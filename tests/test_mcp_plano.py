"""Contratação avulsa do MCP, da matriz ao painel. Só dados temporários."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

from painel import saas_planos
from tests.test_quota_plano import host

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "painel"))
import modulos
import quota_plano


class PlanoMCP(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.arq = self.pasta / host.NOME
        self.db = self.pasta / "planos.db"
        self.cliente = dict(slug="loja-teste", criado_em="2026-12-15T10:00:00", plano="gratis")
        self.planos = json.loads((RAIZ / "saas/planos.json").read_bytes())
        self.enterContext(patch.object(quota_plano, "ARQUIVO", self.arq))
        self.enterContext(patch.dict(os.environ, MARK_TENANT_SLUG="loja-teste", SLUG="",
                                     MARK_PLANO="gratis", MARK_SAAS_MATRIZ_LOCAL=""))

    def salvar(self, **dados):
        revisao = saas_planos.consultar(self.db)["revisao"]
        pedido = dict(self.cliente, revisao=revisao) | dados
        return saas_planos.atualizar(self.db, pedido, [self.cliente])

    def entregar(self, estado):
        quota = host.quota_conta(estado, self.cliente, self.planos, self.pasta)
        self.arq.write_text(json.dumps(quota))
        return quota

    def ativo(self):
        return modulos.ativo(self.pasta, "mcp")

    def test_so_a_matriz_real_recebe_por_padrao(self):
        self.arq.write_text("{")
        for tenant, slug, local, esperado in (
            ("", "", "", False), ("matriz", "matriz", "1", False),
            ("marcos", "marcos", "1", False), ("marcos", "outra", "", False),
            ("outra", "marcos", "", False), ("marcos", "", "", True),
            ("", "marcos", "", True), ("marcos", "marcos", "", True),
        ):
            with self.subTest(tenant=tenant, slug=slug, local=local), patch.dict(
                    os.environ, MARK_TENANT_SLUG=tenant, SLUG=slug, MARK_SAAS_MATRIZ_LOCAL=local):
                self.assertIs(self.ativo(), esperado)
        with patch.dict(os.environ, MARK_TENANT_SLUG="marcos"):
            modulos.definir(self.pasta, "mcp", False)
            self.assertFalse(self.ativo())
            modulos.definir(self.pasta, "mcp", True)
            self.assertTrue(self.ativo())

    def test_ausencia_legado_ou_preferencia_nao_compram_mcp(self):
        (self.pasta / "modulos.json").write_text('{"modulos":{"mcp":true}}')
        for plano in ("gratis", "essencial", ""):
            with self.subTest(plano=plano), patch.dict(os.environ, MARK_PLANO=plano):
                self.arq.unlink(missing_ok=True)
                self.assertFalse(self.ativo())
                for doc in ("{", "[]", "{}", '{"modulos":null}', '{"modulos":"mcp"}',
                            '{"modulos":["integracao"]}', json.dumps({"modulos": modulos.TODOS})):
                    self.arq.write_text(doc)
                    self.assertFalse(self.ativo(), doc)
                    with self.assertRaises(ValueError):
                        modulos.definir(self.pasta, "mcp", True)

    def test_gratis_compra_desliga_religa_e_cancela_sem_integracao(self):
        estado = self.salvar(acao="mcp", contratado=True)
        self.assertEqual(saas_planos.apresentar(estado, [self.cliente])["mcp"], {"loja-teste": True})
        self.assertEqual(estado["precos"], {})
        quota = self.entregar(estado)
        self.assertCountEqual(quota["modulos"], [*quota_plano.MODULOS_GRATIS, "mcp"])
        self.assertTrue(self.ativo())
        self.assertFalse(modulos.ativo(self.pasta, "integracao"))
        modulos.definir(self.pasta, "mcp", False)
        self.assertFalse(self.ativo())
        modulos.definir(self.pasta, "mcp", True)
        self.assertTrue(self.ativo())
        self.entregar(self.salvar(acao="mcp", contratado=False))
        self.assertFalse(self.ativo())
        self.assertCountEqual(modulos.contratados(), quota_plano.MODULOS_GRATIS)

    def test_legado_preserva_os_demais_modulos_e_os_limites(self):
        self.cliente["plano"] = os.environ["MARK_PLANO"] = "essencial"
        self.assertCountEqual(host.MODULOS_LEGADO, modulos.LEGADO)
        anterior = self.entregar(saas_planos.consultar(self.db))
        self.assertNotIn("modulos", anterior)
        self.assertTrue(modulos.ativo(self.pasta, "integracao"))
        self.assertFalse(self.ativo())
        self.entregar(self.salvar(acao="mcp", contratado=True))
        self.assertEqual(modulos.contratados(), set(modulos.TODOS))
        self.assertTrue(self.ativo())
        self.assertEqual(self.entregar(self.salvar(acao="mcp", contratado=False)), anterior)
        self.assertEqual(modulos.contratados(), set(modulos.LEGADO))

    def test_ficha_recriada_quota_vencida_incompleta_ou_de_outra_conta(self):
        estado = self.salvar(acao="mcp", contratado=True)
        quota = self.entregar(estado)
        for campo in ("modulos", "mcp_conta", "mcp_valido_ate"):
            self.arq.write_text(json.dumps({k: v for k, v in quota.items() if k != campo}))
            self.assertFalse(self.ativo())
        for invalido in (dict(modulos=["integracao"]), dict(modulos=["mcp", None]),
                         dict(mcp_conta="outra"), dict(mcp_valido_ate=True), dict(mcp_valido_ate=10**30)):
            self.arq.write_text(json.dumps(quota | invalido))
            self.assertFalse(self.ativo())
        self.arq.write_text(json.dumps(quota))
        with patch("time.time", return_value=quota["mcp_valido_ate"]):
            self.assertFalse(self.ativo())
        self.cliente["criado_em"] = "2026-12-15T11:00:00"
        self.assertEqual(saas_planos.apresentar(estado, [self.cliente])["mcp"], {})
        self.entregar(estado)
        self.assertFalse(self.ativo())

    def test_so_por_consulta_fora_de_precos_e_do_modelo_completo(self):
        catalogo = saas_planos.CATALOGO
        mcp, = (m for m in catalogo["sob_consulta"] if m["id"] == "mcp")
        self.assertEqual(mcp["canal"], "whatsapp")
        self.assertNotIn("preco", mcp)
        self.assertNotIn("mcp", saas_planos.MODULOS)
        for dados in (dict(acao="precos", precos={"mcp": 0}),
                      dict(acao="plano", nome="Teste", modulos=["mcp"], fixo=None),
                      dict(acao="mcp", contratado=1), dict(acao="mcp", contratado="true"),
                      dict(acao="mcp", contratado=True, criado_em=None),
                      dict(acao="mcp", contratado=True, slug="outra")):
            with self.assertRaises(ValueError):
                self.salvar(**dados)
        plano, = self.salvar(acao="plano", nome="Completo", modulos=list(saas_planos.MODULOS),
                             fixo=None)["planos"]
        estado = self.salvar(acao="vinculo", plano=plano, extras={})
        self.entregar(estado)
        self.assertFalse(self.ativo())
        # Nem um catálogo importado com o ID indevido representa uma venda avulsa.
        estado["planos"][plano]["modulos"].append("mcp")
        self.planos["gratis"]["modulos"].append("mcp")
        self.entregar(estado)
        self.assertFalse(self.ativo())

    def test_worker_antigo_ou_resposta_incompleta_nao_libera_mcp(self):
        g = {"PAINEL_ACCOUNT_BACKENDS": {"demo": "http://127.0.0.1:1234"}}
        with patch.object(modulos.http.client, "HTTPConnection") as conexao:
            resposta = conexao.return_value.getresponse.return_value
            resposta.status = 200
            for dados in (dict(modulos=dict.fromkeys(modulos.IDS, True)), dict(modulos={"mcp": True}),
                          dict(modulos={"mcp": True}, contratados=["integracao"]),
                          dict(modulos={"mcp": 1}, contratados=["mcp"])):
                resposta.read.return_value = json.dumps(dados)
                self.assertFalse(modulos.ativo_remoto(g, "demo", "mcp"))
            resposta.read.return_value = json.dumps(dict(modulos={"mcp": True}, contratados=["mcp"]))
            self.assertTrue(modulos.ativo_remoto(g, "demo", "mcp"))

    def test_rotas_e_consulta_whatsapp(self):
        for url in ("/mcp", "/mcp/", "/mcp/ferramentas", "/api/mcp", "/api/mcp;v=1", "/api/mcp/status?x=1"):
            self.assertEqual(modulos.modulos_da_rota(url), ("mcp",))
        self.assertEqual(modulos.modulos_da_rota("/api/v1"), ("integracao",))
        for url in ("/mcp-extra", "/api/mcpx"):
            self.assertEqual(modulos.modulos_da_rota(url), ())
        pagina = unquote(modulos.pagina_bloqueada(("mcp",)))
        self.assertIn("https://wa.me/" + modulos.WHATS_VENDAS + "?text=", pagina)
        self.assertIn("consultar o valor e contratar o módulo MCP", pagina)
        self.assertNotIn("R$", pagina)
        self.assertNotIn("grátis", pagina.lower())
