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
from datetime import datetime, timezone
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


with patch.dict(sys.modules, {"saas_metricas": carregar("saas_metricas", "painel/saas_metricas.py")}):
    matriz = carregar("saas_matriz", "painel/saas_matriz.py")
regras = carregar("regras_matriz", "saas/cadastro/regras.py")
dados_matriz = carregar("dados_matriz", "saas/matriz/dados_matriz.py")
sonda = carregar("sonda_matriz", "saas/matriz/sonda.py")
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

    def test_cliente_provisionado_pelo_cadastro_entra_na_matriz_com_expiracao(self):
        instante = 2000000000
        with closing(sqlite3.connect(self.banco_cadastro)) as db:
            db.executescript("""
                CREATE TABLE cadastros (slug TEXT, estado TEXT, trial_expira_em INTEGER, exclusao_prevista_em INTEGER);
                INSERT INTO cadastros VALUES ('cadastro-novo', 'teste', 2000086400, NULL);
            """)
        with patch.object(publicador, "hora_atual", return_value=instante):
            argumentos = (self.registro, "matriz", "crm.example.invalid", self.banco_cadastro)
            self.assertNotIn("cadastro-novo", {c["slug"] for c in publicador.catalogo(*argumentos)["clientes"]})
            with self.registro.open("a", encoding="utf-8") as arquivo:
                arquivo.write("cadastro-novo\tCadastro Fictício\tcontato@example.invalid\tteste\tativo\n")
            atual = publicador.catalogo(*argumentos)
        conta = next(c for c in atual["clientes"] if c["slug"] == "cadastro-novo")
        self.assertEqual((conta["situacao"], conta["fim_teste"]), ("teste", instante + 86400))
        self.assertNotIn("contato@example.invalid", json.dumps(atual))

    def test_resumo_precifica_catalogo_e_separa_inadimplente_do_suspenso(self):
        modelos = self.raiz / "templates"
        modelos.mkdir()
        (modelos / "planos.json").write_bytes((RAIZ / "saas" / "planos.json").read_bytes())
        self.registro.write_text(
            "slug\tempresa\tplano\testado\tnumeros\tarmaz_extra_10gb\tcriado_em\n"
            "matriz\tMatriz\tessencial\tativo\t1\t0\t2026-12-01T12:00:00+00:00\n"
            "pago-exemplo\tPago Demo\tessencial\tativo\t3\t2\t2026-12-02T12:00:00+00:00\n"
            "mora-exemplo\tAtraso Demo\tessencial\tsuspenso\t1\t0\t2026-12-03T12:00:00+00:00\n"
            "fechada-exemplo\tFechado Demo\tessencial\tsuspenso\t1\t0\t2026-12-04T12:00:00+00:00\n"
            "parada-exemplo\tInativo Demo\tessencial\tsuspenso\t1\t0\t2026-12-05T12:00:00+00:00\n",
            encoding="utf-8",
        )
        medicoes = {
            "pago-exemplo": {"criado_em": "2026-12-02T12:00:00+00:00", "disco_usado_bytes": 8000,
                             "mensagens_por_dia": [{"total": 1}] * 30},
            "mora-exemplo": {"criado_em": "2026-12-03T12:00:00+00:00", "cobranca_estado": "inadimplente"},
            "fechada-exemplo": {"criado_em": "2026-12-04T12:00:00+00:00", "cobranca_estado": "cancelada"},
            "parada-exemplo": {"criado_em": "2025-12-05T12:00:00+00:00", "usuarios": 99},
        }
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid", self.banco_cadastro,
                                    medicoes=medicoes)
        contas = {conta["slug"]: conta for conta in dados["clientes"]}
        self.assertEqual(dados["resumo"], {"ativos": 1, "testes": 0, "inadimplentes": 1, "cancelados": 1,
                                          "receita_centavos": 25080, "disco_usado_bytes": 8000, "discos_medidos": 1})
        paga = contas["pago-exemplo"]
        self.assertEqual((paga["mensagens_7d"], paga["mensagens_30d"], paga["disco_limite_bytes"]),
                         (7, 30, 25 * 1024**3))
        self.assertNotIn("usuarios", contas["parada-exemplo"])

    def test_catalogo_servidor_sem_dados_fora_da_matriz_ou_do_contrato(self):
        caminho = self.raiz / "servidor.json"
        caminho.write_text(json.dumps({
            "coletado_em": 1796986800, "cpu_percentual": 83.5,
            "rede": {"enviados_bytes": 1024, "ip": "dado-ficticio"},
            "backups": {"clientes": {"outro-cliente": {"externo_em": 55, "caminho": "dado-ficticio"}}},
            "clientes": {"outro-cliente": {"ram_bytes": 99, "disco_diario": [
                {"data":"2026-12-11","usado_bytes":0,"interno":"dado-ficticio"},
                {"data":"invalida","usado_bytes":99}]}, "conta-alheia": {"ram_bytes": 123}},
            "historico": {"24h": [{"em": 70, "cpu_percentual": 30, "mensagem": "dado-ficticio"}]},
        }), encoding="utf-8")
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid", self.banco_cadastro)
        self.catalogo.write_text(json.dumps(dados), encoding="utf-8")
        with patch.object(matriz, "CATALOGO", self.catalogo), patch.object(matriz, "SERVIDOR", caminho):
            self.assertFalse(matriz.autoriza_pagina("web-cliente", True, False))
            self.assertFalse(matriz.autoriza_pagina("matriz", False, False))
            self.assertTrue(matriz.autoriza_pagina("matriz", True, False))
            self.assertEqual(matriz.resposta("outro-cliente", True)[0], 404)
            servidor = matriz.resposta("matriz", True)[1]["servidor"]
        self.assertEqual(servidor["clientes"]["outro-cliente"]["ram_bytes"], 99)
        self.assertEqual(servidor["backups"]["clientes"]["outro-cliente"]["externo_em"], 55)
        self.assertEqual(servidor["clientes"]["outro-cliente"]["disco_diario"],
                         [{"data":"2026-12-11","usado_bytes":0}])
        publico = json.dumps(servidor)
        self.assertNotIn("dado-ficticio", publico)
        self.assertNotIn("conta-alheia", publico)

    def test_ranking_por_crescimento_independe_do_volume_atual(self):
        def recurso(dias):
            return {"disco_bytes": dias[-1][1], "disco_diario": [
                {"data": dia, "usado_bytes": uso} for dia, uso in dias]}
        clientes = {
            "maior-volume": recurso([("2026-11-01", 0), ("2026-11-12", 900), ("2026-12-11", 910)]),
            "maior-crescimento": recurso([("2026-12-05", 20), ("2026-12-11", 100)]),
            "estavel": recurso([("2026-12-07", 60), ("2026-12-11", 60)]),
            "reducao": recurso([("2026-12-07", 70), ("2026-12-11", 40)]),
            "um-dia": recurso([("2026-12-11", 999)]),
        }
        arquivo = self.raiz / "servidor.json"
        arquivo.write_text(json.dumps({"coletado_em": 1796986800, "clientes": clientes}), encoding="utf-8")
        resumo = matriz.servidor(arquivo, {*clientes, "sem-medicao"})
        self.assertEqual(resumo["ranking_crescimento_disco"], [
            "maior-crescimento", "maior-volume", "estavel", "reducao", "sem-medicao", "um-dia"])
        self.assertEqual([resumo["clientes"][slug]["variacao_disco_bytes"] for slug in clientes],
                         [10, 80, 0, -30, None])

    def test_disco_diario_guarda_ultima_medicao_valida_dos_30_dias(self):
        with patch.dict(sys.modules, {"publicar": publicador}):
            coleta = carregar("coleta_disco", "saas/matriz/metricas.py")
        hoje = datetime(2026, 12, 11).date()
        anterior = {"loja": [{"data": "2026-11-11", "usado_bytes": 1},
                             {"data": "2026-11-12", "usado_bytes": 2}],
                    "removido": []}
        def medir(valor, historico):
            return coleta.atualizar_disco_diario(historico, {"loja": {"disco_bytes": valor}}, hoje)
        diario = medir(10, anterior)
        self.assertEqual(medir(None, diario), diario)
        self.assertEqual(medir(0, diario), {"loja": [{"data": "2026-11-12", "usado_bytes": 2},
                                                     {"data": "2026-12-11", "usado_bytes": 0}]})

    def test_sonda_soma_mensagens_e_contatos_sem_misturar_instancias(self):
        hoje = datetime(2026, 12, 10, 18, tzinfo=timezone.utc)
        lojas = [self.raiz / nome for nome in ("instancia-demo", "instancia-alheia")]
        for pasta in lojas:
            pasta.mkdir()
            with closing(sqlite3.connect(pasta / "messages.db")) as db:
                db.executescript("""
                    CREATE TABLE messages (timestamp TEXT, chat_jid TEXT, content TEXT);
                    INSERT INTO messages VALUES
                        ('2026-12-10 02:59:00+00:00', '123456@s.whatsapp.net', 'mensagem-ficticia'),
                        ('2026-12-10 03:00:00+00:00', 'grupo@g.us', 'mensagem-ficticia'),
                        ('2026-12-10 03:01:00+00:00', 'status@broadcast', 'evento-ficticio');
                """)
            with closing(sqlite3.connect(pasta / "whatsapp.db")) as db:
                db.executescript("""
                    CREATE TABLE whatsmeow_contacts(their_jid TEXT);
                    INSERT INTO whatsmeow_contacts VALUES ('123456@s.whatsapp.net'), ('123456:1@s.whatsapp.net');
                """)
        serie, contatos = sonda.atividade([lojas[0]], hoje)
        self.assertEqual((serie[-2]["total"], serie[-1]["total"], contatos), (1, 1, 1))
        self.assertEqual(sum(dia["total"] for dia in serie), 2)
        self.assertNotIn("mensagem-ficticia", json.dumps(serie))
        self.assertEqual(sonda.atividade([self.raiz / "sem-banco"], hoje), (None, None))

    def test_backup_de_publicacao_nao_substitui_diario_e_limite_de_vagas(self):
        with patch.dict(sys.modules, {"publicar": publicador}):
            coleta = carregar("coleta_servidor", "saas/matriz/metricas.py")
        with patch.object(coleta, "APP", self.raiz):
            pasta = self.raiz / "backups" / "exemplo" / "deploy"
            pasta.mkdir(parents=True)
            (pasta / "exemplo-20261211.tar.zst").touch()
            copia = coleta.estado_backups(["exemplo"])["clientes"]["exemplo"]
            self.assertIsNone(copia["ultimo_em"])
            self.assertGreater(copia["publicacao_em"], 0)
        with patch.object(Path, "read_text", return_value="MAX_TENANTS=2"):
            cap = coleta.capacidade({"um":"ativo", "dois":"ativo"}, {"livre_bytes":3*coleta.GIB},
                                    coleta.bytes_uso(100,70),20)
        self.assertEqual((cap["clientes_restantes"],cap["ocupacao_percentual"]), (0,100))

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

    def test_matriz_protegida_e_transicoes_administrativas(self):
        for slug in ("matriz", "marcos"):
            for acao in ("editar", "pausar", "bloquear", "reativar", "excluir"):
                with self.subTest(slug=slug, acao=acao), self.assertRaises(regras.ErroCadastro):
                    self.operacoes.agir("matriz", {"slug": slug, "acao": acao, "confirmar": slug})
        for acao, motivo in (("pausar", "pausa"), ("bloquear", "bloqueio")):
            with self.assertRaises(regras.ErroCadastro):
                self.operacoes.agir("matriz", {"slug": "outro-cliente", "acao": acao})
            self.operacoes.agir("matriz", {"slug": "web-cliente", "acao": acao})
            self.comando.assert_called_with("suspender", "web-cliente", "--motivo", motivo)
        registro = {"estado": "suspenso", "plano": "essencial", "pausado": True}
        self.assertEqual(dados_matriz.estado_cliente(registro, {}, 0), "pausado")
        self.assertEqual(dados_matriz.estado_cliente(registro, {}, 0, "inadimplente"), "inadimplente")

    def test_exclusao_por_nome_valida_cliente_e_repassa_codigo(self):
        self.operacoes.agir("matriz", {"acao": "excluir", "slug": "outro-cliente", "confirmar": "Empresa Manual"})
        self.comando.assert_called_once_with("excluir", "outro-cliente", "--confirmar", "outro-cliente")

    def test_manutencao_confirmada_apenas_com_versao_publicada(self):
        releases = self.raiz / "releases"
        releases.mkdir()
        (releases / "atual").write_text("git-demo")
        base = {"slug": "web-cliente", "confirmar": "web-cliente"}
        for erro in (base | {"acao": "backup", "confirmar": ""},
                     base | {"acao": "atualizar", "versao": "outra"},
                     {"acao": "atualizar", "slug": "outro-cliente", "confirmar": "outro-cliente", "versao": "git-demo"}):
            with self.assertRaises(regras.ErroCadastro):
                self.operacoes.agir("matriz", erro)
        self.comando.assert_not_called()
        self.operacoes.agir("matriz", base | {"acao": "backup"})
        self.comando.assert_called_once_with("backup", "web-cliente")
        self.operacoes.agir("matriz", base | {"acao": "atualizar", "versao": "git-demo"})
        self.comando.assert_called_with("atualizar", "git-demo", "web-cliente", "--somente-ativo")

    def test_edicao_preserva_registro_e_valida_vencimento(self):
        dados = {"acao": "editar", "slug": "outro-cliente", "empresa": "Empresa Fictícia",
                 "email": "contato@example.invalid", "responsavel": "Responsável fictício", "vencimento_manual": "2027-01-16"}
        self.operacoes.agir("matriz", dados)
        _, ficha = self.operacoes.agir("matriz", {"slug": dados["slug"], "acao": "detalhar"})
        for campo in ("empresa", "email", "vencimento_manual"):
            self.assertEqual(ficha[campo], dados[campo])
        self.assertEqual(ficha["contato"], dados["responsavel"])
        anterior = self.registro.read_bytes()
        for alteracao in ({"responsavel": "linha\ninválida"}, {"email": "inválido"}, {"vencimento_manual": "2027-02-30"}, {"slug": "web-cliente"}):
            with self.assertRaises(regras.ErroCadastro):
                self.operacoes.agir("matriz", dados | alteracao)
            self.assertEqual(anterior, self.registro.read_bytes())

    def test_falha_backup_impede_exportacao_e_remocao(self):
        import shutil
        import subprocess
        bash = shutil.which("bash")
        if sys.platform == "win32" and shutil.which("git"):
            git_bash = Path(shutil.which("git")).parents[1] / "bin/bash.exe"
            if git_bash.exists():
                bash = str(git_bash)
        if not bash:
            self.skipTest("Bash indisponível")
        fonte = (RAIZ / "saas/bin/markctl").read_text(encoding="utf-8")
        funcao = fonte[fonte.index("cmd_excluir()"):fonte.index("excluir_teste()")]
        # Somente a função isolada, com comandos simulados. Parar antes de tocar em arquivos.
        script = """set -e
TENANTS=/inexistente
exigir() { :; }
estado() { echo suspenso; }
die() { exit 72; }
cmd_backup() { echo backup; return 1; }
cmd_exportar() { echo exportou >&2; exit 73; }
""" + funcao + "\ncmd_excluir exemplo --confirmar exemplo\n"
        resultado = subprocess.run([bash, "-s"], input=script.encode(), capture_output=True)
        self.assertEqual(resultado.returncode, 72)
        self.assertEqual(resultado.stdout.strip(), b"backup")
        self.assertFalse(resultado.stderr)

    def test_exportar_dados_so_de_conta_suspensa_e_confirmada(self):
        dados = {"acao": "exportar", "slug": "outro-cliente", "confirmar": "outro-cliente"}
        with self.assertRaises(regras.ErroCadastro):
            self.operacoes.agir("matriz", dados | {"confirmar": ""})
        with self.assertRaises(regras.ErroCadastro):
            self.operacoes.agir("matriz", dados | {"slug": "web-cliente", "confirmar": "web-cliente"})
        self.comando.assert_not_called()
        self.assertEqual(self.operacoes.agir("matriz", dados)[0], 200)
        self.comando.assert_called_once_with("exportar", "outro-cliente")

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
        campos = ("segmento", "segmento_outro", "cargo")
        self.assertEqual(tuple(ficha[campo] for campo in campos), (None, None, None))
        self.assertEqual(ficha["teste_ate"], 2000000200)
        self.assertEqual([item["evento"] for item in ficha["eventos"]], ["E-mail confirmado", "Conta criada"])
        self.assertFalse(ficha["pode_excluir"])
        self.assertFalse(ficha["pode_alterar_plano"])
        self.comando.assert_not_called()

        with closing(sqlite3.connect(self.banco_cadastro)) as db, db:
            for campo in campos:
                db.execute(f"ALTER TABLE cadastros ADD COLUMN {campo} TEXT")
            db.execute("UPDATE cadastros SET segmento=?, segmento_outro=?, cargo=? WHERE slug=?",
                       ("Outro", "Oficina de cerâmica", "Gerente", "web-cliente"))
        _, ficha = self.operacoes.agir("matriz", {"acao": "detalhar", "slug": "web-cliente"})
        self.assertEqual(tuple(ficha[campo] for campo in campos), ("Outro", "Oficina de cerâmica", "Gerente"))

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
