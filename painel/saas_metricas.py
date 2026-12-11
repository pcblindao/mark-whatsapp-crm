"""Filtra os campos agregados antes de public?-los na API da matriz."""
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from math import isfinite


NUMEROS_CLIENTE = ("whatsapp_conectados", "whatsapp_contratados", "usuarios", "contatos", "mensagens_7d",
                   "mensagens_30d", "disco_usado_bytes", "disco_limite_bytes", "mensal_centavos", "ultimo_acesso",
                   "fim_teste", "coletado_em", "sonda_em", "exclusao_prevista", "armazenamento_extra")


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


def servidor(caminho, slugs):
    try:
        with caminho.open(encoding="utf-8") as arquivo:
            origem = json.loads(arquivo.read(2_097_153))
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
    dados["backups"] = numeros(backups, ("ultimo_em", "publicacao_em", "externo_em", "falha_em"))
    dados["backups"]["clientes"] = {
        slug: numeros(objeto(backups.get("clientes")).get(slug), ("ultimo_em", "publicacao_em", "externo_em", "falha_em"))
        for slug in slugs if slug in objeto(backups.get("clientes"))
    }
    dados["clientes"] = {slug: numeros(objeto(origem.get("clientes")).get(slug),
                                        ("cpu_percentual", "ram_bytes", "disco_bytes"))
                         for slug in slugs if slug in objeto(origem.get("clientes"))}
    try:
        fim = datetime.fromtimestamp(dados["coletado_em"], ZoneInfo("America/Sao_Paulo")).date()
        inicio = (fim - timedelta(days=29)).isoformat()
    except (TypeError, OverflowError, ValueError, OSError):
        fim = None
    for slug, cliente in dados["clientes"].items():
        pontos = lista(objeto(origem["clientes"][slug]).get("disco_diario"))[-30:]
        dias = {dia: uso for p in pontos if (dia := data(objeto(p).get("data")))
                and (uso := numero(objeto(p).get("usado_bytes"))) is not None}
        serie = [{"data": dia, "usado_bytes": dias[dia]} for dia in sorted(dias)
                 if fim and inicio <= dia <= fim.isoformat()]
        cliente["disco_diario"] = serie
        cliente["variacao_disco_bytes"] = serie[-1]["usado_bytes"] - serie[0]["usado_bytes"] if len(serie) >= 2 else None

    def ordem(slug):
        delta = dados["clientes"].get(slug, {}).get("variacao_disco_bytes")
        return (delta is None, -(delta or 0), slug)

    dados["ranking_crescimento_disco"] = sorted(slugs, key=ordem)
    return dados
