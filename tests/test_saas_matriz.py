import http.client
import importlib.util
import io
import json
import sys
import tempfile
import threading
import unittest
from email.message import Message
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import Mock, patch


RAIZ = Path(__file__).resolve().parents[1]


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, RAIZ / caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


matriz = carregar("saas_matriz", "painel/saas_matriz.py")
publicador = carregar("publicar_matriz", "saas/matriz/publicar.py")
regras = carregar("regras_matriz", "saas/cadastro/regras.py")
with patch.dict(sys.modules, {"publicar": publicador, "regras": regras}):
    operacoes = carregar("operacoes_matriz", "saas/matriz/operacoes.py")


class TestMatriz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.registro = self.raiz / "registro.tsv"
        self.registro.write_text(
            "slug\tempresa\temail\tplano\testado\n"
            "matriz\tOperador Exemplo\tadmin@example.invalid\tessencial\tativo\n"
            "web-cliente\tEmpresa Web\tweb@example.invalid\tteste\tativo\n"
            "outro-cliente\tEmpresa Manual\tmanual@example.invalid\tessencial\tsuspenso\n",
            encoding="utf-8",
        )
        self.catalogo = self.raiz / "clientes.json"
        self.config = self.raiz / "config.json"
        self.config.write_text(json.dumps({"matriz": "matriz", "dominio": "crm.example.invalid"}))
        self.comando = Mock()
        self.atualizar = Mock()
        self.teste_aberto = Mock(return_value=True)
        self.operacoes = operacoes.Operacoes(
            self.raiz, self.config, self.comando, lambda func, *args: func(*args),
            self.teste_aberto, self.atualizar,
        )

    def test_todas_as_origens_sem_dados_privados(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        self.assertEqual([cliente["slug"] for cliente in dados["clientes"]], ["outro-cliente", "web-cliente"])
        self.assertNotIn("@example.invalid", json.dumps(dados))

    def test_matriz_precisa_ser_conta_existente(self):
        with self.assertRaises(ValueError):
            publicador.catalogo(self.registro, "nao-existe", "crm.example.invalid")
        with self.assertRaises(ValueError):
            publicador.catalogo(self.registro, "matriz", "http://crm.example.invalid")

    def test_catalogo_so_para_dono_autenticado_da_matriz(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        self.catalogo.write_text(json.dumps(dados), encoding="utf-8")
        with patch.object(matriz, "CATALOGO", self.catalogo):
            self.assertEqual(matriz.resposta("matriz", False)[0], 404)
            self.assertEqual(matriz.resposta("web-cliente", True)[0], 404)
            status, corpo = matriz.resposta("matriz", True)
            self.assertEqual(status, 200)
            self.assertEqual(corpo["clientes"][1]["url"], "https://web-cliente.crm.example.invalid/")

    def test_docker_individual_tem_uma_matriz_sem_clientes(self):
        self.assertEqual(matriz.resposta("matriz", True, True), (200, {"clientes": []}))
        self.assertEqual(matriz.resposta("matriz", False, True)[0], 404)
        self.assertEqual(matriz.resposta("outro-cliente", True, True)[0], 404)

    def test_instalacao_sem_matriz_e_catalogo_invalido(self):
        with patch.object(matriz, "CATALOGO", self.catalogo):
            self.assertEqual(matriz.resposta("matriz", True)[0], 404)
            self.catalogo.write_text("arquivo inválido", encoding="utf-8")
            self.assertEqual(matriz.resposta("matriz", True)[0], 503)


    def test_login_unico_endereca_a_conta_no_dominio_central(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        dados["entrada_unica"] = True
        self.catalogo.write_text(json.dumps(dados), encoding="utf-8")
        with patch.object(matriz, "CATALOGO", self.catalogo):
            status, resposta = matriz.resposta("matriz", True)
        self.assertEqual(status, 200)
        self.assertEqual(resposta["clientes"][0]["url"], "https://crm.example.invalid/entrar/?conta=outro-cliente")

    def test_cria_essencial_e_atualiza_catalogo(self):
        status, resposta = self.operacoes.agir("matriz", {
            "acao": "criar", "slug": "empresa-nova", "empresa": "Empresa Exemplo",
            "email": "teste@example.invalid", "plano": "teste",
        })
        self.assertEqual(status, 201)
        self.assertNotIn("teste@example.invalid", json.dumps(resposta))
        self.comando.assert_called_once_with("novo", "empresa-nova", "--plano", "essencial", "--email",
                                             "teste@example.invalid", "--empresa", "Empresa Exemplo")
        self.atualizar.assert_called_once()

    def test_recusa_matriz_slug_invalido_duplicado_e_comando_extra(self):
        for id_matriz, dados, status in (
            ("outro-cliente", {"acao": "suspender", "slug": "web-cliente"}, 404),
            ("matriz", {"acao": "suspender", "slug": "matriz"}, 409),
            ("matriz", {"acao": "excluir", "slug": "web-cliente"}, 400),
            ("matriz", {"acao": "suspender", "slug": "../web-cliente"}, 400),
            ("matriz", {"acao": "criar", "slug": "web-cliente", "empresa": "Exemplo", "email": "teste@example.invalid"}, 409),
        ):
            with self.subTest(dados=dados, id_matriz=id_matriz):
                with self.assertRaises(regras.ErroCadastro) as erro:
                    self.operacoes.agir(id_matriz, dados)
                self.assertEqual(erro.exception.status, status)
        self.comando.assert_not_called()

    def test_suspende_e_reativa_comandos_sem_opcoes_de_cobranca(self):
        self.operacoes.agir("matriz", {"acao": "suspender", "slug": "web-cliente"})
        self.comando.assert_called_once_with("suspender", "web-cliente")
        self.comando.reset_mock()
        self.operacoes.agir("matriz", {"acao": "reativar", "slug": "outro-cliente"})
        self.comando.assert_called_once_with("reativar", "outro-cliente")
        self.comando.reset_mock()
        self.assertEqual(self.operacoes.agir("matriz", {"acao": "suspender", "slug": "outro-cliente"})[0], 200)
        self.comando.assert_not_called()

    def test_teste_vencido_nao_volta_por_operacao_manual(self):
        self.registro.write_text(self.registro.read_text(encoding="utf-8").replace("teste\tativo", "teste\tsuspenso"),
                                  encoding="utf-8")
        self.teste_aberto.return_value = False
        with self.assertRaises(regras.ErroCadastro) as erro:
            self.operacoes.agir("matriz", {"acao": "reativar", "slug": "web-cliente"})
        self.assertEqual(erro.exception.status, 409)
        self.teste_aberto.assert_called_once_with("web-cliente")
        self.comando.assert_not_called()

    def test_operacao_http_encaminha_apenas_dono_da_matriz(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        self.catalogo.write_text(json.dumps(dados), encoding="utf-8")
        caminho = Mock()
        caminho.is_socket.return_value = True
        corpo = json.dumps({"acao": "suspender", "slug": "web-cliente"}).encode()
        cabecalhos = Message()
        cabecalhos["Content-Type"] = "application/json"
        cabecalhos["Content-Length"] = str(len(corpo))
        servidor = HTTPServer(("127.0.0.1", 0), operacoes.Handler)

        def conexao_de_teste(_):
            return http.client.HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=4)

        servidor.operacoes = self.operacoes
        processo = threading.Thread(target=servidor.serve_forever, daemon=True)
        processo.start()
        try:
            with (patch.object(matriz, "CATALOGO", self.catalogo),
                  patch.object(matriz, "SOQUETE", caminho),
                  patch.object(matriz, "ConexaoPrivada", conexao_de_teste)):
                self.assertEqual(matriz.operacao("matriz", False, False, cabecalhos, io.BytesIO(corpo))[0], 404)
                self.assertEqual(matriz.operacao("outro-cliente", True, False, cabecalhos, io.BytesIO(corpo))[0], 404)
                self.comando.assert_not_called()
                self.assertEqual(matriz.operacao("matriz", True, False, cabecalhos, io.BytesIO(corpo))[0], 200)
                self.comando.assert_called_once_with("suspender", "web-cliente")
        finally:
            servidor.shutdown()
            servidor.server_close()
            processo.join()
