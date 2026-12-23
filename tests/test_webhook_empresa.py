"""Endereço público dos webhooks no domínio compartilhado: leva o código da empresa; matriz, domínio próprio e
acesso sem HTTPS ficam como antes. Dados fictícios."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_responsavel import carregar

CENTRAL = "crm.markcloud.com.br"


def pedido(host=CENTRAL, via_proxy=False, encaminhado="", https=True, matriz=False):
    return SimpleNamespace(https=https, via_proxy=via_proxy, _sessao_matriz=lambda: ("matriz" if matriz else "loja", True, False),
                           headers={"Host": host, "X-Forwarded-Host": encaminhado})


class OrigemPublica(unittest.TestCase):
    def setUp(self):
        self.g = {"os": os, "re": __import__("re"), "PROXY_HOSTS": {"painel.exemplo.com.br"},
                  "saas_matriz": SimpleNamespace(autoriza_pagina=lambda slug, dono, local: slug == "matriz")}
        carregar({"_webhook_empresa", "_wofi_origem_publica", "_fx_origem_gancho"}, self.g)

    def com_slug(self, slug):
        return patch.dict(os.environ, {"MARK_TENANT_SLUG": slug, "SLUG": ""})

    def test_empresa_no_dominio_compartilhado_leva_o_codigo(self):
        with self.com_slug("loja-teste"):
            for req in (pedido(), pedido(host="crm-loja-teste", via_proxy=True, encaminhado=CENTRAL)):
                self.assertEqual(self.g["_fx_origem_gancho"](req), f"https://{CENTRAL}/loja-teste")
                self.assertEqual(self.g["_wofi_origem_publica"](req), f"https://{CENTRAL}/loja-teste")

    def test_matriz_mantem_o_endereco_do_whatsapp_e_o_gancho_leva_o_codigo(self):
        with self.com_slug("matriz"):
            self.assertEqual(self.g["_wofi_origem_publica"](pedido(matriz=True)), f"https://{CENTRAL}")
            self.assertEqual(self.g["_fx_origem_gancho"](pedido(matriz=True)), f"https://{CENTRAL}/matriz")

    def test_dominio_proprio_ou_sem_https_ficam_como_antes(self):
        with self.com_slug("loja-teste"):
            req = pedido(host="loja-teste.crm.markcloud.com.br")
            self.assertEqual(self.g["_fx_origem_gancho"](req), "")      # o navegador usa o próprio endereço
            self.assertEqual(self.g["_wofi_origem_publica"](req), "")
            self.assertEqual(self.g["_wofi_origem_publica"](pedido(host="painel.exemplo.com.br")), "https://painel.exemplo.com.br")
            self.assertEqual(self.g["_fx_origem_gancho"](pedido(https=False)), "")
            self.assertEqual(self.g["_wofi_origem_publica"](pedido(https=False)), "")

    def test_sem_codigo_valido_da_empresa_nao_inventa_endereco(self):
        for slug in ("", "Loja Teste", "a", "../x"):
            with self.com_slug(slug):
                self.assertEqual(self.g["_fx_origem_gancho"](pedido()), "")
                self.assertEqual(self.g["_wofi_origem_publica"](pedido()), "")


if __name__ == "__main__":
    unittest.main()
