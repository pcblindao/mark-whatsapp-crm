import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import agendamento
import crm
import modulos
import quota_plano
import uso_conta
from tests.test_quota_plano import host


class LimitesUso(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.arq = self.root / "quota-plano.json"
        self.enterContext(patch.dict(os.environ, MARK_TENANT_SLUG="teste", SLUG="teste"))
        self.enterContext(patch.object(quota_plano, "ARQUIVO", self.arq))
        self.enterContext(patch.object(agendamento.Agendamento, "_start_reminder_loop"))
        self.paineis = []
        self.agendas = []
        self.crms = []
        for sufixo in ("", "-conta2"):
            pasta = self.root / ("WhatsApp-Assistente" + sufixo) / "painel"
            pasta.mkdir(parents=True)
            self.paineis.append(pasta)
            self.crms.append(crm.CRM(str(pasta / "crm.db")))
            self.agendas.append(agendamento.Agendamento({"AQUI": str(pasta)}))
        self.arq.write_text(json.dumps(dict(contatos_incluidos=1, agendas_incluidas=1, modulos=["crm"])))

    def disputar(self, func):
        barreira = threading.Barrier(2)
        def tarefa(i):
            barreira.wait()
            try:
                func(i)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(tarefa, range(2)), [True, False])

    def salvar(self, i, **dados):
        return self.crms[i].salvar(dict(entidade="clientes", nome="Exemplo", **dados))

    def test_contatos_concorrentes_dois_numeros(self):
        self.disputar(lambda i: self.salvar(i, telefone=f"551100000000{i}"))
        self.assertEqual(uso_conta.contatos_uso(None, self.paineis[0]), 1)

    def test_grupo_duplicado_e_novo(self):
        self.salvar(0, telefone="55 11 90000-0001")
        self.salvar(1, jid="5511900000001@s.whatsapp.net")
        self.salvar(1, jid="123456@g.us")
        with self.assertRaisesRegex(ValueError, "continuar atendendo"):
            self.salvar(0, telefone="5511900000002")
        self.assertEqual(uso_conta.contatos_uso(None, self.paineis[1]), 1)

    def test_conversa_livre_salvo_duplicado_e_conversao(self):
        pasta = self.paineis[0]
        wa = pasta / "whatsapp.db"
        with closing(sqlite3.connect(wa)) as banco, banco:
            banco.execute("CREATE TABLE whatsmeow_lid_map(lid,pn)")
            banco.execute("INSERT INTO whatsmeow_lid_map VALUES('123456','5511900000001')")
            banco.execute("CREATE TABLE whatsmeow_contacts(our_jid,their_jid,first_name,full_name,push_name,business_name)")
            banco.executemany("INSERT INTO whatsmeow_contacts VALUES('999999@s.whatsapp.net',?,?,?,?,?)",
                              [("123456@lid","Exemplo","","",""), ("5511900000002@s.whatsapp.net","","","Conversando","")])
        self.crms[0].wa_db = str(wa)
        dominio = crm.Agenda(self.crms[0], dict(WA_DB=str(wa), MSG_DB=str(pasta/"ausente"),
                            _marca_wa_db=lambda:0, _marca_db=lambda:0, ro=sqlite3.connect,
                            numero_normalizar=lambda n:n))
        dominio.salvar(dict(acao="salvar", nome="Local", telefone="5511900000001"))
        dominio.salvar(dict(acao="vincular", chave="wa:123456@lid"))
        with self.assertRaisesRegex(ValueError, "Amplie"):
            dominio.salvar(dict(acao="salvar", nome="Novo", telefone="5511900000002"))
        with self.crms[0].db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM clientes").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM agenda_contatos").fetchone()[0], 1)

    def test_agendas_uma_vaga_dois_numeros(self):
        self.disputar(lambda i: self.agendas[i].ativar(str(i)))
        dono, = uso_conta.agenda_uso(None, self.paineis[0])
        self.agendas[0].ativar(dono)
        self.assertEqual(uso_conta.agenda_uso(None, self.paineis[1]), {dono})

    def test_compartilhamento_e_reconexao_nao_abrem_agenda(self):
        ag = self.agendas[0]
        ag.ativar("dono")
        with patch.object(ag, "_pessoas", return_value=[{"id":"dono"}, {"id":"p:1"}]):
            ag.agir(dict(action="compartilhar", owner="dono", viewer="p:1", nivel="editar"))
        ag._salvar_conta("dono", refresh_token="teste")
        ag.agir(dict(action="google_desconectar"))
        ag.ativar("dono")
        self.assertEqual(uso_conta.agenda_uso(None, self.paineis[0]), {"dono"})
        with self.assertRaisesRegex(ValueError, "agenda"):
            ag.ativar("p:1")

    def test_modulos_comprados_e_escolha_persistente(self):
        pasta = self.paineis[0]
        self.assertFalse(modulos.ativo(pasta, "hotel"))
        with self.assertRaises(ValueError):
            modulos.definir(pasta, "hotel", True)
        modulos.definir(pasta, "crm", False)
        self.arq.unlink()
        self.assertTrue(modulos.ativo(pasta, "hotel"))
        self.assertFalse(modulos.ativo(pasta, "crm"))
        self.arq.write_text('{"modulos":[]}')
        with patch.dict(os.environ, MARK_TENANT_SLUG="marcos"):
            self.assertTrue(modulos.ativo(pasta, "hotel"))

    def test_primeiro_login_antes_da_sincronizacao(self):
        self.arq.write_text('{"contatos_incluidos":500,"agendas_incluidas":1}')
        self.assertEqual(modulos.contratados(), {"crm","tarefas","contatos","agenda","ia","oficial"})
        with patch.dict(os.environ, SLUG="marcos"):
            # MARK_TENANT_SLUG continua "teste". Identidade ambígua não libera MCP.
            self.assertEqual(modulos.contratados(), set(modulos.LEGADO))

    def test_gratis_sem_arquivo_parcial_contratado_e_matriz(self):
        catalogo = json.loads((Path(__file__).resolve().parents[1] / "saas/planos.json").read_bytes())
        gratis = catalogo["gratis"]
        with patch.dict(os.environ, MARK_PLANO="gratis"):
            self.arq.unlink()
            for campo in ("usuarios_incluidos", "numeros_incluidos", "agendas_incluidas",
                          "disco_limite_bytes", "contatos_incluidos"):
                self.assertEqual(quota_plano.limite(campo), gratis[campo])
            self.assertCountEqual(modulos.contratados(), gratis["modulos"])
            self.arq.write_text('{"usuarios_incluidos":null}')
            self.assertEqual(quota_plano.limite("usuarios_incluidos"), 1)
            self.assertFalse(modulos.ativo(self.paineis[0], "financeiro"))
            self.arq.write_text('{"usuarios_incluidos":3,"modulos":["financeiro","crm"]}')
            self.assertTrue(modulos.ativo(self.paineis[0], "financeiro"))
            self.assertEqual(quota_plano.limite("usuarios_incluidos"), 3)
            self.arq.write_text('{')
            self.assertFalse(modulos.ativo(self.paineis[0], "financeiro"))
            with self.assertRaises(ValueError):
                quota_plano.limite("usuarios_incluidos")
            with patch.dict(os.environ, MARK_TENANT_SLUG="marcos", SLUG="marcos"):
                self.assertCountEqual(modulos.contratados(), modulos.TODOS)
                self.assertIsNone(quota_plano.limite("usuarios_incluidos"))

    def test_franquia_adicionais_e_legado(self):
        base = dict(usuarios_incluidos=1, contatos_incluidos=500, agendas_incluidas=1,
                    numeros_incluidos=1, disco_limite_bytes=500000000, modulos=["crm", "ia"])
        cli = dict(slug="teste", criado_em="2026-12-15T10:00:00", plano="gratis")
        estado = dict(planos={"p": {"modulos": ["hotel", "marketing"]}}, vinculos={})
        def entregar():
            return host.quota_conta(estado, cli, {"gratis": base}, self.root)
        self.assertEqual(entregar(), base)
        estado["vinculos"]["teste"] = dict(plano="p", criado_em=cli["criado_em"],
                                           extras=dict(bloco_contatos=2, agenda_adicional=1, bloco_disco=1, whatsapp=1, usuario_adicional=1))
        q = entregar()
        self.assertEqual([q[k] for k in ("contatos_incluidos", "agendas_incluidas", "disco_limite_bytes",
                                          "numeros_incluidos", "usuarios_incluidos")], [2500, 3, 10500000000, 2, 2])
        self.assertCountEqual(q["modulos"], ["crm", "ia", "hotel", "campanhas"])
        estado["vinculos"]["teste"]["plano"] = None
        self.assertEqual(entregar()["contatos_incluidos"], 2500)
        self.assertEqual(entregar()["modulos"], base["modulos"])
        cli["plano"] = "legado"
        self.assertNotIn("modulos", entregar())
        self.assertNotIn("agendas_incluidas", entregar())

    def test_cada_usuario_contratado_libera_agenda_no_painel(self):
        catalogo = json.loads((Path(__file__).resolve().parents[1] / "saas" / "planos.json").read_bytes())
        cliente = dict(slug="teste", criado_em="2026-12-15T10:00:00", plano="gratis")
        extras = {"usuario_adicional": 4}
        vinculo = dict(plano=None, criado_em=cliente["criado_em"], extras=extras)
        estado = dict(planos={}, vinculos={"teste": vinculo})
        def publicar_quota():
            quota = host.quota_conta(estado, cliente, catalogo, self.root)
            self.arq.write_text(json.dumps(quota))
            return quota
        self.assertIn("oficial", publicar_quota()["modulos"])
        self.assertEqual(quota_plano.limite("agendas_incluidas"), 5)
        agenda = self.agendas[0]
        for i in range(5):
            agenda.ativar(str(i))
        with self.assertRaisesRegex(ValueError, "agenda"):
            agenda.ativar("extra")
        extras["agenda_adicional"] = 1
        publicar_quota()
        agenda.ativar("extra")
        self.assertEqual(len(uso_conta.agenda_uso(None, self.paineis[0])), 6)
        with patch.dict(os.environ, MARK_TENANT_SLUG="marcos"):
            self.assertIsNone(quota_plano.limite("agendas_incluidas"))
