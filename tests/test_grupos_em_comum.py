import ast
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

PAINEL = Path(__file__).resolve().parents[1] / "painel"
FONTE = (PAINEL / "server.py").read_text(encoding="utf-8-sig")
FUNCOES = {"_ev_ids", "registrar_evidencia_ids", "registrar_evidencia_participantes", "_usuario_jid", "_chaves_pessoa", "_montar_indice_grupos", "grupos_em_comum"}


def carregar(g):
    g["CONTA_ID"] = "teste"
    arvore = ast.parse(FONTE)
    nos = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name in FUNCOES]
    nos += [n for n in arvore.body if isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id in {"_evidencia_ids", "GRUPOS_TTL", "_grupos_estado", "_grupos_lock"} for t in n.targets)]
    exec(compile(ast.Module(body=nos, type_ignores=[]), "server.py", "exec"), g)
    return g


GRUPOS = {  # jid do grupo -> participantes devolvidos pela ponte
    "1@g.us": [{"jid": "111@s.whatsapp.net", "phone": "111", "lid": ""}, {"jid": "me@lid", "me": True}],
    "2@g.us": [{"jid": "999999999999999@lid", "phone": "", "lid": "999999999999999@lid"}, {"jid": "x@lid", "me": True}],
    "3@g.us": [{"jid": "222@s.whatsapp.net", "phone": "222", "lid": ""}],
    "4@g.us": [{"jid": "111@s.whatsapp.net", "phone": "111", "lid": ""}],  # oculto
    "5@g.us": None,  # saiu do grupo: a ponte dá erro
}


class GruposEmComum(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(pasta.cleanup)
        self.db = str(Path(pasta.name) / "m.db")
        c = sqlite3.connect(self.db)
        c.execute("create table chats (jid text, name text, last_message_time text)")
        c.executemany("insert into chats values (?,?,?)", [
            ("1@g.us", "Clientes", "2026-12-05"), ("2@g.us", "Equipe", "2026-12-08"), ("3@g.us", "Outro", "2026-12-01"),
            ("4@g.us", "Grupo ignorado", "2026-12-04"), ("5@g.us", "Antigo", "2026-11-01"),
            ("111@s.whatsapp.net", "Ana", "2026-12-08"), ("999999999999999@lid", "Bia", "2026-12-08")])
        c.commit(); c.close()
        self.chamadas = []

        def ponte_get(rota, timeout=20):
            self.chamadas.append(rota)
            gj = rota.split("jid=")[1].replace("%40", "@")
            if GRUPOS.get(gj) is None:
                raise OSError("erro")
            return {"success": True, "participants": GRUPOS[gj]}

        def ro(path):
            return sqlite3.connect(self.db)

        self.g = carregar({
            "time": time, "threading": threading, "quote": quote, "ro": ro, "MSG_DB": self.db, "ponte_get": ponte_get,
            "carregar_nomes": lambda: ({}, {"999999999999999": "333"}), "config": lambda: {},
            "oculto": lambda j, t, cfg: "ignorado" in t.lower(),
            "jid_conhecido": lambda j: True, "numero_liberado": lambda j: False, "aliases": lambda: ({}, {})})

    def esperar(self, jid):
        for _ in range(100):
            r = self.g["grupos_em_comum"](jid)
            if r["pronto"]:
                return r
            time.sleep(0.05)
        self.fail("o índice não ficou pronto")

    def test_lista_so_os_grupos_do_contato_sem_ocultos_e_sem_grupos_que_saiu(self):
        r = self.esperar("111@s.whatsapp.net")
        self.assertEqual([g["nome"] for g in r["grupos"]], ["Clientes"])
        self.assertEqual(r["grupos"][0]["membros"], 2)

    def test_contato_por_lid_acha_o_grupo_mesmo_com_numero_conhecido(self):
        self.assertEqual([g["jid"] for g in self.esperar("999999999999999@lid")["grupos"]], ["2@g.us"])
        # o mesmo contato pelo número (333 <-> lid) também enxerga o grupo
        self.assertEqual([g["jid"] for g in self.g["grupos_em_comum"]("333@s.whatsapp.net")["grupos"]], ["2@g.us"])

    def test_sem_grupo_em_comum_e_conversa_de_grupo(self):
        self.assertEqual(self.esperar("555@s.whatsapp.net")["grupos"], [])
        self.assertEqual(self.g["grupos_em_comum"]("1@g.us"), {"success": True, "pronto": True, "grupos": []})

    def test_consulta_nao_refaz_o_indice_dentro_do_prazo(self):
        self.esperar("111@s.whatsapp.net")
        antes = len(self.chamadas)
        self.g["grupos_em_comum"]("222@s.whatsapp.net")
        self.assertEqual(len(self.chamadas), antes)

    def test_enquanto_monta_diz_que_nao_esta_pronto(self):
        liberar = threading.Event()
        original = self.g["ponte_get"]
        self.g["ponte_get"] = lambda rota, timeout=20: (liberar.wait(5), original(rota))[1]
        r = self.g["grupos_em_comum"]("111@s.whatsapp.net")
        self.assertFalse(r["pronto"])
        liberar.set()
        self.assertEqual([g["nome"] for g in self.esperar("111@s.whatsapp.net")["grupos"]], ["Clientes"])


if __name__ == "__main__":
    unittest.main()
