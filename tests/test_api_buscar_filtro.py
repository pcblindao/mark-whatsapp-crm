import os
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    for _mod in ("pty", "fcntl", "termios"):
        sys.modules.setdefault(_mod, types.ModuleType(_mod))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PAINEL = os.path.join(ROOT, "painel")
if PAINEL not in sys.path:
    sys.path.insert(0, PAINEL)

import server  # noqa: E402


class TestApiBuscarFiltro(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.msg_db = os.path.join(self.tmp.name, "messages.db")
        self.trans_db = os.path.join(self.tmp.name, "transcricoes.db")
        db = sqlite3.connect(self.msg_db)
        db.executescript(
            """
            CREATE TABLE chats (jid TEXT PRIMARY KEY, name TEXT);
            CREATE TABLE messages (
                id TEXT,
                chat_jid TEXT,
                sender TEXT,
                content TEXT,
                timestamp INTEGER,
                is_from_me INTEGER,
                revoked INTEGER DEFAULT 0,
                extra TEXT,
                PRIMARY KEY (id, chat_jid)
            );
            """
        )
        # 205 mensagens de grupo mais recentes que a mensagem privada
        db.execute("INSERT INTO chats (jid, name) VALUES (?, ?)", ("120363000000000001@g.us", "Grupo Fictício"))
        db.execute("INSERT INTO chats (jid, name) VALUES (?, ?)", ("5511999990001@s.whatsapp.net", "Contato Fictício"))
        for i in range(205):
            db.execute(
                "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me, revoked) VALUES (?, ?, ?, ?, ?, 0, 0)",
                (f"g-{i}", "120363000000000001@g.us", "5511888880001", f"reserva confirmada grupo {i}", 2000 + i),
            )
        db.execute(
            "INSERT INTO messages (id, chat_jid, sender, content, timestamp, is_from_me, revoked) VALUES (?, ?, ?, ?, ?, 0, 0)",
            ("p-1", "5511999990001@s.whatsapp.net", "5511999990001", "reserva confirmada privado", 1000),
        )
        db.commit()
        db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _run_buscar(self, *args, **kwargs):
        with patch.object(server, "MSG_DB", self.msg_db), \
             patch.object(server, "TRANS_DB", self.trans_db), \
             patch.object(server, "carregar_nomes", return_value=({}, {})), \
             patch.object(server, "aliases", return_value=({}, {})), \
             patch.object(server, "config", return_value={}):
            return server.api_buscar(*args, **kwargs)

    def test_transcricoes_filtradas_antes_do_limite(self):
        db = sqlite3.connect(self.trans_db)
        try:
            db.execute("CREATE TABLE transcricoes(id, chat_jid, texto, timestamp)")
            db.execute("ATTACH DATABASE ? AS origem", (self.msg_db,))
            db.execute("INSERT INTO transcricoes SELECT id, chat_jid, 'audio teste', timestamp FROM origem.messages")
            db.commit()
        finally:
            db.close()
        res = self._run_buscar("audio teste", ocultos=True, filtro="individual")
        self.assertEqual([(r["id"], r["audio"]) for r in res], [("p-1", True)])

    def test_sem_filtro_retorna_resultados(self):
        res = self._run_buscar("reserva confirmada", ocultos=True)
        self.assertGreater(len(res), 0)
        self.assertTrue(any(r["jid"].endswith("@g.us") for r in res))

    def test_filtro_individual_nao_e_cortado_por_grupos(self):
        res = self._run_buscar("reserva confirmada", ocultos=True, filtro="individual")
        self.assertEqual([r["id"] for r in res], ["p-1"])
        self.assertTrue(all(not r["jid"].endswith("@g.us") for r in res))

    def test_filtro_grupo_retorna_apenas_grupos(self):
        res = self._run_buscar("reserva confirmada", ocultos=True, filtro="grupo")
        self.assertGreater(len(res), 0)
        self.assertTrue(all(r["jid"].endswith("@g.us") for r in res))


if __name__ == "__main__":
    unittest.main()
