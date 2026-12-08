import ast
import re
import unittest
from pathlib import Path

FONTE = (Path(__file__).resolve().parents[1] / "painel" / "server.py").read_text(encoding="utf-8")


def carregar():
    partes = [n for n in ast.parse(FONTE).body
              if (isinstance(n, ast.FunctionDef) and n.name in ("nome", "nomes_mencionados", "com_nomes"))
              or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_RE_MENCAO")]
    g = {"re": re, "meus_ids": lambda: {"5511900000000"}}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


class Mencoes(unittest.TestCase):
    def setUp(self):
        self.g = carregar()
        self.nomes = {"111222333444555": "Pessoa Exemplo"}
        self.mapa = {"999888777666555": "5511988887777"}

    def test_troca_so_o_que_identifica(self):
        texto = self.g["com_nomes"]("@111222333444555 @999888777666555 @5511900000000 @123456789", self.nomes, self.mapa)
        self.assertEqual(texto, "@Pessoa Exemplo @+5511988887777 @Você @123456789")

    def test_nao_mexe_em_email_nem_texto_sem_marcacao(self):
        for texto in ("contato@12345678.com", "preço 111222333444555", ""):
            self.assertEqual(self.g["com_nomes"](texto, self.nomes, self.mapa), texto)

    def test_marcacao_listada_sem_nome_vira_telefone(self):
        mapa = self.g["nomes_mencionados"]("oi @5511977776666", {}, {}, ["5511977776666"])
        self.assertEqual(mapa, {"5511977776666": "+5511977776666"})


if __name__ == "__main__":
    unittest.main()
