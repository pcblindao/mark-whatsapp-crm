import importlib.util
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

CAMINHO = Path(__file__).resolve().parents[1] / "painel" / "agenda.py"
spec = importlib.util.spec_from_file_location("agenda_teste", CAMINHO)
agenda = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agenda)


class Banco:
    def __init__(self, caminho):
        self.caminho = caminho
        with self.db() as c:
            c.execute("create table clientes(id text,jid text,nome text,telefone text,email text,empresa text,arquivado int)")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.caminho)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()


class Renomear(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        g = {"WA_DB": os.path.join(pasta.name, "nao-ha.db"), "MSG_DB": os.path.join(pasta.name, "nao-ha2.db"),
             "_marca_wa_db": lambda: 0, "_marca_db": lambda: 0}
        self.a = agenda.Agenda(Banco(os.path.join(pasta.name, "crm.db")), g)
        self.jid = "5511900000001@s.whatsapp.net"

    def renomear(self, nome, jid=None):
        return self.a.salvar({"acao": "renomear", "jid": jid or self.jid, "nome": nome})

    def test_salva_troca_e_volta_ao_nome_do_whatsapp(self):
        self.renomear("  Pessoa   Exemplo ")
        self.assertEqual(self.a.nomes_locais(), {"5511900000001": "Pessoa Exemplo"})
        self.renomear("Outro Nome")
        self.assertEqual(self.a.nomes_locais(), {"5511900000001": "Outro Nome"})
        self.renomear("")
        self.assertEqual(self.a.nomes_locais(), {})

    def test_voltar_preserva_os_outros_dados_do_cadastro(self):
        self.renomear("Pessoa Exemplo")
        with self.a.crm.db() as c:
            c.execute("update agenda_contatos set empresa='Empresa Exemplo'")
        self.renomear("")
        with self.a.crm.db() as c:
            self.assertEqual(c.execute("select empresa,nome from agenda_contatos").fetchone()["empresa"], "Empresa Exemplo")
        self.assertEqual(self.a.nomes_locais(), {})

    def test_recusa_grupo(self):
        with self.assertRaises(ValueError):
            self.renomear("Nome", "123@g.us")


if __name__ == "__main__":
    unittest.main()
