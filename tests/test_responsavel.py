import ast
import importlib.util
import tempfile
import time
import unittest
from pathlib import Path

PAINEL = Path(__file__).resolve().parents[1] / "painel"
FONTE = (PAINEL / "server.py").read_text(encoding="utf-8-sig")


def carregar(nomes, g):
    nos = [n for n in ast.parse(FONTE).body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    assert len(nos) == len(nomes)
    exec(compile(ast.Module(body=nos, type_ignores=[]), "server.py", "exec"), g)
    return g


class Erro(ValueError):
    pass


class Usuarios(unittest.TestCase):
    def test_dono_e_pessoas_ativas_desta_conta(self):
        pessoas = [{"nome": "Ana", "ativo": True}, {"nome": "Bia", "ativo": False},
                   {"nome": "Caio", "ativo": True, "contas": ["outra"]}, {"nome": "dona", "ativo": True}]
        acessos = type("A", (), {"_ler": staticmethod(lambda: {"pessoas": pessoas})})
        g = carregar({"usuarios_do_painel"}, {"_perfil_ler": lambda: {"nome": "Dona"}, "_acessos_mod": acessos,
                                              "CONTA_ID": "principal"})
        self.assertEqual(g["usuarios_do_painel"](), ["Dona", "Ana"])


class OportunidadePorAutomacao(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(pasta.cleanup)
        spec = importlib.util.spec_from_file_location("crm_teste", PAINEL / "crm.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.crm = mod.CRM(str(Path(pasta.name) / "crm.db"))
        cid = self.crm.salvar({"entidade": "clientes", "nome": "Cliente"})["id"]

        def cliente(*_, **__):
            return next(c for c in self.crm.listar()["clientes"] if c["id"] == cid)

        self.g = carregar({"_fx_acao", "_fx_limpar_acao"}, {
            "FxErro": Erro, "time": time, "FX_ACOES": {"oportunidade": ""}, "FX_PARA": {},
            "usuarios_do_painel": lambda: ["Dona", "Ana"], "_fx_crm": lambda: self.crm, "_fx_cliente": cliente,
            "_fx_render": lambda m, _: m, "_fx_txt": lambda v, *a, **k: str(v or "").strip(),
            "_fx_funil_ok": lambda *_: "", "_fx_etapa_no_funil": lambda *_: None, "_fx_funil_padrao": lambda: ""})

    def acao(self, responsavel):
        return {"tipo": "oportunidade", "titulo": "Venda", "valor": 0, "responsavel": responsavel}

    def test_exige_um_usuario(self):
        for ruim in ("", "Fulano"):
            with self.assertRaises(Erro):
                self.g["_fx_limpar_acao"](self.acao(ruim))
        self.assertEqual(self.g["_fx_limpar_acao"](self.acao("Ana"))["responsavel"], "Ana")

    def test_cria_ja_com_responsavel(self):
        ok = self.g["_fx_acao"]({"nome": "Fluxo"}, self.acao("Ana"), {"jid": "1@s.whatsapp.net", "nome": "Cliente"}, "k")
        self.assertEqual(ok, (True, "oportunidade criada"))
        dados = self.crm.listar()
        self.assertEqual(dados["oportunidades"][0]["responsavel"], "Ana")
        self.assertEqual(dados["clientes"][0]["responsavel"], "Ana")
        self.assertEqual(dados["clientes"][0]["nome"], "Cliente")

    def test_usuario_removido_nao_recebe(self):
        with self.assertRaises(Erro):
            self.g["_fx_acao"]({"nome": "Fluxo"}, self.acao("Saiu"), {"jid": "1@s.whatsapp.net"}, "k")
        self.assertEqual(self.crm.listar()["oportunidades"], [])


if __name__ == "__main__":
    unittest.main()
