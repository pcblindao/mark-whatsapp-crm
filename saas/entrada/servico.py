"""Resolve rotas da entrada central e mantém as sessões nativas no servidor."""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import socketserver
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from ipaddress import IPv4Address, ip_address
from pathlib import Path
from typing import NamedTuple

from indexar import ARQUIVO, DOMINIO, EMAIL, SLUG, email_id

BASE = Path("/var/lib/markcloud-entrada")
COOKIE = "__Host-markcloud"
IDENTIFICADOR = re.compile(r"[A-Za-z0-9_-]{43}")
DIA = 86400
SESSAO = 30 * DIA
SESSAO_MAXIMA = 400 * DIA
ESCOLHA = 120
ORIGEM = f"https://{DOMINIO}"
SOCKET = "/srv/markcloud/edge/entrada-run/entrada.sock"
CADASTRO = "/srv/markcloud/edge/cadastro-run/cadastro.sock"
CONCESSOES = Path("/var/lib/markcloud-entrada-grants")
WEBHOOK_ROTA = re.compile(r"/(?P<slug>[a-z][a-z0-9-]{1,29}[a-z0-9])/(?:gancho|webhook/whatsapp)/(?P<codigo>[0-9a-f]{32})")


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, caminho):
        super().__init__("localhost", timeout=3)
        self.caminho = caminho

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.caminho)


class Sessao(NamedTuple):
    slug: str
    nativa: str
    nonce: str
    expira: int
    limite: int


class Controle:
    def __init__(self, chave, chave_cadastro=b"", arquivo=ARQUIVO, db=BASE / "sessoes.sqlite3"):
        self.chave, self.arquivo, self.db = chave, arquivo, db
        self.chave_cadastro = chave_cadastro
        with self.transacao() as sql:
            sql.executescript("""
                CREATE TABLE IF NOT EXISTS sessoes (
                    id TEXT PRIMARY KEY, slug TEXT, nativa TEXT, tipo TEXT, expira INTEGER
                );
                CREATE INDEX IF NOT EXISTS sessoes_validade ON sessoes(expira);
                CREATE TABLE IF NOT EXISTS tentativas (ip TEXT, quando INTEGER);
                CREATE INDEX IF NOT EXISTS tentativas_validade ON tentativas(quando);
                CREATE TABLE IF NOT EXISTS concessoes (pedido TEXT PRIMARY KEY, expira INTEGER);
            """)

    @contextmanager
    def transacao(self):
        with closing(sqlite3.connect(self.db, timeout=5)) as sql, sql:
            yield sql

    def indice(self):
        return json.loads(self.arquivo.read_text(encoding="utf-8"))

    def limitar(self, ip):
        agora = int(time.time())
        digest = self.assinar(f"ip:{ip}")
        with self.transacao() as sql:
            sql.execute("DELETE FROM tentativas WHERE quando <= ?", (agora - 900,))
            sql.execute("DELETE FROM sessoes WHERE expira <= ?", (agora,))
            sql.execute("DELETE FROM concessoes WHERE expira <= ?", (agora,))
            quantidade = sql.execute("SELECT COUNT(*) FROM tentativas WHERE ip=?", (digest,)).fetchone()[0]
            if quantidade >= 20:
                return False
            sql.execute("INSERT INTO tentativas VALUES (?, ?)", (digest, agora))
        return True

    def assinar(self, conteudo):
        return hmac.digest(self.chave, conteudo.encode(), hashlib.sha256).hex()

    def gravar(self, slug, nativa, tipo="sessao", concessao=None):
        nonce = secrets.token_urlsafe(32)
        idade = ESCOLHA if tipo == "escolha" else SESSAO
        agora = int(time.time())
        expira = agora + idade
        limite = agora + (ESCOLHA if tipo == "escolha" else SESSAO_MAXIMA)
        with self.transacao() as sql:
            if concessao:
                if concessao["expira"] <= agora:
                    return None
                if not sql.execute("INSERT OR IGNORE INTO concessoes VALUES (?, ?)",
                                   (concessao["pedido"], concessao["expira"])).rowcount:
                    return None
            sql.execute("INSERT INTO sessoes VALUES (?, ?, ?, ?, ?)", (nonce, slug, nativa, tipo, expira))
        conteudo = f"{tipo}.{slug}.{nonce}.{limite}"
        return f"{conteudo}.{self.assinar(conteudo)}"

    def sessao(self, token, tipo, consumir=False):
        conteudo, _, assinatura = token.rpartition(".")
        partes = conteudo.split(".")
        if len(partes) != 4 or partes[0] != tipo or not hmac.compare_digest(
            assinatura.encode(), self.assinar(conteudo).encode()
        ):
            return None
        _, slug, nonce, expira = partes
        if not SLUG.fullmatch(slug) or not IDENTIFICADOR.fullmatch(nonce) or not re.fullmatch(r"[0-9]{1,12}", expira):
            return None
        limite = int(expira)
        if limite <= time.time():
            return None
        with self.transacao() as sql:
            if consumir:
                sql.execute("BEGIN IMMEDIATE")
            # O prazo assinado continua limitando inclusive as sessões antigas de 12 horas.
            row = sql.execute(
                "SELECT nativa, expira FROM sessoes WHERE id=? AND slug=? AND tipo=? AND expira>? AND expira<=?",
                (nonce, slug, tipo, time.time(), limite),
            ).fetchone()
            if row and consumir:
                sql.execute("DELETE FROM sessoes WHERE id=?", (nonce,))
        return Sessao(slug, row[0], nonce, row[1], limite) if row else None

    def renovar(self, sessao):
        agora = int(time.time())
        novo_prazo = min(agora + SESSAO, sessao.limite)
        if sessao.expira > agora + SESSAO - DIA or novo_prazo <= sessao.expira:
            return
        with self.transacao() as sql:
            sql.execute("UPDATE sessoes SET expira=? WHERE id=? AND tipo='sessao' AND expira=? AND expira>?",
                        (novo_prazo, sessao.nonce, sessao.expira, agora))


