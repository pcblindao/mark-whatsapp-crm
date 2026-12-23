"""Ensaio local com CADDY_TEST_BIN e sockets Unix, sem acessar serviços externos."""
import http.client
import json
import os
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CADDY = os.environ.get("CADDY_TEST_BIN")
ENTRADA = Path(__file__).resolve().parents[2] / "edge/entrada.caddy"


class PainelDeTeste(BaseHTTPRequestHandler):
    def do_POST(self):
        self.do_GET()

    def do_GET(self):
        dados = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.chamadas.append((self.command, self.path, self.headers, dados))
        corpo = b"data: exemplo\n\n" if self.command == "GET" else b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if self.command == "GET" else "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Mcp-Session-Id", "sessao-do-mcp")
        self.send_header("Set-Cookie", "painel_sessao=ficticia")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):
        pass


@unittest.skipUnless(CADDY and hasattr(socketserver, "UnixStreamServer"), "requer CADDY_TEST_BIN em Unix")
class CaddyMCPTest(unittest.TestCase):
    def servir(self, servidor):
        self.addCleanup(servidor.server_close)
        thread = threading.Thread(target=servidor.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(servidor.shutdown)
        return servidor

    def setUp(self):
        from servico import Controle, DOMINIO, ORIGEM, Handler, Servidor

        self.origem = ORIGEM
        self.host = f"loja-teste.{DOMINIO}"
        self.matriz_host = DOMINIO
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="mcp-caddy-")))
        self.loja = self.servir(ThreadingHTTPServer(("127.0.0.1", 0), PainelDeTeste))
        self.matriz = self.servir(ThreadingHTTPServer(("127.0.0.1", 0), PainelDeTeste))
        self.loja.chamadas, self.matriz.chamadas = [], []
        indice = self.raiz / "contas.json"
        indice.write_text(json.dumps({
            "loja-teste": {"host": self.host, "teste": False},
            "matriz-teste": {"host": self.matriz_host, "teste": False},
            "bloqueada": {"bloqueado": True},
        }), encoding="utf-8")
        caminho_socket = self.raiz / "entrada.sock"
        entrada = Servidor(str(caminho_socket), Handler)
        entrada.controle = Controle(b"chave-ficticia", arquivo=indice, db=self.raiz / "sessoes.sqlite3")
        self.servir(entrada)

        with socket.socket() as reserva:
            reserva.bind(("127.0.0.1", 0))
            self.porta = reserva.getsockname()[1]
        # Em produção os nomes crm-* são resolvidos pelo Docker.
        trecho = ENTRADA.read_text(encoding="utf-8").replace(
            "/etc/caddy/entrada-run/entrada.sock", str(caminho_socket),
        ).replace("{http.request.header.X-MarkCloud-Upstream}:8780", "127.0.0.1:{porta_teste}")
        conf = self.raiz / "Caddyfile"
        conf.write_text(f"""{{
    admin off
    persist_config off
}}
http://127.0.0.1:{self.porta} {{
    bind 127.0.0.1
    map {{http.request.header.X-MarkCloud-Upstream}} {{porta_teste}} {{
        crm-loja-teste {self.loja.server_port}
        crm-matriz-teste {self.matriz.server_port}
        default 0
    }}
    {trecho}
    handle {{
        respond 404
    }}
}}
""", encoding="utf-8")
        self.validar(conf)
        log = self.raiz / "caddy.log"
        with log.open("wb") as saida:
            self.caddy = subprocess.Popen([CADDY, "run", "--config", str(conf)], stdout=saida, stderr=saida)
        self.addCleanup(self.encerrar_caddy)
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", self.porta), timeout=0.2):
                    return
            except OSError:
                if self.caddy.poll() is not None:
                    break
                time.sleep(0.1)
        self.fail(log.read_text(encoding="utf-8", errors="replace"))

    def validar(self, conf):
        resultado = subprocess.run([CADDY, "validate", "--config", str(conf)], capture_output=True, text=True, timeout=10)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def encerrar_caddy(self):
        self.caddy.terminate()
        try:
            self.caddy.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.caddy.kill()
            self.caddy.wait(timeout=5)

    def pedir(self, metodo, caminho, cabecalhos=(), corpo=None):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=4)
        try:
            conexao.putrequest(metodo, caminho)
            for nome, valor in cabecalhos:
                conexao.putheader(nome, valor)
            if corpo is not None:
                conexao.putheader("Content-Length", str(len(corpo)))
            conexao.endheaders(corpo)
            resposta = conexao.getresponse()
            return resposta.status, resposta.headers, resposta.read()
        finally:
            conexao.close()

    def test_post_preserva_protocolo_e_ignora_cabecalhos_de_roteamento(self):
        mcp = {"Authorization": "Bearer exemplo", "Accept": "application/json, text/event-stream",
               "Content-Type": "application/json", "Mcp-Session-Id": "sessao-do-cliente",
               "Mcp-Protocol-Version": "versao-do-cliente", "Last-Event-ID": "evento-anterior"}
        falsos = {"X-MarkCloud-Caminho": "/mcp/matriz-teste", "X-MarkCloud-Upstream": "crm-matriz-teste",
                  "X-MarkCloud-Host": self.matriz_host, "X-WhatsApp-Account-ID": "outra",
                  "X-Forwarded-Host": "example.invalid", "X-Forwarded-For": "192.0.2.1",
                  "X-Forwarded-Proto": "https", "Forwarded": "host=example.invalid", "Cookie": "sessao=ficticia"}
        corpo = b'{"jsonrpc":"2.0","method":"ping","id":1}'
        status, resposta, _ = self.pedir("POST", "/mcp/loja-teste", (mcp | falsos | {"Origin": self.origem}).items(), corpo)
        self.assertEqual(status, 200)
        self.assertEqual(resposta["Mcp-Session-Id"], "sessao-do-mcp")
        self.assertIsNone(resposta["Set-Cookie"])
        self.assertEqual(resposta["Cache-Control"], "private, no-store")
        self.assertFalse(self.matriz.chamadas)
        [(metodo, caminho, headers, dados)] = self.loja.chamadas
        self.assertEqual((metodo, caminho, dados), ("POST", "/mcp", corpo))
        self.assertEqual({nome: headers[nome] for nome in mcp}, mcp)
        self.assertEqual(headers["Host"], self.host)
        self.assertEqual(headers["Origin"], f"https://{self.host}")
        self.assertEqual(headers["X-Forwarded-Host"], self.host)
        self.assertEqual(headers["X-Forwarded-For"], "127.0.0.1")
        self.assertEqual(headers["X-Forwarded-Proto"], "http")
        for nome in falsos.keys() - {"X-Forwarded-Host", "X-Forwarded-For", "X-Forwarded-Proto"}:
            self.assertIsNone(headers[nome], nome)

    def test_get_sem_origin_entrega_sse_da_matriz(self):
        status, headers, corpo = self.pedir("GET", "/mcp/matriz-teste", [("Accept", "text/event-stream")])
        self.assertEqual((status, headers["Content-Type"], corpo), (200, "text/event-stream", b"data: exemplo\n\n"))
        self.assertFalse(self.loja.chamadas)
        [(metodo, caminho, enviados, _)] = self.matriz.chamadas
        self.assertEqual((metodo, caminho, enviados["Host"]), ("GET", "/mcp", self.matriz_host))
        self.assertIsNone(enviados["Origin"])

    def test_rejeicoes_na_borda_nunca_consultam_o_painel(self):
        for metodo in ("OPTIONS", "HEAD", "DELETE", "PUT", "PATCH"):
            status, headers, _ = self.pedir(metodo, "/mcp/loja-teste")
            self.assertEqual((status, headers["Allow"]), (405, "GET, POST"), metodo)
        for caminho in ("/mcp", "/mcp/ausente", "/mcp/bloqueada", "/mcp/loja-teste/", "/mcp/loja%2dteste",
                        "/mcp/loja-teste/api", "/mcp/loja-teste?x=1", "/interno/mcp-rota"):
            self.assertEqual(self.pedir("GET", caminho)[0], 404, caminho)
        for headers in [[("Origin", "https://example.invalid"), ("Connection", "Origin")],
                        [("Origin", self.origem), ("Origin", self.origem)],
                        [("Origin", "")]]:
            self.assertEqual(self.pedir("GET", "/mcp/loja-teste", headers)[0], 403, headers)
        self.assertEqual(self.pedir("GET", "/app/")[0], 303)
        self.assertFalse(self.loja.chamadas)
        self.assertFalse(self.matriz.chamadas)


