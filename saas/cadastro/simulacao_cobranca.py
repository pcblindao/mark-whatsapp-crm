"""Cobrança local sem tráfego ao Asaas, exclusiva da homologação."""
import hmac
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from configuracao import ler_conf

sys.path.insert(0, "/opt/markcloud/saas/cobranca")
from cobranca import Conflito, EntradaInvalida, Pedido

DB = Path("/var/lib/markcloud-cobranca/cobranca-simulador.sqlite3")
SLUG = re.compile(r"[a-z][a-z0-9-]{1,29}[a-z0-9]")


def operar(config, path, dados):
    slug = dados.get("slug")
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise EntradaInvalida("Identificador inválido.")
    with closing(sqlite3.connect(DB, timeout=5)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE IF NOT EXISTS pedidos (slug TEXT PRIMARY KEY, contrato TEXT, convertido INTEGER, encerrado INTEGER)")
        registro = conn.execute("SELECT contrato, convertido, encerrado FROM pedidos WHERE slug=?", (slug,)).fetchone()
        convertido = bool(registro and registro[1])
        encerrado = bool(registro and registro[2])
        if path == "/interno/status":
            confirmar = dados.get("verificar_exclusao") is True
            resposta = {"teste_convertido": convertido}
            if confirmar:
                resposta["exclusao_autorizada"] = not convertido
                if not convertido:
                    conn.execute("""
                        INSERT INTO pedidos VALUES (?, NULL, 0, 1)
                        ON CONFLICT(slug) DO UPDATE SET encerrado=1
                    """, (slug,))
            return resposta
        if encerrado:
            raise Conflito("A conta está em encerramento.")
        if path == "/interno/confirmar-simulacao":
            if not registro or registro[0] is None:
                raise Conflito("Não há pedido de teste preparado.")
            conn.execute("UPDATE pedidos SET convertido=1 WHERE slug=?", (slug,))
            return {"simulacao": True, "teste_convertido": True}
        pedido = Pedido.montar(config, dados)
        if pedido.plano != "essencial" or not pedido.teste:
            raise EntradaInvalida("Escolha um teste do Essencial.")
        pedido.conferir_tenant(config)
        contrato = json.dumps([pedido.plano, pedido.numeros, pedido.extra, pedido.meio])
        if registro and registro[0] != contrato:
            raise Conflito("Já existe um pedido com outros adicionais.")
        conn.execute("INSERT OR IGNORE INTO pedidos VALUES (?, ?, 0, 0)", (slug, contrato))
        return {"simulacao": True, "valor_mensal": str(pedido.valor), "url_pagamento": None}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *_args):
        pass

    def responder(self, status, dados):
        corpo = json.dumps(dados).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_POST(self):
        if self.path not in ("/interno/confirmar-simulacao", "/interno/checkout", "/interno/status"):
            return self.responder(404, {"erro": "Rota indisponível."})
        admin = self.path == "/interno/confirmar-simulacao"
        key = "ASAAS_WEBHOOK_TOKEN" if admin else "COBRANCA_CHECKOUT_TOKEN"
        header = "asaas-access-token" if admin else "X-MarkCloud-Token"
        token = (self.headers.get(header) or "").encode()
        if not hmac.compare_digest(token, self.server.segredos[key].encode()):
            return self.responder(403, {"erro": "Acesso negado."})
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if not 0 < tamanho <= 4096 or self.headers.get("Transfer-Encoding"):
                raise ValueError
            dados = json.loads(self.rfile.read(tamanho))
            if not isinstance(dados, dict):
                raise ValueError
            return self.responder(200, operar(self.server.config, self.path, dados))
        except Conflito as erro:
            return self.responder(409, {"erro": str(erro)})
        except (EntradaInvalida, ValueError):
            return self.responder(400, {"erro": "Confira os dados da simulação."})
        except (OSError, sqlite3.Error):
            return self.responder(503, {"erro": "Simulação temporariamente indisponível."})


if __name__ == "__main__":
    pasta = Path(os.environ["CREDENTIALS_DIRECTORY"])
    segredos = ler_conf(pasta / "cobranca.conf")
    if (segredos.get("COBRANCA_OFFLINE") != "1" or segredos.get("ASAAS_API_KEY")
            or any(not re.fullmatch(r"[a-f0-9]{64}", segredos.get(k, ""))
                   for k in ("ASAAS_WEBHOOK_TOKEN", "COBRANCA_CHECKOUT_TOKEN"))):
        raise SystemExit("Configuração inválida da simulação local de cobrança.")
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", 8787), Handler) as http:
        http.segredos = segredos
        http.config = SimpleNamespace(planos=Path("/opt/markcloud/saas/planos.json"),
                                      registro=Path("/srv/markcloud/markcrm/registro.tsv"))
        http.serve_forever()
