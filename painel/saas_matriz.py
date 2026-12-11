"""Catálogo da instalação, montado somente no painel da matriz."""
import http.client
import json
import re
import socket
from contextlib import closing
from datetime import date, datetime
from math import isfinite
from pathlib import Path


ROTA = "/api/saas/clientes"
CATALOGO = Path("/run/markcrm-matriz/clientes.json")
SERVIDOR = Path("/run/markcrm-matriz/servidor.json")
SOQUETE = Path("/run/markcrm-matriz/operacoes.sock")
LIMITE = 4096
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)

NUMEROS_CLIENTE = ("whatsapp_conectados", "whatsapp_contratados", "usuarios", "contatos", "mensagens_7d",
                   "mensagens_30d", "disco_usado_bytes", "disco_limite_bytes", "mensal_centavos", "ultimo_acesso",
                   "fim_teste", "coletado_em", "sonda_em", "exclusao_prevista")


def numeros(origem, campos):
    origem = objeto(origem)
    return {campo: numero(origem.get(campo)) for campo in campos}


def numero(valor):
    return valor if type(valor) in (int, float) and 0 <= valor <= 2**53 - 1 and isfinite(valor) else None


def objeto(valor):
    return valor if isinstance(valor, dict) else {}


def lista(valor):
    return valor if isinstance(valor, list) else []


def data(valor, classe=date):
    try:
        return classe.fromisoformat(valor).isoformat()
    except (TypeError, ValueError):
        return None


def serie_cliente(origem):
    pontos = []
    for p in lista(origem)[-30:]:
        dia, total = data(objeto(p).get("data")), numero(objeto(p).get("total"))
        if dia and total is not None:
            pontos.append({"data": dia, "total": total})
    return pontos


def servidor(slugs):
    try:
        with SERVIDOR.open(encoding="utf-8") as arquivo:
            origem = json.loads(arquivo.read(262_145))
        if not isinstance(origem, dict):
            return None
    except (OSError, ValueError):
        return None
    dados = numeros(origem, ("coletado_em", "cpu_percentual"))
    dados["carga"] = [numero(x) for x in lista(origem.get("carga"))[:3]]
    for chave in ("ram", "swap", "disco"):
        dados[chave] = numeros(origem.get(chave), ("usado_bytes", "livre_bytes", "total_bytes"))
    dados["rede"] = numeros(origem.get("rede"), ("recebidos_bytes", "enviados_bytes"))
    dados["capacidade"] = numeros(origem.get("capacidade"), ("clientes_ativos", "limite_configurado",
                                                            "clientes_restantes", "ocupacao_percentual"))
    dados["historico"] = {}
    for periodo, limite in (("24h", 96), ("7d", 168)):
        pontos = lista(objeto(origem.get("historico")).get(periodo))
        dados["historico"][periodo] = [
            numeros(p, ("em", "cpu_percentual", "ram_percentual", "disco_percentual"))
            for p in pontos[-limite:] if numero(objeto(p).get("em")) is not None
        ]
    backups = objeto(origem.get("backups"))
    dados["backups"] = numeros(backups, ("ultimo_em", "externo_em"))
    dados["backups"]["clientes"] = {
        slug: numeros(objeto(backups.get("clientes")).get(slug), ("ultimo_em", "externo_em"))
        for slug in slugs if slug in objeto(backups.get("clientes"))
    }
    dados["clientes"] = {slug: numeros(objeto(origem.get("clientes")).get(slug),
                                        ("cpu_percentual", "ram_bytes", "disco_bytes"))
                         for slug in slugs if slug in objeto(origem.get("clientes"))}
    return dados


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
                "proxima_cobranca": data(um.get("proxima_cobranca")),
                "mensagens_por_dia": serie_cliente(um.get("mensagens_por_dia")),
                "url": (f"https://{catalogo['dominio']}/entrar/?conta={slug}"
                        if central else f"https://{slug}.{catalogo['dominio']}/"),
            })
        ativos = [c for c in clientes if c["situacao"] == "ativo"]
        receita = sum(c["mensal_centavos"] for c in ativos) if all(c["mensal_centavos"] is not None for c in ativos) else None
        resumo = numeros(catalogo.get("resumo"), ("disco_usado_bytes", "discos_medidos"))
        resumo["receita_centavos"] = receita
        return 200, {"clientes": clientes, "operacoes": SOQUETE.is_socket(), "entrada_unica": central,
                     "atualizado_em": numero(catalogo.get("atualizado_em")), "resumo": resumo,
                     "servidor": servidor({c["slug"] for c in clientes})}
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
        with closing(ConexaoPrivada(SOQUETE)) as http:
            http.request("POST", "/interno/clientes", body=corpo, headers={
                "Content-Type": "application/json", "X-MarkCRM-Matriz": matriz,
            })
            retorno = http.getresponse()
            return retorno.status, json.loads(retorno.read(8192))
    except (OSError, http.client.HTTPException, ValueError):
        return 503, {"erro": "Não foi possível confirmar a operação. Atualize a lista."}
