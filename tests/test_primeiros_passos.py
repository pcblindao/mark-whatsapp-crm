import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import primeiros_passos as pp


class Guia(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.g = dict(AQUI=self.pasta, ACCOUNT_IDS_TODOS=["demo"], _whatsapp_oficial=self,
                      _situacao_numero=lambda _: {"logged_in": False, "active": True},
                      ia_ordem=lambda: ["ia_teste"], ia_conectada=lambda _: False)
        with self.db() as db:
            db.execute("CREATE TABLE numeros(status TEXT)")
        for nome, tabela in [("crm", "tarefas"), ("crm", "oportunidades"), ("agendamento", "reunioes")]:
            with closing(sqlite3.connect(self.pasta / (nome + ".db"))) as db:
                db.execute("CREATE TABLE " + tabela + "(id INTEGER)")

    def db(self):
        return closing(sqlite3.connect(self.pasta / "oficial.db", isolation_level=None))

    def agir(self, acao="ler", passo=None):
        return pp.atualizar(self.g, dict(acao=acao, passo=passo))

    def test_elegibilidade(self):
        arq = self.pasta / "quota.json"
        with patch.dict(os.environ, {"SLUG": "loja"}, clear=True), patch.object(pp.quota_plano, "ARQUIVO", arq):
            self.assertFalse(pp.elegivel())
            arq.write_text('{"contatos_incluidos":500,"agendas_incluidas":1}')
            self.assertTrue(pp.elegivel())
            for plano in ("teste", "essencial", "personalizado"):
                with patch.dict(os.environ, {"MARK_PLANO": plano}):
                    self.assertFalse(pp.elegivel())
            with patch.dict(os.environ, {"MARK_SAAS_MATRIZ_LOCAL": "1"}):
                self.assertFalse(pp.elegivel())
            arq.write_text('{"contatos_incluidos":500}')
            self.assertFalse(pp.elegivel())
            os.environ["MARK_PLANO"] = "gratis"
            self.assertTrue(pp.elegivel())
            for campo in ("MARK_TENANT_SLUG", "SLUG"):
                with patch.dict(os.environ, {campo:"marcos"}):
                    self.assertFalse(pp.elegivel())
            arq.write_text("corrompido")
            self.assertFalse(pp.elegivel())

    def test_pular_retornar_fechar_e_isolar(self):
        self.agir("pular","agenda")
        self.agir("dica","ia")
        self.agir("fechar")
        estado = self.agir()
        self.assertTrue(estado["fechado"])
        self.assertEqual(estado["dicas"], ["ia"])
        self.assertEqual(estado["pulados"], ["agenda"])
        self.assertEqual(estado["feitos"], [])
        with tempfile.TemporaryDirectory() as outra:
            with patch.dict(self.g, AQUI=outra):
                self.assertFalse(self.agir()["fechado"])
                self.assertEqual(self.agir()["pulados"], [])
        self.assertFalse(self.agir("retomar")["fechado"])
        self.assertEqual(self.agir("voltar","agenda")["pulados"], [])

    def test_so_provas_e_marcos_persistentes(self):
        self.assertEqual(self.agir("verificar")["feitos"], [])
        self.agir("pular","crm")
        self.agir("conversa")
        self.g.update(_situacao_numero=lambda _: {"logged_in":True}, ia_conectada=lambda _:True)
        for nome, tabela in [("crm","tarefas"), ("crm","oportunidades"), ("agendamento","reunioes")]:
            with closing(sqlite3.connect(self.pasta / (nome + ".db"))) as db, db:
                db.execute("INSERT INTO " + tabela + " VALUES(1)")
        resultado = self.agir("verificar")
        self.assertEqual(resultado["feitos"], list(pp.PASSOS))
        self.assertEqual(resultado["pulados"], [])
        self.g.update(ia_conectada=lambda _:False)
        self.assertEqual(self.agir("verificar"), resultado)

    def test_meta_exige_teste_bem_sucedido(self):
        with self.db() as db:
            db.execute("INSERT INTO numeros VALUES('nova')")
            self.assertEqual(self.agir("verificar")["feitos"], [])
            db.execute("UPDATE numeros SET status='ok'")
            self.assertEqual(self.agir("verificar")["feitos"], ["whatsapp"])

    def test_nao_aceita_marcar_manual(self):
        for acao, passo in [("pular","admin"), ("feito","crm"), ("dica",{})]:
            with self.assertRaises(ValueError):
                self.agir(acao,passo)
