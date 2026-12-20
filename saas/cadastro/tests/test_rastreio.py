"""Origem da chegada (UTM, fbclid, cookies da Meta), pixel no navegador e aviso da conversão ao webhook do CRM."""
import json
import os
import re
import tempfile
import threading
import unittest
from dataclasses import replace
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from configuracao import Config
from main import Handler
from rastreio import ORIGEM, Rastreio, extrair_origem, novo_evento_id, pixel_valido, webhook_valido
from servico import Cadastro
from tests.test_cadastro import AsaasFalso, CLI, SMTPFalso
from verificador import buscar, processar_fila

WEBHOOK = "https://crm.example.invalid/gancho/codigo-ficticio"
ORIGEM_ENVIO = {"utm_source": "meta", "utm_medium": "paid", "utm_campaign": "campanha-ficticia",
                "utm_content": "anuncio-ficticio", "utm_term": "termo", "fbclid": "IwY2xjawFicticio",
                "fbc": "fb.1.1700000000.IwY2xjawFicticio", "fbp": "fb.1.1700000000.1234567890",
                "url": "https://crm.markcloud.com.br/"}


def servir_gancho(status=200):
    """Webhook falso do CRM: devolve o endereço, a lista do que recebeu (caminho, cabeçalhos, corpo) e o servidor."""
    recebidos = []

    class Gancho(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_POST(self):
            corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            recebidos.append((self.path, {k.lower(): v for k, v in self.headers.items()}, json.loads(corpo)))
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Gancho)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/gancho/codigo-ficticio", recebidos, server


class ValidadoresTest(unittest.TestCase):
    def test_pixel_e_webhook_vazios_ou_invalidos(self):
        for valor in (None, "", "  "):
            self.assertEqual((pixel_valido(valor), webhook_valido(valor)), ("", ""), valor)
        self.assertEqual(pixel_valido(" 1234567890 "), "1234567890")
        for valor in ("abc", "12 34", "123-4", "1" * 31, "1.0"):
            with self.subTest(pixel=valor):
                with self.assertRaises(ValueError) as erro:
                    pixel_valido(valor)
                self.assertIn("CADASTRO_META_PIXEL_ID", str(erro.exception))
        self.assertEqual(webhook_valido(WEBHOOK), WEBHOOK)
        self.assertEqual(webhook_valido("http://127.0.0.1:8787/gancho/x"), "http://127.0.0.1:8787/gancho/x")
        for valor in ("http://example.com/gancho/x", "https://user:senha@example.com/x", "https://example.com/x?t=1",
                      "https://example.com/x#f", "ftp://example.com/x", "example.com/x", "https://exa mple.com/x",
                      "https://example.com/x\ny", "https://" + "a" * 500):
            with self.subTest(webhook=valor):
                with self.assertRaises(ValueError) as erro:
                    webhook_valido(valor)
                self.assertIn("CADASTRO_META_WEBHOOK_URL", str(erro.exception))

    def test_origem_guarda_so_campos_conhecidos_limpos_e_limitados(self):
        origem = extrair_origem({"utm_source": "  meta\n", "fbclid": "x" * 600, "fbc": 123, "ip": "192.0.2.5",
                                 "nome": "Pessoa Fictícia", "url": " https://crm.markcloud.com.br/ ", "meta_evento": "Lead"})
        self.assertEqual(origem, {"utm_source": "meta", "fbclid": "x" * 512, "url": "https://crm.markcloud.com.br/"})
        self.assertEqual(extrair_origem("texto"), {})
        self.assertTrue(re.fullmatch(r"[0-9a-f]{32}", novo_evento_id()))
        self.assertNotEqual(novo_evento_id(), novo_evento_id())


