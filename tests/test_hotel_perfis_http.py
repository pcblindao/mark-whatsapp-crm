"""Perfis 0 a 3 em A e B pelo repasse: nível e autoria vêm do painel central, nunca de cabeçalho externo.

Dados fictícios. A é o painel central; B é o worker que atende o repasse.
"""
import io
import json
import sqlite3
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import test_multiaccount_http as base

SENHA = "senha-sintetica-123"
ENTRADA = (date.today() + timedelta(days=20)).isoformat()
SAIDA = (date.today() + timedelta(days=22)).isoformat()
PERMISSOES = {0: {"ver": False, "editar": False, "gerir": False},
              1: {"ver": True, "editar": False, "gerir": False},
              2: {"ver": True, "editar": True, "gerir": False},
              3: {"ver": True, "editar": True, "gerir": True}}


def _png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (30, 90, 200)).save(buf, "PNG")
    return buf.getvalue()


class TestHotelPerfisHTTP(unittest.TestCase):
    setUp = base.TestSinglePanelMultiAccountHTTP.setUp
    tearDown = base.TestSinglePanelMultiAccountHTTP.tearDown
    wait_ready = base.TestSinglePanelMultiAccountHTTP.wait_ready
    request = base.TestSinglePanelMultiAccountHTTP.request

    # ----- auxiliares (mesmos do teste de isolamento) -----

    def api(self, acao, corpo=None, conta=None, status=200, query=""):
        if corpo is None:
            code, dados = self.request(f"/api/hotel?acao={acao}{query}", conta)
        else:
            code, dados = self.request("/api/hotel", conta, dict(corpo, acao=acao))
        self.assertEqual(code, status, (acao, dados))
        return dados

    def preparar(self, conta):
        self.api("config", {"ativo": True}, conta)
        tipo = self.api("tipo_salvar", dict(nome="Standard", capacidade=2, ocupacao_base=2, diaria_cent=25000), conta)["tipo"]["id"]
        self.api("quarto_salvar", dict(nome="101", tipo_id=tipo), conta)
        return tipo

    def bruto(self, caminho, conta=None, cookie=None, corpo=None, cabecalhos_extra=None):
        dados = None if corpo is None else json.dumps(corpo).encode()
        cabecalhos = {"Host": urlsplit(self.urls[0]).netloc}
        if conta:
            cabecalhos["X-WhatsApp-Account-ID"] = conta
        if cookie:
            cabecalhos["Cookie"] = cookie
        if corpo is not None:
            cabecalhos.update({"Origin": self.urls[0], "X-Painel": "1", "Content-Type": "application/json"})
        cabecalhos.update(cabecalhos_extra or {})
        req = urllib.request.Request(self.urls[0] + caminho, data=dados, headers=cabecalhos,
                                     method="POST" if dados is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resposta:
                return resposta.status, resposta.read(), resposta.headers
        except urllib.error.HTTPError as erro:
            return erro.code, erro.read(), erro.headers

    def pessoa_com_nivel(self, nome, email, nivel_hotel, contas):
        conta = self.ids[0]
        _, corpo, _ = self.bruto("/api/acessos", conta, corpo={
            "acao": "funcao_criar", "nome": "Perfil " + nome, "descricao": "", "crm_escopo": "proprio",
            "regras": {"hotel": nivel_hotel}})
        fid = json.loads(corpo)["id"]
        code, corpo, _ = self.bruto("/api/acessos", conta, corpo={
            "acao": "pessoa_criar", "nome": nome, "email": email, "funcao": fid, "senha": SENHA, "contas": contas})
        self.assertEqual(code, 200, corpo)
        pid = json.loads(corpo)["id"]
        arquivo = Path(self.tmp.name) / conta / "painel" / "acessos.json"
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        for p in dados["pessoas"]:
            if p["id"] == pid:
                p["trocar_senha"] = False
        arquivo.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")

    def entrar(self, email):
        code, corpo, cabecalhos = self.bruto("/api/login", corpo={"email": email, "senha": SENHA})
        self.assertEqual(code, 200, corpo)
        for valor in cabecalhos.get_all("Set-Cookie") or []:
            if valor.startswith("painel_sessao="):
                return valor.split(";", 1)[0]
        self.fail("login sem cookie de sessão")

    def perfis(self, contas=("*",)):
        """Uma pessoa por nível (0 a 3), com sessão própria."""
        cookies = {}
        for nivel in PERMISSOES:
            email = f"perfil{nivel}@exemplo.test"
            self.pessoa_com_nivel(f"Perfil {nivel}", email, nivel, list(contas))
            cookies[nivel] = self.entrar(email)
        return cookies

    def banco(self, conta):
        return sqlite3.connect(Path(self.tmp.name) / conta / "painel" / "hotel.db")

    # ----- matriz de perfis em A e B -----

    def test_primeiro_acesso_sem_hotel_ativo(self):
        cookies = self.perfis()
        for conta in self.ids:
            for nivel, cookie in cookies.items():
                code, html, _ = self.bruto("/modulos/hotel", conta, cookie=cookie)
                self.assertEqual(code, 200 if nivel else 403, (conta, nivel))
                if nivel:
                    self.assertIn(b'btn-ligar', html)
                    code, body, _ = self.bruto("/api/hotel?acao=estado", conta, cookie=cookie)
                    self.assertEqual(code, 200)
                    estado = json.loads(body)
                    self.assertFalse(estado["ativo"])
                    self.assertEqual(estado["permissoes"], PERMISSOES[nivel])
                if nivel < 3:
                    code, _, _ = self.bruto("/api/hotel", conta, cookie=cookie, corpo={"acao":"config","ativo":True})
                    self.assertEqual(code, 403)
            code, _, _ = self.bruto("/api/hotel", conta, cookie=cookies[3], corpo={"acao":"config","ativo":True})
            self.assertEqual(code, 200)
            self.assertTrue(self.api("estado", conta=conta)["ativo"])

    def test_matriz_de_perfis_igual_em_A_e_B(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        cookies = self.perfis()
        for nivel, cookie in cookies.items():
            estados = {}
            for conta in (a, b):
                code, corpo, _ = self.bruto("/api/hotel?acao=estado", conta, cookie=cookie)
                if nivel == 0:
                    self.assertEqual(code, 403, (nivel, conta))
                    continue
                self.assertEqual(code, 200, (nivel, conta, corpo[:200]))
                estados[conta] = json.loads(corpo)
                self.assertEqual(estados[conta]["permissoes"], PERMISSOES[nivel], (nivel, conta))
            if len(estados) == 2:
                self.assertEqual(estados[a], estados[b], f"perfil {nivel}: A e B diferem")

    def test_escrita_respeita_nivel_em_A_e_B(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        cookies = self.perfis()
        for conta in (a, b):
            for nivel, cookie in cookies.items():
                # Reservar exige nível 2: com nível menor o pedido nem chega à reserva.
                code, _, _ = self.bruto("/api/hotel", conta, cookie=cookie,
                                        corpo={"acao": "status", "reserva_id": 999, "status": "cancelada"})
                if nivel < 2:
                    self.assertEqual(code, 403, (nivel, conta))
                else:
                    self.assertNotEqual(code, 403, (nivel, conta))
                # Configurar exige nível 3.
                code, corpo, _ = self.bruto("/api/hotel", conta, cookie=cookie, corpo={"acao": "config", "ativo": True})
                if nivel < 3:
                    self.assertEqual(code, 403, (nivel, conta, corpo[:120]))
                else:
                    self.assertEqual(code, 200, (nivel, conta, corpo[:120]))

    def test_acao_desconhecida_e_negada_para_todos_os_perfis(self):
        a, b = self.ids
        self.preparar(b)
        cookies = self.perfis()
        for nivel, cookie in cookies.items():
            # A portaria exige nível 1 para ler e 2 para escrever; acima disso a ação desconhecida é negada (400).
            code, corpo, _ = self.bruto("/api/hotel", b, cookie=cookie, corpo={"acao": "nao_existe"})
            self.assertEqual(code, 403 if nivel < 2 else 400, (nivel, corpo[:120]))
            if nivel >= 2:
                self.assertIn("Ação desconhecida", corpo.decode("utf-8"))
            code, _, _ = self.bruto("/api/hotel?acao=nao_existe", b, cookie=cookie)
            self.assertEqual(code, 403 if nivel == 0 else 400, nivel)

    def test_autoria_da_reserva_vem_da_pessoa_que_reservou(self):
        a, b = self.ids
        tb = self.preparar(b)
        self.pessoa_com_nivel("Atendente Hotel", "atendente.hotel@exemplo.test", 2, ["*"])
        cookie = self.entrar("atendente.hotel@exemplo.test")
        code, corpo, _ = self.bruto("/api/hotel", b, cookie=cookie, corpo={
            "acao": "pre_reservar", "entrada": ENTRADA, "saida": SAIDA, "adultos": 2, "pets": 0, "criancas": [],
            "tipo_id": tb, "nome": "Hospede Autoria", "chave": "chave-autoria"})
        self.assertEqual(code, 200, corpo)
        con = self.banco(b)
        try:
            autores = [r[0] for r in con.execute("select autor from reservas where nome = 'Hospede Autoria'")]
            historico = [r[0] for r in con.execute("select autor from historico where evento like 'pre_reserva%'")]
        finally:
            con.close()
        self.assertEqual(autores, ["Atendente Hotel"])
        self.assertTrue(historico and all(x == "Atendente Hotel" for x in historico), historico)

    # ----- cabeçalho externo não eleva nível -----

    def test_cabecalho_externo_nao_eleva_perfil(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        self.pessoa_com_nivel("Leitor Hotel", "leitor.hotel@exemplo.test", 1, ["*"])
        cookie = self.entrar("leitor.hotel@exemplo.test")
        falso = {"X-Hotel-Repasse": "3:Hacker", "X-Painel-Repasse": "1"}
        for conta in (a, b):
            code, corpo, _ = self.bruto("/api/hotel", conta, cookie=cookie,
                                        corpo={"acao": "config", "ativo": False}, cabecalhos_extra=falso)
            self.assertEqual(code, 403, (conta, corpo[:120]))
            code, corpo, _ = self.bruto("/api/hotel?acao=estado", conta, cookie=cookie, cabecalhos_extra=falso)
            self.assertEqual(code, 200, (conta, corpo[:120]))
            self.assertEqual(json.loads(corpo)["permissoes"], PERMISSOES[1], conta)
        self.assertTrue(self.api("estado", conta=b)["ativo"])

    # ----- página, foto e ações dos extras por nível -----

    def test_pagina_e_foto_por_nivel_em_B(self):
        a, b = self.ids
        tb = self.preparar(b)
        cookies = self.perfis()
        png = _png()
        import base64
        foto = self.api("foto_salvar", dict(tipo_id=tb, legenda="Vista", arquivo=base64.b64encode(png).decode()), b)["foto"]
        for nivel, cookie in cookies.items():
            code, html, _ = self.bruto("/modulos/hotel", b, cookie=cookie)
            code_foto, corpo, _ = self.bruto(f"/api/hotel/foto?id={foto['id']}&account_id={b}", cookie=cookie)
            if nivel == 0:
                self.assertEqual(code, 403, nivel)
                self.assertEqual(code_foto, 403, nivel)
            else:
                self.assertEqual(code, 200, nivel)
                self.assertIn(b"const CONTA_PADRAO = 'synthetic-b';", html)
                self.assertEqual(code_foto, 200, nivel)
                self.assertTrue(corpo.startswith(b"\x89PNG"))

    def test_extras_respeitam_nivel_de_cada_acao(self):
        a, b = self.ids
        self.preparar(b)
        cookies = self.perfis()
        for nivel, cookie in cookies.items():
            code, _, _ = self.bruto("/api/hotel?acao=canais", b, cookie=cookie)
            if nivel == 0:
                self.assertEqual(code, 403, ("canais", nivel))
            else:
                self.assertEqual(code, 200, ("canais", nivel))
            code, _, _ = self.bruto("/api/hotel", b, cookie=cookie, corpo={"acao": "canal_salvar"})
            if nivel < 3:
                self.assertEqual(code, 403, ("canal_salvar", nivel))
            else:
                self.assertNotEqual(code, 403, ("canal_salvar", nivel))
            code, _, _ = self.bruto("/api/hotel", b, cookie=cookie, corpo={"acao": "pedido_salvar"})
            if nivel < 2:
                self.assertEqual(code, 403, ("pedido_salvar", nivel))
            else:
                self.assertNotEqual(code, 403, ("pedido_salvar", nivel))

    def test_perfil_restrito_a_A_nao_acessa_B_em_nenhum_nivel(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        for nivel in PERMISSOES:
            self.pessoa_com_nivel(f"So A {nivel}", f"so.a.{nivel}@exemplo.test", nivel, [a])
        for nivel in PERMISSOES:
            cookie = self.entrar(f"so.a.{nivel}@exemplo.test")
            self.assertEqual(self.bruto("/api/hotel?acao=estado", b, cookie=cookie)[0], 403, nivel)
            self.assertEqual(self.bruto("/modulos/hotel", b, cookie=cookie)[0], 403, nivel)


if __name__ == "__main__":
    unittest.main()
