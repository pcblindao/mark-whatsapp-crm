"""Catálogo da instalação, montado somente no painel da matriz."""
import http.client
import json
import re
import socket
from contextlib import closing
from datetime import datetime
from pathlib import Path

from saas_metricas import NUMEROS_CLIENTE, data, numero, numeros, serie_cliente, servidor


ROTA = "/api/saas/clientes"
CATALOGO = Path("/run/markcrm-matriz/clientes.json")
SERVIDOR = Path("/run/markcrm-matriz/servidor.json")
SOQUETE = Path("/run/markcrm-matriz/operacoes.sock")
LIMITE = 4096
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)


def autoriza_pagina(matriz, dono_autenticado, matriz_local):
    if not dono_autenticado:
        return False
    if matriz_local:
        return matriz == "matriz"
    try:
        dados = json.loads(CATALOGO.read_text(encoding="utf-8"))
        return dados["matriz"] == matriz and bool(DOMINIO.fullmatch(dados["dominio"]))
    except (OSError, TypeError, ValueError, KeyError):
        return False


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

        try:
            discos = json.loads(CATALOGO.with_name("quotas-disco.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            discos = {}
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
                **numeros(um, NUMEROS_CLIENTE),
                "criado_em": data(um.get("criado_em"), datetime),
                "vencimento_manual": data(um.get("vencimento_manual")),
                "proxima_cobranca": data(um.get("proxima_cobranca")),
                "mensagens_por_dia": serie_cliente(um.get("mensagens_por_dia")),
                "url": (f"https://{catalogo['dominio']}/entrar/?conta={slug}"
                        if central else f"https://{slug}.{catalogo['dominio']}/"),
            })
            disco = discos.get(slug)
            if disco and disco.get("criado_em") == clientes[-1]["criado_em"]:
                clientes[-1]["disco_limite_bytes"] = numero(disco.get("disco_limite_bytes"))
        ativos = [c for c in clientes if c["situacao"] == "ativo"]
        receita = sum(c["mensal_centavos"] for c in ativos) if all(c["mensal_centavos"] is not None for c in ativos) else None
        resumo = numeros(catalogo.get("resumo"), ("ativos", "testes", "inadimplentes", "cancelados",
                                                  "disco_usado_bytes", "discos_medidos"))
        resumo["receita_centavos"] = receita
        return 200, {"clientes": clientes, "operacoes": SOQUETE.is_socket(), "entrada_unica": central,
                     "atualizado_em": numero(catalogo.get("atualizado_em")), "resumo": resumo,
                     "servidor": servidor(SERVIDOR, {c["slug"] for c in clientes})}
    except (OSError, TypeError, ValueError, KeyError):
        return 503, {"erro": "Não foi possível carregar os clientes."}


class ConexaoPrivada(http.client.HTTPConnection):
    def __init__(self, soquete):
        super().__init__("localhost", timeout=1845)
        self.soquete = str(soquete)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.soquete)


def sincronizar_quotas(matriz):
    try:
        with closing(ConexaoPrivada(SOQUETE)) as http:
            http.timeout = 8
            http.request("POST", "/interno/clientes", body=b'{"acao":"sincronizar-quotas"}',
                         headers={"Content-Type": "application/json", "X-MarkCRM-Matriz": matriz})
            return http.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False


def operacao(matriz, dono_autenticado, matriz_local, cabecalhos, entrada, autorizar=None):
    if not autoriza_pagina(matriz, dono_autenticado, matriz_local):
        return 404, {"erro": "Rota inexistente."}
    if matriz_local or not SOQUETE.is_socket():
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
        dados = json.loads(corpo)
    except (ValueError, RecursionError):
        dados = None
    if not isinstance(dados, dict):
        return 400, {"erro": "Confira os dados do pedido."}
    if dados.get("acao") == "sincronizar-quotas":
        return 400, {"erro": "Escolha uma operação válida."}
    executar = lambda: encaminhar(matriz, corpo)
    return autorizar(dados, executar) if autorizar else executar()


def encaminhar(matriz, corpo):
    try:
        with closing(ConexaoPrivada(SOQUETE)) as http:
            http.request("POST", "/interno/clientes", body=corpo, headers={
                "Content-Type": "application/json", "X-MarkCRM-Matriz": matriz,
            })
            retorno = http.getresponse()
            return retorno.status, json.loads(retorno.read(8192))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return 503, {"erro": "Não foi possível confirmar a operação. Atualize a lista."}
