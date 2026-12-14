"""Isolamento do Hotel entre números: duas instâncias reais do server.py, só dados fictícios.

A conta A é o painel central (recebe a requisição); a conta B é o worker que atende o repasse.
Cobre contas independentes, ativação isolada, página por conta, conflito, reserva e repetição,
fotos por conta, iCal por conta e o nível da pessoa conferido antes do repasse ao worker.
"""
import base64
import io
import json
import secrets
import sqlite3
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import test_multiaccount_http as base

SENHA = "senha-sintetica-123"
ENTRADA = (date.today() + timedelta(days=10)).isoformat()
SAIDA = (date.today() + timedelta(days=12)).isoformat()


def _png_base64():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 40, 40)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class TestHotelIsolamentoHTTP(unittest.TestCase):
    # Reaproveita o harness de duas instâncias sem repetir os testes de lá.
    setUp = base.TestSinglePanelMultiAccountHTTP.setUp
    tearDown = base.TestSinglePanelMultiAccountHTTP.tearDown
    wait_ready = base.TestSinglePanelMultiAccountHTTP.wait_ready
    request = base.TestSinglePanelMultiAccountHTTP.request

    # ----- auxiliares -----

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

    @staticmethod
    def reserva(tipo, nome, chave):
        return dict(entrada=ENTRADA, saida=SAIDA, adultos=2, pets=0, criancas=[], tipo_id=tipo,
                    nome=nome, chave=chave)

    def livres(self, conta):
        dados = self.api("cotar", conta=conta, query=f"&entrada={ENTRADA}&saida={SAIDA}&adultos=2&pets=0&criancas=")
        return [o["livres"] for o in dados["opcoes"]]

    def bruto(self, caminho, conta=None, cookie=None, corpo=None):
        """Pedido sem interpretar a resposta: devolve (código, corpo em bytes, cabeçalhos)."""
        dados = None if corpo is None else json.dumps(corpo).encode()
        cabecalhos = {"Host": urlsplit(self.urls[0]).netloc}
        if conta:
            cabecalhos["X-WhatsApp-Account-ID"] = conta
        if cookie:
            cabecalhos["Cookie"] = cookie
        if corpo is not None:
            cabecalhos.update({"Origin": self.urls[0], "X-Painel": "1", "Content-Type": "application/json"})
        req = urllib.request.Request(self.urls[0] + caminho, data=dados, headers=cabecalhos,
                                     method="POST" if dados is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as resposta:
                return resposta.status, resposta.read(), resposta.headers
        except urllib.error.HTTPError as erro:
            return erro.code, erro.read(), erro.headers

    def pessoa_com_nivel(self, nome, email, nivel_hotel, contas):
        """O dono (pelo próprio computador) cria função e pessoa; a senha inicial não força troca."""
        conta = self.ids[0]
        _, corpo, _ = self.bruto("/api/acessos", conta, corpo={
            "acao": "funcao_criar", "nome": "Teste " + nome, "descricao": "", "crm_escopo": "proprio",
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
        return pid

    def entrar(self, email):
        code, corpo, cabecalhos = self.bruto("/api/login", corpo={"email": email, "senha": SENHA})
        self.assertEqual(code, 200, corpo)
        for valor in cabecalhos.get_all("Set-Cookie") or []:
            if valor.startswith("painel_sessao="):
                return valor.split(";", 1)[0]
        self.fail("login sem cookie de sessão")

    def canal_em_banco(self, conta):
        """Canal iCal de saída inserido direto no hotel.db do worker (dados fictícios)."""
        token = secrets.token_urlsafe(36)
        con = sqlite3.connect(Path(self.tmp.name) / conta / "painel" / "hotel.db")
        try:
            quarto_id = con.execute("select id from quartos order by id limit 1").fetchone()[0]
            con.execute("insert into canais(quarto_id, nome, url, token_saida, ativo) values(?,?,?,?,1)",
                        (quarto_id, "Canal de teste", "", token))
            con.commit()
        finally:
            con.close()
        return token

    # ----- contas independentes e ativação isolada -----

    def test_ativacao_e_contas_sao_independentes(self):
        a, b = self.ids
        self.assertTrue(self.api("estado", conta=a)["ativo"])
        self.assertTrue(self.api("estado", conta=b)["ativo"])
        code, dados = self.request("/api/modulos", b, {"modulo": "hotel", "ativo": False})
        self.assertEqual(code, 200, dados)
        self.assertFalse(dados["modulos"]["hotel"])
        self.assertFalse(self.request("/api/modulos", b)[1]["modulos"]["hotel"])
        self.assertTrue(self.request("/api/modulos", a)[1]["modulos"]["hotel"])
        self.assertTrue(self.api("estado", conta=a)["ativo"])

    def test_pagina_nao_mistura_contas_e_desligar_so_uma(self):
        a, b = self.ids
        self.request("/api/modulos", b, {"modulo": "hotel", "ativo": False})
        code, html = self.request("/modulos/hotel", a)
        self.assertEqual(code, 200)
        self.assertIn(b"const CONTA_PADRAO = 'synthetic-a';", html)
        self.assertNotIn(b"synthetic-b", html)
        # B desligada: a página dela não abre, nem com o contexto de A.
        code, html = self.request("/modulos/hotel", b)
        self.assertEqual(code, 403)
        self.assertNotIn(b"synthetic-a", html if isinstance(html, bytes) else b"")
        self.assertTrue(self.api("estado", conta=a)["ativo"])

    def test_quartos_nao_aparecem_na_outra_conta(self):
        a, b = self.ids
        self.preparar(a)
        self.assertEqual(self.livres(a), [1])
        self.api("config", {"ativo": True}, b)
        self.assertEqual(self.livres(b), [])

    # ----- conflito, reserva e repetição -----

    def test_reserva_conflito_e_repeticao_nao_cruzam_contas(self):
        a, b = self.ids
        ta, tb = self.preparar(a), self.preparar(b)
        ra = self.api("pre_reservar", self.reserva(ta, "Hospede A", "chave-a"), a)["reserva"]
        rb = self.api("pre_reservar", self.reserva(tb, "Hospede B", "chave-b"), b)["reserva"]
        self.assertNotEqual(ra["codigo"], rb["codigo"])
        self.assertEqual((ra["nome"], rb["nome"]), ("Hospede A", "Hospede B"))
        # Conflito: quarto único ocupado nas mesmas datas, em cada conta.
        self.api("pre_reservar", self.reserva(ta, "Outra pessoa", "chave-a2"), a, status=409)
        self.api("pre_reservar", self.reserva(tb, "Outra pessoa", "chave-b2"), b, status=409)
        # Repetição da mesma chave devolve a reserva da própria conta.
        repetida = self.api("pre_reservar", self.reserva(tb, "Hospede B", "chave-b"), b)["reserva"]
        self.assertEqual((repetida["id"], repetida["codigo"]), (rb["id"], rb["codigo"]))
        # A chave de A pedida em B não traz a reserva de A: B não tem essa chave nem quarto livre.
        cruzada = self.api("pre_reservar", self.reserva(tb, "Hospede A", "chave-a"), b, status=409)
        self.assertNotIn(ra["codigo"], json.dumps(cruzada))
        self.assertNotIn("Hospede A", json.dumps(cruzada))
        self.assertEqual(self.livres(a), [])
        self.assertEqual(self.livres(b), [])
        # Cancelar em A libera só A.
        self.api("status", dict(reserva_id=ra["id"], status="cancelada"), a)
        self.assertEqual(self.livres(a), [1])
        self.assertEqual(self.livres(b), [])

    # ----- fotos -----

    def test_foto_so_aparece_na_conta_que_guardou(self):
        a, b = self.ids
        tb = self.preparar(b)
        self.preparar(a)
        foto = self.api("foto_salvar", dict(tipo_id=tb, legenda="Vista", arquivo=_png_base64()), b)["foto"]
        fid = foto["id"]
        code, corpo, _ = self.bruto(f"/api/hotel/foto?id={fid}&account_id={b}")
        self.assertEqual(code, 200)
        self.assertTrue(corpo.startswith(b"\x89PNG"))
        code, _, _ = self.bruto(f"/api/hotel/foto?id={fid}&account_id={a}")
        self.assertNotEqual(code, 200)

    # ----- iCal por conta -----

    def test_ical_de_outra_conta_e_servido_pelo_painel_central(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        token = self.canal_em_banco(b)
        code, corpo, cabecalhos = self.bruto(f"/hotel/ical/{token}.ics")
        self.assertEqual(code, 200, corpo[:120])
        self.assertTrue(corpo.startswith(b"BEGIN:VCALENDAR"), corpo[:40])
        self.assertIn("text/calendar", cabecalhos.get("Content-Type", ""))
        code, _, _ = self.bruto(f"/hotel/ical/{secrets.token_urlsafe(36)}.ics")
        self.assertEqual(code, 404)

    # ----- usuário sem permissão e nível que não sobe pelo repasse -----

    def test_usuario_sem_area_hotel_nao_ve_nada(self):
        a, b = self.ids
        self.preparar(b)
        self.pessoa_com_nivel("Sem Hotel", "sem.hotel@exemplo.test", 0, ["*"])
        cookie = self.entrar("sem.hotel@exemplo.test")
        code, corpo, _ = self.bruto("/api/hotel?acao=estado", b, cookie=cookie)
        self.assertEqual(code, 403)
        self.assertNotIn(b'"ativo"', corpo)
        code, _, _ = self.bruto("/modulos/hotel", b, cookie=cookie)
        self.assertEqual(code, 403)

    def test_reserva_pode_reservar_mas_nao_configurar_pelo_repasse(self):
        a, b = self.ids
        tb = self.preparar(b)
        self.pessoa_com_nivel("Reserva Hotel", "reserva.hotel@exemplo.test", 2, ["*"])
        cookie = self.entrar("reserva.hotel@exemplo.test")
        code, _, _ = self.bruto("/api/hotel?acao=estado", b, cookie=cookie)
        self.assertEqual(code, 200)
        code, corpo, _ = self.bruto("/api/hotel", b, cookie=cookie,
                                    corpo=dict(self.reserva(tb, "Hospede C", "chave-c"), acao="pre_reservar"))
        self.assertEqual(code, 200, corpo)
        code, corpo, _ = self.bruto("/api/hotel", b, cookie=cookie, corpo={"acao": "config", "ativo": False})
        self.assertEqual(code, 403, corpo)
        self.assertTrue(self.api("estado", conta=b)["ativo"])

    def test_pessoa_restrita_a_um_numero_nao_entra_no_outro(self):
        a, b = self.ids
        self.preparar(a)
        self.preparar(b)
        self.pessoa_com_nivel("So A", "so.a@exemplo.test", 3, [a])
        cookie = self.entrar("so.a@exemplo.test")
        self.assertEqual(self.bruto("/api/hotel?acao=estado", a, cookie=cookie)[0], 200)
        self.assertEqual(self.bruto("/api/hotel?acao=estado", b, cookie=cookie)[0], 403)
        self.assertEqual(self.bruto("/modulos/hotel", b, cookie=cookie)[0], 403)


if __name__ == "__main__":
    unittest.main()
