import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from servico import Handler
from indexar import email_id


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

    def test_link_de_cliente_restringe_login_sem_substituir_autenticacao(self):
        handler = Handler.__new__(Handler)
        controle = Mock()
        controle.chave = b"chave-ficticia"
        email = "teste@example.invalid"
        digest = email_id(controle.chave, email)
        outra = {"emails": [digest], "teste": False, "empresa": "Outra loja"}
        alvo = {"emails": [digest], "teste": False, "empresa": "Loja escolhida"}
        controle.indice.return_value = {"outra-loja": outra, "loja-alvo": alvo}
        handler.server = SimpleNamespace(controle=controle)
        handler.concluir = Mock()
        handler.responder = Mock()
        dados = {"email": email, "senha": "senha-ficticia", "conta": "loja-alvo"}
        with patch("servico.painel", return_value="nativa-ficticia") as painel:
            handler.login(dados, "192.0.2.2")
            painel.assert_called_once_with(alvo, "/api/login", "192.0.2.2", {"email": email, "senha": "senha-ficticia"})
            handler.concluir.assert_called_once_with("loja-alvo", "nativa-ficticia")
        handler.concluir.reset_mock()
        with patch("servico.painel", return_value=None):
            handler.login(dados, "192.0.2.2")
        handler.concluir.assert_not_called()
        self.assertEqual(handler.responder.call_args.args[0], 401)
