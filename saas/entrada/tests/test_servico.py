import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from servico import Handler


class RotaDoPainelTest(unittest.TestCase):
    def test_autoriza_a_rota_interna_com_a_consulta_original(self):
        handler = Handler.__new__(Handler)
        handler.path = "/interno/rota?account_id=conta2"
        handler.headers = {"X-MarkCloud-Caminho": "/api/mensagens?account_id=conta2"}
        controle = Mock()
        controle.indice.return_value = {"loja-ficticia": {"host": "crm.example.invalid", "teste": False}}
        handler.server = SimpleNamespace(controle=controle)
        handler.token = Mock(return_value="sessao-ficticia")
        handler.responder = Mock()
        controle.sessao.return_value = ("loja-ficticia", "sessao-nativa-ficticia")

        handler.do_GET()
        handler.responder.assert_called_once_with(204, headers={
            "X-MarkCloud-Upstream": "crm-loja-ficticia",
            "X-MarkCloud-Host": "crm.example.invalid",
            "X-MarkCloud-Nativo": "sessao-nativa-ficticia",
        })

        controle.sessao.return_value = None
        handler.responder.reset_mock()
        handler.do_GET()
        self.assertEqual(handler.responder.call_args.args[0], 401)
