import argparse
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import os
import re
import socket
import socketserver
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from contextlib import closing
from urllib.parse import parse_qs, urlsplit

from configuracao import Config
from emails import WHATS_VENDAS
from regras import ErroCadastro, SLUG
from servico import Cadastro
from verificador import atualizar_prazos, processar_fila

API = "/api/cadastro"
COOKIE_HOMOLOGACAO = "__Host-markcloud-homologacao"


class EntradaHTTP(http.client.HTTPConnection):
    def __init__(self):
        super().__init__("localhost", timeout=6)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/srv/markcloud/edge/entrada-run/entrada.sock")


class Handler(BaseHTTPRequestHandler):
    timeout = 20
    server_version = "MarkCloud"
    sys_version = ""

    def log_message(self, *_args):
        # A API nunca registra os parâmetros, os corpos ou as credenciais.
        return

    def responder(self, status, objeto=None, headers=None):
        payload = b"" if objeto is None else json.dumps(objeto, ensure_ascii=False).encode()
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if payload:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def endereco(self):
        """IP da pessoa em texto (o X-Cadastro-IP que o Caddy põe), IPv4-mapped reduzido a IPv4."""
        value = self.headers.get("X-Cadastro-IP")
        try:
            addr = ipaddress.ip_address(value)
        except ValueError:
            raise ErroCadastro(400, "Não foi possível identificar a conexão.") from None
        return str(addr.ipv4_mapped if addr.version == 6 and addr.ipv4_mapped else addr)

    def ip(self):
        addr = ipaddress.ip_address(self.endereco())
        chave = addr if addr.version == 4 else ipaddress.ip_network((addr, 64), strict=False)
        return self.server.cadastro.digest("ip", str(chave))

    def json_entrada(self):
        if self.headers.get_all("Origin") != [self.server.cadastro.config.origem]:
            raise ErroCadastro(403, "Envie os dados pelo site do Mark CRM.")
        if self.headers.get_content_type() != "application/json":
            raise ErroCadastro(415, "Dados do cadastro inválidos.")
        try:
            tamanhos = self.headers.get_all("Content-Length") or []
            if len(tamanhos) != 1 or not re.fullmatch(r"[0-9]{1,4}", tamanhos[0]) or self.headers.get("Transfer-Encoding"):
                raise ErroCadastro(400, "Tamanho de requisição inválido.")
            tamanho = int(tamanhos[0])
            if not 1 <= tamanho <= 4096:
                raise ErroCadastro(413, "Dados do cadastro excedem o tamanho permitido.")
            dados = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except (ValueError, RecursionError):
            raise ErroCadastro(400, "Dados do cadastro inválidos.") from None
        if not isinstance(dados, dict):
            raise ErroCadastro(400, "Dados do cadastro inválidos.")
        return dados

    def do_GET(self):
        self.chamar(self.get)

    def do_POST(self):
        self.chamar(self.post)

    def segundos_homologacao(self, token):
        cadastro = self.server.cadastro
        restante = cadastro.config.homologacao_expira_em - cadastro.agora()
        if restante <= 0 or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token):
            return 0
        resumo = hashlib.sha256(token.encode()).hexdigest()
        return restante if hmac.compare_digest(resumo, cadastro.config.homologacao_hash) else 0

    def tem_homologacao(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE_HOMOLOGACAO)
        except CookieError:
            return False
        return cookie is not None and self.segundos_homologacao(cookie.value) > 0

    def iniciar_homologacao(self):
        token = self.json_entrada().get("token")
        restante = self.segundos_homologacao(token)
        if not restante:
            raise ErroCadastro(403, "O acesso deste teste expirou ou é inválido.")
        return self.responder(200, {}, {"Set-Cookie": (
            f"{COOKIE_HOMOLOGACAO}={token}; Path=/; Max-Age={restante}; Secure; HttpOnly; SameSite=Lax"
        )})

    def chamar(self, action):
        try:
            cadastro = self.server.cadastro
            token = cadastro.config.simulacao_token
            path = urlsplit(self.path).path
            if cadastro.config.homologacao_hash and path.startswith(API + "/"):
                if (self.command, self.path) == ("POST", API + "/homologacao"):
                    return self.iniciar_homologacao()
                if (self.command, path) != ("GET", API + "/config") and not self.tem_homologacao():
                    raise ErroCadastro(403, "O cadastro abre em breve.")
            if (self.command == "POST" and path.startswith(API + "/")
                    and not token and not cadastro.smtp_configurado()):
                raise ErroCadastro(503, f"O cadastro abre em breve. Fale pelo WhatsApp: {WHATS_VENDAS}.")
            if token and path.startswith(API + "/") and (self.command, path) != ("GET", API + "/config"):
                recebido = (self.headers.get("X-MarkCloud-Homologacao") or "").encode()
                if not hmac.compare_digest(recebido, token.encode()):
                    raise ErroCadastro(403, "O cadastro abre em breve.")
            action()
        except ErroCadastro as error:
            result = {"erro": error.mensagem}
            if error.campo:
                result["campo"] = error.campo
            self.responder(error.status, result)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except sqlite3.Error as error:
            logging.error("Acesso ao banco de cadastro falhou (%s)", type(error).__name__)
            self.responder(503, {"erro": "O cadastro está temporariamente indisponível."})
        except OSError as error:
            logging.error("Acesso aos arquivos de cadastro falhou (%s)", type(error).__name__)
            self.responder(503, {"erro": "O cadastro está temporariamente indisponível."})

    def get(self):
        cadastro = self.server.cadastro
        url = urlsplit(self.path)
        if url.path == f"{API}/config":
            publico = cadastro.configuracao_publica()
            if cadastro.config.homologacao_hash and not self.tem_homologacao():
                publico["cadastro_abre_em_breve"] = True
            return self.responder(200, publico)
        if url.path == f"{API}/disponibilidade":
            slug = parse_qs(url.query).get("slug", [""])[0]
            return self.responder(200, cadastro.disponivel(slug, self.ip()))
        if url.path == "/interno/acesso":
            slug = self.headers.get("X-Cadastro-Conta", "")
            if not SLUG.fullmatch(slug):
                return self.responder(403)
            status = cadastro.acesso(slug)
            if status == 303:
                planos = f"{cadastro.config.origem}/planos/?conta={slug}&teste=expirado"
                return self.responder(status, headers={"Location": planos})
            return self.responder(status)
        self.responder(404, {"erro": "Página não encontrada."})

    def post(self):
        cadastro = self.server.cadastro
        if self.path == f"{API}/entrar":
            dados = self.json_entrada()
            identificador = cadastro.entrada_confirmada(dados, self.ip())
            if not identificador:
                return self.responder(410, {"erro": "Entre com o e-mail e a senha do cadastro."})
            diretorio = os.environ.get("CREDENTIALS_DIRECTORY")
            if not diretorio:
                return self.responder(410, {"erro": "Entre com o e-mail e a senha do cadastro."})
            try:
                chave = (Path(diretorio) / "entrada-cadastro.key").read_text().strip()
                with closing(EntradaHTTP()) as conn:
                    conn.request("POST", "/interno/entrada-cadastro", json.dumps(identificador),
                                 {"Content-Type": "application/json", "X-MarkCloud-Cadastro": chave})
                    resposta = conn.getresponse()
                    cookie = resposta.getheader("Set-Cookie", "")
                    if resposta.status == 200 and cookie.startswith("__Host-markcloud="):
                        return self.responder(200, {"url": "/app/"}, {"Set-Cookie": cookie})
                    if resposta.status == 425:
                        return self.responder(425, {"erro": "Estamos preparando o acesso ao painel."})
                    if resposta.status == 503:
                        return self.responder(503, {"erro": "O acesso automático está temporariamente indisponível."})
            except (OSError, http.client.HTTPException):
                return self.responder(503, {"erro": "O acesso automático está temporariamente indisponível."})
            return self.responder(410, {"erro": "Entre com o e-mail e a senha do cadastro."})
        rotas = {
            f"{API}/iniciar": (201, cadastro.iniciar),
            f"{API}/confirmar": (200, cadastro.confirmar),
            f"{API}/confirmar-link": (200, cadastro.confirmar_link),
            f"{API}/reenviar": (200, cadastro.reenviar),
            f"{API}/trocar-email": (200, cadastro.trocar_email),
            f"{API}/cancelar": (200, cadastro.cancelar),
            f"{API}/status": (200, cadastro.progresso),
            f"{API}/link-acesso": (200, cadastro.enviar_link_acesso),
            f"{API}/link-assinatura": (200, cadastro.enviar_link_checkout),
            f"{API}/checkout": (200, cadastro.checkout),
        }
        rota = rotas.get(self.path)
        if rota is None:
            return self.responder(404, {"erro": "Página não encontrada."})
        status, executar = rota
        dados, ip = self.json_entrada(), self.ip()
        if executar in (cadastro.confirmar, cadastro.confirmar_link):
            # Só a confirmação avisa a conversão ao CRM: leva o IP e o navegador da pessoa, não o resumo do IP.
            return self.responder(status, executar(dados, ip, self.endereco(), self.headers.get("User-Agent", "")))
        self.responder(status, executar(dados, ip))


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    vagas = threading.BoundedSemaphore(48)

    def process_request(self, request, client_address):
        if not self.vagas.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.vagas.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.vagas.release()

    def handle_error(self, _request, _client_address):
        logging.error("Falha ao responder pela API de cadastro")


