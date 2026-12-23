import http.client
import socketserver
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch

with patch.object(socketserver, "UnixStreamServer", getattr(socketserver, "UnixStreamServer", socketserver.TCPServer),
                  create=True):
    from servico import DOMINIO, Handler

CODIGO = "0123456789abcdef0123456789abcdef"


class RotaWebhookTest(unittest.TestCase):
    def setUp(self):
        self.handler = Handler.__new__(Handler)
        self.handler.path = "/interno/webhook-rota"
        self.handler.headers = Message()
        self.handler.headers["X-MarkCloud-Caminho"] = f"/loja-teste/gancho/{CODIGO}"
        self.handler.responder = Mock()
        self.controle = Mock()
        self.handler.server = SimpleNamespace(controle=self.controle)
        self.conta = {"host": f"loja-teste.{DOMINIO}", "teste": False}
        self.controle.indice.return_value = {"loja-teste": self.conta}

    def test_gancho_e_whatsapp_resolvem_pelo_indice_sem_sessao(self):
        self.handler.headers["X-MarkCloud-Upstream"] = "crm-outra-conta"
        self.handler.headers["Cookie"] = "sessao=ficticia"
        for caminho in (f"/loja-teste/gancho/{CODIGO}", f"/loja-teste/webhook/whatsapp/{CODIGO}"):
            with self.subTest(caminho=caminho):
                self.handler.headers.replace_header("X-MarkCloud-Caminho", caminho)
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(204, headers={
                    "X-MarkCloud-Upstream": "crm-loja-teste", "X-MarkCloud-Host": self.conta["host"]})
        self.controle.sessao.assert_not_called()

    def test_consulta_da_verificacao_da_meta_nao_atrapalha_a_rota(self):
        self.handler.path = "/interno/webhook-rota?hub.mode=subscribe&hub.challenge=123"
        self.handler.do_GET()
        self.assertEqual(self.handler.responder.call_args.args, (204,))

    def test_caminho_precisa_ser_canonico(self):
        for caminho in ["", "/gancho/" + CODIGO, "/loja-teste/gancho/", "/loja-teste/gancho/abc",
                        f"/LOJA-TESTE/gancho/{CODIGO}", f"/loja-teste/gancho/{CODIGO.upper()}",
                        f"/loja-teste/gancho/{CODIGO}/", f"/loja-teste/gancho/{CODIGO}?x=1",
                        f"/loja%2dteste/gancho/{CODIGO}", f"/loja-teste/outro/{CODIGO}",
                        f"/loja-teste/webhook/{CODIGO}", f"/../loja-teste/gancho/{CODIGO}",
                        f"/loja-teste/gancho/{CODIGO}/api"]:
            with self.subTest(caminho=caminho):
                self.handler.headers.replace_header("X-MarkCloud-Caminho", caminho)
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(404)
        self.controle.indice.assert_not_called()

    def test_empresa_ausente_bloqueada_ou_com_teste_fechado_recebe_404(self):
        with patch("servico.UnixHTTP") as cadastro:
            cadastro.return_value.getresponse.return_value.status = 403
            for indice in [{}, {"loja-teste": {"bloqueado": True}}, {"loja-teste": self.conta | {"teste": True}}]:
                self.controle.indice.return_value = indice
                self.handler.responder.reset_mock()
                self.handler.do_GET()
                self.handler.responder.assert_called_once_with(404)

    def test_host_de_outra_empresa_e_indisponibilidade_falham_fechado(self):
        self.conta["host"] = f"outra-conta.{DOMINIO}"
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)
        self.handler.responder.reset_mock()
        self.controle.indice.side_effect = OSError
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)
        self.handler.responder.reset_mock()
        self.controle.indice.side_effect = http.client.HTTPException
        self.handler.do_GET()
        self.handler.responder.assert_called_once_with(503)


if __name__ == "__main__":
    unittest.main()
