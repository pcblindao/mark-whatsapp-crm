import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from painel.crm import Agenda, CRM
from painel.tarefas import PREFERENCIAS, Tarefas, fuso
from painel.tarefas_ia import Leitura, enviar_resumo, interpretar_prazo


AGORA = datetime.fromisoformat("2026-12-15T09:00:00-03:00")
JID = "15550000001@s.whatsapp.net"
GRUPO = "1234500000000001@g.us"
GRUPO_EXCLUIDO = "1234500000000002@g.us"
ATOR = {"id": "dono", "nome": "Pessoa Teste", "nivel": 3, "gestor": True,
        "conversas": True, "proprio": False, "atribuido": None}


def sugestao(mid, **dados):
    return {"acao": "registrar", "mensagem": mid, "referencia": "",
            "titulo": "Revisar orçamento", "tipo": "me_pediram", "quem_pediu": "",
            "empresa": "", "pessoa": "", "cliente_nome": "", "cliente_telefone": "",
            "prazo": "", "cobranca": "", **dados}


class TestTarefas(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.mensagens = self.pasta / "mensagens-sinteticas.db"
        with closing(sqlite3.connect(self.mensagens)) as con, con:
            con.executescript("""CREATE TABLE chats(jid TEXT PRIMARY KEY,name TEXT);
                CREATE TABLE messages(id TEXT,chat_jid TEXT,sender TEXT,content TEXT,timestamp TEXT,
                                      is_from_me INTEGER,revoked INTEGER DEFAULT 0,media_type TEXT DEFAULT '');
            """)
            con.executemany("INSERT INTO chats VALUES(?,?)",
                            [(JID, "Contato Teste"), (GRUPO, "Grupo Teste"), (GRUPO_EXCLUIDO, "Grupo Fora")])
        self.crm = CRM(self.pasta / "crm.db")
        self.tarefas = Tarefas(self.crm, "numero-teste", self.mensagens)
        self.chamar = Mock(return_value='{"sugestoes":[]}')
        self.registrar = Mock()
        self.leitura = Leitura(self.tarefas, lambda: True, lambda: [self.chamar], self.registrar)

    def configurar(self, **kwargs):
        return self.tarefas.configurar(dict(PREFERENCIAS, **kwargs), AGORA)

    def mensagem(self, mid, corpo, jid=JID, quando=None, remetente=None):
        with closing(sqlite3.connect(self.mensagens)) as con, con:
            con.execute("INSERT INTO messages(id,chat_jid,sender,content,timestamp) VALUES(?,?,?,?,?)",
                        (mid, jid, remetente or jid, corpo, (quando or AGORA).isoformat()))

    def caixa(self):
        return self.tarefas.listar(ATOR, agora=AGORA)["sugestoes"]

    def responder(self, *itens):
        self.chamar.return_value = json.dumps({"sugestoes": itens})
        return self.leitura.rodar(AGORA)

    def aprovar(self, s, acao="aprovar", **campos):
        return self.tarefas.alterar({"acao": acao, "id": s["id"], "revisao": s["revisao"], "campos": campos}, ATOR)

    def test_migracao_preserva_tarefa_anterior_e_sincroniza_crm(self):
        anterior = self.pasta / "anterior.db"
        with closing(sqlite3.connect(anterior)) as con, con:
            con.executescript("""CREATE TABLE tarefas(id TEXT PRIMARY KEY,titulo TEXT,prazo TEXT,concluida INTEGER,
                notas TEXT,responsavel TEXT,prioridade TEXT);
                INSERT INTO tarefas VALUES('antiga','Tarefa antiga','2026-12-15',0,'Nota original','Equipe Teste','Alta');""")
        crm = CRM(anterior)
        CRM(anterior)
        modulo = Tarefas(crm, "teste", self.mensagens)
        antiga = modulo.listar(ATOR, agora=AGORA)["tarefas"][0]
        self.assertEqual((antiga["id"], antiga["titulo"], antiga["notas"], antiga["responsavel"]),
                         ("antiga", "Tarefa antiga", "Nota original", "Equipe Teste"))
        self.assertEqual(antiga["urgencia"], "Urgente")
        modulo.alterar({"acao": "salvar", "id": "antiga", "versao": antiga["atualizado"],
                       "campos": {"situacao": "esperando", "prazo_hora": "11:30"}}, ATOR)
        self.assertEqual(modulo.listar(ATOR, agora=AGORA)["tarefas"][0]["situacao"], "esperando")
        crm.salvar({"entidade": "tarefas", "id": "antiga", "concluida": 1})
        self.assertEqual(modulo.listar(ATOR, agora=AGORA)["tarefas"][0]["situacao"], "feita")
        crm.salvar({"entidade": "tarefas", "id": "antiga", "concluida": 0, "prazo": "2026-12-16"})
        tarefa = modulo.listar(ATOR, agora=AGORA)["tarefas"][0]
        self.assertEqual((tarefa["situacao"], tarefa["prazo_hora"]), ("a_fazer", ""))
        self.assertNotIn("conversa_jid", crm.listar()["tarefas"][0])

    def test_prazos_usam_horario_local_e_evidencia_literal(self):
        momento = datetime(2026, 12, 16, 1, tzinfo=timezone.utc)
        zona = fuso("America/Sao_Paulo")
        casos = {"amanhã cedo": ("2026-12-16", "09:00"), "até sexta": ("2026-12-18", ""),
                 "na próxima sexta": ("2026-12-25", ""), "hoje às 17h30": ("2026-12-15", "17:30"),
                 "até 21/12 às 15:15": ("2026-12-21", "15:15"), "em dois dias": ("2026-12-17", ""),
                 "em 2 de janeiro": ("2027-01-02", ""), "2027-01-05": ("2027-01-05", ""),
                 "31/02": ("", ""), "assim que der": ("", "")}
        for expressao, esperado in casos.items():
            with self.subTest(expressao=expressao):
                self.assertEqual(interpretar_prazo(expressao, momento, zona), esperado)
        self.configurar(ia_ligada=True)
        self.mensagem("sem-data", "Pode revisar o orçamento?")
        self.assertTrue(self.responder(sugestao("sem-data", prazo="amanhã cedo", empresa="Empresa Inventada")))
        atual = self.caixa()[0]
        self.assertEqual((atual["prazo"], atual["prazo_hora"], atual["empresa"]), ("", "", ""))

    def test_leitura_incremental_pula_historico_e_grupo_excluido(self):
        self.mensagem("antiga", "Histórico fora da análise.")
        self.configurar(ia_ligada=True, grupos_excluidos=[GRUPO_EXCLUIDO])
        self.mensagem("grupo-fora", "Não enviar à IA.", GRUPO_EXCLUIDO)
        self.mensagem("grupo-lido", "Pode revisar o orçamento?", GRUPO)
        self.mensagem("anterior-importada", "Sincronizada depois.", quando=AGORA - timedelta(days=5))
        self.assertTrue(self.responder(sugestao("grupo-lido")))
        self.assertTrue(self.leitura.rodar(AGORA))  # consome a importação antiga sem chamar a IA
        self.assertFalse(self.leitura.rodar(AGORA))
        self.assertEqual(self.chamar.call_count, 1)
        dados = json.loads(self.chamar.call_args.args[1])
        self.assertEqual([m["id"] for m in dados["mensagens"]], ["grupo-lido"])
        self.assertEqual(self.caixa()[0]["conversa_jid"], GRUPO)
        self.configurar(ia_ligada=True)
        self.mensagem("grupo-liberado", "Revisar o novo orçamento.", GRUPO_EXCLUIDO)
        self.assertTrue(self.responder())
        self.assertEqual([m["id"] for m in json.loads(self.chamar.call_args.args[1])["mensagens"]], ["grupo-liberado"])

    def test_deduplicacao_atualiza_e_conclui_so_com_aprovacao_em_um_crm(self):
        cliente = self.crm.salvar({"entidade": "clientes", "nome": "Cliente Teste",
                                   "telefone": "(1) 555-000-0001", "empresa": "Empresa Teste"})["id"]
        self.configurar(ia_ligada=True)
        self.mensagem("primeira", "Contato Teste: revisar orçamento até sexta.")
        self.assertTrue(self.responder(sugestao("primeira", prazo="até sexta")))
        primeira = self.caixa()[0]
        self.mensagem("reforco", "Agora é urgente, preciso amanhã cedo.")
        self.assertTrue(self.responder(sugestao("reforco", referencia="s:" + primeira["id"],
                                               prazo="amanhã cedo", cobranca="é urgente")))
        pendente, = self.caixa()
        self.assertEqual((pendente["id"], pendente["prazo_hora"], pendente["cliente_id"]), (primeira["id"], "09:00", cliente))
        self.assertEqual(self.crm.listar()["tarefas"], [])
        with self.assertRaisesRegex(ValueError, "sugestão mudou"):
            self.aprovar(primeira)
        tarefa_id = self.aprovar(pendente, titulo="Revisar orçamento corrigido")["id"]
        self.assertEqual(self.tarefas.listar(ATOR, agora=AGORA)["tarefas"][0]["mensagem_id"], "primeira")
        Agenda(self.crm, {})
        self.crm.salvar({"entidade": "clientes", "id": cliente, "jid": JID})
        ficha, = self.crm.contexto_conversa([JID])["tarefas"]
        self.assertEqual(ficha["titulo"], "Revisar orçamento corrigido")
        salva, = self.crm.listar()["tarefas"]
        self.assertEqual((salva["id"], salva["cliente_id"], salva["prioridade"]), (tarefa_id, cliente, "Urgente"))
        self.mensagem("novo-prazo", "A revisão ficou para sexta às 16h.")
        self.assertTrue(self.responder(sugestao("novo-prazo", referencia="t:" + tarefa_id, prazo="sexta às 16h")))
        atualizacao, = self.caixa()
        self.assertEqual(atualizacao["acao"], "atualizar")
        self.assertEqual(self.crm.listar()["tarefas"][0]["prazo"], "2026-12-16")
        self.aprovar(atualizacao)
        self.assertEqual(self.crm.listar()["tarefas"][0]["prazo"], "2026-12-18")
        self.mensagem("entrega", "Segue o orçamento revisado.")
        self.assertTrue(self.responder(sugestao("entrega", acao="concluir", referencia="t:" + tarefa_id)))
        conclusao, = self.caixa()
        self.assertFalse(self.crm.listar()["tarefas"][0]["concluida"])
        self.aprovar(conclusao)
        feita, = self.crm.listar()["tarefas"]
        self.assertEqual((feita["id"], feita["concluida"]), (tarefa_id, 1))

    def test_json_invalido_descartado_e_limite_conta_tentativas(self):
        self.configurar(ia_ligada=True, limite_diario=1)
        self.mensagem("nova", "Revisar orçamento.")
        self.chamar.return_value = 'Texto fora do JSON {"sugestoes":[]}'
        self.assertTrue(self.leitura.rodar(AGORA))
        self.assertEqual(self.caixa(), [])
        self.mensagem("outra", "Revisar também a proposta.")
        self.assertFalse(self.leitura.rodar(AGORA))
        self.assertEqual(self.chamar.call_count, 1)
        self.assertEqual(self.registrar.call_args.args[0], "tarefas_ia_resposta_invalida")
        self.assertTrue(self.leitura.rodar(AGORA + timedelta(days=1)))
        self.assertEqual(self.chamar.call_count, 2)

    def test_resumo_simulado_uma_vez_e_avisos(self):
        enviar = Mock(return_value={"success": True})
        ativo = lambda: True
        self.assertFalse(enviar_resumo(self.tarefas, ativo, enviar, AGORA))
        enviar.assert_not_called()
        self.configurar(avisos=True, resumo=True, numero="15550000002", horario="09:00")
        for titulo, dia in (("Tarefa de hoje", "2026-12-15"), ("Tarefa atrasada", "2026-12-14")):
            self.crm.salvar({"entidade": "tarefas", "titulo": titulo, "prazo": dia})
        self.assertEqual(self.tarefas.listar(ATOR, somente_avisos=True, agora=AGORA), {"avisos": 2})
        self.assertFalse(enviar_resumo(self.tarefas, ativo, enviar, AGORA - timedelta(minutes=1)))
        self.assertTrue(enviar_resumo(self.tarefas, ativo, enviar, AGORA))
        self.assertFalse(enviar_resumo(self.tarefas, ativo, enviar, AGORA + timedelta(minutes=20)))
        enviar.assert_called_once_with("15550000002", "Bom dia! Hoje você tem 1 tarefa com prazo e 1 atrasada.")


if __name__ == "__main__":
    unittest.main()