def executar_api(cadastro):
    UnixHTTPServer.address_family = socket.AF_UNIX
    caminho = cadastro.config.socket
    if caminho.is_socket():
        caminho.unlink()
    with UnixHTTPServer(str(caminho), Handler) as server:
        os.chmod(caminho, 0o660)
        server.cadastro = cadastro
        server.serve_forever()


def main():
    cli = argparse.ArgumentParser(description="Cadastro de contas do Mark CRM")
    cli.add_argument("--config", type=Path, default=Path("/etc/markcloud/cadastro.conf"))
    cmds = cli.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("api")
    cmds.add_parser("fila")
    cmds.add_parser("verificar")
    args = cli.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        cadastro = Cadastro(Config.carregar(args.config))
        if args.cmd == "api":
            executar_api(cadastro)
        elif args.cmd == "fila":
            while True:
                try:
                    if not processar_fila(cadastro):
                        time.sleep(3)
                except sqlite3.OperationalError:
                    logging.warning("Fila do cadastro aguardando o banco.")
                    time.sleep(3)
        elif args.cmd == "verificar":
            return int(atualizar_prazos(cadastro) != 0)
    except ErroCadastro as error:
        logging.error("%s", error.mensagem)
        return 1
    except (OSError, KeyError, ValueError, sqlite3.Error) as error:
        logging.error("Comando de cadastro falhou (%s)", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
