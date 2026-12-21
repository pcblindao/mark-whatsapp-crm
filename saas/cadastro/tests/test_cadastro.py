import hashlib
import importlib
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.cookies import SimpleCookie
from dataclasses import replace
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from cobranca_cliente import Cobranca
from configuracao import Config, Mailer
from main import COOKIE_HOMOLOGACAO, Handler
from markctl_dados import confirmar_exclusao
from regras import CARGOS, SEGMENTOS, ErroCadastro
from servico import Cadastro, DIA, HORA, MINUTO
from verificador import atualizar_prazos, buscar, processar_fila


class SMTPFalso:
    def __init__(self):
        self.mensagens = []
        self.falha = False

    def enviar(self, destino, assunto, corpo, html=None):
        if self.falha:
            raise OSError()
        self.mensagens.append((destino, assunto, corpo, html))


class CLI:
    def __init__(self):
        self.comandos = []
        self.falha = ""

    def executar(self, *args, entrada=None):
        self.comandos.append((args, entrada))
        if args[0] == self.falha:
            raise subprocess.CalledProcessError(1, args)


class AsaasFalso:
    def __init__(self):
        self.pago = False
        self.falha = False
        self.pedidos = []
        self.exclusoes_consultadas = []
        self.exclusao_autorizada = True

    def confirmar_exclusao(self, slug):
        self.exclusoes_consultadas.append(slug)
        if self.falha:
            raise ErroCadastro(503, "Indisponível.")
        return self.exclusao_autorizada and not self.pago

    def convertido(self, _slug):
        if self.falha:
            raise ErroCadastro(503, "Indisponível.")
        return self.pago

    def checkout(self, dados):
        self.pedidos.append(dados)
        return "https://sandbox.asaas.com/i/ficticio"


class CadastroTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        capacidade = patch("servico.CAPACIDADE", root / "capacidade.json")
        capacidade.start()
        self.addCleanup(capacidade.stop)
        tenants = root / "tenants"
        tenants.mkdir()
        self.agora = 2_000_000_000
        cfg = Config(
            b"c" * 32, "crm.markcloud.com.br", root, root / "unix.sock", tenants, root / "smtp.conf",
            "2.0", "1.0", "http://127.0.0.1:8787", "ficticio",
        )
        self.smtp = SMTPFalso()
        self.cli = CLI()
        self.asaas = AsaasFalso()
        self.app = Cadastro(cfg, mailer=self.smtp, markctl=self.cli, cobranca=self.asaas, clock=lambda: self.agora)
        self.ip = self.app.digest("ip", "192.0.2.5")
        self.dados = {
            "slug": "loja-ficticia", "empresa": "Loja Fictícia", "nome": "Pessoa Fictícia",
            "segmento": "Varejo e loja", "cargo": "Dono(a) ou sócio(a)",
            "email": "cadastro@example.invalid", "whatsapp": "(11) 90000-0000", "whatsapp_pais": "BR",
            "senha": "SenhaFicticia44", "confirmar_senha": "SenhaFicticia44", "empresa_site": "",
            "aceite": True, "termos_versao": "2.0", "privacidade_versao": "1.0",
        }

    def iniciar(self, **dados):
        cadastro = self.app.iniciar(self.dados | dados, self.ip)
        codigo = re.search(r"\b[0-9]{6}\b", self.smtp.mensagens[-1][2]).group()
        return cadastro | {"codigo": codigo}

    def criar_legado(self):
        dados = self.iniciar()
        with self.app.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET plano_inicial='teste', termos_versao='1.0' WHERE slug=?",
                         (self.dados["slug"],))
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        return dados

    def test_segmento_e_cargo_sao_obrigatorios_e_recusam_opcoes_invalidas(self):
        for campo, valor in (("segmento", ""), ("segmento", "Ramo livre"), ("cargo", ""),
                             ("cargo", ["Gerente"]), ("cargo", "Cargo desconhecido")):
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ErroCadastro) as erro:
                self.iniciar(**{campo: valor})
            self.assertEqual((erro.exception.status, erro.exception.campo), (400, campo))
        self.assertFalse(self.smtp.mensagens)
        self.assertIsNone(buscar(self.app, self.dados["slug"]))

    def test_segmento_outro_e_cargo_sao_salvos_apos_confirmacao(self):
        dados = self.iniciar(segmento="Outro", segmento_outro="  Oficina de cerâmica  ", cargo="Gerente")
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        row = buscar(self.app, self.dados["slug"])
        self.assertEqual((row["segmento"], row["segmento_outro"], row["cargo"]),
                         ("Outro", "Oficina de cerâmica", "Gerente"))

    def test_segmento_outro_e_opcional_e_so_e_salvo_quando_selecionado(self):
        pendente = self.iniciar(segmento="Outro")
        self.assertIsNone(buscar(self.app, self.dados["slug"])["segmento_outro"])
        self.app.cancelar(pendente, self.ip)
        self.iniciar(segmento_outro="Qualificação de uma seleção anterior")
        self.assertIsNone(buscar(self.app, self.dados["slug"])["segmento_outro"])

    def test_segmento_outro_recusa_texto_longo_e_caracter_de_controle(self):
        for valor in ("a" * 61, "linha\noutra", 123):
            with self.subTest(valor=valor), self.assertRaises(ErroCadastro) as erro:
                self.iniciar(segmento="Outro", segmento_outro=valor)
            self.assertEqual(erro.exception.campo, "segmento_outro")
        self.assertFalse(self.smtp.mensagens)

    def test_listas_do_formulario_correspondem_as_escolhas_do_servidor(self):
        site = Path(__file__).resolve().parents[3] / "site/cadastro/index.html"
        html = site.read_text(encoding="utf-8")
        for campo, permitidos in (("segmento", SEGMENTOS), ("cargo", CARGOS)):
            select = re.search(fr'<select id="{campo}"[^>]*>(.*?)</select>', html, re.DOTALL)
            opcoes = re.findall(r"<option>([^<]+)</option>", select[1])
            self.assertEqual(set(opcoes), permitidos, campo)
            self.assertEqual(len(opcoes), len(permitidos), campo)

    def test_provisionamento_grava_nome_do_cadastro_no_perfil(self):
        nome = "Pessoa Fictícia d'Ávila"
        dados = self.iniciar(nome=f"  {nome}  ")
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        args, entrada = self.cli.comandos[0]
        self.assertEqual(args, ("novo", self.dados["slug"], "--plano", "gratis", "--cadastro-stdin"))
        helper = Path(__file__).resolve().parents[1] / "markctl_dados.py"
        comando = [sys.executable, "-B", str(helper)]
        lido = subprocess.run(comando + ["ler", args[1]], input=entrada.encode("utf-8"),
                              capture_output=True, check=True)
        pedido, email, _, nome_validado, senha, _ = lido.stdout.split(b"\0")
        pasta = self.app.config.dados / "painel"
        config = pasta / "config.json"
        campos = b"\n".join((senha, email, pedido, nome_validado, b""))
        subprocess.run(comando + ["gravar", str(config)], input=campos, check=True)
        perfil = pasta / "perfil.json"
        self.assertEqual(json.loads(perfil.read_text(encoding="utf-8")), {"nome": nome})

        # Uma repetição fora da pasta provisória também não sobrescreve o perfil.
        perfil.write_text('{"nome":"Nome Editado"}', encoding="utf-8")
        repeticao = subprocess.run(comando + ["gravar", str(config)], input=campos, capture_output=True)
        self.assertNotEqual(repeticao.returncode, 0)
        self.assertEqual(json.loads(perfil.read_text(encoding="utf-8")), {"nome": "Nome Editado"})

    def test_markctl_exige_liberacao_do_pedido_e_cobranca_atual(self):
        self.criar_legado()
        slug = self.dados["slug"]
        row = buscar(self.app, slug)
        pedido = row["token_hash"]
        trava = self.app.config.dados / "cobranca.lock"
        trava.touch()
        config = replace(self.app.config, trava_cobranca=trava)
        with patch("markctl_dados.Config.carregar", return_value=config), \
                patch("markctl_dados.Cobranca", return_value=self.asaas):
            self.assertFalse(confirmar_exclusao(slug, pedido, trava))
            with self.app.conexao(escrita=True) as conn:
                conn.execute("UPDATE cadastros SET estado='encerrando' WHERE id=?", (row["id"],))
            self.assertFalse(confirmar_exclusao(slug, "a" * 64, trava))
            self.assertEqual(self.asaas.exclusoes_consultadas, [])
            self.assertTrue(confirmar_exclusao(slug, pedido, trava))
            self.asaas.pago = True
            self.assertFalse(confirmar_exclusao(slug, pedido, trava))
            self.assertEqual(self.asaas.exclusoes_consultadas, [slug, slug])

    def pedido(self, token="", **dados):
        return {
            "slug": self.dados["slug"], "token": token, "whatsapp_extra": 2,
            "armazenamento_extra": 2, "pagador_nome": "Pagador Fictício",
            "cpf_cnpj": "00.000.000/0000-00", "aceite_mensal": True,
        } | dados

    def test_disponibilidade_reserva_e_importa_clientes_existentes(self):
        self.assertTrue(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])
        self.iniciar()
        self.assertFalse(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])
        (self.app.config.tenants / "manual-ficticio").mkdir()
        self.assertFalse(self.app.disponivel("manual-ficticio", self.ip)["disponivel"])
        for invalido in ("admin", "a--", "a/../b", "cadastro", "www"):
            with self.assertRaises(ErroCadastro):
                self.app.disponivel(invalido, self.ip)
        self.agora += 15 * MINUTO
        self.assertFalse(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])
        self.agora += DIA - 15 * MINUTO
        self.assertTrue(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])

    def test_isca_e_confirmacao_de_senha_antes_de_enviar_email(self):
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(empresa_site="https://example.invalid")
        self.assertEqual(erro.exception.status, 400)
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(confirmar_senha="SenhaDiferente44")
        self.assertEqual(erro.exception.campo, "confirmar_senha")
        self.assertFalse(self.smtp.mensagens)
        self.iniciar()

    def test_whatsapp_internacional_salva_e164_e_confere_pais(self):
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(whatsapp_pais="BR", whatsapp="+1 202 555 0104")
        self.assertEqual(erro.exception.campo, "whatsapp")
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(whatsapp_pais="US", whatsapp="202 55")
        self.assertEqual(erro.exception.campo, "whatsapp")
        dados = self.iniciar(whatsapp_pais="US", whatsapp="(202) 555-0104")
        with self.app.conexao() as conn:
            row = self.app.localizar(conn, dados)
        self.assertEqual(row["whatsapp_contato"], "+12025550104")
        self.assertEqual(row["whatsapp_hash"], self.app.digest("whatsapp", "12025550104"))
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(whatsapp_pais="US", whatsapp="+1 202 555 0104", email="outro@example.invalid")
        self.assertEqual(erro.exception.campo, "whatsapp")
        self.assertEqual(self.app.configuracao_publica()["paises_whatsapp"]["BR"]["codigo"], "55")

    def test_capacidade_do_servidor_impede_novo_teste_quando_lotado(self):
        capacidade = self.app.config.dados / "capacidade.json"
        with patch("servico.CAPACIDADE", capacidade):
            capacidade.write_text('{"ativos": 2, "limite": 2}', encoding="utf-8")
            with self.assertRaises(ErroCadastro) as falha:
                self.iniciar()
            self.assertEqual(falha.exception.status, 409)
            self.assertEqual(self.smtp.mensagens, [])
            capacidade.write_text('{"ativos": 1, "limite": 2}', encoding="utf-8")
            self.assertIn("token", self.iniciar())

    def test_entrada_automatica_exige_prova_da_confirmacao_do_email(self):
        dados = self.iniciar()
        resultado = self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        self.assertIsNone(self.app.entrada_confirmada({"token": dados["token"]}, self.ip))
        credencial = {"token": dados["token"], "entrada": resultado["entrada"]}
        self.assertEqual(self.app.entrada_confirmada(credencial, self.ip)["slug"], self.dados["slug"])
        self.assertNotIn("entrada", self.app.progresso(dados, self.ip))
        self.agora += 15 * MINUTO
        self.assertIsNone(self.app.entrada_confirmada(credencial, self.ip))

    def test_link_confirmado_no_limite_ainda_permite_preparar_acesso(self):
        self.iniciar()
        chave = {"chave": self.chave_email()}
        self.assertIsNone(self.app.entrada_confirmada(chave, self.ip))
        self.agora += 15 * MINUTO - 1
        self.app.confirmar_link(chave, self.ip)
        self.agora += 2
        self.app.limpar()
        self.assertEqual(self.app.progresso(chave, self.ip)["estado"], "criando")
        with self.assertRaises(ErroCadastro) as espera:
            self.app.entrada_confirmada(chave, self.ip)
        self.assertEqual(espera.exception.status, 425)
        self.assertTrue(processar_fila(self.app))
        self.assertEqual(self.app.entrada_confirmada(chave, self.ip)["slug"], self.dados["slug"])

    def test_link_de_acesso_por_email_aguarda_confirmacao_e_permite_retry(self):
        dados = self.iniciar()
        chave = {"chave": self.chave_email()}
        self.assertEqual(self.app.enviar_link_acesso(dados, self.ip), {"enviado": False})
        self.app.confirmar(dados, self.ip)
        self.smtp.falha = True
        with self.assertRaises(ErroCadastro) as erro:
            self.app.enviar_link_acesso(dados, self.ip)
        self.assertEqual(erro.exception.status, 503)
        self.smtp.falha = False
        enviar = self.smtp.enviar

        def enviar_enquanto_consulta(*args, **kwargs):
            self.assertEqual(self.app.enviar_link_acesso(dados, self.ip), {"enviado": False})
            enviar(*args, **kwargs)

        with patch.object(self.smtp, "enviar", side_effect=enviar_enquanto_consulta):
            self.assertEqual(self.app.enviar_link_acesso(dados, self.ip), {"enviado": True})
        for prova in (dados, chave):
            self.assertEqual(self.app.enviar_link_acesso(prova, self.ip), {"enviado": True})
        self.assertEqual(len(self.smtp.mensagens), 2)
        destino, _, texto, html = self.smtp.mensagens[-1]
        self.assertEqual(destino, self.dados["email"])
        for corpo in (texto, html):
            self.assertIn("https://crm.markcloud.com.br/entrar/", corpo)
            self.assertNotIn(dados["token"], corpo)


    def test_ip_e_email_tem_limites_independentes(self):
        for _ in range(10):
            with self.assertRaises(ErroCadastro):
                self.app.iniciar({}, self.ip)
        with self.assertRaises(ErroCadastro) as error:
            self.app.iniciar({}, self.ip)
        self.assertEqual(error.exception.status, 429)
        for i in range(3):
            ip = f"ip-{i}"
            dados = self.app.iniciar(self.dados, ip)
            self.app.cancelar(dados, ip)
        with self.assertRaises(ErroCadastro) as error:
            self.app.iniciar(self.dados, "novo-ip")
        self.assertEqual(error.exception.status, 429)

    def test_email_e_whatsapp_normalizados_impedem_segundo_teste(self):
        self.criar_legado()
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(slug="outra-firma", email=self.dados["email"].upper(), whatsapp="11911111111")
        self.assertEqual(erro.exception.campo, "email")
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(slug="outra-firma", email="outro@example.invalid", whatsapp="+55 (11) 90000-0000")
        self.assertEqual(erro.exception.campo, "whatsapp")

    def test_otp_tentativas_e_expiracao(self):
        dados = self.iniciar()
        errado = "111111" if dados["codigo"] != "111111" else "111112"
        for _ in range(5):
            with self.assertRaisesRegex(ErroCadastro, "não confere"):
                self.app.confirmar(dados | {"codigo": errado}, self.ip)
        with self.assertRaises(ErroCadastro) as erro:
            self.app.confirmar(dados, self.ip)
        self.assertEqual(erro.exception.status, 429)
        self.agora += MINUTO
        self.app.reenviar(dados, self.ip)
        reenvio = re.search(r"\b[0-9]{6}\b", self.smtp.mensagens[-1][2]).group()
        with self.assertRaises(ErroCadastro) as erro:
            self.app.confirmar(dados | {"codigo": reenvio}, "outro-ip")
        self.assertEqual(erro.exception.status, 429)
        self.agora += 14 * MINUTO
        self.assertFalse(processar_fila(self.app))
        self.app.cancelar(dados, self.ip)
        outro = self.iniciar()
        self.agora += 15 * MINUTO
        with self.assertRaises(ErroCadastro):
            self.app.confirmar(outro, self.ip)

    def test_politica_de_senha_rejeita_comuns_e_dados_da_conta(self):
        for valor, extras in (
            ("Curta123", {}), ("SomenteLetras", {}), ("0000012345", {}), ("Senha123456", {}),
            ("Empresa2Ficticia", {"empresa": "empresa2ficticia"}),
            ("conta2@example.invalid", {"email": "conta2@example.invalid"}),
        ):
            with self.subTest(valor=valor), self.assertRaises(ErroCadastro) as erro:
                self.iniciar(senha=valor, confirmar_senha=valor, **extras)
            self.assertEqual(erro.exception.campo, "senha")
        self.assertFalse(self.smtp.mensagens)
        self.iniciar()

    def test_politica_instalada_no_painel_e_no_cadastro_e_a_mesma(self):
        raiz = Path(__file__).resolve().parents[3]
        principal = raiz / "saas/cadastro/politica_senha.py"
        painel = raiz / "painel/politica_senha.py"
        self.assertEqual(principal.read_text(encoding="utf-8"), painel.read_text(encoding="utf-8"))

    def chave_email(self):
        corpo = self.smtp.mensagens[-1][2]
        return re.search(r"/cadastro/#confirmar=([A-Za-z0-9_-]{43})", corpo).group(1)

    def test_slug_automatico_ignora_entrada_e_evita_colisoes(self):
        (self.app.config.tenants / "loja-ficticia").mkdir()
        with ThreadPoolExecutor(max_workers=2) as pool:
            tarefas = [pool.submit(self.iniciar, slug="admin", empresa="Loja Fictícia",
                                    email=f"conta{i}@example.invalid", whatsapp=f"1190000000{i}") for i in range(2)]
            pessoas = [tarefa.result() for tarefa in tarefas]
        self.assertTrue(all("slug" not in pessoa for pessoa in pessoas))
        with self.app.conexao() as conn:
            slugs = [row[0] for row in conn.execute("SELECT slug FROM cadastros ORDER BY slug")]
        self.assertEqual(slugs, ["loja-ficticia-2", "loja-ficticia-3"])

    def test_link_confirma_sem_codigo_nem_sessao_e_fila_envia_boas_vindas(self):
        dados = self.iniciar()
        corpo, html = self.smtp.mensagens[-1][2:]
        self.assertIn(dados["codigo"], corpo)
        self.assertIn(dados["codigo"], html)
        self.assertIn("Confirmar minha conta", html)
        chave = self.chave_email()
        self.assertNotIn(dados["token"], corpo)
        with self.app.conexao() as conn:
            guardada = conn.execute("SELECT confirmacao_link_hash FROM cadastros").fetchone()[0]
        self.assertNotEqual(guardada, chave)
        self.assertEqual(self.app.progresso({"chave": chave}, self.ip), {"estado": "pendente"})
        self.assertFalse(processar_fila(self.app))
        self.assertEqual(self.app.confirmar_link({"chave": chave}, "outro-ip"), {"estado": "criando"})
        self.assertEqual(self.app.confirmar_link({"chave": chave}, "outro-ip")["estado"], "criando")
        self.assertTrue(processar_fila(self.app))
        self.assertFalse(processar_fila(self.app))
        boas_vindas = self.smtp.mensagens[-1]
        for texto in boas_vindas[2:]:
            self.assertIn("https://crm.markcloud.com.br/entrar/", texto)
            self.assertIn("Sua conta é gratuita e não tem prazo de expiração.", texto)
            self.assertIn("https://wa.me/5511970530923", texto)
        self.assertEqual(self.app.progresso({"chave": chave}, "outro-ip")["estado"], "gratis")
        self.assertEqual(len(self.cli.comandos), 1)
        self.agora += 15 * MINUTO
        with self.assertRaises(ErroCadastro) as erro:
            self.app.confirmar_link({"chave": chave}, self.ip)
        self.assertEqual(erro.exception.status, 410)

    def test_reenvio_troca_email_e_revoga_link_e_codigo_anteriores(self):
        dados = self.iniciar()
        antiga = self.chave_email()
        with self.assertRaises(ErroCadastro) as erro:
            self.app.reenviar(dados, self.ip)
        self.assertEqual(erro.exception.status, 429)
        self.assertEqual(self.app.progresso(dados, self.ip)["reenvio_em"], 60)
        self.agora += 16 * MINUTO
        self.assertEqual(self.app.reenviar(dados, self.ip)["reenvio_em"], 60)
        with self.assertRaisesRegex(ErroCadastro, "não confere"):
            self.app.confirmar(dados, self.ip)
        reenviada = self.chave_email()
        novo_email = "corrigido@example.invalid"
        self.assertEqual(self.app.trocar_email(dados | {"email": novo_email}, self.ip)["email"], novo_email)
        self.assertEqual(self.smtp.mensagens[-1][0], novo_email)
        for chave in (antiga, reenviada):
            with self.assertRaises(ErroCadastro) as erro:
                self.app.confirmar_link({"chave": chave}, self.ip)
            self.assertEqual(erro.exception.status, 410)
        self.assertEqual(self.app.confirmar_link({"chave": self.chave_email()}, self.ip)["estado"], "criando")
        with self.app.conexao() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM cadastros").fetchone()[0], 1)

    def test_erro_reenvio_recuperavel_e_limite_por_email(self):
        dados = self.iniciar()
        primeira_chave = self.chave_email()
        self.agora += MINUTO
        self.smtp.falha = True
        with self.assertRaises(ErroCadastro) as erro:
            self.app.reenviar(dados, self.ip)
        self.assertEqual(erro.exception.status, 503)
        self.agora += MINUTO
        self.smtp.falha = False
        self.app.reenviar(dados, self.ip)
        with self.assertRaises(ErroCadastro):
            self.app.confirmar_link({"chave": primeira_chave}, self.ip)
        self.agora += MINUTO
        with self.assertRaises(ErroCadastro) as erro:
            self.app.reenviar(dados, self.ip)
        self.assertEqual(erro.exception.status, 429)
        self.assertEqual(self.app.confirmar_link({"chave": self.chave_email()}, self.ip)["estado"], "criando")

    def test_boas_vindas_tenta_de_novo_sem_recriar_painel(self):
        dados = self.iniciar()
        self.app.confirmar(dados, self.ip)
        self.smtp.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertTrue(processar_fila(self.app))
        self.assertEqual(self.app.progresso(dados, self.ip)["estado"], "gratis")
        self.assertFalse(processar_fila(self.app))
        self.agora += MINUTO
        self.smtp.falha = False
        self.assertTrue(processar_fila(self.app))
        self.assertFalse(processar_fila(self.app))
        self.assertEqual(len(self.cli.comandos), 1)
        self.assertEqual(len(self.smtp.mensagens), 2)

    def test_smtp_configurado_habilita_cadastro_e_envia_mime(self):
        caminho = self.app.config.smtp
        self.app.mailer = Mailer(caminho)
        self.assertTrue(self.app.configuracao_publica()["cadastro_abre_em_breve"])
        caminho.write_text("SMTP_HOST=smtp.example.invalid\nSMTP_USER=teste\n", encoding="utf-8")
        self.assertTrue(self.app.configuracao_publica()["cadastro_abre_em_breve"])
        caminho.write_text("SMTP_HOST=smtp.example.invalid\nSMTP_PORT=587\n", encoding="utf-8")
        with patch("configuracao.smtplib.SMTP") as fake:
            self.assertNotIn("cadastro_abre_em_breve", self.app.configuracao_publica())
            self.app.iniciar(self.dados, self.ip)
            conexao = fake.return_value
            conexao.starttls.assert_called_once()
            mime = conexao.send_message.call_args.args[0]
            self.assertIn("no-reply@markcloud.com.br", mime["From"])
            self.assertEqual(mime["To"], "cadastro@example.invalid")
            self.assertIn("Confirmar minha conta", mime.get_body(preferencelist=("plain",)).get_content())
            self.assertIn("Confirmar minha conta", mime.get_body(preferencelist=("html",)).get_content())
        self.app.config = replace(self.app.config, simulacao_token="x" * 64)
        self.assertTrue(self.app.configuracao_publica()["simulacao"])

    def test_falha_smtp_libera_reserva(self):
        self.smtp.falha = True
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar()
        self.assertEqual(erro.exception.status, 503)
        self.assertTrue(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])
        self.smtp.falha = False
        self.criar_legado()

    def test_aceite_exige_versoes_atualizadas(self):
        for dados in ({"aceite": False}, {"termos_versao": "1.0"}, {"privacidade_versao": "2.0"}):
            with self.assertRaises(ErroCadastro) as erro:
                self.iniciar(**dados)
            self.assertEqual(erro.exception.campo, "aceite")
        self.assertFalse(self.smtp.mensagens)

    def test_criacao_repetivel_e_senha_em_hash(self):
        dados = self.iniciar()
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: self.app.confirmar(dados, self.ip), range(2)))
        self.assertEqual([resultado["estado"] for resultado in resultados], ["criando", "criando"])
        self.cli.falha = "novo"
        with self.assertLogs(level="ERROR"):
            self.assertTrue(processar_fila(self.app))
        self.assertFalse(processar_fila(self.app))
        self.agora += MINUTO
        self.cli.falha = ""
        self.assertTrue(processar_fila(self.app))
        self.assertFalse(processar_fila(self.app))
        self.assertEqual(self.cli.comandos[-1], self.cli.comandos[0])
        args, entrada = self.cli.comandos[-1]
        self.assertEqual(args, ("novo", self.dados["slug"], "--plano", "gratis", "--cadastro-stdin"))
        self.assertNotIn(self.dados["senha"], entrada)
        algoritmo, iteracoes, salt, hash_guardado = json.loads(entrada)["senha_hash"].split("$")
        self.assertEqual(algoritmo, "pbkdf2_sha256")
        self.assertEqual(hash_guardado, hashlib.pbkdf2_hmac(
            "sha256", self.dados["senha"].encode(), bytes.fromhex(salt), int(iteracoes),
        ).hex())
        row = buscar(self.app, self.dados["slug"])
        self.assertIsNone(row["senha_hash"])
        self.assertIsNone(row["trial_expira_em"])
        self.assertEqual(self.app.progresso(dados, self.ip)["url"], "https://crm.markcloud.com.br/entrar/")

    def test_cadastro_gratis_nao_expira_nem_abre_cobranca(self):
        dados = self.iniciar()
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        slug = self.dados["slug"]
        self.agora += 365 * DIA
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.app.acesso(slug), 204)
        self.assertEqual(self.app.progresso(dados, self.ip), {
            "estado": "gratis", "url": self.app.config.origem + "/entrar/",
        })
        self.assertEqual(self.app.enviar_link_checkout({"slug": slug}, self.ip), {})
        with self.assertRaisesRegex(ErroCadastro, "Grátis não tem assinatura"):
            self.app.checkout(self.pedido(dados["token"]), self.ip)
        self.assertFalse(processar_fila(self.app))
        self.assertEqual(len(self.cli.comandos), 1)
        self.assertEqual(len(self.smtp.mensagens), 2)
        self.assertFalse(self.asaas.pedidos or self.asaas.exclusoes_consultadas)
        row = buscar(self.app, slug)
        for campo in ("trial_expira_em", "pedido_preparado_em", "exclusao_prevista_em", "numeros"):
            self.assertIsNone(row[campo], campo)
        self.assertEqual(row["termos_versao"], "2.0")
        self.assertEqual(row["privacidade_versao"], "1.0")

    def test_franquia_gratis_entregue_ao_volume(self):
        saas = Path(__file__).resolve().parents[2]
        catalogo = saas / "planos.json"
        planos = json.loads(catalogo.read_text(encoding="utf-8"))
        plano = planos["gratis"]
        self.assertEqual(plano["nome"], "Grátis")
        self.assertEqual(plano["preco_mensal"], 0)
        self.assertEqual(plano["modulos"], ["crm", "tarefas", "contatos", "agenda", "ia", "oficial"])
        self.assertTrue(planos["essencial"]["legado"])
        resultado = subprocess.run(
            [sys.executable, "-B", str(saas / "cadastro/markctl_dados.py"), "franquia-gratis", str(catalogo)],
            capture_output=True, check=True,
        )
        self.assertEqual(json.loads(resultado.stdout), {
            "usuarios_incluidos": 1, "contatos_incluidos": 500, "disco_limite_bytes": 500_000_000,
            "agendas_incluidas": 1, "numeros_incluidos": 1, "modulos": plano["modulos"],
        })

    def test_provisionamento_de_cadastro_alimenta_catalogo_da_matriz(self):
        from unittest.mock import Mock

        matriz = Path(__file__).resolve().parents[2] / "matriz"
        with patch.object(sys, "path", [str(matriz), *sys.path]):
            publicador = importlib.import_module("publicar")
        raiz = self.app.config.dados
        registro = raiz / "registro.tsv"
        registro.write_text("slug\tempresa\tplano\testado\tmensal\n"
                            "matriz\tDono fictício\tessencial\tativo\t97.00\n"
                            "cliente-ficticio\tOutro cliente\tessencial\tativo\t97.00\n", encoding="utf-8")

        def provisionar(acao, slug, *opcoes, entrada=None):
            self.assertEqual(acao, "novo")
            self.assertEqual(opcoes, ("--plano", "gratis", "--cadastro-stdin"))
            self.assertEqual(json.loads(entrada)["empresa"], "Loja Fictícia")
            (self.app.config.tenants / slug).mkdir()
            with registro.open("a", encoding="utf-8") as arquivo:
                arquivo.write(f"{slug}\tLoja Fictícia\tgratis\tativo\t0.00\n")

        self.app.markctl = Mock()
        self.app.markctl.executar.side_effect = provisionar
        dados = self.iniciar()
        dominio = "crm.example.invalid"
        antes = publicador.catalogo(registro, "matriz", dominio, self.app.db)
        self.assertEqual([item["slug"] for item in antes["clientes"]], ["cliente-ficticio"])
        self.assertFalse(processar_fila(self.app))
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        catalogo = publicador.catalogo(registro, "matriz", dominio, self.app.db)
        clientes = {item["slug"]: item["situacao"] for item in catalogo["clientes"]}
        self.assertEqual(clientes, {"cliente-ficticio": "ativo", "loja-ficticia": "ativo"})
        self.assertEqual({item["slug"]: (item["plano"], item["mensal_centavos"]) for item in catalogo["clientes"]},
                         {"cliente-ficticio": ("essencial", 9700), "loja-ficticia": ("gratis", 0)})
        self.assertTrue((self.app.config.tenants / "loja-ficticia").is_dir())
        self.assertIsNone(buscar(self.app, "loja-ficticia")["trial_expira_em"])
        self.assertNotIn("@", json.dumps(catalogo))

    def test_aviso_limite_exato_bloqueio_e_exclusao_sem_dados(self):
        self.criar_legado()
        slug = self.dados["slug"]
        self.agora += DIA - 2 * HORA - 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 2)
        self.agora += 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 3)
        self.assertIn("https://wa.me/5511970530923?text=", self.smtp.mensagens[-1][2])
        self.assertIn("Essencial", self.smtp.mensagens[-1][3])
        self.assertNotIn("/planos/?conta=", self.smtp.mensagens[-1][2])
        self.agora += 2 * HORA - 1
        self.assertEqual(self.app.acesso(slug), 204)
        self.agora += 1
        self.assertEqual(self.app.acesso(slug), 303)
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.cli.comandos[-1][0], ("suspender", slug, "--motivo", "teste-expirado"))
        self.assertEqual(len(self.smtp.mensagens), 4)
        self.assertIn("Assinar o plano Essencial", self.smtp.mensagens[-1][3])
        prazo = self.agora + 7 * DIA
        self.assertEqual(buscar(self.app, slug)["exclusao_prevista_em"], prazo)
        self.assertIn("serão excluídos a partir de", self.smtp.mensagens[-1][2])
        self.agora = prazo - DIA - 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 4)
        self.agora += 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertIn("Aviso final", self.smtp.mensagens[-1][1])
        self.assertIn("Assinar o plano Essencial", self.smtp.mensagens[-1][3])
        self.agora = prazo - 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.asaas.exclusoes_consultadas, [])
        pedido = buscar(self.app, slug)["token_hash"]
        self.agora += 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.asaas.exclusoes_consultadas, [slug])
        self.assertEqual(self.cli.comandos[-1][0], ("excluir", slug, "--confirmar", slug, "--definitivo", "--pedido", pedido))
        self.assertIsNone(buscar(self.app, slug))
        with self.app.conexao() as conn:
            marcas = conn.execute("SELECT * FROM testes_encerrados").fetchone()
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", valor) for valor in marcas[:3]))
        self.assertGreaterEqual(marcas["expira_em"] - self.agora, 365 * DIA)
        self.assertFalse(self.app.disponivel(slug, self.ip)["disponivel"])
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(slug="outra-firma", whatsapp="11911111111")
        self.assertEqual(erro.exception.campo, "email")
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar(slug="outra-firma", email="outro@example.invalid")
        self.assertEqual(erro.exception.campo, "whatsapp")
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.asaas.exclusoes_consultadas), 1)

    def test_suspensao_e_smtp_com_falhas_sao_repetiveis(self):
        self.criar_legado()
        self.agora += DIA
        self.cli.falha = "suspender"
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(len(self.smtp.mensagens), 2)
        self.cli.falha = ""
        self.smtp.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(buscar(self.app, self.dados["slug"])["estado"], "bloqueado")
        self.smtp.falha = False
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 3)
        self.assertEqual(len(self.cli.comandos), 3)

    def test_checkout_protegido_prepara_registro_e_chama_asaas(self):
        dados = self.criar_legado()
        with self.assertRaises(ErroCadastro) as erro:
            self.app.checkout(self.pedido("x" * 43), self.ip)
        self.assertEqual(erro.exception.status, 403)
        pedido = self.pedido(dados["token"])
        with self.assertRaises(ErroCadastro):
            self.app.checkout(pedido | {"aceite_mensal": False}, self.ip)
        self.assertEqual(self.app.checkout(pedido, self.ip)["estado"], "preparando")
        self.assertTrue(processar_fila(self.app))
        self.assertEqual(self.cli.comandos[-1][0], (
            "preparar-assinatura", pedido["slug"], "--plano", "essencial", "--numeros", "3",
            "--armazenamento-extra", "2",
        ))
        self.assertEqual(self.app.checkout(pedido, self.ip)["url_pagamento"], "https://sandbox.asaas.com/i/ficticio")
        self.assertEqual(self.asaas.pedidos[0]["numeros"], 3)
        self.assertTrue(self.asaas.pedidos[0]["teste"])
        self.assertEqual(self.asaas.pedidos[0]["pagador"]["email"], self.dados["email"])
        with self.assertRaises(ErroCadastro):
            self.app.checkout(pedido | {"whatsapp_extra": 1}, self.ip)

    def test_checkout_link_enviado_ao_dono_e_tem_prazo(self):
        self.criar_legado()
        self.app.enviar_link_checkout({"slug": self.dados["slug"]}, self.ip)
        destino, _, mensagem, _ = self.smtp.mensagens[-1]
        self.assertEqual(destino, self.dados["email"])
        self.assertIn("https://wa.me/5511970530923?text=", mensagem.splitlines()[0])
        self.assertNotIn("#chave", mensagem.splitlines()[0])
        token = re.search(r"#chave=([A-Za-z0-9_-]{43})", mensagem).group(1)
        self.assertEqual(self.app.checkout(self.pedido(token), self.ip)["estado"], "preparando")
        self.agora += 30 * MINUTO
        with self.assertRaises(ErroCadastro) as erro:
            self.app.checkout(self.pedido(token), self.ip)
        self.assertEqual(erro.exception.status, 403)

    def test_conversao_confirmada_antes_da_expiracao_espera_marca_ativa(self):
        dados = self.criar_legado()
        pedido = self.pedido(dados["token"])
        self.app.checkout(pedido, self.ip)
        processar_fila(self.app)
        self.agora += DIA
        self.asaas.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(self.app.acesso(pedido["slug"]), 303)
        self.asaas.falha = False
        self.asaas.pago = True
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertNotIn("suspender", [args[0] for args, _ in self.cli.comandos])
        pasta = self.app.config.tenants / pedido["slug"]
        pasta.mkdir()
        (pasta / "assinatura-ativa").write_text("essencial\t3\t2\n", encoding="utf-8")
        self.assertEqual(atualizar_prazos(self.app), 0)
        row = buscar(self.app, pedido["slug"])
        self.assertEqual(row["estado"], "pago")
        self.assertIsNone(row["trial_expira_em"])
        self.assertEqual(self.app.acesso(pedido["slug"]), 204)

    def test_quitacao_apos_bloqueio_cancela_exclusao(self):
        dados = self.criar_legado()
        self.agora += DIA
        atualizar_prazos(self.app)
        slug = self.dados["slug"]
        self.assertIsNotNone(buscar(self.app, slug)["exclusao_prevista_em"])
        self.app.checkout(self.pedido(dados["token"]), self.ip)
        processar_fila(self.app)
        self.agora += 6 * DIA
        atualizar_prazos(self.app)
        self.asaas.pago = True
        pasta = self.app.config.tenants / slug
        pasta.mkdir()
        (pasta / "assinatura-ativa").write_text("essencial\t3\t2\n", encoding="utf-8")
        self.agora += DIA
        atualizar_prazos(self.app)
        row = buscar(self.app, slug)
        self.assertEqual(row["estado"], "pago")
        self.assertIsNone(row["exclusao_prevista_em"])
        self.assertIsNone(row["aviso_exclusao_em"])
        self.assertNotIn("excluir", [a[0] for a, _ in self.cli.comandos])

    def test_prazo_configuravel_e_aviso_atrasado_preserva_24h(self):
        config = self.app.config.dados / "teste.conf"
        config.write_text(
            "CADASTRO_CHAVE=" + "42" * 32 + "\nTERMOS_VERSAO=1.0\nPRIVACIDADE_VERSAO=1.0\nCADASTRO_EXCLUSAO_DIAS=3\n",
            encoding="utf-8",
        )
        self.app.config = replace(self.app.config, prazo_exclusao_dias=Config.carregar(config).prazo_exclusao_dias)
        self.assertEqual(self.app.configuracao_publica()["prazo_exclusao_dias"], 3)
        self.criar_legado()
        self.agora += DIA
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(buscar(self.app, self.dados["slug"])["exclusao_prevista_em"], self.agora + 3 * DIA)
        self.agora += 3 * DIA
        self.smtp.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.smtp.falha = False
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.asaas.exclusoes_consultadas, [])
        self.agora += DIA - 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.asaas.exclusoes_consultadas, [])
        self.agora += 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.asaas.exclusoes_consultadas, [self.dados["slug"]])

    def test_exclusao_pede_confirmacao_nova_apos_falha_e_respeita_pagamento(self):
        self.criar_legado()
        self.agora += DIA
        atualizar_prazos(self.app)
        slug = self.dados["slug"]
        self.agora += 6 * DIA
        atualizar_prazos(self.app)
        self.agora += DIA
        self.asaas.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(buscar(self.app, slug)["estado"], "bloqueado")
        self.assertNotIn("excluir", [a[0] for a, _ in self.cli.comandos])
        self.asaas.falha = False
        self.asaas.pago = True
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertNotIn("excluir", [a[0] for a, _ in self.cli.comandos])
        self.asaas.pago = False
        self.cli.falha = "excluir"
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(buscar(self.app, slug)["estado"], "encerrando")
        self.cli.falha = ""
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertIsNone(buscar(self.app, slug))
        self.assertEqual(self.asaas.exclusoes_consultadas, [slug] * 4)
        self.assertEqual(self.cli.comandos[-1], self.cli.comandos[-2])

    def test_migra_base_anterior_sem_apagar_cadastro(self):
        self.criar_legado()
        self.agora += DIA
        atualizar_prazos(self.app)
        bloqueio = self.agora
        cadastro = dict(buscar(self.app, self.dados["slug"]))
        cadastro.pop("exclusao_prevista_em")
        cadastro.pop("aviso_exclusao_em")
        cadastro.pop("link_acesso_em")
        colunas_novas = ("confirmacao_link_hash", "reenvio_liberado_em", "boas_vindas_pendente",
                         "plano_inicial", "segmento", "segmento_outro", "cargo")
        for coluna in colunas_novas:
            cadastro.pop(coluna)
        cadastro["marcado_exclusao_em"] = bloqueio + 15 * DIA

        pasta = self.app.config.dados / "legado"
        pasta.mkdir()
        schema = Path(__file__).resolve().parents[1].joinpath("schema.sql").read_text(encoding="utf-8")
        schema = schema.replace("    exclusao_prevista_em INTEGER,\n    aviso_exclusao_em INTEGER,", "    marcado_exclusao_em INTEGER,")
        schema = schema.replace("    link_acesso_em INTEGER,\n", "")
        for coluna in colunas_novas:
            schema = re.sub(fr"^    {coluna} .*\n", "", schema, flags=re.MULTILINE)
        with closing(sqlite3.connect(pasta / "cadastro.sqlite3")) as conn:
            conexao = ",".join("?" for _ in cadastro)
            conn.executescript(schema)
            conn.execute(f"INSERT INTO cadastros ({','.join(cadastro)}) VALUES ({conexao})", tuple(cadastro.values()))
            conn.commit()
        self.app = Cadastro(
            replace(self.app.config, dados=pasta), mailer=self.smtp, markctl=self.cli,
            cobranca=self.asaas, clock=lambda: self.agora,
        )
        self.agora += 15 * DIA
        atualizar_prazos(self.app)
        row = buscar(self.app, self.dados["slug"])
        self.assertEqual(row["estado"], "bloqueado")
        self.assertEqual(row["plano_inicial"], "teste")
        self.assertEqual((row["segmento"], row["segmento_outro"], row["cargo"]), (None, None, None))
        self.assertEqual(row["exclusao_prevista_em"], bloqueio + 7 * DIA)
        self.assertEqual(row["aviso_exclusao_em"], self.agora)
        self.assertNotIn("excluir", [a[0] for a, _ in self.cli.comandos])

    def test_recursos_do_teste_iguais_ao_essencial(self):
        catalogo = json.loads(Path(__file__).resolve().parents[2].joinpath("planos.json").read_text(encoding="utf-8"))
        diferencas_comerciais = {"nome", "preco_mensal"}
        for campo in catalogo["essencial"].keys() - diferencas_comerciais:
            self.assertEqual(catalogo["teste"][campo], catalogo["essencial"][campo], campo)
        self.assertEqual(catalogo["teste"]["preco_mensal"], 0)

    def test_protocolo_privado_de_cobranca_e_validacao_da_fatura(self):
        recebidos = []

        class BillingHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                recebido = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                recebidos.append((self.path, self.headers["X-MarkCloud-Token"], recebido))
                if self.path.endswith("/status"):
                    payload = {"teste_convertido": not recebido.get("verificar_exclusao", False)}
                    if recebido.get("verificar_exclusao") and recebido["slug"] == "loja-ficticia":
                        payload["exclusao_autorizada"] = True
                else:
                    payload = {"url_pagamento": recebido.get("fatura", "https://sandbox.asaas.com/i/ficticio")}
                data = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        with ThreadingHTTPServer(("127.0.0.1", 0), BillingHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                cliente = Cobranca(replace(self.app.config, cobranca_url=f"http://127.0.0.1:{server.server_port}"))
                self.assertTrue(cliente.convertido("loja-ficticia"))
                self.assertEqual(recebidos[-1], ("/interno/status", "ficticio", {"slug": "loja-ficticia"}))
                self.assertTrue(cliente.confirmar_exclusao("loja-ficticia"))
                self.assertEqual(recebidos[-1][2], {"slug": "loja-ficticia", "verificar_exclusao": True})
                with self.assertRaises(ErroCadastro):
                    cliente.confirmar_exclusao("loja-legada")
                self.assertEqual(cliente.checkout({"slug": "loja-ficticia"}), "https://sandbox.asaas.com/i/ficticio")
                self.assertEqual(recebidos[-1][0], "/interno/checkout")
                with self.assertRaises(ErroCadastro):
                    cliente.checkout({"fatura": "https://sandbox.asaas.com.example.invalid/i/ficticio"})
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_http_origem_e_limite_exato(self):
        self.criar_legado()
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.cadastro = self.app
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            con = HTTPConnection(*server.server_address, timeout=3)
            try:
                con.request("POST", "/api/cadastro/iniciar", "{}", {"Content-Type": "application/json"})
                resposta = con.getresponse()
                self.assertEqual(resposta.status, 403)
                resposta.read()
                headers = {"X-Cadastro-Conta": self.dados["slug"]}
                con.request("GET", "/interno/acesso", headers=headers)
                resposta = con.getresponse()
                self.assertEqual(resposta.status, 204)
                resposta.read()
                self.agora += DIA
                con.request("GET", "/interno/acesso", headers=headers)
                resposta = con.getresponse()
                self.assertEqual(resposta.status, 303)
                self.assertTrue(resposta.getheader("Location").endswith("&teste=expirado"))
                resposta.read()
            finally:
                con.close()
                server.shutdown()
                thread.join(timeout=2)

    def test_http_homologacao_privada_abre_so_com_convite_e_fecha_no_prazo(self):
        convite = "a" * 64
        email = "equipe@example.com"
        self.app.config = replace(
            self.app.config, cobranca_url="", cobranca_token="",
            homologacao_hash=hashlib.sha256(convite.encode()).hexdigest(),
            homologacao_expira_em=self.agora + HORA, homologacao_email=email,
        )
        headers = {"Content-Type": "application/json", "X-Cadastro-IP": "192.0.2.5",
                   "Origin": self.app.config.origem}
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.cadastro = self.app
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            with closing(HTTPConnection(*server.server_address, timeout=3)) as con:
                def pedir(rota, dados=None, extras=None):
                    corpo = None if dados is None else json.dumps(dados)
                    con.request("GET" if corpo is None else "POST", f"/api/cadastro/{rota}", corpo, headers | (extras or {}))
                    resposta = con.getresponse()
                    return resposta.status, json.loads(resposta.read()), resposta.getheader("Set-Cookie")

                try:
                    self.assertTrue(pedir("config")[1]["cadastro_abre_em_breve"])
                    self.assertEqual(pedir("iniciar", self.dados)[0], 403)
                    self.assertEqual(pedir("confirmar-link", {})[0], 403)
                    self.assertEqual(pedir("homologacao", {"token": "b" * 64})[0], 403)
                    self.assertEqual(pedir("homologacao", {"token": convite}, {"Origin": "https://example.com"})[0], 403)
                    self.assertEqual(self.smtp.mensagens, [])
                    status, _, cabecalho = pedir("homologacao", {"token": convite})
                    self.assertEqual(status, 200)
                    cookie = SimpleCookie(cabecalho)[COOKIE_HOMOLOGACAO]
                    self.assertTrue(cookie["httponly"] and cookie["secure"])
                    self.assertEqual(cookie["max-age"], str(HORA))
                    privado = {"Cookie": f"{cookie.key}={cookie.value}"}
                    config = pedir("config", extras=privado)[1]
                    self.assertFalse(config.get("cadastro_abre_em_breve"))
                    self.assertEqual(config["checkout"], "")
                    self.assertEqual(pedir("iniciar", self.dados, privado)[1]["campo"], "email")
                    self.assertEqual(self.smtp.mensagens, [])
                    status, _, _ = pedir("iniciar", self.dados | {"email": email}, privado)
                    self.assertEqual(status, 201)
                    self.assertEqual(self.smtp.mensagens[-1][0], email)
                    chave = {"chave": self.chave_email()}
                    self.assertEqual(pedir("confirmar-link", chave)[0], 403)
                    self.assertEqual(pedir("confirmar-link", chave, privado)[0], 200)
                    self.assertTrue(processar_fila(self.app))
                    self.assertEqual(buscar(self.app, self.dados["slug"])["estado"], "gratis")
                    self.agora += HORA
                    self.assertEqual(pedir("homologacao", {"token": convite})[0], 403)
                    self.assertEqual(pedir("iniciar", self.dados, privado)[0], 403)
                    self.assertTrue(pedir("config", extras=privado)[1]["cadastro_abre_em_breve"])
                finally:
                    server.shutdown()
                    thread.join(timeout=2)

    def test_mailer_privado_rejeita_outro_destinatario_e_prazo_vencido(self):
        email = "equipe@example.com"
        mailer = Mailer(self.app.config.smtp, destinatario=email, ate=1000)
        with patch("configuracao.time.time", return_value=999), patch.object(mailer, "parametros") as parametros:
            with self.assertRaises(ValueError):
                mailer.enviar("outra@example.com", "Teste", "Teste")
            parametros.assert_not_called()
        with patch("configuracao.time.time", return_value=1000), patch.object(mailer, "parametros") as parametros:
            with self.assertRaises(ValueError):
                mailer.enviar(email, "Teste", "Teste")
            parametros.assert_not_called()

    def test_http_repassa_apenas_cookie_do_roteador_para_os_dois_tipos_de_prova(self):
        dados = self.iniciar()
        chave = {"chave": self.chave_email()}
        confirmado = self.app.confirmar(dados, self.ip)
        headers = {"Content-Type": "application/json", "X-Cadastro-IP": "192.0.2.5",
                   "Origin": self.app.config.origem}
        codigo = {"token": dados["token"], "entrada": confirmado["entrada"]}
        cookie = "__Host-markcloud=sessao-ficticia; Path=/; Secure; HttpOnly; SameSite=Lax"
        (self.app.config.dados / "entrada-cadastro.key").write_text("credencial-ficticia", encoding="utf-8")
        with (ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
              patch.object(self.app, "smtp_configurado", return_value=True),
              patch.dict("os.environ", {"CREDENTIALS_DIRECTORY": str(self.app.config.dados)}),
              patch("main.EntradaHTTP") as cliente):
            server.cadastro = self.app
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            with closing(HTTPConnection(*server.server_address, timeout=3)) as con:
                def entrar(prova):
                    con.request("POST", "/api/cadastro/entrar", json.dumps(prova), headers)
                    resposta = con.getresponse()
                    return resposta.status, resposta.getheader("Set-Cookie"), json.loads(resposta.read())

                try:
                    self.assertEqual(entrar({"token": dados["token"]})[0], 410)
                    self.assertEqual(entrar(codigo)[0], 425)
                    cliente.assert_not_called()
                    self.assertTrue(processar_fila(self.app))
                    roteador = cliente.return_value
                    resposta = roteador.getresponse.return_value
                    resposta.status = 425
                    resposta.getheader.return_value = ""
                    self.assertEqual(entrar(codigo)[0], 425)
                    resposta.status = 200
                    resposta.getheader.return_value = "outro-cookie=ficticio"
                    self.assertEqual(entrar(codigo)[:2], (410, None))
                    resposta.getheader.return_value = cookie
                    for prova in (codigo, chave):
                        self.assertEqual(entrar(prova), (200, cookie, {"url": "/app/"}))
                        metodo, rota, corpo, internos = roteador.request.call_args.args
                        self.assertEqual((metodo, rota), ("POST", "/interno/entrada-cadastro"))
                        self.assertEqual(json.loads(corpo), {"slug": self.dados["slug"],
                                                             "pedido": self.app.digest("token", dados["token"])})
                        self.assertEqual(internos["X-MarkCloud-Cadastro"], "credencial-ficticia")
                    resposta.status = 410
                    self.assertEqual(entrar(chave)[:2], (410, None))
                finally:
                    server.shutdown()
                    thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
