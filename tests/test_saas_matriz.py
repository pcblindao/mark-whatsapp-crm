import http.client
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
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
regras = carregar("regras_matriz", "saas/cadastro/regras.py")
dados_matriz = carregar("dados_matriz", "saas/matriz/dados_matriz.py")
with patch.dict(sys.modules, {"regras": regras}):
    cobranca_matriz = carregar("cobranca_matriz", "saas/matriz/cobranca_matriz.py")
with patch.dict(sys.modules, {"dados_matriz": dados_matriz, "regras": regras, "cobranca_matriz": cobranca_matriz}):
    publicador = carregar("publicar_matriz", "saas/matriz/publicar.py")
with patch.dict(sys.modules, {"publicar": publicador, "regras": regras, "dados_matriz": dados_matriz,
                              "cobranca_matriz": cobranca_matriz}):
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
        self.banco_cadastro = self.raiz / "cadastro.sqlite3"
        self.cobranca_conf = self.raiz / "cobranca.conf"
        self.operacoes = operacoes.Operacoes(
            self.raiz, self.config, self.comando, lambda func, *args: func(*args),
            self.teste_aberto, self.atualizar, banco_cadastro=self.banco_cadastro, cobranca_conf=self.cobranca_conf,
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
            ("matriz", {"acao": "excluir", "slug": "web-cliente", "confirmar": "incorreto"}, 400),
            ("matriz", {"acao": "suspender", "slug": "../web-cliente"}, 400),
            ("matriz", {"acao": "criar", "slug": "web-cliente", "empresa": "Exemplo", "email": "teste@example.invalid"}, 409),
        ):
            with self.subTest(dados=dados, id_matriz=id_matriz):
                with self.assertRaises(regras.ErroCadastro) as erro:
                    self.operacoes.agir(id_matriz, dados)
                self.assertEqual(erro.exception.status, status)
        self.comando.assert_not_called()

    def test_detalhe_mostra_dados_e_historico_apenas_da_conta(self):
        with closing(sqlite3.connect(self.banco_cadastro)) as db:
            db.executescript("""
                CREATE TABLE cadastros (
                    slug TEXT, nome TEXT, whatsapp_contato TEXT, trial_expira_em INTEGER,
                    verificado_em INTEGER
                );
                INSERT INTO cadastros VALUES ('web-cliente','Contato Fictício','5511900000000',2000000200,2000000000);
            """)
        logs = self.raiz / "logs"
        logs.mkdir()
        (logs / "markctl.log").write_text(
            "2033-05-18T00:00:00+00:00 novo web-cliente plano=teste\n"
            "2033-05-18T01:00:00+00:00 suspender outro-cliente\n",
            encoding="utf-8",
        )
        status, ficha = self.operacoes.agir("matriz", {"acao": "detalhar", "slug": "web-cliente"})
        self.assertEqual(status, 200)
        self.assertEqual(ficha["email"], "web@example.invalid")
        self.assertEqual(ficha["contato"], "Contato Fictício")
        self.assertEqual(ficha["whatsapp"], "5511900000000")
        self.assertEqual(ficha["teste_ate"], 2000000200)
        self.assertEqual([item["evento"] for item in ficha["eventos"]], ["E-mail confirmado", "Conta criada"])
        self.assertFalse(ficha["pode_excluir"])
        self.assertFalse(ficha["pode_alterar_plano"])
        self.comando.assert_not_called()

    def test_plano_e_exclusao_manual_exigem_limites_e_confirmacao(self):
        self.config.write_text(json.dumps({
            "matriz": "matriz", "dominio": "crm.example.invalid", "alterar_plano": True,
        }))
        plano = {"acao": "alterar-plano", "slug": "outro-cliente", "plano": "essencial",
                 "numeros": 2, "armazenamento_extra": 1}
        for dados in (plano | {"numeros": True}, plano | {"slug": "web-cliente"},
                      {"acao": "excluir", "slug": "outro-cliente", "confirmar": "outra-conta"}):
            with self.assertRaises(regras.ErroCadastro):
                self.operacoes.agir("matriz", dados)
        self.comando.assert_not_called()
        self.operacoes.agir("matriz", plano)
        self.comando.assert_called_once_with("alterar-plano", "outro-cliente", "--plano", "essencial",
                                             "--numeros", "2", "--armazenamento-extra", "1")
        self.comando.reset_mock()
        self.operacoes.agir("matriz", {"acao": "excluir", "slug": "outro-cliente", "confirmar": "outro-cliente"})
        self.comando.assert_called_once_with("excluir", "outro-cliente", "--confirmar", "outro-cliente")

    def test_catalogo_classifica_pelo_prazo_e_preserva_receita_em_centavos(self):
        with closing(sqlite3.connect(self.banco_cadastro)) as db:
            db.executescript("""
                CREATE TABLE cadastros (slug TEXT, estado TEXT, trial_expira_em INTEGER, exclusao_prevista_em INTEGER);
                INSERT INTO cadastros VALUES ('web-cliente', 'teste', 2000000100, NULL);
            """)
        self.registro.write_text(
            "slug\tempresa\tplano\testado\tmensal\n"
            "matriz\tMatriz\tessencial\tativo\t97.00\n"
            "web-cliente\tConta Teste\tteste\tativo\t0.00\n"
            "ativo-ficticio\tConta Ativa\tessencial\tativo\t173.90\n", encoding="utf-8",
        )
        with patch.object(publicador, "hora_atual", return_value=2000000000):
            dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid", self.banco_cadastro)
        por_slug = {cliente["slug"]: cliente for cliente in dados["clientes"]}
        self.assertEqual(por_slug["web-cliente"]["situacao"], "teste")
        self.assertEqual(por_slug["ativo-ficticio"]["mensal_centavos"], 17390)
        self.assertEqual(dados_matriz.estado_cliente(por_slug["web-cliente"],
                         {"estado": "bloqueado", "exclusao_prevista_em": 100}, 100), "a_excluir")

    def test_catalogo_inclui_situacao_da_cobranca_sem_copiar_dados_financeiros(self):
        banco = self.raiz / "cobranca.sqlite3"
        with closing(sqlite3.connect(banco)) as db:
            db.executescript("""
                CREATE TABLE assinaturas (slug TEXT, fase TEXT, bloqueios TEXT);
                CREATE TABLE cancelamentos (slug TEXT, concluido INTEGER);
                INSERT INTO assinaturas VALUES ('web-cliente', 'suspenso', '["fatura-ficticia"]');
                INSERT INTO cancelamentos VALUES ('outro-cliente', 1);
            """)
        catalogo = publicador.catalogo(self.registro, "matriz", "crm.example.invalid", banco_cobranca=banco)
        self.assertEqual([item["situacao"] for item in catalogo["clientes"]], ["cancelado", "inadimplente"])
        self.assertNotIn("fatura-ficticia", json.dumps(catalogo))

    def test_suspende_e_reativa_comandos_sem_opcoes_de_cobranca(self):
        self.operacoes.agir("matriz", {"acao": "suspender", "slug": "web-cliente"})
        self.comando.assert_called_once_with("suspender", "web-cliente")
        self.comando.reset_mock()
        self.operacoes.agir("matriz", {"acao": "reativar", "slug": "outro-cliente"})
        self.comando.assert_called_once_with("reativar", "outro-cliente")
        self.comando.reset_mock()
        self.assertEqual(self.operacoes.agir("matriz", {"acao": "suspender", "slug": "outro-cliente"})[0], 200)
        self.comando.assert_not_called()

    def test_gestao_de_cobranca_exige_confirmacao_antes_de_mexer_no_cliente(self):
        self.config.write_text(json.dumps({
            "matriz": "matriz", "dominio": "crm.example.invalid", "alterar_plano": True,
        }))
        gestao = Mock()
        self.operacoes.gestao = lambda _: gestao
        gestao.status.return_value = {"estado": "ativa", "pagamento_confirmado": True,
                                      "vencimentos": [{"data": "2033-05-18"}],
                                      "proximo_vencimento": "2033-06-18", "simulacao": False}
        status, ficha = self.operacoes.agir("matriz", {"acao": "detalhar", "slug": "outro-cliente"})
        self.assertEqual(status, 200)
        self.assertTrue(ficha["pode_alterar_plano"])
        self.assertTrue(ficha["pode_excluir"])
        self.assertEqual(ficha["cobranca"]["vencimentos"], ["2033-05-18", "2033-06-18"])
        assinatura = {"plano": "essencial", "numeros": 2, "armazenamento_extra": 1}
        alterar = {"acao": "alterar-plano", "slug": "outro-cliente", **assinatura}
        gestao.alterar.return_value = {"simulacao": False, "aplicacao": "proximas_faturas_a_gerar",
                                       "assinatura": assinatura | {"numeros": 3}}
        with self.assertRaises(regras.ErroCadastro):
            self.operacoes.agir("matriz", alterar)
        self.comando.assert_not_called()
        gestao.alterar.return_value["assinatura"] = assinatura
        self.assertEqual(self.operacoes.agir("matriz", alterar)[0], 200)
        self.comando.assert_called_once_with("alterar-plano", "outro-cliente", "--plano", "essencial",
                                             "--numeros", "2", "--armazenamento-extra", "1")
        self.comando.reset_mock()
        excluir = {"acao": "excluir", "slug": "outro-cliente", "confirmar": "outro-cliente"}
        gestao.cancelar.return_value = {"estado": "cancelamento_pendente", "repetir_a_partir_de": 2_000_000_000}
        status, retorno = self.operacoes.agir("matriz", excluir)
        self.assertEqual(status, 202)
        self.assertEqual(retorno["repetir_a_partir_de"], 2_000_000_000)
        gestao.cancelar.return_value = {"estado": "cancelada", "exclusao_autorizada": True, "simulacao": True}
        with self.assertRaises(regras.ErroCadastro):
            self.operacoes.agir("matriz", excluir)
        self.comando.assert_not_called()
        gestao.cancelar.return_value["simulacao"] = False
        self.assertEqual(self.operacoes.agir("matriz", excluir)[0], 200)
        self.comando.assert_called_once_with("excluir", "outro-cliente", "--confirmar", "outro-cliente")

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
