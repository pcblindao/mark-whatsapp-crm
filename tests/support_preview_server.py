"""Prévia local com APIs fictícias para revisar o modal sem WhatsApp real."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
TICKET = "SUP-20261210-A1B2C3"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def responder(self, status, payload, tipo="application/json; charset=utf-8"):
        corpo = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        caminho = urlparse(self.path).path
        if caminho in ("/", "/index.html", "/app/", "/saas"):
            html = (ROOT / "painel" / "index.html").read_text(encoding="utf-8")
            tela = (ROOT / "painel" / "saas.html").read_text(encoding="utf-8")
            metricas = (ROOT / "painel" / "saas_metricas.html").read_text(encoding="utf-8")
            html = html.replace("<!-- SAAS_PAINEL -->", tela.replace("<!-- SAAS_METRICAS -->", metricas, 1), 1)
            for origem, valor in (("__MARK_TENANT_SLUG__", "cliente-ficticio"),
                                  ("__WA_ACCOUNT_ID__", "principal"), ("__MARK_RELEASE__", "demo"),
                                  ("__MARK_RELEASE_ISO__", "2026-12-10"), ("__MARK_RELEASE_DATE__", "10/12/2026"),
                                  ("__MARK_PASSWORD_POLICY__", "{}")):
                html = html.replace(origem, valor)
            return self.responder(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if caminho == "/api/contas":
            return self.responder(200, {"conta_atual": "principal", "contas": {"principal": True},
                                        "nomes": {"principal": "Número de demonstração"}})
        if caminho == "/api/sessao":
            return self.responder(200, {"remoto": True})
        if caminho in ("/api/chats", "/api/agendadas", "/api/pendentes", "/api/etiquetas/catalogo"):
            return self.responder(200, [])
        if caminho == "/api/campanhas":
            return self.responder(200, {"campanhas": [], "pausado_tudo": True})
        if caminho == "/api/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        if caminho == "/api/saas/clientes":
            return self.responder(200, {"clientes": [{"slug": "cliente-ficticio", "empresa": "Loja de Demonstração",
                "plano": "essencial", "estado": "ativo", "situacao": "ativo", "mensal_centavos": 9700}],
                "operacoes": False, "entrada_unica": True})
        if caminho == "/api/saas/suporte/info":
            return self.responder(200, {"whatsapp": "5511999990000"})
        if caminho == "/api/saas/suporte":
            return self.responder(200, {"whatsapp": "5511999990000", "chamados": [{
                "codigo": TICKET, "tenant": "cliente-ficticio", "assunto": "Erro",
                "descricao": "Falha de demonstração no carregamento de contatos.",
                "tecnico": {"pagina": "/app/", "versao": "demo", "erros": []},
                "criado_em": "2026-12-10T12:00:00+00:00", "notificado": True, "tem_print": False}]})
        if caminho == "/api/saas/suporte/print":
            # Pixel PNG neutro, criado para a prévia fictícia, sem dados pessoais.
            return self.responder(200, bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082"), "image/png")
        return self.responder(200, {})

    def do_POST(self):
        tamanho = int(self.headers.get("Content-Length", "0"))
        if tamanho > 3 * 1024 * 1024:
            return self.responder(413, {"success": False, "erro": "limite de demonstração"})
        dados = json.loads(self.rfile.read(tamanho) or b"{}")
        if urlparse(self.path).path == "/api/ia/resumo-geral":
            return self.responder(200, {"itens": []})
        if urlparse(self.path).path == "/api/saas/suporte/novo":
            if "mock_error=1" in (self.headers.get("Referer") or ""):
                return self.responder(503, {"success": False, "erro": "Falha simulada no suporte."})
            self.server.chamado_ficticio = dados
            return self.responder(200, {"success": True, "ticket": TICKET, "notificado": True})
        if urlparse(self.path).path == "/api/saas/suporte":
            return self.responder(200, {"success": True})
        return self.responder(200, {"success": True})


if __name__ == "__main__":
    servidor = HTTPServer(("127.0.0.1", 8765), Handler)
    print("Prévia fictícia em http://127.0.0.1:8765 (sem envio de WhatsApp)")
    servidor.serve_forever()
