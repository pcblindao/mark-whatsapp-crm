import ast
import json
import re
import unittest
from pathlib import Path

FONTE = (Path(__file__).resolve().parents[1] / "painel" / "server.py").read_text(encoding="utf-8")


def carregar():
    partes = [n for n in ast.parse(FONTE).body
              if (isinstance(n, ast.FunctionDef) and n.name in ("nome", "nomes_mencionados", "destinos_mencionados", "com_nomes", "_ev_ids", "registrar_evidencia_ids", "registrar_evidencia_participantes"))
              or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_RE_MENCAO", "_evidencia_ids"))]
    g = {"CONTA_ID": "teste", "json": json, "re": re, "meus_ids": lambda: {"5511900000000"}}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


class NomeAutores(unittest.TestCase):
    """nome() decide pela evidência de tipo do identificador (sufixo e mapa), não por tamanho."""

    def setUp(self):
        self.g = carregar()
        self.nomes = {"5511977776666": "Pessoa Salva", "999888777666555": "Contato LID"}
        self.lid2pn = {"999888777666555": "5511988887777", "111222333444000": ""}

    def test_id_sem_sufixo_precisa_de_evidencia_para_virar_telefone(self):
        numero = "5511977776666"
        nome = self.g["nome"]
        self.assertEqual(nome(numero, {}, {}, participante=True), "Participante")
        self.assertEqual(nome(numero, {}, {}), "Participante")
        self.assertEqual(nome(numero+"@s.whatsapp.net", {}, {}), "+"+numero)
        self.g["_ev_ids"]()["telefones"].add(numero)
        self.assertEqual(nome(numero, {}, {}, participante=True), "+"+numero)

    def test_telefone_real_com_sufixo_de_contato(self):
        self.assertEqual(self.g["nome"]("5511977776666@s.whatsapp.net", {}, {}), "+5511977776666")

    def test_nome_salvo_vence(self):
        self.assertEqual(self.g["nome"]("5511977776666", self.nomes, {}, participante=True), "Pessoa Salva")
        self.assertEqual(self.g["nome"]("5511977776666@s.whatsapp.net", self.nomes, {}), "Pessoa Salva")

    def test_lid_mapeado_mostra_telefone(self):
        self.assertEqual(self.g["nome"]("999888777666555@lid", {}, self.lid2pn, participante=True), "+5511988887777")

    def test_lid_com_nome_salvo(self):
        self.assertEqual(self.g["nome"]("999888777666555@lid", self.nomes, self.lid2pn), "Contato LID")

    def test_lid_conhecido_sem_telefone_vira_participante(self):
        # LID no mapa sem telefone válido, e LID com sufixo fora do mapa
        self.assertEqual(self.g["nome"]("111222333444000@lid", {}, self.lid2pn, participante=True), "Participante")
        self.assertEqual(self.g["nome"]("123456789012345@lid", {}, {}, participante=True), "Participante")

    def test_vazio(self):
        self.assertEqual(self.g["nome"]("", {}, {}), "")
        self.assertEqual(self.g["nome"](None, {}, {}), "")

    def test_identificador_nao_numerico_volta_como_veio(self):
        self.assertEqual(self.g["nome"]("usuario-x:12@s.whatsapp.net", {}, {}), "usuario-x")

    def test_marcacao_de_telefone_nao_salvo_nao_vira_participante(self):
        mapa = self.g["nomes_mencionados"]("oi @5511977776666", {}, {}, [])
        # sem mapeamento o número fica de fora do mapa (aparece como veio) — nunca "Participante"
        self.assertNotIn("Participante", (mapa or {}).values())


if __name__ == "__main__":
    unittest.main()
