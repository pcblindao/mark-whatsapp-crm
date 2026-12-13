import ast
import json
import re
import time
import unittest
from pathlib import Path

FONTE = (Path(__file__).resolve().parents[1] / "painel" / "server.py").read_text(encoding="utf-8")


def carregar():
    partes = [n for n in ast.parse(FONTE).body
              if (isinstance(n, ast.FunctionDef) and n.name in ("nome", "nomes_mencionados", "destinos_mencionados", "com_nomes", "_ev_ids", "registrar_evidencia_ids", "registrar_evidencia_participantes"))
              or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_RE_MENCAO", "_evidencia_ids"))]
    g = {"CONTA_ID": "teste", "json": json, "re": re, "meus_ids": lambda: {"5511900000000"}, "time": time}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


class Mencoes(unittest.TestCase):
    def setUp(self):
        self.g = carregar()
        self.nomes = {"111222333444555": "Pessoa Exemplo"}
        self.mapa = {"999888777666555": "5511988887777"}

    def test_destino_lid_com_mapa(self):
        u = "999888777666555"
        _, d = self.g["destinos_mencionados"]("@"+u, json.dumps([u+"@lid"]), {}, self.mapa)
        self.assertEqual(d[u]["telefone"], self.mapa[u])

    def test_sem_mapa_nao_inventa_telefone(self):
        u = "111222333444555"
        nomes, d = self.g["destinos_mencionados"]("@"+u, json.dumps([u+"@lid"]), {}, {})
        self.assertEqual(nomes[u], "Participante")
        self.assertEqual(d[u], {"jid": u+"@lid"})
        self.assertEqual(self.g["nome"](u, {}, {}, participante=True), "Participante")   # o id foi tipado como @lid pela menção acima (evidência)
        self.assertEqual(self.g["nome"](u+"@lid", {}, {}, participante=True), "Participante")
        self.assertEqual(self.g["nome"](u+"@lid", self.nomes, {}, participante=True), "Pessoa Exemplo")

    def test_nao_revela_destino_ausente_ou_proprio(self):
        for dados in ["{}", "x", '["999888777666555@lid"]', '["5511900000000@s.whatsapp.net"]']:
            _, d = self.g["destinos_mencionados"]("@5511900000000", dados, {}, self.mapa)
            self.assertEqual(d, {})

    def test_troca_so_o_que_identifica(self):
        texto = self.g["com_nomes"]("@111222333444555 @999888777666555 @5511900000000 @123456789", self.nomes, self.mapa)
        self.assertEqual(texto, "@Pessoa Exemplo @+5511988887777 @Você @123456789")

    def test_nao_mexe_em_email_nem_texto_sem_marcacao(self):
        for texto in ("contato@12345678.com", "preço 111222333444555", ""):
            self.assertEqual(self.g["com_nomes"](texto, self.nomes, self.mapa), texto)

    def test_marcacao_listada_sem_nome_vira_participante(self):
        # fb4983a: marcacao sem nome resolvido nao vira telefone inventado; queda neutra
        mapa = self.g["nomes_mencionados"]("oi @5511977776666", {}, {}, ["5511977776666"])
        self.assertEqual(mapa, {"5511977776666": "Participante"})


if __name__ == "__main__":
    unittest.main()
