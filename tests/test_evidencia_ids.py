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
    g = {"json": json, "re": re, "meus_ids": lambda: {"5511900000000"}, "time": time, "CONTA_ID": "conta-teste"}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


TEL = "5511977776666"        # telefone real não salvo (roteiro)
LID = "999888777666555"      # LID sem mapa (roteiro)


class EvidenciaIds(unittest.TestCase):
    """Dígitos sem sufixo (Sender.User) podem ser telefone OU LID: decidir por evidência local de tipo."""

    def setUp(self):
        self.g = carregar()

    def test_telefone_identificado_explicitamente(self):
        # roteiro, caso 1: participante listado com campo phone/jid de telefone
        self.g["registrar_evidencia_participantes"]([
            {"jid": "111222333444000@lid", "phone": LID, "name": ""},
            {"jid": TEL + "@s.whatsapp.net", "name": ""},
        ])
        self.assertEqual(self.g["nome"](TEL, {}, {}, participante=True), "+" + TEL)
        self.assertEqual(self.g["nome"](TEL + "@s.whatsapp.net", {}, {}), "+" + TEL)

    def test_lid_sem_mapa_identificado_explicitamente(self):
        # roteiro, caso 2: Sender.User sem @ que a lista de participantes/menções tipou como LID
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        self.g["registrar_evidencia_ids"]("@" + LID + "@lid", "lid")
        self.assertEqual(self.g["nome"](LID, {}, {}, participante=True), "Participante")
        self.assertEqual(self.g["nome"](LID + "@lid", {}, {}, participante=True), "Participante")

    def test_mencao_tipada_do_navegador_e_evidencia(self):
        _, d = self.g["destinos_mencionados"]("@" + LID, json.dumps([LID + "@lid"]), {}, {})
        self.assertEqual(self.g["nome"](LID, {}, {}, participante=True), "Participante")
        self.assertEqual(d[LID], {"jid": LID + "@lid"})

    def test_caso_desconhecido_fallback_neutro(self):
        # sem nenhuma evidência local, dígitos sem sufixo podem ser telefone OU código interno:
        # queda neutra (fb4983a) para não mostrar telefone falso com link
        self.assertEqual(self.g["nome"](TEL, {}, {}, participante=True), "Participante")
        self.assertEqual(self.g["nome"](LID, {}, {}, participante=True), "Participante")

    def test_nome_real_salvo_vence_evidencia(self):
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "phone": TEL, "name": ""}])
        nomes = {LID: "Pessoa Salva"}
        self.assertEqual(self.g["nome"](LID, nomes, {}, participante=True), "Pessoa Salva")

    def test_nome_placeholder_para_lid_e_ignorado(self):
        # nomes iguais ao próprio id ou ao id com "+" não identificam
        self.g["registrar_evidencia_participantes"]([{"jid": LID + "@lid", "name": ""}])
        self.assertEqual(self.g["nome"](LID, {LID: LID}, {}, participante=True), "Participante")
        self.assertEqual(self.g["nome"](LID, {LID: "+" + LID}, {}, participante=True), "Participante")

    def test_homonimos_por_jid(self):
        # dois participantes com o mesmo nome: cada id com o seu nome, sem inferir pelo nome
        nomes = {"111222333444000": "Maria", LID: "Maria"}
        self.g["registrar_evidencia_participantes"]([
            {"jid": "111222333444000@lid", "name": ""}, {"jid": LID + "@s.whatsapp.net", "name": ""}])
        self.assertEqual(self.g["nome"]("111222333444000@lid", nomes, {}), "Maria")
        self.assertEqual(self.g["nome"](LID + "@s.whatsapp.net", nomes, {}), "Maria")

    def test_privado_inalterado(self):
        # conversas privadas (jid com sufixo de contato) seguem como antes
        self.assertEqual(self.g["nome"](TEL + "@s.whatsapp.net", {}, {}), "+" + TEL)
        self.assertEqual(self.g["nome"](LID + "@lid", {"x": "y"}, {LID: TEL}), "+" + TEL)

    def test_evidencia_por_conta_nao_vaza(self):
        self.g["registrar_evidencia_participantes"]([{"jid": TEL + "@s.whatsapp.net", "phone": TEL, "name": ""}])
        self.g["CONTA_ID"] = "conta-b"
        # sem evidencia na conta B: queda neutra (fb4983a), sem telefone inventado
        self.assertEqual(self.g["nome"](TEL, {}, {}, participante=True), "Participante")
        self.g["CONTA_ID"] = "conta-teste"
        self.assertEqual(self.g["nome"](TEL, {}, {}, participante=True), "+" + TEL)

    def test_telefone_explicito_e_privado_nao_herdam_tipo_de_grupo(self):
        self.g["registrar_evidencia_ids"](TEL, "lid")
        # fb4983a: digitos sem sufixo com evidencia de LID ficam neutros em qualquer contexto
        # (nao herdam tipo e nao inventam telefone); o sufixo de contato segue mostrando +telefone
        self.assertEqual(self.g["nome"](TEL, {}, {}), "Participante")
        self.assertEqual(self.g["nome"](TEL + "@s.whatsapp.net", {}, {TEL: LID}), "+" + TEL)

    def test_sem_rede_por_mensagem(self):
        # o registro de evidência não chama rede: só lê a estrutura passada
        lista = [{"jid": LID + "@lid", "name": ""}]
        self.g["registrar_evidencia_participantes"](lista)
        self.assertIsNone(self.g["registrar_evidencia_participantes"](None))
        self.assertIsNone(self.g["registrar_evidencia_participantes"](["texto"]))


if __name__ == "__main__":
    unittest.main()
