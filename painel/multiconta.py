"""Loopback-only account API gateway for isolated panel worker processes."""
from __future__ import annotations

import http.client
import json
import re
from urllib.parse import parse_qs, urlsplit

_HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
                "te", "trailers", "transfer-encoding", "upgrade", "set-cookie"}
_CONNECT_TIMEOUT = 15
_IO_TIMEOUT = 300  # Per socket operation; large documents can stream well beyond five minutes total.


def install(handler_class, context):
    """Route account-scoped /api requests to one isolated panel worker per account.

    The public panel remains the only browser origin. Worker URLs are validated as
    loopback HTTP endpoints so this map cannot become a general-purpose proxy.
    """
    local_id = context["CONTA_ID"]
    backends = context.get("PAINEL_ACCOUNT_BACKENDS", {})
    original = {method: getattr(handler_class, "do_" + method)
                for method in ("GET", "POST", "HEAD")}

    def fail(self, code, message):
        return self.enviar(code, json.dumps({"success": False, "erro": message}, ensure_ascii=False),
                           "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def proxy(self, backend, account_id):
        target = urlsplit(backend)
        conn = http.client.HTTPConnection(target.hostname, target.port, timeout=_CONNECT_TIMEOUT)
        response_started = False
        try:
            conn.connect()
            if conn.sock:
                conn.sock.settimeout(_IO_TIMEOUT)
            conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", target.netloc)
            conn.putheader("Connection", "close")
            for name in ("Accept", "Accept-Encoding", "Content-Type", "If-None-Match", "Range"):
                value = self.headers.get(name)
                if value:
                    conn.putheader(name, value)
            if self.command == "POST":
                conn.putheader("Origin", "http://" + target.netloc)
                conn.putheader("X-Painel", "1")
                conn.putheader("X-WhatsApp-Account-ID", account_id)
                conn.putheader("X-Painel-Repasse", "1")  # [log-atividades] o central já anotou a ação
                conn.putheader("Content-Length", self.headers.get("Content-Length") or "0")
            for nome, valor in (getattr(self, "_repasse_cabecalhos", None) or {}).items():
                conn.putheader(nome, valor)  # [hotel] nível e autor já conferidos pelo central
            conn.endheaders()
            if self.command == "POST":
                remaining = int(self.headers.get("Content-Length") or "0")
                while remaining:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        raise ConnectionError("request body ended early")
                    conn.send(chunk)
                    remaining -= len(chunk)
            response = conn.getresponse()
            self.send_response(response.status, response.reason)
            has_length = False
            for name, value in response.getheaders():
                low = name.lower()
                if low in _HOP_HEADERS:
                    continue
                if low == "content-length":
                    has_length = True
                self.send_header(name, value)
            if not has_length:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            response_started = True
            if self.command != "HEAD":
                while True:
                    chunk = response.read1(16384)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except (OSError, http.client.HTTPException, ConnectionError, ValueError):
            try:
                if not response_started:
                    return fail(self, 502, "A instância isolada da conta não respondeu.")
                self.close_connection = True
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
        finally:
            conn.close()

    def dispatch(self, method):
        path = urlsplit(self.path).path
        if path in ("/api/tarefas/equipe", "/api/primeiros-passos"):
            return original[method](self)
        # Company management data belongs to the central panel, never to a WhatsApp worker.
        if path.startswith(("/api/gestao/", "/api/social/")) or path in ("/api/mapas-mentais", "/api/social", "/api/marketing/conteudo", "/api/crm/arquivos", "/api/novidades", "/api/perfil", "/api/perfil/foto"):
            return original[method](self)
        # The central panel owns login, the account list and the static SPA/CRM page.
        # [canais 03/12] A tela Canais fala com todos os números: é do painel central, nunca de um worker.
        # [meta-eventos 10/12] Evento Meta: o painel central usa a conexão Meta dele e pede o contato à instância do número.
        if path.startswith(("/api/canais", "/api/meta-eventos/", "/api/convites/", "/api/conversas-oficiais/")) or path == "/api/conversas-oficiais":
            return original[method](self)
        # [metricas] catálogo, arrumação do Início e fontes da empresa (Gestão, calendário) ficam no painel central.
        central_metricas = context.get("_metricas_central")
        if central_metricas and path.startswith("/api/metricas/") and central_metricas(path):
            return original[method](self)
        # Página de módulo que guarda dados por conta (ex.: /modulos/hotel) também vai para a conta pedida.
        por_conta = context.get("_rota_por_conta")
        escopo_conta = bool(por_conta and por_conta(path))
        if not escopo_conta and (path in ("/api/login", "/api/contas", "/api/saas/clientes", "/api/agentes/numeros", "/api/agentes/mover") or not path.startswith("/api/")):
            return original[method](self)
        query_ids = parse_qs(urlsplit(self.path).query).get("account_id", [])
        header_id = self.headers.get("X-WhatsApp-Account-ID", "").strip()
        query_id = query_ids[0].strip() if query_ids else ""
        if header_id and query_id and header_id != query_id:
            return fail(self, 409, "A conta solicitada não corresponde à conta da aba.")
        account_id = header_id or query_id or local_id
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", account_id):
            return fail(self, 400, "Identificador de conta inválido.")
        qr_gerado = method == "GET" and path in ("/api/qr", "/api/pareamento", "/api/pareamento/qr.png")
        iniciar_remoto = method == "POST" and path == "/api/pareamento/iniciar" and account_id != local_id
        aplicar = False
        if (qr_gerado or iniciar_remoto) and (account_id == local_id or account_id in backends):
            try:
                aplicar = context["quota_plano"].limite("numeros_incluidos") is not None
            except ValueError as erro:
                return fail(self, 409, str(erro))
        # O QR gerado automaticamente pela ponte também exige vaga ao ser exibido.
        if qr_gerado and aplicar:
            if not self.portaria(post=False):
                return
            try:
                with context["_quota_numero"](account_id):
                    pass
            except ValueError as erro:
                return fail(self, 409, str(erro))
        if account_id == local_id:
            return original[method](self)
        backend = backends.get(account_id)
        if not backend:
            return fail(self, 404, "Esta conta não está configurada.")
        if not self.portaria(post=(method == "POST")):
            return
        # Módulo com dados por conta confere nível e número aqui, antes do repasse: o worker trata o repasse como dono.
        for autorizar in context.get("_autorizadores_repasse", ()):
            if not autorizar(self, method, path, account_id):
                return
        if iniciar_remoto and aplicar:
            return context["_pa_do_POST"](self, conta_qr=account_id)
        return proxy(self, backend, account_id)

    for method in original:
        setattr(handler_class, "do_" + method,
                (lambda method: lambda self: dispatch(self, method))(method))
