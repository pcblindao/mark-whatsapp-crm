import json
import socketserver
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from indexar import email_id
with patch.object(socketserver, "UnixStreamServer", getattr(socketserver, "UnixStreamServer", socketserver.TCPServer),
                  create=True):
    from servico import Controle, Handler


class EntradaCadastroTest(unittest.TestCase):
    def test_concessao_espera_painel_e_so_vale_uma_vez_para_o_pedido(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            slug, pedido, chave = "loja-ficticia", "a" * 64, b"chave-ficticia"
            conta = {"teste": True}
            indice = raiz / "contas.json"
            indice.write_text(json.dumps({slug: conta}), encoding="utf-8")
            controle = Controle(b"chave-da-sessao", chave, arquivo=indice, db=raiz / "sessoes.sqlite3")
            concessao = raiz / f"{slug}.json"
            dados = {"pedido": pedido, "expira": int(time.time()) + 120, "nativa": "teste-nativo"}
            concessao.write_text(json.dumps(dados), encoding="utf-8")
            handler = Handler.__new__(Handler)
            handler.server = SimpleNamespace(controle=controle)
            handler.headers = {"X-MarkCloud-Cadastro": chave.decode()}
            handler.dados = Mock(return_value={"slug": slug, "pedido": pedido})
            handler.responder = Mock()

            with patch("servico.CONCESSOES", raiz), patch("servico.teste_aberto", return_value=True), \
                    patch("servico.painel_pronto", return_value=False) as pronto:
                handler.entrada_cadastro()
                handler.responder.assert_called_with(425)
                pronto.assert_called_once_with(conta, dados["nativa"])

                with patch.object(controle, "indice", return_value={}):
                    handler.entrada_cadastro()
                    handler.responder.assert_called_with(425)

                pronto.reset_mock()
                pronto.return_value = True
                handler.dados.return_value["pedido"] = "b" * 64
                handler.entrada_cadastro()
                handler.responder.assert_called_with(410)
                pronto.assert_not_called()

                handler.dados.return_value["pedido"] = pedido
                with patch("servico.time.time", return_value=dados["expira"]):
                    handler.entrada_cadastro()
                    handler.responder.assert_called_with(410)
                pronto.assert_not_called()

                handler.entrada_cadastro()
                status, corpo, headers = handler.responder.call_args.args
                self.assertEqual((status, corpo), (200, {"url": "/app/"}))
                cookie = headers["Set-Cookie"]
                self.assertTrue(cookie.startswith("__Host-markcloud="))
                self.assertIn("HttpOnly", cookie)
                self.assertIn("Secure", cookie)
                self.assertIn("SameSite=Lax", cookie)

                handler.entrada_cadastro()
                handler.responder.assert_called_with(410)


class RotaDoPainelTest(unittest.TestCase):
    def test_login_central_pede_codigo_na_conta_certa_sem_emitir_sessao(self):
        handler = Handler.__new__(Handler)
        controle = Mock(chave=b"c" * 32)
        email = "pessoa@example.invalid"
        digest = email_id(controle.chave, email)
        alvo = {"empresa": "Empresa A", "teste": False, "emails": [digest]}
        outra = {"empresa": "Empresa B", "teste": False, "emails": [digest]}
        controle.indice.return_value = {"empresa-a": alvo, "empresa-b": outra}
        handler.server = SimpleNamespace(controle=controle)
        handler.responder, handler.concluir = Mock(), Mock()
        credenciais = {"email": email, "senha": "SenhaFicticia45!"}
        with patch("servico.painel", side_effect=[428, "sessao-ficticia-b"]):
            handler.login(credenciais, "192.0.2.2")
        handler.concluir.assert_not_called()
        codigo, corpo = handler.responder.call_args.args
        self.assertEqual(codigo, 428)
        self.assertTrue(corpo["mfa"])
        self.assertEqual([(op["conta"], op["codigo"]) for op in corpo["opcoes"]],
                         [("empresa-a", True), ("empresa-b", False)])
        self.assertNotIn("sessao-ficticia-b", repr(corpo))
        with patch("servico.painel", return_value="sessao-ficticia-a") as painel:
            handler.login({**credenciais, "conta": "empresa-a", "codigo": "123456"}, "192.0.2.2")
            painel.assert_called_once_with(alvo, "/api/login", "192.0.2.2", {**credenciais, "codigo": "123456"})
        handler.concluir.assert_called_once_with("empresa-a", "sessao-ficticia-a")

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

    def test_sessao_de_conta_bloqueada_recebe_aviso_sem_encaminhamento(self):
        handler = Handler.__new__(Handler)
        handler.path = "/interno/rota"
        handler.token = Mock(return_value="sessao-ficticia")
        handler.server = SimpleNamespace(controle=Mock())
        handler.server.controle.sessao.return_value = ("exemplo", "nativa")
        handler.server.controle.indice.return_value = {"exemplo": {"bloqueado": True}}
        handler.responder = Mock()
        handler.headers = {"X-MarkCloud-Caminho": "/app/"}
        handler.do_GET()
        handler.responder.assert_called_once_with(303, headers={"Location": "/entrar/?aviso=bloqueio"})
        handler.headers["X-MarkCloud-Caminho"] = "/api/teste"
        handler.do_GET()
        self.assertEqual(handler.responder.call_args.args[0], 403)

    def test_pagina_saas_sem_sessao_retorna_404(self):
        handler = Handler.__new__(Handler)
        handler.path = "/interno/rota"
        handler.token = Mock(return_value="")
        handler.server = SimpleNamespace(controle=Mock())
        handler.server.controle.sessao.return_value = None
        handler.responder = Mock()
        for caminho, status in (("/saas", 404), ("/saas/", 404), ("/app/", 303)):
            with self.subTest(caminho=caminho):
                handler.headers = {"X-MarkCloud-Caminho": caminho}
                handler.do_GET()
                self.assertEqual(handler.responder.call_args.args[0], status)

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

    def test_abrir_cliente_pela_matriz_autentica_apenas_a_conta_solicitada(self):
        handler = Handler.__new__(Handler)
        controle = Mock()
        controle.chave = b"c" * 32
        email = "pessoa@example.invalid"
        digest = email_id(controle.chave, email)
        outras = {"empresa": "Outra fictícia", "teste": False, "emails": [digest]}
        alvo = {"empresa": "Empresa fictícia", "teste": False, "emails": [digest]}
        controle.indice.return_value = {"outra-conta": outras, "conta-ficticia": alvo}
        handler.server = SimpleNamespace(controle=controle)
        handler.responder = Mock()
        handler.concluir = Mock()
        dados = {"email": email, "senha": "Ficticia123", "conta": "conta-ficticia"}
        with patch("servico.painel", return_value="sessao-ficticia") as painel:
            handler.login(dados, "192.0.2.7")
            painel.assert_called_once_with(alvo, "/api/login", "192.0.2.7", {"email": email, "senha": "Ficticia123"})
            handler.concluir.assert_called_once_with("conta-ficticia", "sessao-ficticia")
            painel.reset_mock()
            handler.concluir.reset_mock()
            for destino in ("conta-ausente", "Conta Invalida", "", None, []):
                with self.subTest(destino=destino):
                    handler.responder.reset_mock()
                    handler.login(dados | {"conta": destino}, "192.0.2.7")
                    handler.responder.assert_called_once_with(401, {"erro": "E-mail ou senha inválidos."})
            with patch.dict(alvo, {"emails": []}):
                handler.responder.reset_mock()
                handler.login(dados, "192.0.2.7")
                handler.responder.assert_called_once_with(401, {"erro": "E-mail ou senha inválidos."})
            with patch("servico.teste_aberto", return_value=False) as aberto:
                handler.responder.reset_mock()
                handler.login(dados, "192.0.2.7")
                aberto.assert_called_once_with("conta-ficticia", alvo)
                handler.responder.assert_called_once_with(401, {"erro": "E-mail ou senha inválidos."})
            painel.assert_not_called()
            handler.concluir.assert_not_called()

            handler.responder.reset_mock()
            controle.gravar.side_effect = ["escolha-outra", "escolha-alvo"]
            handler.login({"email": email, "senha": dados["senha"]}, "192.0.2.7")
            handler.responder.assert_called_once_with(200, {"contas": [
                {"nome": outras["empresa"], "opcao": "escolha-outra"},
                {"nome": alvo["empresa"], "opcao": "escolha-alvo"},
            ]})
            handler.concluir.assert_not_called()
