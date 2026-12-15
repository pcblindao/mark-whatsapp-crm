import http.client
import socketserver
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch

with patch.object(socketserver, "UnixStreamServer", getattr(socketserver, "UnixStreamServer", socketserver.TCPServer),
                  create=True):
    from servico import DOMINIO, ORIGEM, Handler


class RotaMCPTest(unittest.TestCase):
    def setUp(self):
        self.handler = Handler.__new__(Handler)
        self.handler.path = "/interno/mcp-rota"
        self.handler.headers = Message()
        self.handler.headers["X-MarkCloud-Caminho"] = "/mcp/loja-teste"
        self.handler.responder = Mock()
        self.controle = Mock()
        self.handler.server = SimpleNamespace(controle=self.controle)
        self.conta = {"host": f"loja-teste.{DOMINIO}", "teste": False}
        self.controle.indice.return_value = {"loja-teste": self.conta}

    def test_rota_vem_do_indice_sem_consultar_sessao_do_navegador(self):
        self.handler.headers["Origin"] = ORIGEM
        self.handler.headers["X-MarkCloud-Upstream"] = "crm-outra-conta"
        self.handler.headers["X-MarkCloud-Host"] = "outra-conta.example.invalid"
        self.handler.headers["Cookie"] = "sessao=ficticia"
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(204, headers={
            "X-MarkCloud-Upstream": "crm-loja-teste",
            "X-MarkCloud-Host": self.conta["host"],
        })
        self.controle.sessao.assert_not_called()

    def test_origem_ausente_e_host_central_sao_validos(self):
        self.conta["host"] = DOMINIO
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(204, headers={
            "X-MarkCloud-Upstream": "crm-loja-teste", "X-MarkCloud-Host": DOMINIO,
        })

    def test_origem_externa_vazia_ou_duplicada_e_recusada_antes_do_indice(self):
        for origens in [("https://example.invalid",), ("null",), ("",), (ORIGEM, ORIGEM)]:
            with self.subTest(origens=origens):
                del self.handler.headers["Origin"]
                for origem in origens:
                    self.handler.headers["Origin"] = origem
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(403)
        self.controle.indice.assert_not_called()

    def test_rota_precisa_ser_canonica(self):
        for caminho in ["/mcp/", "/mcp/LOJA-TESTE", "/mcp/loja%2dteste", "/mcp/loja-teste/",
                        "/mcp/loja-teste?conta=outra", "/mcp/loja-teste/api", "/mcp/../loja-teste",
                        "https://example.invalid/mcp/loja-teste"]:
            with self.subTest(caminho=caminho):
                self.handler.headers.replace_header("X-MarkCloud-Caminho", caminho)
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(404)
        self.controle.indice.assert_not_called()

    def test_conta_ausente_bloqueada_ou_com_teste_expirado_tem_a_mesma_resposta(self):
        with patch("servico.UnixHTTP") as cadastro:
            cadastro.return_value.getresponse.return_value.status = 403
            for indice in [{}, {"loja-teste": {"bloqueado": True}}, {"loja-teste": self.conta | {"teste": True}}]:
                self.controle.indice.return_value = indice
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(404)
            cadastro.return_value.request.assert_called_once_with(
                "GET", "/interno/acesso", headers={"X-Cadastro-Conta": "loja-teste"},
            )

    def test_host_precisa_ser_do_proprio_tenant(self):
        self.conta["host"] = f"outra-conta.{DOMINIO}"
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)

    def test_indisponibilidade_do_indice_ou_do_cadastro_falha_fechado(self):
        self.controle.indice.side_effect = OSError
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)

        self.controle.indice.side_effect = None
        self.conta["teste"] = True
        self.handler.responder.reset_mock()
        with patch("servico.UnixHTTP", side_effect=http.client.HTTPException):
            self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)
