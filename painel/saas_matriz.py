"""Catálogo da instalação, montado somente no painel da matriz."""
import http.client
import json
import re
import socket
from contextlib import closing
from pathlib import Path


ROTA = "/api/saas/clientes"
CATALOGO = Path("/run/markcrm-matriz/clientes.json")
SOQUETE = Path("/run/markcrm-matriz/operacoes.sock")
LIMITE = 4096
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)


def resposta(matriz, dono_autenticado, matriz_local=False):
    inexistente = (404, {"erro": "Rota inexistente."})
    if not dono_autenticado:
        return inexistente
    if matriz_local:
        if matriz == "matriz":
            return 200, {"clientes": []}
        return inexistente
    if not CATALOGO.is_file():
        return inexistente
    try:
        catalogo = json.loads(CATALOGO.read_text(encoding="utf-8"))
        if catalogo["matriz"] != matriz or not DOMINIO.fullmatch(catalogo["dominio"]):
            return inexistente

        central = catalogo.get("entrada_unica") is True
        clientes = []
        for um in catalogo["clientes"]:
            slug = um["slug"]
            if not SLUG.fullmatch(slug) or slug == matriz:
                continue
            clientes.append({
                "slug": slug,
                "empresa": str(um["empresa"])[:160],
                "plano": str(um["plano"])[:32],
                "estado": str(um["estado"])[:32],
                "situacao": str(um.get("situacao") or ("bloqueado" if um["estado"] == "suspenso" else
                                "teste" if um["estado"] == "ativo" and um["plano"] == "teste" else um["estado"]))[:32],
                "exclusao_prevista": um.get("exclusao_prevista") if type(um.get("exclusao_prevista")) is int else None,
                "mensal_centavos": um.get("mensal_centavos") if type(um.get("mensal_centavos")) is int else None,
                "url": (f"https://{catalogo['dominio']}/entrar/?conta={slug}"
                        if central else f"https://{slug}.{catalogo['dominio']}/"),
            })
        return 200, {"clientes": clientes, "operacoes": SOQUETE.is_socket(), "entrada_unica": central}
    except (OSError, TypeError, ValueError, KeyError):
        return 503, {"erro": "Não foi possível carregar os clientes."}


class ConexaoPrivada(http.client.HTTPConnection):
    def __init__(self, soquete):
        super().__init__("localhost", timeout=165)
        self.soquete = str(soquete)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.soquete)


def operacao(matriz, dono_autenticado, matriz_local, cabecalhos, entrada):
    status, resposta_atual = resposta(matriz, dono_autenticado, matriz_local)
    if status != 200:
        return status, resposta_atual
    if not resposta_atual.get("operacoes"):
        return 503, {"erro": "As operações da matriz estão indisponíveis."}
    tamanhos = cabecalhos.get_all("Content-Length") or []
    if (cabecalhos.get_content_type() != "application/json" or cabecalhos.get("Transfer-Encoding")
            or len(tamanhos) != 1 or not re.fullmatch(r"[0-9]{1,4}", tamanhos[0])
            or not 0 < int(tamanhos[0]) <= LIMITE):
        return 400, {"erro": "Confira os dados do pedido."}

    corpo = entrada.read(int(tamanhos[0]))
    if len(corpo) != int(tamanhos[0]):
        return 400, {"erro": "Pedido incompleto."}
    try:
        with closing(ConexaoPrivada(SOQUETE)) as http:
            http.request("POST", "/interno/clientes", body=corpo, headers={
                "Content-Type": "application/json", "X-MarkCRM-Matriz": matriz,
            })
            retorno = http.getresponse()
            return retorno.status, json.loads(retorno.read(8192))
    except (OSError, http.client.HTTPException, ValueError):
        return 503, {"erro": "Não foi possível confirmar a operação. Atualize a lista."}