def teste_aberto(slug, conta):
    if conta.get("bloqueado"):
        return False
    if not conta["teste"]:
        return True
    with closing(UnixHTTP(CADASTRO)) as http:
        http.request("GET", "/interno/acesso", headers={"X-Cadastro-Conta": slug})
        return http.getresponse().status == 204


def painel(conta, path, ip, dados, nativa=None):
    with closing(http.client.HTTPConnection(str(IPv4Address(conta["ip"])), 8780, timeout=8)) as conexao:
        host = conta["host"]
        headers = {
            "Host": host, "Origin": f"https://{host}", "X-Painel": "1", "Content-Type": "application/json",
            "X-Forwarded-For": ip, "X-Forwarded-Proto": "https", "X-WhatsApp-Account-ID": "principal",
        }
        if nativa:
            headers["Cookie"] = f"painel_sessao={nativa}"
        conexao.request("POST", path, body=json.dumps(dados), headers=headers)
        resposta = conexao.getresponse()
        cookie = SimpleCookie(resposta.headers.get("Set-Cookie", ""))
        if resposta.status == 200 and (valor := cookie.get("painel_sessao")) and IDENTIFICADOR.fullmatch(valor.value):
            return valor.value
        if path == "/api/login" and resposta.status in (401, 428, 429):
            try:
                corpo = json.loads(resposta.read(4096))
            except (ValueError, RecursionError):
                return None
            if isinstance(corpo, dict) and corpo.get("mfa") is True:
                return resposta.status
        return None


def status_sessao_painel(conta, nativa):
    headers = {
        "Host": conta["host"], "X-Forwarded-For": "192.0.2.1",
        "X-Forwarded-Proto": "https", "Cookie": f"painel_sessao={nativa}",
    }
    with closing(http.client.HTTPConnection(str(IPv4Address(conta["ip"])), 8780, timeout=3)) as conexao:
        conexao.request("GET", "/api/sessao", headers=headers)
        return conexao.getresponse().status


