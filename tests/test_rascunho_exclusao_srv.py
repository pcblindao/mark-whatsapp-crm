# [leitura-v9] Teste isolado (AST) para proteção contra POST antigo após exclusão em rascunho_chat_salvar
import ast
import threading
import time
import unittest
from pathlib import Path

SERVER_PY = Path(__file__).resolve().parents[1] / "painel" / "server.py"


def _carregar_rascunho_chat_salvar(estado):
    tree = ast.parse(SERVER_PY.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "rascunho_chat_salvar")
    mod = ast.Module(body=[fn], type_ignores=[])
    ns = {
        "time": time,
        "_estado_lock": threading.Lock(),
        "jid_conhecido": lambda j: True,
        "estado_ler": lambda: estado,
        "estado_gravar": lambda e: None,
        "ErroEnvio": RuntimeError,
    }
    exec(compile(mod, str(SERVER_PY), "exec"), ns)
    return ns["rascunho_chat_salvar"]


class RascunhoExclusaoSrvTest(unittest.TestCase):
    def test_exclusao_bloqueia_post_antigo_e_permite_edicao_mais_nova(self):
        estado = {"rascunhos_chat": {}}
        salvar = _carregar_rascunho_chat_salvar(estado)
        jid = "551199@s.whatsapp.net"
        agora = int(time.time() * 1000)

        # 1. Exclusão em t0
        salvar({"jid": jid, "t": "", "em": agora})
        # 2. POST antigo (agora - 500) não pode recriar texto
        salvar({"jid": jid, "t": "Texto velho", "em": agora - 500})
        self.assertNotIn(jid, estado["rascunhos_chat"])
        # 3. Edição legítima mais nova (agora + 500) deve salvar normalmente
        salvar({"jid": jid, "t": "Texto novo", "em": agora + 500})
        self.assertEqual(estado["rascunhos_chat"][jid]["t"], "Texto novo")
        # 4. Registro de apagados não guarda texto
        self.assertFalse(any(isinstance(v, dict) for v in estado.get("rascunhos_chat_apagados", {}).values()))


if __name__ == "__main__":
    unittest.main()
