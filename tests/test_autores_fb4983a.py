# -*- coding: utf-8 -*-
"""Etapa autores fb4983a: queda neutra sem evidencia, nome atualiza na tela, previa sem @codigo cru."""
import ast
import json
import re
import unittest
from pathlib import Path

FONTE = (Path(__file__).resolve().parents[1] / "painel" / "server.py").read_text(encoding="utf-8")


def carregar():
    partes = [n for n in ast.parse(FONTE).body
              if (isinstance(n, ast.FunctionDef) and n.name in ("nome", "nomes_mencionados", "destinos_mencionados", "com_nomes", "_ev_ids", "_marca_evidencia", "registrar_evidencia_ids", "registrar_evidencia_participantes"))
              or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_RE_MENCAO", "_evidencia_ids"))]
    g = {"json": json, "re": re, "meus_ids": lambda: {"5511900000000"}, "CONTA_ID": "conta-teste",
         "time": __import__("time")}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


TEL = "5511977776666"
LID = "100000000000031"      # codigo interno na lista do grupo (roteiro fb4983a)


class QuedaNeutra(unittest.TestCase):
    """Sem evidencia de tipo, digitos sem sufixo nao podem virar telefone falso com link."""

    def setUp(self):
        self.g = carregar()

    def test_sem_evidencia_nao_inventa_telefone(self):
        # roteiro, caso 3: sem nenhuma evidencia a pessoa via um telefone falso com +
        self.assertEqual(self.g["nome"](LID, {}, {}, participante=True), "Participante")
        self.assertEqual(self.g["nome"](LID, {}, {}), "Participante")

    def test_telefone_confirmado_pela_lista_mantem_mais(self):
        self.g["registrar_evidencia_participantes"]([{"jid": TEL + "@s.whatsapp.net", "phone": TEL, "name": ""}])
        self.assertEqual(self.g["nome"](TEL, {}, {}, participante=True), "+" + TEL)

    def test_telefone_com_sufixo_inalterado(self):
        self.assertEqual(self.g["nome"](TEL + "@s.whatsapp.net", {}, {}), "+" + TEL)

    def test_lid_na_lista_vira_participante_ja_na_abertura(self):
        # roteiro, caso 2 (Grupo Sem Lista) e caso da 1a abertura: LID tipado sem telefone
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        self.assertEqual(self.g["nome"](LID, {}, {}, participante=True), "Participante")

    def test_nome_salvo_e_mapa_ainda_vencem(self):
        self.assertEqual(self.g["nome"](TEL, {TEL: "Salva Exemplo"}, {}, participante=True), "Salva Exemplo")
        self.assertEqual(self.g["nome"](LID + "@lid", {}, {LID: TEL}, participante=True), "+" + TEL)

    def test_contas_nao_misturam_evidencia(self):
        self.g["registrar_evidencia_participantes"]([{"jid": TEL + "@s.whatsapp.net", "phone": TEL, "name": ""}])
        self.g["CONTA_ID"] = "conta-b"
        ev = self.g["_ev_ids"]()          # evidencia da conta A nao aparece na conta B
        self.assertNotIn(TEL, ev["telefones"])


class AtualizacaoNaTela(unittest.TestCase):
    """Quando a evidencia chega, os caches recomputam e a tela pode receber os nomes novos."""

    def setUp(self):
        self.g = carregar()

    def test_carimbo_de_evidencia_muda_quando_a_lista_chega(self):
        antes = self.g["_marca_evidencia"]()
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        self.assertGreater(self.g["_marca_evidencia"](), antes)

    def test_carimbo_nao_muda_se_nada_novo(self):
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        antes = self.g["_marca_evidencia"]()
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        self.assertEqual(self.g["_marca_evidencia"](), antes)

    def test_chave_do_cache_de_mensagens_tem_o_carimbo(self):
        # api_mensagens reaproveita por CACHE_TTL: sem o carimbo na chave, o nome novo nao sairia
        bloco = FONTE[FONTE.index("def api_mensagens(jid"):FONTE.index("def _api_mensagens")]
        self.assertIn("_marca_evidencia()", bloco)

    def test_chave_do_cache_de_chats_tem_o_carimbo(self):
        bloco = FONTE[FONTE.index("def api_chats()"):FONTE.index("def _api_chats")]
        self.assertIn("_marca_evidencia()", bloco)


class MencaoTipadaNeutra(unittest.TestCase):
    """Mencao tipada sem dados resolvidos nao fica @codigo cru nem vira telefone."""

    def setUp(self):
        self.g = carregar()

    def test_mencao_tipada_sem_dados_vira_participante(self):
        marcados = self.g["nomes_mencionados"]("@" + LID + " oi", {}, {}, {LID})
        self.assertEqual(marcados, {LID: "Participante"})

    def test_arroba_escrito_a_mao_continua_cru(self):
        # sem evidencia de mencao tipada, @numero no texto permanece como veio
        self.assertEqual(self.g["com_nomes"]("@" + LID + " oi", {}, {}), "@" + LID + " oi")

    def test_previa_com_lista_tipada_mostra_participante(self):
        self.assertEqual(self.g["com_nomes"]("@" + LID + " oi", {}, {}, {LID}), "@Participante oi")

    def test_mencao_resolvida_continua_nome(self):
        self.assertEqual(self.g["com_nomes"]("@" + TEL + " oi", {TEL: "Ana Exemplo"}, {}, {TEL}), "@Ana Exemplo oi")


if __name__ == "__main__":
    unittest.main()
