"""Módulos ligados ou desligados por conta, com duas instâncias reais do server.py (só dados fictícios).

A conta A é o painel central (recebe a requisição); a conta B é o worker que atende o repasse.
Cobre: padrão ligado, ligar e desligar só a conta pedida, página e rotas bloqueadas, repasse recusado,
gestor e pessoas sem gestor, perfis 0 a 3 do Hotel, essenciais e Configurações, e dados e acessos intactos.
"""
import json
import sqlite3
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import test_multiaccount_http as base

SENHA = "senha-sintetica-123"
ROTA = "/api/modulos"
MODULOS = ("crm", "prospeccao", "hotel", "tarefas", "contatos", "agenda", "estoque", "financeiro", "automacoes",
           "campanhas", "relatorios", "agentes", "mapas", "ia")
LEGADO = sorted((*MODULOS, "integracao", "oficial", "sociais"))
TODOS_LIGADOS = dict.fromkeys(MODULOS, True) | {"mcp": False}
TODOS_DESLIGADOS = dict.fromkeys(TODOS_LIGADOS, False)


class TestModulosHTTP(unittest.TestCase):
    # Reaproveita o harness de duas instâncias sem repetir os testes de lá.
    setUp = base.TestSinglePanelMultiAccountHTTP.setUp
    tearDown = base.TestSinglePanelMultiAccountHTTP.tearDown
    wait_ready = base.TestSinglePanelMultiAccountHTTP.wait_ready
    request = base.TestSinglePanelMultiAccountHTTP.request

    # ----- auxiliares -----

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

    def pedido(self, caminho, conta=None, cookie=None, corpo=None):
        """Como bruto, mas devolve o corpo já lido como JSON quando for JSON."""
        codigo, corpo_bytes, _ = self.bruto(caminho, conta, cookie, corpo)
        try:
            return codigo, json.loads(corpo_bytes)
        except ValueError:
            return codigo, corpo_bytes

    def ligar(self, conta, modulo, ativo, cookie=None):
        return self.pedido(ROTA, conta, cookie, {"modulo": modulo, "ativo": ativo})

    def modulos_de(self, conta, cookie=None):
        codigo, dados = self.pedido(ROTA, conta, cookie)
        self.assertEqual(codigo, 200, dados)
        return dados["modulos"]

    def funcao(self, nome, nivel_hotel):
        """Função nova (o dono cria pelo próprio computador)."""
        codigo, dados = self.pedido("/api/acessos", self.ids[0], corpo={
            "acao": "funcao_criar", "nome": "Teste " + nome, "descricao": "", "crm_escopo": "todos",
            "regras": {"hotel": nivel_hotel}})
        self.assertEqual(codigo, 200, dados)
        return dados["id"]

    def acesso(self, nome, email, funcao_id, contas):
        """Cria pessoa com a função dada, tira a troca obrigatória de senha e devolve o cookie de sessão."""
        codigo, dados = self.pedido("/api/acessos", self.ids[0], corpo={
            "acao": "pessoa_criar", "nome": nome, "email": email, "funcao": funcao_id, "senha": SENHA,
            "contas": contas})
        self.assertEqual(codigo, 200, dados)
        arquivo = Path(self.tmp.name) / self.ids[0] / "painel" / "acessos.json"
        arq = json.loads(arquivo.read_text(encoding="utf-8"))
        for p in arq["pessoas"]:
            if p["id"] == dados["id"]:
                p["trocar_senha"] = False
        arquivo.write_text(json.dumps(arq, ensure_ascii=False), encoding="utf-8")
        codigo, corpo, cabecalhos = self.bruto("/api/login", corpo={"email": email, "senha": SENHA})
        self.assertEqual(codigo, 200, corpo)
        for valor in cabecalhos.get_all("Set-Cookie") or []:
            if valor.startswith("painel_sessao="):
                return valor.split(";", 1)[0]
        self.fail("login sem cookie de sessão")

    def arquivo_conta(self, conta, nome):
        return Path(self.tmp.name) / conta / "painel" / nome

    # ----- padrão e ligar/desligar -----

    def test_gratis_e_contratacao_por_modulo(self):
        arquivo = Path(self.tmp.name) / "quota-teste.json"
        plano = json.loads((base.ROOT / "saas/planos.json").read_bytes())["gratis"]
        arquivo.write_text(json.dumps(plano))
        a, b = self.ids
        rotas = {
            "estoque": ("/gestao", "/api/gestao/estoque"),
            "financeiro": ("/api/gestao/financeiro", "/api/gestao/ia"),
            "automacoes": ("/api/automacoes", "/api/cadencias", "/api/orcamento-auto"),
            "campanhas": ("/marketing", "/api/campanhas", "/api/marketing/conteudo"),
            "relatorios": ("/marketing/painel?v=relatorios", "/api/relatorios", "/api/marketing/visao"),
            "prospeccao": ("/modulos/prospeccao", "/api/prospeccao"),
            "hotel": ("/modulos/hotel", "/api/hotel"),
            "agentes": ("/agentes", "/api/agentes"),
            "mapas": ("/mapas-mentais", "/api/mapas-mentais"),
            "integracao": ("/api/integrations",),
            "sociais": ("/conversas-sociais", "/api/social"),
        }
        for modulo, caminhos in rotas.items():
            with self.subTest(modulo=modulo):
                self.assertEqual(self.ligar(a, modulo, True)[0], 400)
                for caminho in caminhos:
                    self.assertEqual(self.bruto(caminho, a)[0], 403, caminho)
        for rota, corpo in (("/api/marketing/oauth", {}), ("/api/marketing/oauth/app", {}),
                            ("/api/marketing/conexoes", None), ("/api/marketing/meta", {}),
                            ("/api/marketing/clientes", None), ("/api/meta-eventos/status", None),
                            ("/api/meta-eventos/enviar", {}), ("/marketing/painel?v=conexoes", None),
                            ("/api/gestao/usuarios", {}), ("/api/gestao/login", {})):
            self.assertEqual(self.bruto(rota, a, corpo=corpo)[0], 403, rota)
        self.assertEqual(self.bruto("/api/marketing/conexoes", b)[0], 403)
        self.assertEqual(self.bruto("/modulos/hotel", b)[0], 403)
        pagina = urllib.request.Request(self.urls[0] + "/modulos/hotel", headers={"Accept": "text/html"})
        with self.assertRaises(urllib.error.HTTPError) as negado:
            urllib.request.urlopen(pagina, timeout=5)
        with negado.exception as erro:
            self.assertEqual(erro.code, 403)
            self.assertEqual(erro.headers.get_content_type(), "text/html")
            pagina = erro.read()
            self.assertIn(b"Contratar pelo WhatsApp", pagina)
            self.assertIn(b"https://wa.me/5511970530923?text=", pagina)
            self.assertIn(b"contratar%20o%20m%C3%B3dulo%20Hotel", pagina)
            self.assertNotIn(b"__VENDAS__", pagina)
        inicio = self.bruto("/", a)[1]
        self.assertIn(b"https://wa.me/5511970530923?text=", inicio)
        self.assertNotIn(b"__WHATS_VENDAS__", inicio)
        self.assertCountEqual(self.pedido(ROTA, a)[1]["contratados"], plano["modulos"])
        for caminho in ("/", "/modulos/funil", "/modulos/tarefas", "/api/crm", "/api/contas"):
            self.assertEqual(self.bruto(caminho, a)[0], 200, caminho)

        def contratar(modulo):
            arquivo.write_text(json.dumps(dict(plano, modulos=plano["modulos"] + [modulo])))

        item = {"entidade": "produtos", "nome": "Item de teste", "valor_centavos": 1200}
        self.assertEqual(self.pedido("/api/crm", a, corpo=item)[0], 403)
        contratar("estoque")
        self.assertEqual(self.pedido("/api/crm", a, corpo=item)[0], 200)
        self.assertEqual(len(self.pedido("/api/crm", a)[1]["produtos"]), 1)
        contratar("relatorios")
        crm = self.pedido("/api/crm", a)[1]
        self.assertTrue(crm["catalogo_bloqueado"])
        self.assertEqual(crm["produtos"], [])
        self.assertFalse(any(h["entidade"] == "produtos" for h in crm["historico"]))
        for rota in ("/marketing/painel?v=relatorios", "/api/marketing/conexoes", "/api/relatorios"):
            self.assertEqual(self.bruto(rota, a)[0], 200, rota)
        self.assertEqual(self.bruto("/marketing", a)[0], 403)
        contratar("campanhas")
        self.assertEqual(self.bruto("/marketing", a)[0], 200)
        self.assertEqual(self.bruto("/marketing/painel?v=relatorios", a)[0], 403)
        self.assertEqual(self.bruto("/api/relatorios", a)[0], 403)
        contratar("hotel")
        self.assertEqual(self.bruto("/modulos/hotel", a)[0], 200)
        self.assertEqual(self.bruto("/modulos/hotel", b)[0], 200)
        self.assertEqual(self.bruto("/api/marketing/conexoes", a)[0], 403)
        self.assertEqual(self.ligar(a, "hotel", False)[0], 200)
        self.assertEqual(self.bruto("/modulos/hotel", a)[0], 403)

    def test_contrato_comercial_no_painel(self):
        a = self.ids[0]
        arquivo = Path(self.tmp.name) / "quota-teste.json"
        arquivo.write_text(json.dumps({"modulos":["crm","contatos","agenda","ia"],
                            "contatos_incluidos":1, "agendas_incluidas":1}))
        self.assertEqual(self.pedido("/api/hotel", a)[0], 403)
        self.assertEqual(self.ligar(a, "hotel", True)[0], 400)
        self.assertEqual(self.pedido("/api/social", a)[0], 403)
        self.assertIn("oficial", self.pedido(ROTA, a)[1]["contratados"])
        self.assertEqual(self.pedido("/api/integrations", a)[0], 403)
        novo = {"entidade":"clientes","nome":"Exemplo","telefone":"5511900000001"}
        self.assertEqual(self.pedido("/api/crm", a, corpo=novo)[0], 200)
        self.assertEqual(self.pedido("/api/crm", a, corpo=dict(novo,telefone="5511900000002"))[0], 400)
        codigo, uso = self.pedido("/api/uso-conta", a)
        self.assertEqual(codigo, 200, uso)
        contato = next(x for x in uso["itens"] if x["nome"] == "Contatos")
        self.assertEqual((contato["usado"],contato["contratado"]), (1,1))
        self.assertEqual(self.pedido("/api/crm", a)[0], 200)
        self.assertEqual(self.bruto("/api/contas", a)[0], 200)

    def test_mcp_local_e_repasse_exigem_contrato_proprio(self):
        arquivo = Path(self.tmp.name) / "quota-teste.json"
        a, b = self.ids
        for conta in (a, b):
            # O transporte externo recusa o Host local e cabeçalhos de troca de
            # número antes de consultar a assinatura. Sua resposta é JSON-RPC.
            codigo, protocolo = self.pedido("/mcp", conta)
            self.assertEqual(codigo, 403)
            self.assertEqual(protocolo["error"]["code"], -32000)
            self.assertEqual(protocolo["error"]["message"], "Origem inválida.")
            for rota in ("/api/mcp", "/api/mcp/config?x=1"):
                codigo, dados = self.pedido(rota, conta)
                self.assertEqual(codigo, 403, dados)
                self.assertEqual(dados["modulo_desligado"], "mcp")
            self.assertEqual(self.ligar(conta, "mcp", True)[0], 400)
        arquivo.write_text(json.dumps(dict(modulos=["mcp"], mcp_conta="loja-teste",
                                           mcp_valido_ate=int(time.time()) + 120)))
        for conta in (a, b):
            dados = self.pedido(ROTA, conta)[1]
            self.assertTrue(dados["modulos"]["mcp"])
            self.assertFalse(dados["modulos"]["integracao"])
            self.assertEqual(dados["contratados"], ["mcp"])
        self.assertEqual(self.ligar(b, "mcp", False)[0], 200)
        self.assertEqual(self.pedido("/api/mcp", b, corpo={})[0], 403)
        self.assertTrue(self.modulos_de(a)["mcp"])
        arquivo.unlink()
        self.assertFalse(self.modulos_de(a)["mcp"])

    def test_padrao_legado_nas_duas_contas(self):
        for conta in self.ids:
            with self.subTest(conta=conta):
                codigo, dados = self.pedido(ROTA, conta)
                self.assertEqual(codigo, 200, dados)
                self.assertEqual(dados, {"success": True, "modulos": TODOS_LIGADOS, "gerir": True, "contratados": LEGADO})
                self.assertFalse(self.arquivo_conta(conta, "modulos.json").exists())

    def test_ligar_e_desligar_muda_so_a_conta_pedida(self):
        a, b = self.ids
        codigo, dados = self.ligar(b, "hotel", False)
        self.assertEqual(codigo, 200, dados)
        self.assertEqual(dados, {"success": True, "modulos": dict(TODOS_LIGADOS, hotel=False),
                                 "gerir": True, "contratados": LEGADO})
        self.assertEqual(self.modulos_de(b), dict(TODOS_LIGADOS, hotel=False))
        self.assertEqual(self.modulos_de(a), TODOS_LIGADOS)
        codigo, dados = self.ligar(b, "hotel", True)
        self.assertEqual(codigo, 200, dados)
        self.assertEqual(self.modulos_de(b), TODOS_LIGADOS)

    def test_post_recusa_pedido_invalido_e_nao_grava(self):
        a = self.ids[0]
        for corpo in ({"modulo": "conversas", "ativo": False}, {"modulo": "hotel", "ativo": "nao"},
                      {"ativo": False}, [1, 2]):
            with self.subTest(corpo=corpo):
                codigo, dados = self.pedido(ROTA, a, corpo=corpo)
                self.assertEqual(codigo, 400, dados)
        self.assertEqual(self.modulos_de(a), TODOS_LIGADOS)

    # ----- bloqueio na conta local e no repasse -----

    def test_desligado_bloqueia_pagina_e_rota_na_conta_local(self):
        a = self.ids[0]
        self.assertEqual(self.ligar(a, "crm", False)[0], 200)
        codigo, dados = self.pedido("/api/crm", a)
        self.assertEqual(codigo, 403, dados)
        self.assertEqual(dados.get("modulo_desligado"), "crm")
        self.assertEqual(self.bruto("/crm", a)[0], 403)
        self.assertEqual(self.ligar(a, "crm", True)[0], 200)
        self.assertEqual(self.pedido("/api/crm", a)[0], 200)

    def test_desligado_na_outra_conta_bloqueia_repasse_e_pagina(self):
        a, b = self.ids
        self.assertEqual(self.ligar(b, "prospeccao", False)[0], 200)
        self.assertEqual(self.pedido("/api/prospeccao", b)[0], 403)
        self.assertEqual(self.pedido("/api/prospeccao", a)[0], 200)
        self.assertEqual(self.ligar(b, "hotel", False)[0], 200)
        self.assertEqual(self.bruto("/modulos/hotel", b)[0], 403)
        self.assertEqual(self.bruto("/api/hotel?acao=estado", b)[0], 403)
        self.assertEqual(self.bruto("/modulos/hotel", a)[0], 200)

    # ----- Configurações e dados intactos -----

    def test_ligar_desligar_nao_muda_acessos_nem_configuracao_do_hotel(self):
        a, b = self.ids
        codigo, dados = self.request("/api/hotel", b, {"acao": "config", "nome": "Hotel Sintético"})
        self.assertEqual(codigo, 200, dados)
        self.acesso("Pessoa Fixa", "pessoa.fixa@exemplo.test", self.funcao("Fixa", 1), ["*"])
        acessos = self.arquivo_conta(a, "acessos.json")  # o central guarda as pessoas e os acessos
        antes = acessos.read_bytes()
        for modulo in ("hotel", "crm", "hotel"):
            self.ligar(b, modulo, False)
            self.ligar(b, modulo, True)
        self.assertEqual(acessos.read_bytes(), antes)
        con = sqlite3.connect(self.arquivo_conta(b, "hotel.db"))
        try:
            config = con.execute("select dados from config where id = 1").fetchone()[0]
        finally:
            con.close()
        self.assertIn("Hotel Sintético", config)
        self.assertEqual(self.modulos_de(b), TODOS_LIGADOS)

    def test_essenciais_e_configuracoes_seguem_com_tudo_desligado(self):
        a = self.ids[0]
        for modulo in MODULOS:
            self.assertEqual(self.ligar(a, modulo, False)[0], 200)
        self.assertEqual(self.modulos_de(a), TODOS_DESLIGADOS)
        for caminho in ("/api/conta", "/api/contas", ROTA):
            with self.subTest(caminho=caminho):
                codigo, dados = self.pedido(caminho, a)
                self.assertEqual(codigo, 200, dados)
        self.assertEqual(self.bruto("/", a)[0], 200)
        self.assertEqual(self.pedido("/api/hotel?acao=estado", a)[0], 403)
        for modulo in MODULOS:
            self.assertEqual(self.ligar(a, modulo, True)[0], 200)
        self.assertEqual(self.modulos_de(a), TODOS_LIGADOS)

    # ----- gestor e pessoas sem gestor -----

    def test_pessoa_sem_gestor_nao_liga_nem_desliga_em_nenhum_nivel(self):
        a = self.ids[0]
        for nivel in (0, 1, 2, 3):
            with self.subTest(nivel=nivel):
                cookie = self.acesso(f"Hotel {nivel}", f"hotel{nivel}@exemplo.test",
                                     self.funcao(f"Sem gestor {nivel}", nivel), ["*"])
                codigo, dados = self.pedido(ROTA, a, cookie)
                self.assertEqual(codigo, 200, dados)
                self.assertFalse(dados["gerir"])
                codigo, dados = self.ligar(a, "hotel", False, cookie)
                self.assertEqual(codigo, 403, dados)
                self.assertTrue(dados.get("sem_permissao"))
        self.assertEqual(self.modulos_de(a), TODOS_LIGADOS)

    def test_gestor_liga_e_desliga(self):
        b = self.ids[1]
        cookie = self.acesso("Gestor Teste", "gestor@exemplo.test", "gestor", ["*"])
        codigo, dados = self.pedido(ROTA, b, cookie)
        self.assertEqual((codigo, dados["gerir"]), (200, True))
        self.assertEqual(self.ligar(b, "hotel", False, cookie)[0], 200)
        self.assertFalse(self.modulos_de(b)["hotel"])
        self.assertEqual(self.ligar(b, "hotel", True, cookie)[0], 200)
        self.assertTrue(self.modulos_de(b)["hotel"])

    def test_pessoa_restrita_a_uma_conta_nao_mexe_em_modulos(self):
        a, b = self.ids
        cookie = self.acesso("Hotel So A", "so.a.modulos@exemplo.test", self.funcao("So A", 3), [a])
        codigo, dados = self.ligar(b, "crm", False, cookie)
        self.assertEqual(codigo, 403, dados)
        self.assertTrue(self.modulos_de(b)["crm"])
        codigo, dados = self.ligar(a, "crm", False, cookie)
        self.assertEqual(codigo, 403, dados)
        self.assertTrue(self.modulos_de(a)["crm"])

    def test_rota_servida_pelo_central_confere_estado_da_conta_remota(self):
        a, b = self.ids
        self.assertEqual(self.bruto("/api/prospeccao", b)[0], 200)
        self.assertEqual(self.ligar(b, "prospeccao", False)[0], 200)
        codigo, dados = self.pedido("/api/prospeccao", b)
        self.assertEqual(codigo, 403, dados)
        self.assertEqual(dados.get("modulo_desligado"), "prospeccao")
        self.assertEqual(self.bruto("/api/prospeccao", a)[0], 200)
        self.assertEqual(self.ligar(b, "prospeccao", True)[0], 200)
        self.assertEqual(self.bruto("/api/prospeccao", b)[0], 200)

    # ----- perfis 0 a 3 do Hotel com o Hotel desligado em B -----

    def test_perfis_com_hotel_desligado_em_b(self):
        a, b = self.ids
        self.assertEqual(self.ligar(b, "hotel", False)[0], 200)
        for nivel in (0, 1, 2, 3):
            with self.subTest(nivel=nivel):
                cookie = self.acesso(f"Perfil {nivel}", f"perfil{nivel}@exemplo.test",
                                     self.funcao(f"Perfil hotel {nivel}", nivel), ["*"])
                self.assertEqual(self.bruto("/modulos/hotel", a, cookie)[0], 403 if nivel == 0 else 200)
                self.assertEqual(self.bruto("/api/hotel?acao=estado", b, cookie)[0], 403)
        self.assertEqual(self.ligar(b, "hotel", True)[0], 200)
        self.assertEqual(self.bruto("/api/hotel?acao=estado", b)[0], 200)


if __name__ == "__main__":
    unittest.main()
