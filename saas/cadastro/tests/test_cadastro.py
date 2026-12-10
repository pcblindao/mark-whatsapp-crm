import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cobranca_cliente import Cobranca
from configuracao import Config
from dataclasses import replace
from main import Handler
from regras import ErroCadastro
from servico import Cadastro, DIA, HORA, MINUTO
from verificador import atualizar_prazos, buscar, processar_fila


class SMTPFalso:
    def __init__(self):
        self.mensagens = []
        self.falha = False

    def enviar(self, destino, assunto, corpo):
        if self.falha:
            raise OSError()
        self.mensagens.append((destino, assunto, corpo))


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
        tenants = root / "tenants"
        tenants.mkdir()
        self.agora = 2_000_000_000
        cfg = Config(
            b"c" * 32, "crm.markcloud.com.br", root, root / "unix.sock", tenants, root / "smtp.conf",
            "1.0", "1.0", "http://127.0.0.1:8787", "ficticio",
        )
        self.smtp = SMTPFalso()
        self.cli = CLI()
        self.asaas = AsaasFalso()
        self.app = Cadastro(cfg, mailer=self.smtp, markctl=self.cli, cobranca=self.asaas, clock=lambda: self.agora)
        self.ip = self.app.digest("ip", "192.0.2.5")
        self.dados = {
            "slug": "loja-ficticia", "empresa": "Loja Fictícia", "nome": "Pessoa Fictícia",
            "email": "cadastro@example.invalid", "whatsapp": "(11) 90000-0000",
            "senha": "SenhaFicticia44", "aceite": True, "termos_versao": "1.0", "privacidade_versao": "1.0",
        }

    def captcha(self, ip=None):
        desafio = self.app.captcha(ip or self.ip)
        a, b = map(int, desafio["pergunta"].split(" + "))
        return {"captcha_id": desafio["id"], "captcha_resposta": str(a + b)}

    def iniciar(self, **dados):
        cadastro = self.app.iniciar(self.dados | dados | self.captcha(), self.ip)
        codigo = re.search(r"\b[0-9]{6}\b", self.smtp.mensagens[-1][2]).group()
        return cadastro | {"codigo": codigo}

    def criar(self):
        dados = self.iniciar()
        self.app.confirmar(dados, self.ip)
        self.assertTrue(processar_fila(self.app))
        return dados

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
        self.assertTrue(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])

    def test_captcha_vinculado_ao_ip_consumido_e_expira(self):
        dados = self.dados | self.captcha()
        with self.assertRaises(ErroCadastro):
            self.app.iniciar(dados, "outro-ip")
        self.app.iniciar(dados, self.ip)
        with self.assertRaisesRegex(ErroCadastro, "Confira a soma"):
            self.app.iniciar(dados, self.ip)
        vencido = self.dados | self.captcha()
        self.agora += 5 * MINUTO
        with self.assertRaisesRegex(ErroCadastro, "Confira a soma"):
            self.app.iniciar(vencido, self.ip)

    def test_ip_e_email_tem_limites_independentes(self):
        for _ in range(10):
            with self.assertRaises(ErroCadastro):
                self.app.iniciar({}, self.ip)
        with self.assertRaises(ErroCadastro) as error:
            self.app.iniciar({}, self.ip)
        self.assertEqual(error.exception.status, 429)
        for i in range(3):
            ip = f"ip-{i}"
            dados = self.app.iniciar(self.dados | self.captcha(ip), ip)
            self.app.cancelar(dados, ip)
        with self.assertRaises(ErroCadastro) as error:
            self.app.iniciar(self.dados | self.captcha("novo-ip"), "novo-ip")
        self.assertEqual(error.exception.status, 429)

    def test_email_e_whatsapp_normalizados_impedem_segundo_teste(self):
        self.criar()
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
        self.assertEqual(erro.exception.status, 410)
        self.assertFalse(processar_fila(self.app))
        self.app.cancelar(dados, self.ip)
        outro = self.iniciar()
        self.agora += 15 * MINUTO
        with self.assertRaises(ErroCadastro):
            self.app.confirmar(outro, self.ip)

    def test_falha_smtp_libera_reserva(self):
        self.smtp.falha = True
        with self.assertRaises(ErroCadastro) as erro:
            self.iniciar()
        self.assertEqual(erro.exception.status, 503)
        self.assertTrue(self.app.disponivel(self.dados["slug"], self.ip)["disponivel"])
        self.smtp.falha = False
        self.criar()

    def test_aceite_exige_versoes_atualizadas(self):
        for dados in ({"aceite": False}, {"termos_versao": "0.9"}):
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
        self.assertEqual(args, ("novo", self.dados["slug"], "--plano", "teste", "--cadastro-stdin"))
        self.assertNotIn(self.dados["senha"], entrada)
        algoritmo, iteracoes, salt, hash_guardado = json.loads(entrada)["senha_hash"].split("$")
        self.assertEqual(algoritmo, "pbkdf2_sha256")
        self.assertEqual(hash_guardado, hashlib.pbkdf2_hmac(
            "sha256", self.dados["senha"].encode(), bytes.fromhex(salt), int(iteracoes),
        ).hex())
        row = buscar(self.app, self.dados["slug"])
        self.assertIsNone(row["senha_hash"])
        self.assertEqual(row["trial_expira_em"], self.agora + DIA)
        self.assertTrue(self.app.progresso(dados, self.ip)["url"].endswith("/login"))

    def test_aviso_limite_exato_bloqueio_e_marca_sem_excluir(self):
        self.criar()
        slug = self.dados["slug"]
        self.agora += DIA - 2 * HORA - 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 1)
        self.agora += 1
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 2)
        self.assertIn("/planos/?conta=" + slug, self.smtp.mensagens[-1][2])
        self.agora += 2 * HORA - 1
        self.assertEqual(self.app.acesso(slug), 204)
        self.agora += 1
        self.assertEqual(self.app.acesso(slug), 303)
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(self.cli.comandos[-1][0], ("suspender", slug, "--motivo", "teste-expirado"))
        self.assertEqual(len(self.smtp.mensagens), 3)
        self.agora += 15 * DIA
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(buscar(self.app, slug)["marcado_exclusao_em"], self.agora)
        self.assertEqual([a[0] for a, _ in self.cli.comandos], ["novo", "suspender"])

    def test_suspensao_e_smtp_com_falhas_sao_repetiveis(self):
        self.criar()
        self.agora += DIA
        self.cli.falha = "suspender"
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(len(self.smtp.mensagens), 1)
        self.cli.falha = ""
        self.smtp.falha = True
        with self.assertLogs(level="ERROR"):
            self.assertEqual(atualizar_prazos(self.app), 1)
        self.assertEqual(buscar(self.app, self.dados["slug"])["estado"], "bloqueado")
        self.smtp.falha = False
        self.assertEqual(atualizar_prazos(self.app), 0)
        self.assertEqual(len(self.smtp.mensagens), 2)
        self.assertEqual(len(self.cli.comandos), 3)

    def test_checkout_protegido_prepara_registro_e_chama_asaas(self):
        dados = self.criar()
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
        self.criar()
        self.app.enviar_link_checkout({"slug": self.dados["slug"]}, self.ip)
        destino, _, mensagem = self.smtp.mensagens[-1]
        self.assertEqual(destino, self.dados["email"])
        token = re.search(r"#chave=([A-Za-z0-9_-]{43})", mensagem).group(1)
        self.assertEqual(self.app.checkout(self.pedido(token), self.ip)["estado"], "preparando")
        self.agora += 30 * MINUTO
        with self.assertRaises(ErroCadastro) as erro:
            self.app.checkout(self.pedido(token), self.ip)
        self.assertEqual(erro.exception.status, 403)

    def test_conversao_confirmada_antes_da_expiracao_espera_marca_ativa(self):
        dados = self.criar()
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

    def test_quitacao_apos_bloqueio_limpa_marca_de_exclusao(self):
        dados = self.criar()
        self.agora += 16 * DIA
        atualizar_prazos(self.app)
        slug = self.dados["slug"]
        self.assertIsNotNone(buscar(self.app, slug)["marcado_exclusao_em"])
        self.app.checkout(self.pedido(dados["token"]), self.ip)
        processar_fila(self.app)
        self.asaas.pago = True
        pasta = self.app.config.tenants / slug
        pasta.mkdir()
        (pasta / "assinatura-ativa").write_text("essencial\t3\t2\n", encoding="utf-8")
        atualizar_prazos(self.app)
        self.assertIsNone(buscar(self.app, slug)["marcado_exclusao_em"])

    def test_protocolo_privado_de_cobranca_e_validacao_da_fatura(self):
        recebidos = []

        class BillingHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                recebido = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                recebidos.append((self.path, self.headers["X-MarkCloud-Token"], recebido))
                payload = {"teste_convertido": True} if self.path.endswith("/status") else {
                    "url_pagamento": recebido.get("fatura", "https://sandbox.asaas.com/i/ficticio"),
                }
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
                self.assertEqual(cliente.checkout({"slug": "loja-ficticia"}), "https://sandbox.asaas.com/i/ficticio")
                self.assertEqual(recebidos[-1][0], "/interno/checkout")
                with self.assertRaises(ErroCadastro):
                    cliente.checkout({"fatura": "https://sandbox.asaas.com.example.invalid/i/ficticio"})
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_http_origem_e_limite_exato(self):
        self.criar()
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


if __name__ == "__main__":
    unittest.main()
