import ast
import sqlite3
import tempfile
import unittest
from pathlib import Path

FONTE = (Path(__file__).resolve().parents[1] / "painel" / "server.py").read_text(encoding="utf-8")


class ContatoEscreveu(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        banco = str(Path(pasta.name) / "m.db")
        db = sqlite3.connect(banco)
        db.execute("create table messages(chat_jid text, is_from_me int, timestamp text)")
        db.executemany("insert into messages values(?,?,?)", [
            ("a@s.whatsapp.net", 0, "2026-01-01 09:00:00-03:00"),
            ("a@s.whatsapp.net", 1, "2026-01-02 11:00:00-03:00"),
            ("b@lid", 0, "2026-01-02 11:00:00-03:00")])
        db.commit()
        db.close()
        no = [n for n in ast.parse(FONTE).body if isinstance(n, ast.FunctionDef) and n.name == "contato_escreveu_desde"]
        g = {"ro": lambda _: sqlite3.connect(banco), "MSG_DB": banco,
             "jids_da_conversa": lambda j: [j, "b@lid"] if j == "c@s.whatsapp.net" else [j]}
        exec(compile(ast.Module(body=no, type_ignores=[]), "server.py", "exec"), g)
        self.f = g["contato_escreveu_desde"]

    def test_so_conta_mensagem_recebida_depois(self):
        self.assertFalse(self.f("a@s.whatsapp.net", "2026-01-02T10:00"))
        self.assertTrue(self.f("a@s.whatsapp.net", "2026-01-01T08:00"))

    def test_considera_o_outro_endereco_da_mesma_conversa(self):
        self.assertTrue(self.f("c@s.whatsapp.net", "2026-01-02T10:00"))


if __name__ == "__main__":
    unittest.main()