def painel_pronto(conta, nativa):
    try:
        return status_sessao_painel(conta, nativa) == 200
    except (OSError, http.client.HTTPException):
        return False


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "MarkCloud"
    sys_version = ""

    def log_message(self, *_):
        pass

    def responder(self, status, dados=None, headers=None):
        corpo = b"" if dados is None else json.dumps(dados, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        if status != 204:
            self.send_header("Content-Length", str(len(corpo)))
        if corpo:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        for chave, valor in (headers or {}).items():
            self.send_header(chave, valor)
        self.end_headers()
        if corpo:
            self.wfile.write(corpo)

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookie[COOKIE].value if COOKIE in cookie else ""

    def ip(self):
        return str(ip_address(self.headers.get("X-MarkCloud-IP") or ""))

    def dados(self):
        comprimentos = self.headers.get_all("Content-Length") or []
        if len(comprimentos) != 1 or not re.fullmatch(r"[0-9]{1,4}", comprimentos[0]):
            raise ValueError
        tamanho = int(comprimentos[0])
        if not 0 < tamanho <= 4096 or self.headers.get("Transfer-Encoding"):
            raise ValueError
        dados = json.loads(self.rfile.read(tamanho))
        if not isinstance(dados, dict):
            raise ValueError
        return dados

    def mapa_publico(self):
        # Apenas este GET pode chegar ao painel. IP e Host vêm do índice do operador.
        m = re.fullmatch(r"/mapa-publico/([a-z][a-z0-9-]{1,29}[a-z0-9])/([A-Za-z0-9_-]{43})",
                         self.headers.get("X-MarkCloud-Leitura", ""))
        corpo = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
                 '<meta name="viewport" content="width=device-width,initial-scale=1">'
                 '<meta name="robots" content="noindex"><title>Link indisponível</title>'
                 '<main><h1>Este link não está mais disponível</h1></main></html>').encode()
        status, csp = 404, "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        try:
            if m:
                slug, token = m.groups()
                conta = self.server.controle.indice().get(slug)
                if conta and teste_aberto(slug, conta):
                    with closing(http.client.HTTPConnection(str(IPv4Address(conta["ip"])), 8780, timeout=8)) as conexao:
                        conexao.request("GET", f"/mapa-publico/{slug}/{token}", headers={"Host": conta["host"]})
                        r = conexao.getresponse()
                        if (r.status == 200 and r.getheader("Content-Type") == "text/html; charset=utf-8"
                                and r.getheader("X-Robots-Tag") == "noindex" and r.getheader("Content-Security-Policy")):
                            pagina = r.read(50 * 1024 * 1024 + 1)
                            if len(pagina) <= 50 * 1024 * 1024:
                                status, corpo, csp = 200, pagina, r.getheader("Content-Security-Policy")
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            pass
        self.send_response(status)
        for chave, valor in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(corpo)),
                             "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex",
                             "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": csp}.items():
            self.send_header(chave, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def mcp_rota(self):
        # Somente o Caddy chama este endpoint pelo socket local.
        prefixo, _, slug = self.headers.get("X-MarkCloud-Caminho", "").rpartition("/")
        if prefixo != "/mcp" or not SLUG.fullmatch(slug):
            return self.responder(404)
        if self.headers.get_all("Origin") not in (None, [ORIGEM]):
            return self.responder(403)
        try:
            conta = self.server.controle.indice().get(slug)
            if conta and not conta.get("bloqueado"):
                host = conta["host"]
                if host not in (DOMINIO, f"{slug}.{DOMINIO}") or type(conta["teste"]) is not bool:
                    return self.responder(503)
                if teste_aberto(slug, conta):
                    return self.responder(204, headers={
                        "X-MarkCloud-Upstream": f"crm-{slug}",
                        "X-MarkCloud-Host": host,
                    })
        except (OSError, ValueError, AttributeError, KeyError, http.client.HTTPException):
            return self.responder(503)
        return self.responder(404)

    def webhook_rota(self):
        # Webhooks públicos de uma empresa no endereço compartilhado: /<empresa>/gancho/<código> (Automações) e
        # /<empresa>/webhook/whatsapp/<código> (WhatsApp oficial). Sem sessão: o código de 32 caracteres é a chave
        # e quem valida é o painel. Só o Caddy chama, pelo socket local; a conta vem do índice, nunca do visitante.
        m = WEBHOOK_ROTA.fullmatch(self.headers.get("X-MarkCloud-Caminho", ""))
        if not m:
            return self.responder(404)
        try:
            conta = self.server.controle.indice().get(m["slug"])
            if conta and not conta.get("bloqueado"):
                host = conta["host"]
                if host not in (DOMINIO, f"{m['slug']}.{DOMINIO}") or type(conta["teste"]) is not bool:
                    return self.responder(503)
                if teste_aberto(m["slug"], conta):
                    return self.responder(204, headers={
                        "X-MarkCloud-Upstream": f"crm-{m['slug']}",
                        "X-MarkCloud-Host": host,
                    })
        except (OSError, ValueError, AttributeError, KeyError, http.client.HTTPException):
            return self.responder(503)
        return self.responder(404)

    def do_GET(self):
        if self.path == "/interno/leitor-mapa":
            return self.mapa_publico()
        if self.path == "/interno/mcp-rota":
            return self.mcp_rota()
        if self.path.split("?", 1)[0] == "/interno/webhook-rota":   # a verificação da Meta leva consulta (hub.challenge)
            return self.webhook_rota()
        caminho = self.path.split("?", 1)[0]
        if caminho not in ("/interno/rota", "/api/entrada/sessao"):
            return self.responder(404)
        try:
            controle = self.server.controle
            token = self.token()
            sessao = controle.sessao(token, "sessao")
            if caminho == "/api/entrada/sessao":
                return self.verificar_sessao(controle, token, sessao)
            if sessao:
                slug, nativa = sessao.slug, sessao.nativa
                conta = controle.indice().get(slug)
                if conta and conta.get("bloqueado"):
                    if self.headers.get("X-MarkCloud-Caminho", "").startswith("/api/"):
                        return self.responder(403, {"erro": "Conta bloqueada. Fale com o suporte."})
                    return self.responder(303, headers={"Location": "/entrar/?aviso=bloqueio"})
                if conta and teste_aberto(slug, conta):
                    controle.renovar(sessao)
                    return self.responder(204, headers={
                        "X-MarkCloud-Upstream": f"crm-{slug}",
                        "X-MarkCloud-Host": conta["host"],
                        "X-MarkCloud-Nativo": nativa,
                    })
        except (OSError, ValueError, http.client.HTTPException, sqlite3.Error):
            return self.responder(503, {"erro": "Painel temporariamente indisponível."})
        caminho = self.headers.get("X-MarkCloud-Caminho", "")
        if caminho in ("/saas", "/saas/"):
            return self.responder(404, {"erro": "Página inexistente."})
        if caminho.startswith("/api/"):
            return self.responder(401, {"erro": "Entre novamente para continuar."})
        return self.responder(303, headers={"Location": "/entrar/"})

    def verificar_sessao(self, controle, token, sessao):
        if not sessao:
            return self.responder(401)
        conta = controle.indice().get(sessao.slug)
        if not conta or not teste_aberto(sessao.slug, conta):
            return self.responder(401)
        status = status_sessao_painel(conta, sessao.nativa)
        if status == 401:
            controle.sessao(token, "sessao", consumir=True)
            return self.responder(401)
        if status != 200:
            return self.responder(503)
        # A conferência no painel pode terminar depois de um logout em outra aba.
        if not (atual := controle.sessao(token, "sessao")):
            return self.responder(401)
        controle.renovar(atual)
        return self.responder(204)

    def concluir(self, slug, nativa):
        controle = self.server.controle
        controle.sessao(self.token(), "sessao", consumir=True)
        token = controle.gravar(slug, nativa)
        return self.responder(200, {"url": "/app/"}, {"Set-Cookie": self.cookie(token, SESSAO_MAXIMA)})

    @staticmethod
    def cookie(token, idade):
        return f"{COOKIE}={token}; Path=/; Max-Age={idade}; Secure; HttpOnly; SameSite=Lax"

    def login(self, dados, ip):
        email = dados.get("email", "")
        senha = dados.get("senha", "")
        if not (isinstance(email, str) and EMAIL.fullmatch(email) and isinstance(senha, str) and 1 <= len(senha) <= 200):
            raise ValueError
        codigo = dados.get("codigo", "")
        if not isinstance(codigo, str) or len(codigo) > 32:
            raise ValueError
        controle = self.server.controle
        digest = email_id(controle.chave, email)
        indice = controle.indice()
        if "conta" in dados:
            alvo = dados["conta"]
            destino = indice.get(alvo) if isinstance(alvo, str) and SLUG.fullmatch(alvo) else None
            indice = {alvo: destino} if destino is not None else {}
        validas, com_mfa = [], []
        credenciais = {"email": email, "senha": senha}
        if codigo and "conta" in dados:
            credenciais["codigo"] = codigo
        for slug, conta in indice.items():
            if digest not in conta["emails"] or not teste_aberto(slug, conta):
                continue
            nativa = painel(conta, "/api/login", ip, credenciais)
            if type(nativa) is int:
                com_mfa.append((slug, conta["empresa"], nativa))
            elif nativa:
                validas.append((slug, conta["empresa"], nativa))
        if com_mfa and ("conta" in dados or not (validas or len(com_mfa) > 1)):
            slug, _, status = com_mfa[0]
            mensagem = {428: "Informe o código do aplicativo ou um código de recuperação.",
                        401: "Código inválido ou já usado. Confira e tente novamente.",
                        429: "Muitas tentativas. Aguarde até 15 minutos."}[status]
            return self.responder(status, {"erro": mensagem, "mfa": True, "conta": slug})
        if com_mfa:
            opcoes = [{"conta": slug, "nome": nome, "codigo": True} for slug, nome, _ in com_mfa]
            opcoes.extend({"conta": slug, "nome": nome, "codigo": False} for slug, nome, _ in validas)
            return self.responder(428, {"erro": "Escolha a conta para continuar.", "mfa": True, "opcoes": opcoes})
        if not validas:
            # Reduz a diferença de tempo quando o e-mail não está no índice.
            hashlib.pbkdf2_hmac("sha256", senha.encode(), controle.chave, 600_000)
            return self.responder(401, {"erro": "E-mail ou senha inválidos."})
        if len(validas) == 1:
            slug, _, nativa = validas[0]
            return self.concluir(slug, nativa)
        return self.responder(200, {"contas": [
            {"nome": nome, "opcao": controle.gravar(slug, nativa, tipo="escolha")}
            for slug, nome, nativa in validas
        ]})

    def sair(self, ip):
        controle = self.server.controle
        sessao = controle.sessao(self.token(), "sessao", consumir=True)
        if sessao:
            slug, nativa = sessao.slug, sessao.nativa
            try:
                conta = controle.indice().get(slug)
                if conta and not conta.get("bloqueado"):
                    painel(conta, "/api/sair", ip, {}, nativa)
            except (OSError, ValueError, http.client.HTTPException):
                pass
        return self.responder(200, {"success": True, "url": "/entrar/"}, {"Set-Cookie": self.cookie("", 0)})

    def entrada_cadastro(self):
        controle = self.server.controle
        chave = (self.headers.get("X-MarkCloud-Cadastro") or "").encode()
        if not controle.chave_cadastro or not hmac.compare_digest(chave, controle.chave_cadastro):
            return self.responder(403)
        dados = self.dados()
        slug, pedido = dados.get("slug"), dados.get("pedido")
        if not (isinstance(slug, str) and SLUG.fullmatch(slug)
                and isinstance(pedido, str) and re.fullmatch(r"[0-9a-f]{64}", pedido)):
            return self.responder(400)
        conta = controle.indice().get(slug)
        if not conta:
            return self.responder(425)
        if not (conta["teste"] or conta.get("cadastro_gratis")) or not teste_aberto(slug, conta):
            return self.responder(403)
        try:
            concessao = json.loads((CONCESSOES / f"{slug}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self.responder(410)
        if concessao["expira"] <= time.time() or not hmac.compare_digest(concessao["pedido"], pedido):
            return self.responder(410)
        if not painel_pronto(conta, concessao["nativa"]):
            return self.responder(425)
        token = controle.gravar(slug, concessao["nativa"], concessao=concessao)
        if not token:
            return self.responder(410)
        return self.responder(200, {"url": "/app/"}, {"Set-Cookie": self.cookie(token, SESSAO_MAXIMA)})

    def do_POST(self):
        try:
            if self.path == "/interno/entrada-cadastro":
                return self.entrada_cadastro()
            if self.headers.get_all("Origin") != [ORIGEM] or self.headers.get_content_type() != "application/json":
                return self.responder(403, {"erro": "Use a tela de entrada do Mark CRM."})
            ip = self.ip()
            dados = self.dados()
            if self.path == "/api/sair":
                return self.sair(ip)
            controle = self.server.controle
            if not controle.limitar(ip):
                return self.responder(429, {"erro": "Aguarde alguns minutos antes de tentar novamente."})
            if self.path == "/api/entrada/login":
                return self.login(dados, ip)
            if self.path == "/api/entrada/escolher":
                opcao = dados.get("opcao")
                sessao = controle.sessao(opcao, "escolha", consumir=True) if isinstance(opcao, str) else None
                if sessao:
                    return self.concluir(sessao.slug, sessao.nativa)
                return self.responder(401, {"erro": "A escolha expirou. Entre novamente."})
            return self.responder(404)
        except (ValueError, TypeError):
            return self.responder(400, {"erro": "Confira os dados de acesso."})
        except (OSError, sqlite3.Error, http.client.HTTPException):
            return self.responder(503, {"erro": "Entrada temporariamente indisponível."})


class Servidor(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 32
    vagas = threading.BoundedSemaphore(32)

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


if __name__ == "__main__":
    credenciais = Path(os.environ["CREDENTIALS_DIRECTORY"])
    chave = bytes.fromhex((credenciais / "entrada.key").read_text().strip())
    os.umask(0o077)
    if Path(SOCKET).is_socket():
        Path(SOCKET).unlink()
    with Servidor(SOCKET, Handler) as servidor:
        os.chmod(SOCKET, 0o660)
        chave_cadastro = (credenciais / "entrada-cadastro.key").read_text().strip().encode()
        servidor.controle = Controle(chave, chave_cadastro)
        servidor.serve_forever()
