"""Prévia local do antes e depois com dados fictícios. Execute com Python."""
import json
import subprocess
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parents[2]
AGORA = 1796882400
GIB = 1024**3
CLIENTES = [
    ("atende-exemplo", "Atendimento Exemplo", "ativo", 8, 3, 1200),
    ("balcao-demo", "Balcão Demo", "teste", 2, 1, 98),
    ("comercio-amostra", "Comércio Amostra", "inadimplente", 5, 2, 480),
    ("entregas-teste", "Entregas Teste", "ativo", 4, 2, 830),
    ("feira-ficticia", "Feira Fictícia", "cancelado", 2, 1, 0),
]


def pagina_metricas():
    fragmento = (RAIZ / "painel" / "saas_metricas.html").read_text(encoding="utf-8")
    return ("""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
      <title>SaaS · Métricas da matriz</title><style>
      :root{color-scheme:dark;--painel:#111b21;--borda:#222d34;--texto:#e9edef;--sub:#97a7b1;--sel:#2a3942;
            --ok-txt:#25d366;--link:#53bdeb;--amb-txt:#ffc24d;--err-txt:#f15c6d}
      *{box-sizing:border-box}body{margin:0;background:var(--sel);color:var(--texto);font:14px/1.45 "Segoe UI",Arial,sans-serif}
      main{max-width:1440px;margin:auto;padding:24px}h1{margin:0}p{color:var(--sub);margin:6px 0}
      </style><main><h1>Uso dos clientes e do servidor</h1><p>Prévia com dados fictícios</p>
      <section id="preview-uso"></section><div id="preview-servidor"></div></main>""" + fragmento + """
      <script>
        fetch('/api/saas/clientes').then(r => r.json()).then(dados => {
          MarkSaasMetricas.cliente(document.getElementById('preview-uso'), dados.clientes[0], dados.servidor);
          MarkSaasMetricas.servidor(document.getElementById('preview-servidor'), dados);
        });
      </script></html>""").encode()


def fixture():
    clientes, recursos, backups = [], {}, {}
    for i, (slug, empresa, situacao, usuarios, numeros, contatos) in enumerate(CLIENTES):
        serie = [{"data": (date(2026, 11, 11) + timedelta(days=d)).isoformat(),
                  "total": 12 + ((i + 7) * (d + 3) + (d * d)) % 120 if contatos else 0} for d in range(30)]
        clientes.append({"slug": slug, "empresa": empresa, "url": "/amostra/" + slug,
                         "plano": "teste" if situacao == "teste" else "essencial",
                         "estado": "suspenso" if situacao in ("inadimplente", "cancelado") else "ativo",
                         "situacao": situacao, "criado_em": "2026-10-19T10:00:00-03:00", "usuarios": usuarios,
                         "whatsapp_contratados": numeros, "whatsapp_conectados": numeros if contatos else 0,
                         "contatos": contatos, "ultimo_acesso": AGORA - 1800 * i, "sonda_em": AGORA - 60,
                         "fim_teste": AGORA + 45000 if situacao == "teste" else None,
                         "proxima_cobranca": None if situacao in ("teste", "cancelado") else "2026-12-15",
                         "disco_usado_bytes": (i + 1) * GIB, "disco_limite_bytes": (15 if i == 0 else 5) * GIB,
                         "mensagens_por_dia": serie, "mensagens_7d": sum(x["total"] for x in serie[-7:]),
                         "mensagens_30d": sum(x["total"] for x in serie)})
        recursos[slug] = {"cpu_percentual": 2.5 * (i + 1), "ram_bytes": (i + 1) * 60 * 1024**2,
                          "disco_bytes": (i + 1) * GIB}
        backups[slug] = {"ultimo_em": AGORA - 7200, "externo_em": AGORA - 3600 if i < 4 else None}
    historico = [{"em": AGORA - (47 - i) * 1800, "cpu_percentual": 19 + i * i % 27,
                  "ram_percentual": 45 + i * 13 % 21, "disco_percentual": 32 + i // 10} for i in range(48)]
    return {"clientes": clientes, "atualizado_em": AGORA, "operacoes": True, "entrada_unica": True,
            "resumo": {"ativos": 2, "testes": 1, "inadimplentes": 1, "cancelados": 1,
                       "receita_centavos": 36490, "disco_usado_bytes": 15 * GIB, "discos_medidos": 5},
            "servidor": {"coletado_em": AGORA, "cpu_percentual": 28.4, "carga": [0.81, 0.66, 0.59],
                         "ram": {"usado_bytes": 5 * GIB, "total_bytes": 8 * GIB},
                         "swap": {"usado_bytes": 220 * 1024**2, "total_bytes": 2 * GIB},
                         "disco": {"usado_bytes": 49 * GIB, "livre_bytes": 71 * GIB},
                         "rede": {"recebidos_bytes": 38 * GIB, "enviados_bytes": 12 * GIB},
                         "capacidade": {"clientes_restantes": 2, "ocupacao_percentual": 78},
                         "backups": {"ultimo_em": AGORA - 7200, "externo_em": AGORA - 3600, "clientes": backups},
                         "historico": {"24h": historico, "7d": historico[::2]}, "clientes": recursos}}


class Preview(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def enviar(self, estado, corpo, tipo):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, dados, estado=200):
        self.enviar(estado, json.dumps(dados).encode(), "application/json")

    def do_GET(self):
        caminho = urlsplit(self.path).path
        if caminho == "/antes":
            return self.enviar(200, self.server.antes, "text/html; charset=utf-8")
        if caminho in ("/", "/saas"):
            return self.enviar(200, pagina_metricas(), "text/html; charset=utf-8")
        if caminho == "/api/saas/clientes":
            modo = self.headers.get("Cookie", "")
            if "preview=erro" in modo:
                return self.json({"erro": "Falha simulada"}, 503)
            dados = self.server.dados
            if "preview=vazio" in modo:
                dados = dados | {"clientes": [], "resumo": {}, "operacoes": False, "servidor": None}
            return self.json(dados)
        if caminho.startswith("/api/"):
            return self.json({})
        self.enviar(404, b"", "text/plain")

    def do_POST(self):
        if self.path != "/api/saas/clientes":
            return self.json({}, 404)
        dados = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        acao = dados["acao"]
        for c in self.server.dados["clientes"]:
            if c["slug"] == dados.get("slug"):
                if acao == "detalhar":
                    return self.json({"slug": c["slug"], "pode_alterar_plano": c["plano"] == "essencial",
                                      "pode_excluir": c["estado"] == "suspenso",
                                      "eventos": [{"data": c["criado_em"], "evento": "Conta criada"}]})
                estado = {"suspender": "suspenso", "reativar": "ativo"}.get(acao)
                if estado:
                    c["estado"] = c["situacao"] = estado
                if acao == "excluir" and dados.get("confirmar") == c["slug"] and c["estado"] == "suspenso":
                    self.server.dados["clientes"].remove(c)
                    break
        self.json({"mensagem": "Operação confirmada na prévia."})


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8871), Preview) as servidor:
        servidor.dados = fixture()
        servidor.antes = subprocess.check_output(["git", "show", "381bbc7:painel/index.html"], cwd=RAIZ)
        print("Prévia em http://127.0.0.1:8871/saas", flush=True)
        servidor.serve_forever()