class RastreioTest(unittest.TestCase):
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
        cfg = Config(b"c" * 32, "crm.markcloud.com.br", root, root / "unix.sock", tenants, root / "smtp.conf",
                     "2.0", "1.0", "http://127.0.0.1:8787", "ficticio")
        self.enviados = []      # (endereço, corpo, cabeçalhos) de cada tentativa do aviso
        self.falha = None

        def postar(endereco, corpo, cabecalhos=()):
            self.enviados.append((endereco, corpo, {k.lower(): v for k, v in dict(cabecalhos).items()}))
            if self.falha:
                raise self.falha

        rastreio = Rastreio(cfg, postar=postar, tentativas=2, pausa=0)
        self.smtp, self.cli, self.asaas = SMTPFalso(), CLI(), AsaasFalso()
        self.app = Cadastro(cfg, mailer=self.smtp, markctl=self.cli, cobranca=self.asaas, rastreio=rastreio,
                            clock=lambda: self.agora)
        self.ip = self.app.digest("ip", "192.0.2.5")
        self.dados = {
            "slug": "loja-ficticia", "empresa": "Loja Fictícia", "nome": "Pessoa Fictícia",
            "segmento": "Varejo e loja", "cargo": "Dono(a) ou sócio(a)",
            "email": "cadastro@example.invalid", "whatsapp": "(11) 90000-0000", "whatsapp_pais": "BR",
            "senha": "SenhaFicticia44", "confirmar_senha": "SenhaFicticia44", "empresa_site": "",
            "aceite": True, "termos_versao": "2.0", "privacidade_versao": "1.0",
        }

    def meta(self, pixel="", webhook=WEBHOOK):
        """Aplica as duas variáveis como o systemd as entregaria ao serviço."""
        self.app.config = self.app.rastreio.config = replace(self.app.config, meta_pixel_id=pixel, meta_webhook_url=webhook)
        return self.app.config

    def iniciar(self, **campos):
        cadastro = self.app.iniciar(self.dados | campos, self.ip)
        codigo = re.search(r"\b[0-9]{6}\b", self.smtp.mensagens[-1][2]).group()
        return cadastro | {"codigo": codigo}

    def confirmar(self, cadastro, ip_pessoa="", user_agent=""):
        return self.app.confirmar(cadastro, self.ip, ip_pessoa, user_agent)

    def esperar(self):
        """Espera as threads de aviso ao webhook terminarem."""
        for thread in threading.enumerate():
            if thread.name == "rastreio-cadastro":
                thread.join(timeout=5)

    def entregas(self):
        """(corpo, cabeçalhos) de cada tentativa do aviso, depois que as threads terminam."""
        self.esperar()
        return [(corpo, cabecalhos) for _, corpo, cabecalhos in self.enviados]

    def guardado(self, slug="loja-ficticia"):
        with self.app.conexao() as conn:
            return conn.execute("SELECT origem, meta_event_id FROM cadastros WHERE slug=?", (slug,)).fetchone()

    def test_sem_as_variaveis_nada_da_meta_sai(self):
        self.assertFalse(self.app.config.meta_pixel_id or self.app.config.meta_webhook_url)
        self.assertNotIn("meta_pixel_id", self.app.configuracao_publica())
        cadastro = self.iniciar(**ORIGEM_ENVIO, ip="192.0.2.9", user_agent="Navegador/1.0", meta_evento="Lead")
        resposta = self.confirmar(cadastro, "192.0.2.5", "Navegador/1.0")
        self.assertEqual(resposta["estado"], "criando")
        self.assertNotIn("event_id", resposta)
        self.assertNotIn("event_id", self.app.progresso({"token": cadastro["token"]}, self.ip))
        self.assertEqual(self.entregas(), [])
        origem, evento = self.guardado()
        self.assertEqual(json.loads(origem), ORIGEM_ENVIO)
        self.assertTrue(re.fullmatch(r"[0-9a-f]{32}", evento))

    def test_sem_pixel_o_webhook_recebe_a_origem_sem_nada_da_meta(self):
        self.meta()
        self.assertNotIn("meta_pixel_id", self.app.configuracao_publica())
        cadastro = self.iniciar(**ORIGEM_ENVIO, ip="192.0.2.9", user_agent="Navegador/1.0", meta_evento="Lead",
                                event_id="evento-do-navegador")
        resposta = self.confirmar(cadastro, "192.0.2.5", "Navegador/1.0")
        self.assertNotIn("event_id", resposta)
        (corpo, cabecalhos), = self.entregas()
        self.assertEqual(cabecalhos["idempotency-key"], corpo["event_id"])
        self.assertEqual(corpo, {
            "nome": "Pessoa Fictícia", "telefone": "+5511900000000", "email": "cadastro@example.invalid",
            "origem": ORIGEM, "event_id": self.guardado()[1], "url": "https://crm.markcloud.com.br/",
            "utm_source": "meta", "utm_medium": "paid", "utm_campaign": "campanha-ficticia",
            "utm_content": "anuncio-ficticio", "utm_term": "termo", "fbclid": "IwY2xjawFicticio",
        })
        self.assertEqual(self.enviados[0][0], WEBHOOK)

    def test_com_pixel_o_webhook_recebe_o_mesmo_event_id_da_resposta(self):
        self.meta(pixel="123456789012345")
        self.assertEqual(self.app.configuracao_publica()["meta_pixel_id"], "123456789012345")
        cadastro = self.iniciar(**ORIGEM_ENVIO)
        resposta = self.confirmar(cadastro, "192.0.2.5", "NavegadorFicticio/1.0")
        (corpo, cabecalhos), = self.entregas()
        self.assertEqual(resposta["event_id"], corpo["event_id"])
        self.assertEqual(cabecalhos["idempotency-key"], corpo["event_id"])
        self.assertEqual(corpo, {
            "nome": "Pessoa Fictícia", "telefone": "+5511900000000", "email": "cadastro@example.invalid",
            "origem": ORIGEM, "event_id": resposta["event_id"], **ORIGEM_ENVIO,
            "meta_evento": "CompleteRegistration", "ip": "192.0.2.5", "user_agent": "NavegadorFicticio/1.0",
        })
        # A consulta de status devolve o mesmo event_id: a página o usa para não marcar o pixel em dobro.
        self.assertEqual(self.app.progresso({"token": cadastro["token"]}, self.ip)["event_id"], corpo["event_id"])

    def test_pelo_link_do_email_o_aviso_leva_o_mesmo_event_id(self):
        self.meta(pixel="123456789012345")
        self.iniciar(utm_campaign="campanha-do-link")
        chave = re.search(r"#confirmar=([A-Za-z0-9_-]{43})", self.smtp.mensagens[-1][2]).group(1)
        resposta = self.app.confirmar_link({"chave": chave}, self.ip, "192.0.2.6", "NavegadorDoLink/2.0")
        (corpo, _), = self.entregas()
        self.assertEqual(resposta["event_id"], corpo["event_id"])
        self.assertEqual((corpo["utm_campaign"], corpo["ip"], corpo["user_agent"], corpo["meta_evento"]),
                         ("campanha-do-link", "192.0.2.6", "NavegadorDoLink/2.0", "CompleteRegistration"))
        self.assertTrue(processar_fila(self.app))
        self.assertEqual(self.entregas(), [(corpo, _)])   # a fila não avisa de novo

    def test_falha_do_webhook_nao_derruba_o_cadastro(self):
        self.meta(pixel="123456789012345")
        self.falha = OSError("sem rede")
        cadastro = self.iniciar()
        with self.assertLogs(level="WARNING") as logs:
            resposta = self.confirmar(cadastro, "192.0.2.5", "Navegador/1.0")
            entregas = self.entregas()
        self.assertEqual(resposta["estado"], "criando")
        self.assertEqual(len(entregas), 2)   # duas tentativas, com o mesmo event_id
        self.assertEqual(entregas[0][0]["event_id"], entregas[1][0]["event_id"])
        self.assertTrue(processar_fila(self.app))
        self.assertEqual(buscar(self.app, "loja-ficticia")["estado"], "gratis")
        log = "\n".join(logs.output)
        self.assertIn("não entregue (OSError)", log)
        for dado_pessoal in ("cadastro@example.invalid", "90000-0000", "Pessoa Fictícia", "192.0.2.5",
                             "Navegador/1.0", resposta["event_id"], WEBHOOK):
            self.assertNotIn(dado_pessoal, log)

    def test_corpo_imprevisto_nao_derruba_o_cadastro(self):
        self.meta(pixel="123")
        cadastro = self.iniciar()
        with patch.object(self.app.rastreio, "corpo", side_effect=KeyError("nome")):
            with self.assertLogs(level="ERROR"):
                self.assertEqual(self.confirmar(cadastro)["estado"], "criando")
        self.assertEqual(self.entregas(), [])

    def test_webhook_http_real_recebe_o_json_uma_vez(self):
        endereco, recebidos, servidor = servir_gancho()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.app.rastreio = Rastreio(self.meta(pixel="1234567890", webhook=endereco))
        resposta = self.confirmar(self.iniciar(**ORIGEM_ENVIO), "192.0.2.5", "Navegador/1.0")
        self.esperar()
        (caminho, cabecalhos, corpo), = recebidos
        self.assertEqual(caminho, "/gancho/codigo-ficticio")
        self.assertEqual(cabecalhos["content-type"], "application/json")
        self.assertEqual(cabecalhos["idempotency-key"], corpo["event_id"])
        self.assertEqual(corpo["event_id"], resposta["event_id"])
        self.assertEqual(corpo["meta_evento"], "CompleteRegistration")
        self.assertEqual(corpo["url"], "https://crm.markcloud.com.br/")

    def test_webhook_http_real_com_erro_tenta_de_novo_e_nao_derruba(self):
        endereco, recebidos, servidor = servir_gancho(status=500)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.app.rastreio = Rastreio(self.meta(pixel="1234567890", webhook=endereco), tentativas=2, pausa=0)
        cadastro = self.iniciar()
        with self.assertLogs(level="WARNING") as logs:
            self.assertEqual(self.confirmar(cadastro)["estado"], "criando")
            self.esperar()
        self.assertEqual(len(recebidos), 2)
        self.assertIn("não entregue (HTTPError)", "\n".join(logs.output))
        self.assertTrue(processar_fila(self.app))

    def test_webhook_recusado_nao_segue_redirecionamento(self):
        endereco, recebidos, servidor = servir_gancho(status=302)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.app.rastreio = Rastreio(self.meta(pixel="1234567890", webhook=endereco), tentativas=1)
        with self.assertLogs(level="WARNING") as logs:
            self.confirmar(self.iniciar())
            self.esperar()
        self.assertEqual(len(recebidos), 1)
        self.assertIn("não entregue (HTTPError)", "\n".join(logs.output))

    def test_cadastro_antigo_sem_origem_nem_event_id_recebe_os_do_servidor(self):
        self.meta(pixel="1234567890")
        cadastro = self.iniciar()
        with self.app.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET origem=NULL, meta_event_id=''")
        resposta = self.confirmar(cadastro)
        (corpo, _), = self.entregas()
        self.assertEqual(resposta["event_id"], corpo["event_id"])
        self.assertEqual(corpo["url"], "https://crm.markcloud.com.br/")
        self.assertNotIn("utm_source", corpo)

    def test_http_passa_o_ip_e_o_navegador_da_pessoa_e_cabe_no_limite_da_api(self):
        self.meta(pixel="1234567890")
        cadastro = self.iniciar(**ORIGEM_ENVIO)
        corpo = json.dumps({"token": cadastro["token"], "codigo": cadastro["codigo"]}).encode()
        envio = json.dumps(self.dados | ORIGEM_ENVIO, ensure_ascii=False).encode()
        self.assertLessEqual(len(envio), 4096)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.cadastro = self.app
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            headers = {"Content-Type": "application/json", "X-Cadastro-IP": "::ffff:192.0.2.5",
                       "Origin": self.app.config.origem, "User-Agent": "NavegadorFicticio/1.0"}
            with closing(HTTPConnection(*server.server_address, timeout=3)) as con:
                try:
                    con.request("POST", "/api/cadastro/confirmar", corpo, headers)
                    resposta = con.getresponse()
                    situacao = json.loads(resposta.read())
                    self.assertEqual(resposta.status, 200)
                finally:
                    server.shutdown()
                    thread.join(timeout=2)
        (aviso, cabecalhos), = self.entregas()
        self.assertEqual((aviso["ip"], aviso["user_agent"]), ("192.0.2.5", "NavegadorFicticio/1.0"))
        self.assertEqual(aviso["event_id"], situacao["event_id"])
        self.assertEqual(cabecalhos["idempotency-key"], situacao["event_id"])
        # Os outros pontos da API continuam sem receber o IP em texto nem o navegador.
        with patch.object(self.app, "iniciar", return_value={"ok": True}) as iniciar, patch.object(self.app, "progresso", return_value={"estado": "pendente"}) as progresso:
            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                server.cadastro = self.app
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                with closing(HTTPConnection(*server.server_address, timeout=3)) as con:
                    try:
                        con.request("POST", "/api/cadastro/iniciar", "{}", headers)
                        con.getresponse().read()
                        con.request("POST", "/api/cadastro/status", '{"token": "x"}', headers)
                        con.getresponse().read()
                    finally:
                        server.shutdown()
                        thread.join(timeout=2)
            iniciar.assert_called_once()
            progresso.assert_called_once()
            self.assertEqual(len(iniciar.call_args.args), 2)
            self.assertEqual(len(progresso.call_args.args), 2)

    def test_config_le_as_variaveis_de_ambiente(self):
        config = self.app.config.dados / "teste.conf"
        config.write_text("CADASTRO_CHAVE=" + "42" * 32 + "\nTERMOS_VERSAO=1.0\nPRIVACIDADE_VERSAO=1.0\n",
                          encoding="utf-8")
        with patch.dict(os.environ, {"CADASTRO_META_PIXEL_ID": " 1234567890 ", "CADASTRO_META_WEBHOOK_URL": WEBHOOK}):
            carregada = Config.carregar(config)
        self.assertEqual((carregada.meta_pixel_id, carregada.meta_webhook_url), ("1234567890", WEBHOOK))
        with patch.dict(os.environ, {}, clear=True):
            carregada = Config.carregar(config)
        self.assertEqual((carregada.meta_pixel_id, carregada.meta_webhook_url), ("", ""))
        for nome, valor in (("CADASTRO_META_PIXEL_ID", "abc"), ("CADASTRO_META_WEBHOOK_URL", "http://example.com/g")):
            with self.subTest(variavel=nome), patch.dict(os.environ, {nome: valor}):
                with self.assertRaises(ValueError) as erro:
                    Config.carregar(config)
                self.assertIn(nome, str(erro.exception))

    def test_pagina_e_servico_nao_tem_pixel_nem_endereco_do_crm_fixos(self):
        cadastro = Path(__file__).resolve().parents[1]
        site = cadastro.parents[1] / "site"
        html = (site / "index.html").read_text(encoding="utf-8")
        js = (site / "assets/cadastro.js").read_text(encoding="utf-8")
        self.assertIn('assets/cadastro.js?v=9"', html)
        # Nada da Meta no HTML estático: o script só entra pela configuração da API.
        for pagina in ("index.html", "cadastro/index.html"):
            texto = (site / pagina).read_text(encoding="utf-8").lower()
            self.assertNotIn("facebook", texto, pagina)
            self.assertNotIn("fbq", texto, pagina)
        self.assertNotRegex(js, r"fbq\(['\"]init['\"],\s*['\"]")
        self.assertIn("config?.meta_pixel_id", js)
        self.assertIn("CompleteRegistration", js)
        self.assertIn("{ eventID: eventId }", js)
        self.assertEqual(len(re.findall(r"facebook\.net", js)), 1)
        # Nenhum endereço de webhook escrito no código; a variável chega pela unit do systemd.
        for modulo in ("rastreio.py", "servico.py", "configuracao.py", "main.py"):
            codigo = (cadastro / modulo).read_text(encoding="utf-8")
            self.assertNotRegex(codigo, r"https?://[^\"'\s]*(gancho|hook)", modulo)
        unit = (cadastro / "systemd/markcloud-cadastro.service").read_text(encoding="utf-8")
        self.assertIn("EnvironmentFile=-/etc/markcloud/cadastro.env", unit)
        self.assertIn("CADASTRO_META_PIXEL_ID", (cadastro / "cadastro.conf.example").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