CODIGO = "0123456789abcdef0123456789abcdef"


@unittest.skipUnless(CADDY and hasattr(socketserver, "UnixStreamServer"), "requer CADDY_TEST_BIN em Unix")
class CaddyWebhookTest(CaddyMCPTest):
    """Webhooks públicos por empresa (/<empresa>/gancho/<código> e /<empresa>/webhook/whatsapp/<código>)."""

    def test_gancho_chega_na_empresa_certa_sem_credenciais_do_visitante(self):
        enviados = {"Idempotency-Key": "evento-1", "X-Webhook-Event-Id": "evento-1", "Content-Type": "application/json"}
        falsos = {"Cookie": "sessao=ficticia", "Authorization": "Bearer exemplo", "X-MarkCloud-Upstream": "crm-matriz-teste",
                  "X-MarkCloud-Host": self.matriz_host, "X-MarkCloud-Nativo": "falso"}
        corpo = b'{"telefone":"11999990000"}'
        status, resposta, _ = self.pedir("POST", f"/loja-teste/gancho/{CODIGO}", (enviados | falsos).items(), corpo)
        self.assertEqual(status, 200)
        self.assertIsNone(resposta["Set-Cookie"])
        self.assertFalse(self.matriz.chamadas)
        [(metodo, caminho, headers, dados)] = self.loja.chamadas
        self.assertEqual((metodo, caminho, dados), ("POST", f"/gancho/{CODIGO}", corpo))
        self.assertEqual(headers["Host"], self.host)
        for nome, valor in enviados.items():
            self.assertEqual(headers[nome], valor)
        for nome in falsos:
            self.assertIsNone(headers[nome], nome)

    def test_whatsapp_oficial_preserva_consulta_e_assinatura(self):
        consulta = "hub.mode=subscribe&hub.verify_token=abc&hub.challenge=123"
        status, _, _ = self.pedir("GET", f"/loja-teste/webhook/whatsapp/{CODIGO}?{consulta}")
        self.assertEqual(status, 200)
        status, _, _ = self.pedir("POST", f"/loja-teste/webhook/whatsapp/{CODIGO}",
                                  [("X-Hub-Signature-256", "sha256=ficticio"), ("Cookie", "a=b")], b"{}")
        self.assertEqual(status, 200)
        [(m1, c1, _, _), (m2, c2, h2, _)] = self.loja.chamadas
        self.assertEqual((m1, c1), ("GET", f"/webhook/whatsapp/{CODIGO}?{consulta}"))
        self.assertEqual((m2, c2, h2["X-Hub-Signature-256"], h2["Cookie"]),
                         ("POST", f"/webhook/whatsapp/{CODIGO}", "sha256=ficticio", None))

    def test_recusas_na_borda_nao_consultam_o_painel(self):
        for caminho in (f"/ausente/gancho/{CODIGO}", f"/bloqueada/gancho/{CODIGO}",
                        f"/ausente/webhook/whatsapp/{CODIGO}", f"/loja-teste/gancho/curto",
                        f"/loja-teste/gancho/{CODIGO}/"):
            self.assertIn(self.pedir("POST", caminho, [], b"{}")[0], (303, 404), caminho)
        status, headers, _ = self.pedir("GET", f"/loja-teste/gancho/{CODIGO}")
        self.assertEqual((status, headers["Allow"]), (405, "POST"))
        for metodo in ("PUT", "DELETE"):
            self.assertEqual(self.pedir(metodo, f"/loja-teste/webhook/whatsapp/{CODIGO}")[0], 405)
        grande = self.pedir("POST", f"/loja-teste/gancho/{CODIGO}", [], b"x" * (33 * 1024))[0]
        self.assertEqual(grande, 413)
        self.assertFalse(self.loja.chamadas)
        self.assertFalse(self.matriz.chamadas)
