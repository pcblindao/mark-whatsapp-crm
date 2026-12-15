import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from painel import agendamento, crm, mcp_rotina, tarefas


class TestMCPRotina(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)
        self.efeito_externo = Mock(side_effect=AssertionError("Chamada externa durante uma operação local"))
        self.cota = Mock(return_value={})
        cota_agenda = patch.object(agendamento.quota_plano, "documento", self.cota)
        cota_contatos = patch.object(crm.uso_conta.quota_plano, "documento", self.cota)
        cota_agenda.start()
        self.addCleanup(cota_agenda.stop)
        cota_contatos.start()
        self.addCleanup(cota_contatos.stop)

        self.g = {
            "CONTA_ID": "numero-teste", "AQUI": temp.name,
            "MSG_DB": str(self.pasta / "mensagens-teste.db"), "WA_DB": str(self.pasta / "contatos-teste.db"),
            "ro": sqlite3.connect, "_marca_db": lambda: 0, "_marca_wa_db": lambda: 0,
            "numero_normalizar": lambda n: n.lstrip("+") if re.fullmatch(r"\+?[1-9][0-9]{9,14}", n) else "",
            "estado_ler_cache": lambda: {},
            "usuarios_do_painel": lambda: ["Titular Teste", "Pessoa da Conta"],
            "_acessos_mod": SimpleNamespace(_ler=lambda: {"pessoas": [
                {"id": "equipe-local", "nome": "Pessoa da Conta", "ativo": True, "contas": ["numero-teste"]},
                {"id": "equipe-fora", "nome": "Outra Pessoa", "ativo": True, "contas": ["outro-numero"]},
            ]}),
            "_nomes_cache": {"t": 100}, "enviar_mensagem": self.efeito_externo,
            "_emit_integracao": self.efeito_externo,
        }
        self.crm = crm.CRM(self.pasta / "crm.db")
        self.contatos = crm.Agenda(self.crm, self.g)
        self.tarefas = tarefas.Tarefas(self.crm, self.g["CONTA_ID"], self.g["MSG_DB"])
        with patch.object(agendamento.Agendamento, "_start_reminder_loop"):
            self.agenda = agendamento.Agendamento(self.g)
        self.agenda._create_google_event = self.efeito_externo
        self.agenda._fetch_connected_email = self.efeito_externo
        self.agenda._atualizar_convidados_google = self.efeito_externo
        self.g.update(_crm_domain=self.crm, _agenda_domain=self.contatos,
                      _agendamento_domain=self.agenda, _tarefas=self.tarefas)
        self.catalogo = {f["name"]: f for f in mcp_rotina.ferramentas(self.g)}

    def tearDown(self):
        self.efeito_externo.assert_not_called()

    def chamar(self, nome, /, **args):
        resposta = self.catalogo[nome]["executar"](args)
        json.dumps(resposta, allow_nan=False)
        return resposta

    def itens(self, nome, /, **args):
        return self.chamar(nome, **args)["itens"]

    def campo_crm(self, entidade, ident, campo):
        with self.crm.db() as c:
            return c.execute(f"SELECT {campo} FROM {entidade} WHERE id=?", (ident,)).fetchone()[0]

    def contatos_whatsapp_ficticios(self):
        with closing(sqlite3.connect(self.g["WA_DB"])) as c, c:
            c.executescript("""
                CREATE TABLE whatsmeow_lid_map(lid,pn);
                CREATE TABLE whatsmeow_contacts(our_jid,their_jid,first_name,full_name,push_name,business_name);
                INSERT INTO whatsmeow_contacts VALUES
                  ('12025550100@s.whatsapp.net','12025550101@s.whatsapp.net','Nome salvo','','',''),
                  ('12025550100@s.whatsapp.net','12025550102@s.whatsapp.net','','','Nome público','');
            """)

    def test_contrato_descritores_e_argumentos_desconhecidos(self):
        self.assertEqual(len(self.catalogo), 16)
        for area, gravacoes in (("tarefas", 2), ("agenda", 2), ("contatos", 2), ("crm", 4)):
            ferramentas = [t for t in self.catalogo.values() if t["area"] == area]
            self.assertEqual(sum(t["escrita"] for t in ferramentas), gravacoes)
            for t in ferramentas:
                with self.subTest(nome=t["name"]):
                    self.assertEqual(set(t), {"name", "description", "inputSchema", "area", "escrita", "executar"})
                    self.assertTrue(t["name"].startswith(area + "_"))
                    self.assertIs(t["inputSchema"]["additionalProperties"], False)
                    json.dumps(t["inputSchema"])
                    for dados in ([], None, {"account_id": "outra-conta"}, {"acao": "apagar"}):
                        with self.assertRaises(ValueError):
                            t["executar"](dados)

    def test_rejeita_tipos_limites_e_edicoes_vazias(self):
        exemplos = [
            ("tarefas_listar", {"limite": True}), ("tarefas_listar", {"pagina": 10_001}),
            ("tarefas_criar", {"titulo": "  "}), ("tarefas_criar", {"titulo": "T" * 201}),
            ("tarefas_criar", {"titulo": "Teste", "notas": "\ud800"}),
            ("tarefas_criar", {"titulo": "Teste", "tipo": []}),
            ("tarefas_editar", {"id": "tarefa", "versao": "versao"}),
            ("agenda_editar", {"id": "reuniao", "status": "cancelada"}),
            ("agenda_criar", {"titulo": "Teste", "inicio_iso": "2026-12-27T10:00"}),
            ("agenda_criar", {"titulo": "Teste", "inicio_iso": "2026-12-27T10:00-03:00", "duracao_min": 481}),
            ("contatos_editar", {"chave": "crm:cliente", "nome": "Cliente"}),
            ("contatos_criar", {"nome": "Nome", "telefone": "+12025550101", "email": "abc@"}),
            ("crm_criar_oportunidade", {"titulo": "Teste", "valor_centavos": 12.5}),
            ("crm_editar_cliente", {"id": "cliente", "nome": "Novo nome"}),
        ]
        for nome, args in exemplos:
            with self.subTest(nome=nome, args=args), self.assertRaises(ValueError):
                self.chamar(nome, **args)

    def test_cria_edita_tarefa_e_mantem_mesma_tabela_do_crm(self):
        cliente = self.chamar("crm_criar_cliente", nome="Cliente Tarefa")["id"]
        ident = self.chamar("tarefas_criar", titulo="Revisar", prazo="2026-12-22", prazo_hora="08:30",
                            tipo="eu_prometi", responsavel_id="equipe-local", cliente_id=cliente)["id"]
        antiga, = self.itens("tarefas_listar", cliente_id=cliente)
        self.assertEqual((antiga["id"], antiga["responsavel"], antiga["prazo_hora"]),
                         (ident, "Pessoa da Conta", "08:30"))
        self.chamar("tarefas_editar", id=ident, versao=antiga["atualizado"], situacao="feita", prazo="")
        atual, = self.itens("tarefas_listar", situacao="feita")
        self.assertEqual((atual["id"], atual["prazo"], atual["prazo_hora"]), (ident, "", ""))
        self.assertEqual(self.campo_crm("tarefas", ident, "concluida"), 1)
        with self.assertRaisesRegex(ValueError, "mudou"):
            self.chamar("tarefas_editar", id=ident, versao=antiga["atualizado"], titulo="Versão vencida")

    def test_tarefas_ignora_outro_numero_e_omite_conversas_e_sugestoes(self):
        ident = self.crm.salvar({"entidade": "tarefas", "titulo": "Só a local"})["id"]
        outra = self.crm.salvar({"entidade": "tarefas", "titulo": "Outra conta"})["id"]
        with self.crm.db() as c:
            c.execute("UPDATE tarefas SET conversa_jid='12025550100@s.whatsapp.net',mensagem_id='msg-ficticia' WHERE id=?", (ident,))
            c.execute("UPDATE tarefas SET conta_origem='outra' WHERE id=?", (outra,))
            c.execute("""INSERT INTO tarefas_sugestoes(conversa_jid,chave,acao,dados,atualizado)
                         VALUES('12345000000@g.us','x','registrar','{}','')""")
        self.assertEqual(self.itens("tarefas_listar", id=outra), [])
        local, = self.itens("tarefas_listar")
        self.assertNotIn("conversa_jid", local)
        self.assertNotIn("mensagem_id", local)
        self.assertNotIn("sugestoes", self.chamar("tarefas_listar"))
        with self.assertRaisesRegex(ValueError, "indisponível"):
            self.chamar("tarefas_editar", id=outra, versao=self.campo_crm("tarefas", outra, "atualizado"), titulo="Não")
        with self.assertRaises(RuntimeError):
            self.g["CONTA_ID"] = "outra"
            self.chamar("tarefas_listar")

    def test_tarefa_rejeita_usuario_de_outro_numero_e_prazo_invalido(self):
        for campos in ({"responsavel_id": "equipe-fora"}, {"cliente_id": "fora"},
                       {"prazo": "2026-02-31"}, {"prazo_hora": "08:30"}, {"prazo_hora": "24:00", "prazo": "2026-12-20"}):
            with self.subTest(campos=campos), self.assertRaises(ValueError):
                self.chamar("tarefas_criar", titulo="Teste", **campos)
        self.assertEqual(self.itens("tarefas_listar"), [])

    def test_agenda_mantem_reuniao_local_sem_lembrete_ou_google(self):
        self.agenda._salvar_conta("dono", refresh_token="valor-ficticio")
        ident = self.chamar("agenda_criar", titulo="Reunião Teste", inicio_iso="2030-12-22T12:00Z")["id"]
        self.chamar("agenda_editar", id=ident, titulo="Revisão Teste", duracao_min=60)
        item, = self.itens("agenda_listar", id=ident)
        self.assertEqual(set(item), {"id", "titulo", "inicio_iso", "duracao_min", "observacoes", "status"})
        self.assertEqual((item["titulo"], item["duracao_min"], item["inicio_iso"]),
                         ("Revisão Teste", 60, "2030-12-22T12:00:00+00:00"))
        with self.agenda._db() as c:
            r = c.execute("SELECT * FROM reunioes WHERE id=?", (ident,)).fetchone()
            self.assertEqual((r["agenda"], r["jid"], r["google_event_id"], r["lembrete_min"]), ("dono", "", "", 0))
        self.agenda._enviar_lembretes_pendentes(datetime.fromisoformat(item["inicio_iso"]))

    def test_agenda_restringe_titular_e_edicoes_com_efeitos_externos(self):
        base = {"titulo": "Teste", "inicio_iso": "2026-12-22T12:00:00-03:00"}
        membro, google, lembrete = [self.chamar("agenda_criar", **base)["id"] for _ in range(3)]
        with self.agenda._db() as c:
            c.execute("UPDATE reunioes SET agenda='p:equipe-local' WHERE id=?", (membro,))
            c.execute("UPDATE reunioes SET google_event_id='externo-ficticio' WHERE id=?", (google,))
            c.execute("UPDATE reunioes SET jid='12025550101@s.whatsapp.net',lembrete_min=30 WHERE id=?", (lembrete,))
        self.assertEqual({r["id"] for r in self.itens("agenda_listar")}, {google, lembrete})
        for ident in (membro, google, lembrete):
            with self.subTest(ident=ident), self.assertRaises(ValueError):
                self.chamar("agenda_editar", id=ident, inicio_iso="2030-12-22T12:00Z")

    def test_agenda_filtra_intervalo_por_instante_e_ordena_legado_sem_fuso(self):
        local = self.chamar("agenda_criar", titulo="Hora local", inicio_iso="2030-12-22T09:00-03:00")["id"]
        externa = self.chamar("agenda_criar", titulo="Outro fuso", inicio_iso="2030-12-22T18:59+07:00")["id"]
        with self.agenda._db() as c:
            c.execute("UPDATE reunioes SET inicio_iso='2030-12-22T09:00' WHERE id=?", (local,))
        filtrados = self.itens("agenda_listar", inicio="2030-12-22T11:59Z", fim="2030-12-22T12:01Z")
        self.assertEqual([r["id"] for r in filtrados], [externa, local])
        self.assertEqual(self.itens("agenda_listar", fim="2030-12-22T11:59Z"), [])
        with self.assertRaises(ValueError):
            self.chamar("agenda_listar", inicio="2030-12-22T12:00Z", fim="2030-12-22T11:59Z")

    def test_agenda_aplica_cota_de_agendas_ativas(self):
        self.cota.return_value = {"agendas_incluidas": 1}
        with self.agenda._db() as c:
            c.execute("INSERT INTO agendas_ativas VALUES ('p:equipe-local')")
        with patch.object(agendamento.quota_plano, "ARQUIVO", self.pasta / "cota-teste.json"):
            with self.assertRaisesRegex(ValueError, "Seu plano inclui"):
                self.chamar("agenda_criar", titulo="Teste", inicio_iso="2030-12-22T12:00Z")
        self.assertEqual(self.itens("agenda_listar"), [])

    def test_contatos_cria_edita_parcialmente_e_atualiza_cache(self):
        contato = self.chamar("contatos_criar", nome="Pessoa Teste", telefone="+12025550101",
                              email="teste@example.test", empresa="Oficina Teste")["chave"]
        self.chamar("contatos_editar", chave=contato, notas="Nota alterada")
        r, = self.itens("contatos_listar", busca="Pessoa Teste")
        self.assertEqual((r["telefone"], r["email"], r["empresa"], r["notas"]),
                         ("12025550101", "teste@example.test", "Oficina Teste", "Nota alterada"))
        self.assertEqual(self.g["_nomes_cache"]["t"], 0)
        with self.assertRaisesRegex(ValueError, "Já existe"):
            self.chamar("contatos_criar", nome="Cadastro duplicado", telefone="+12025550101")
        self.assertEqual(self.itens("contatos_listar"), [r])

    def test_contatos_mostra_salvos_do_whatsapp_e_resguarda_dados_crm(self):
        self.contatos_whatsapp_ficticios()
        cliente = self.crm.salvar({"entidade": "clientes", "nome": "Nome só do CRM",
                                  "email": "crm@example.test", "empresa": "Privado CRM",
                                  "jid": "12025550101@s.whatsapp.net"})["id"]
        crm_so = self.crm.salvar({"entidade": "clientes", "nome": "Solo CRM"})["id"]
        wa, = self.itens("contatos_listar")
        self.assertEqual((wa["chave"], wa["nome"], wa["email"], wa["empresa"]),
                         ("wa:12025550101@s.whatsapp.net", "Nome salvo", "", ""))
        self.assertEqual(self.itens("contatos_listar", busca="Nome só do CRM"), [])
        self.assertEqual(self.itens("contatos_listar", busca="Solo CRM"), [])
        self.assertNotIn(crm_so, json.dumps(wa))
        with self.assertRaisesRegex(ValueError, "Contato indisponível"):
            self.chamar("contatos_editar", chave="wa:12025550102@s.whatsapp.net", notas="Teste")
        local = self.contatos.salvar({"acao": "salvar", "chave": wa["chave"],
                                     "nome": "Nome no painel", "email": "painel@example.test"})["chave"]
        self.chamar("contatos_editar", chave=local, nome="Nome novo")
        with self.crm.db() as c:
            self.assertEqual(c.execute("SELECT crm_id FROM agenda_contatos").fetchone()[0], cliente)
        self.assertEqual(self.campo_crm("clientes", cliente, "nome"), "Nome só do CRM")
        with self.assertRaisesRegex(ValueError, "só pode ser alterado"):
            self.chamar("contatos_editar", chave=local, telefone="+12025550103")

    def test_contatos_e_clientes_aplicam_cota_sem_gravacao_parcial(self):
        self.cota.return_value = {"contatos_incluidos": 1}
        with patch.object(crm.uso_conta.quota_plano, "ARQUIVO", self.pasta / "cota-teste.json"):
            self.chamar("contatos_criar", nome="Teste um", telefone="+12025550101")
            with self.assertRaisesRegex(ValueError, "Sua conta inclui"):
                self.chamar("contatos_criar", nome="Teste dois", telefone="+12025550102")
            with self.assertRaisesRegex(ValueError, "Sua conta inclui"):
                self.chamar("crm_criar_cliente", nome="Cliente fora", telefone="+12025550103")
        self.assertEqual(len(self.itens("contatos_listar")), 1)
        self.assertEqual(self.itens("crm_listar_clientes"), [])

    def test_crm_cria_edita_filtra_clientes_oportunidades_e_funis(self):
        cliente = self.chamar("crm_criar_cliente", nome="Clínica Exemplo", telefone="+12025550101")["id"]
        r, = self.itens("crm_listar_clientes", busca="clinica")
        self.chamar("crm_editar_cliente", id=cliente, versao=r["atualizado"], empresa="Empresa Teste")
        with self.assertRaisesRegex(ValueError, "alterado"):
            self.chamar("crm_editar_cliente", id=cliente, versao=r["atualizado"], empresa="Concorrente")
        funil, = self.itens("crm_listar_funis")
        op = self.chamar("crm_criar_oportunidade", titulo="Orçamento", cliente_id=cliente, funil_id=funil["id"])["id"]
        antiga, = self.itens("crm_listar_oportunidades", funil_id=funil["id"], cliente_id=cliente)
        etapa = funil["etapas"][1]["nome"]
        self.chamar("crm_editar_oportunidade", id=op, versao=antiga["atualizado"], etapa=etapa, valor_centavos=150)
        atual, = self.itens("crm_listar_oportunidades", etapa=etapa)
        self.assertEqual((atual["id"], atual["valor_centavos"], atual["cliente_id"]), (op, 150, cliente))
        self.assertEqual(self.campo_crm("clientes", cliente, "empresa"), "Empresa Teste")

    def test_crm_respeita_regras_e_omite_arquivados_dados_internos_e_outros_dominios(self):
        ident = self.crm.salvar({"entidade": "clientes", "nome": "Teste",
                                 "jid": "12025550101@s.whatsapp.net"})["id"]
        self.crm.salvar({"entidade": "tarefas", "titulo": "Somente Tarefas", "cliente_id": ident})
        self.crm.salvar({"entidade": "atividades", "titulo": "Nota interna", "cliente_id": ident})
        dados = self.chamar("crm_listar_clientes")
        self.assertEqual(set(dados), {"itens", "pagina", "proxima_pagina"})
        self.assertNotIn("jid", dados["itens"][0])
        self.assertNotIn("extras", dados["itens"][0])
        with self.assertRaisesRegex(ValueError, "Etapa inválida"):
            self.chamar("crm_criar_oportunidade", titulo="Teste", etapa="Desconhecida")
        self.crm.salvar({"entidade": "clientes", "id": ident, "acao": "arquivar"})
        self.assertEqual(self.itens("crm_listar_clientes"), [])
        with self.assertRaises(ValueError):
            self.chamar("crm_editar_cliente", id=ident, versao=self.campo_crm("clientes", ident, "atualizado"), nome="Novo")
        with self.assertRaises(ValueError):
            self.chamar("crm_criar_oportunidade", titulo="Teste", cliente_id=ident)

    def test_versao_vazia_permite_editar_registro_legado_uma_vez(self):
        with self.crm.db() as c:
            c.execute("INSERT INTO tarefas(id,titulo) VALUES('tarefa-antiga','Tarefa antiga')")
            c.execute("INSERT INTO clientes(id,nome) VALUES('cliente-antigo','Cliente antigo')")
        for ident, listar, editar, campo in (
            ("tarefa-antiga", "tarefas_listar", "tarefas_editar", "titulo"),
            ("cliente-antigo", "crm_listar_clientes", "crm_editar_cliente", "nome"),
        ):
            with self.subTest(ident=ident):
                antigo, = self.itens(listar, id=ident)
                self.assertEqual(antigo["atualizado"], "")
                self.chamar(editar, id=ident, versao="", **{campo: "Revisto"})
                with self.assertRaises(ValueError):
                    self.chamar(editar, id=ident, versao="", **{campo: "Conflito"})
                atual, = self.itens(listar, id=ident)
                self.assertEqual(atual[campo], "Revisto")

    def test_paginacao_e_erro_interno_sem_caminho_ou_dados_da_conexao(self):
        for nome in ("Contato Um", "Contato Dois", "Contato Três"):
            self.chamar("crm_criar_cliente", nome=nome)
        primeira = self.chamar("crm_listar_clientes", limite=2)
        segunda = self.chamar("crm_listar_clientes", limite=2, pagina=primeira["proxima_pagina"])
        self.assertEqual((len(primeira["itens"]), len(segunda["itens"]), segunda["proxima_pagina"]), (2, 1, None))
        self.assertEqual(len({r["id"] for r in primeira["itens"] + segunda["itens"]}), 3)
        with patch.object(self.crm, "db", side_effect=sqlite3.Error("informação interna")):
            with self.assertRaisesRegex(RuntimeError, "^O serviço de crm está indisponível"):
                self.chamar("crm_listar_clientes")
