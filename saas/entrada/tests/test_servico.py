import json
import socketserver
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from indexar import contas, email_id
with patch.object(socketserver, "UnixStreamServer", getattr(socketserver, "UnixStreamServer", socketserver.TCPServer),
                  create=True):
    from servico import COOKIE, DIA, ESCOLHA, SESSAO, SESSAO_MAXIMA, Controle, Handler, Sessao, teste_aberto


class EntradaCadastroTest(unittest.TestCase):
    def test_indice_distingue_gratis_de_teste_legado(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        chave = raiz / "entrada.key"
        chave.write_text("ab" * 32)
        registro = raiz / "registro.tsv"
        registro.write_text("slug\tplano\testado\tempresa\n"
                            "loja-gratis\tgratis\tativo\tLoja Grátis\n"
                            "loja-teste\tessencial\tativo\tLoja Teste\n"
                            "loja-essencial\tessencial\tativo\tLoja Essencial\n", encoding="utf-8")
        pedidos = raiz / "pedidos-cadastro"
        pedidos.mkdir()
        for slug in ("loja-gratis", "loja-teste", "loja-essencial"):
            tenant = raiz / "tenants" / slug
            tenant.mkdir(parents=True)
            (tenant / "tenant.env").write_text("CRM_DOMAIN=crm.markcloud.com.br\n", encoding="utf-8")
            (pedidos / slug).touch()
        (raiz / "tenants/loja-essencial/assinatura-ativa").touch()
        with patch("indexar.APP", raiz), patch("indexar.CHAVE", chave), \
                patch("indexar.destino", return_value="192.0.2.2"):
            indice = contas()
        self.assertEqual({slug: (row["teste"], row["cadastro_gratis"]) for slug, row in indice.items()}, {
            "loja-gratis": (False, True), "loja-teste": (True, False), "loja-essencial": (False, False),
        })
        with patch("servico.UnixHTTP") as http:
            self.assertTrue(teste_aberto("loja-gratis", indice["loja-gratis"]))
            http.assert_not_called()

    def test_gratis_aceita_concessao_de_entrada_do_cadastro(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        indice = raiz / "contas.json"
        slug, pedido = "loja-gratis", "a" * 64
        indice.write_text(json.dumps({slug: {"teste": False, "cadastro_gratis": True}}), encoding="utf-8")
        controle = Controle(b"chave-da-sessao", b"chave-ficticia", arquivo=indice, db=raiz / "sessoes.sqlite3")
        (raiz / f"{slug}.json").write_text(json.dumps({
            "pedido": pedido, "expira": int(time.time()) + 120, "nativa": "sessao-ficticia",
        }), encoding="utf-8")
        handler = Handler.__new__(Handler)
        handler.server = SimpleNamespace(controle=controle)
        handler.headers = {"X-MarkCloud-Cadastro": "chave-ficticia"}
        handler.dados = Mock(return_value={"slug": slug, "pedido": pedido})
        handler.responder = Mock()
        with patch("servico.CONCESSOES", raiz), patch("servico.painel_pronto", return_value=True):
            handler.entrada_cadastro()
            self.assertEqual(handler.responder.call_args.args[:2], (200, {"url": "/app/"}))
            handler.entrada_cadastro()
            handler.responder.assert_called_with(410)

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
        controle.sessao.return_value = Sessao("loja-ficticia", "sessao-nativa-ficticia", "", 0, 0)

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
        handler.server.controle.sessao.return_value = Sessao("exemplo", "nativa", "", 0, 0)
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


class SessaoPersistenteTest(unittest.TestCase):
    inicio = 1_800_000_000
    slug = "empresa-ficticia"

    def setUp(self):
        temporario = tempfile.TemporaryDirectory()
        self.addCleanup(temporario.cleanup)
        raiz = Path(temporario.name)
        indice = raiz / "contas.json"
        self.conta = {"host": "crm.example.invalid", "teste": False}
        self.escrever_indice = lambda contas: indice.write_text(json.dumps(contas), encoding="utf-8")
        self.escrever_indice({self.slug: self.conta})
        self.controle = Controle(b"chave-exclusiva-do-teste", arquivo=indice, db=raiz / "sessoes.sqlite3")
        relogio = patch("servico.time.time", return_value=self.inicio)
        self.relogio = relogio.start()
        self.addCleanup(relogio.stop)
        self.token = self.controle.gravar(self.slug, "nativa-ficticia")

    def aba(self, caminho, token=None):
        handler = Handler.__new__(Handler)
        handler.path = caminho
        handler.headers = {"Cookie": f"{COOKIE}={self.token if token is None else token}",
                           "X-MarkCloud-Caminho": "/app/"}
        handler.server = SimpleNamespace(controle=self.controle)
        handler.responder = Mock()
        return handler

    def validade(self):
        return self.controle.sessao(self.token, "sessao").expira

    def test_nova_aba_confirma_sessao_apos_12_horas_sem_expor_dados(self):
        self.relogio.return_value += 13 * 3600
        with patch("servico.status_sessao_painel", return_value=200) as painel:
            aba = self.aba("/api/entrada/sessao")
            aba.do_GET()
        painel.assert_called_once_with(self.conta, "nativa-ficticia")
        aba.responder.assert_called_once_with(204)
        self.assertEqual(self.validade(), self.inicio + SESSAO)

    def test_painel_renova_no_maximo_uma_vez_por_dia(self):
        aba = self.aba("/interno/rota")
        self.relogio.return_value += DIA
        aba.do_GET()
        self.assertEqual(aba.responder.call_args.args, (204,))
        self.assertEqual(self.validade(), self.inicio + DIA + SESSAO)
        self.relogio.return_value += DIA - 1
        aba.do_GET()
        self.assertEqual(self.validade(), self.inicio + DIA + SESSAO)
        self.relogio.return_value += 1
        aba.do_GET()
        self.assertEqual(self.validade(), self.inicio + 2 * DIA + SESSAO)

    def test_expira_apos_30_dias_sem_uso_desde_a_renovacao(self):
        self.relogio.return_value += 10 * DIA
        self.aba("/interno/rota").do_GET()
        self.relogio.return_value += SESSAO - 1
        self.assertIsNotNone(self.controle.sessao(self.token, "sessao"))
        self.relogio.return_value += 1
        aba = self.aba("/interno/rota")
        aba.do_GET()
        aba.responder.assert_called_once_with(303, headers={"Location": "/entrar/"})
        self.assertIsNone(self.controle.sessao(self.token, "sessao"))

    def test_teto_de_400_dias_mesmo_com_uso_continuo(self):
        for dias in range(20, 400, 20):
            self.relogio.return_value = self.inicio + dias * DIA
            self.aba("/interno/rota").do_GET()
        self.assertEqual(self.validade(), self.inicio + SESSAO_MAXIMA)
        self.relogio.return_value = self.inicio + SESSAO_MAXIMA
        self.assertIsNone(self.controle.sessao(self.token, "sessao"))

    def test_logout_em_uma_aba_revoga_o_acesso_das_outras(self):
        outra = self.aba("/api/entrada/sessao")
        self.assertIn(f"Max-Age={SESSAO_MAXIMA}", Handler.cookie(self.token, SESSAO_MAXIMA))
        with patch("servico.painel") as painel:
            aba = self.aba("/api/sair")
            aba.sair("192.0.2.2")
        painel.assert_called_once_with(self.conta, "/api/sair", "192.0.2.2", {}, "nativa-ficticia")
        self.assertIn("Max-Age=0", aba.responder.call_args.args[2]["Set-Cookie"])
        with patch("servico.status_sessao_painel") as consulta:
            outra.do_GET()
        consulta.assert_not_called()
        outra.responder.assert_called_once_with(401)

    def test_conta_bloqueada_ou_suspensa_e_teste_expirado_nao_renovam(self):
        self.relogio.return_value += DIA
        for contas, acesso, esperado in (
            ({self.slug: {"bloqueado": True}}, False, "/entrar/?aviso=bloqueio"),
            ({}, False, "/entrar/"),
            ({self.slug: self.conta | {"teste": True}}, False, "/entrar/"),
        ):
            with self.subTest(contas=contas):
                self.escrever_indice(contas)
                with patch("servico.teste_aberto", return_value=acesso), patch("servico.status_sessao_painel") as painel:
                    rota = self.aba("/interno/rota")
                    rota.do_GET()
                    rota.responder.assert_called_once_with(303, headers={"Location": esperado})
                    consulta = self.aba("/api/entrada/sessao")
                    consulta.do_GET()
                    consulta.responder.assert_called_once_with(401)
                painel.assert_not_called()
                self.assertEqual(self.validade(), self.inicio + SESSAO)

    def test_sessao_nativa_revogada_encerra_central_e_evita_loop(self):
        with patch("servico.status_sessao_painel", return_value=401) as painel:
            primeira = self.aba("/api/entrada/sessao")
            primeira.do_GET()
            primeira.responder.assert_called_once_with(401)
            rota = self.aba("/interno/rota")
            rota.do_GET()
            rota.responder.assert_called_once_with(303, headers={"Location": "/entrar/"})
            segunda = self.aba("/api/entrada/sessao")
            segunda.do_GET()
            segunda.responder.assert_called_once_with(401)
        painel.assert_called_once()

    def test_indisponibilidade_do_painel_preserva_a_sessao(self):
        self.relogio.return_value += DIA
        with patch("servico.status_sessao_painel", side_effect=[503, TimeoutError]):
            for _ in range(2):
                aba = self.aba("/api/entrada/sessao")
                aba.do_GET()
                self.assertEqual(aba.responder.call_args.args[0], 503)
        self.assertEqual(self.validade(), self.inicio + SESSAO)

    def test_token_adulterado_ou_de_outro_tipo_nao_autoriza(self):
        token = self.token
        alterado = token[:-1] + ("0" if token[-1] != "0" else "1")
        escolha = self.controle.gravar(self.slug, "nativa-ficticia", tipo="escolha")
        for invalido in ("", alterado, escolha):
            with patch("servico.status_sessao_painel") as painel:
                aba = self.aba("/api/entrada/sessao", token=invalido)
                aba.do_GET()
            painel.assert_not_called()
            aba.responder.assert_called_once_with(401)

    def test_sessao_antiga_respeita_o_prazo_original(self):
        nonce = "x" * 43
        limite = self.inicio + 12 * 3600
        conteudo = f"sessao.{self.slug}.{nonce}.{limite}"
        self.token = f"{conteudo}.{self.controle.assinar(conteudo)}"
        with self.controle.transacao() as sql:
            sql.execute("INSERT INTO sessoes VALUES (?, ?, ?, 'sessao', ?)",
                        (nonce, self.slug, "nativa-ficticia", limite))
        self.relogio.return_value = limite - 1
        self.aba("/interno/rota").do_GET()
        self.assertEqual(self.validade(), limite)
        self.relogio.return_value = limite
        self.assertIsNone(self.controle.sessao(self.token, "sessao"))

    def test_escolha_continua_com_120_segundos_e_consumo_unico_em_paralelo(self):
        token = self.controle.gravar(self.slug, "nativa-ficticia", tipo="escolha")
        self.relogio.return_value += ESCOLHA - 1
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: self.controle.sessao(token, "escolha", consumir=True), range(2)))
        self.assertEqual(sum(sessao is not None for sessao in resultados), 1)
        outro = self.controle.gravar(self.slug, "nativa-ficticia", tipo="escolha")
        self.relogio.return_value += ESCOLHA
        self.assertIsNone(self.controle.sessao(outro, "escolha", consumir=True))
