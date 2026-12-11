#!/usr/bin/env python3
"""Publica os campos do registro de operação que o dono da matriz precisa."""
import argparse
import csv
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from cobranca_matriz import caminho_banco, ler_cobranca
from dados_matriz import (
    CADASTROS, COBRANCA_CONF, cadastro_resumo, centavos, cobranca_resumo, estado_cliente, hora_atual,
)

APP = Path("/srv/markcloud/markcrm")
CONFIG = Path("/etc/markcloud/markcrm-matriz.conf")
SAIDA = APP / "matriz" / "catalogo"
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)
TRAVA = "/run/lock/markcloud-markcrm.lock"
INTERVALO_METRICAS = 300


def inteiro(valor, limite=2**53 - 1):
    return valor if type(valor) is int and 0 <= valor <= limite else None


def numero_tsv(valor, minimo, padrao):
    if isinstance(valor, str) and re.fullmatch(r"[0-9]{1,3}", valor) and int(valor) >= minimo:
        return int(valor)
    return padrao


def data_iso(valor, tipo):
    try:
        return tipo.fromisoformat(valor).isoformat()
    except (ValueError, TypeError):
        return None


def ler_json(caminho):
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def entradas_registro(registro, matriz, dominio):
    if not SLUG.fullmatch(matriz) or not DOMINIO.fullmatch(dominio):
        raise ValueError("Slug da matriz ou domínio inválido.")
    with registro.open(encoding="utf-8", newline="") as arquivo:
        linhas = csv.DictReader(arquivo, delimiter="\t")
        campos = ("slug", "empresa", "estado", "plano")
        if not linhas.fieldnames or any(campo not in linhas.fieldnames for campo in campos):
            raise ValueError("Registro de clientes inválido.")
        clientes = []
        achou_matriz = False
        for linha in linhas:
            slug = linha["slug"]
            if slug == matriz:
                achou_matriz = True
            elif SLUG.fullmatch(slug or ""):
                clientes.append({campo: valor or "" for campo, valor in linha.items() if campo})
    if not achou_matriz:
        raise ValueError("A conta matriz precisa estar no registro da instalação.")
    clientes.sort(key=lambda linha: (linha["empresa"].casefold(), linha["slug"]))
    return clientes


def catalogo(registro, matriz, dominio, banco=CADASTROS, banco_cobranca=None, *, medicoes=None):
    planos = ler_json(registro.parent / "templates" / "planos.json")
    clientes = []
    for linha in entradas_registro(registro, matriz, dominio):
        cliente = {campo: linha[campo] for campo in ("slug", "empresa", "estado", "plano")}
        cliente["vencimento_manual"] = data_iso(linha.get("vencimento_manual"), date)
        marcador = registro.parent / "tenants" / cliente["slug"] / "suspensao-matriz"
        if cliente["estado"] == "suspenso" and marcador.is_file():
            cliente["pausado"] = marcador.read_text().strip() == "pausa"
        plano = planos.get(cliente["plano"], {})
        incluidos = plano.get("numeros_incluidos", 1)
        numeros = numero_tsv(linha.get("numeros"), incluidos, incluidos)
        extra = numero_tsv(linha.get("armaz_extra_10gb"), 0, 0)
        preco = mensalidade(plano, planos.get("addons", {}), numeros, extra, incluidos)
        limite = plano.get("disco_gb")
        cliente.update(criado_em=data_iso(linha.get("criado_em"), datetime),
                       whatsapp_contratados=numeros, armazenamento_extra=extra,
                       mensal_centavos=preco if preco is not None else centavos(linha.get("mensal")),
                       disco_limite_bytes=(limite + 10 * extra) * 1024**3 if type(limite) is int else None)
        clientes.append(cliente)
    dados = {"matriz": matriz, "dominio": dominio, "clientes": clientes}
    enriquecer(dados, medicoes or {}, cadastro_resumo(banco), cobranca_resumo(banco_cobranca), hora_atual())
    return dados


def mensalidade(plano, adicionais, numeros, extra, incluidos):
    if "preco_mensal" not in plano:
        return None
    preco = Decimal(str(plano["preco_mensal"]))
    if not preco:
        return 0
    preco += (numeros - incluidos) * Decimal(str(adicionais["whatsapp_adicional"]))
    preco += extra * Decimal(str(adicionais["armazenamento_10gb"]))
    return int(preco * 100)


def sondar(cliente, script):
    try:
        resposta = subprocess.run(
            ["/usr/bin/docker", "exec", "-i", "--user", "10001:10001", "crm-" + cliente["slug"], "python", "-"],
            input=script, capture_output=True, timeout=12, check=True,
        )
        if len(resposta.stdout) <= 8192:
            dados = json.loads(resposta.stdout)
            if isinstance(dados, dict):
                return dados
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {}


def disco_usado(raiz, slug):
    dados = raiz / "tenants" / slug / "data"
    if dados.parent.is_symlink() or dados.is_symlink() or not dados.is_dir():
        return None
    try:
        resposta = subprocess.run(["/usr/bin/du", "-sx", "-B1", "--", str(dados)], capture_output=True,
                                  timeout=8, check=True)
        return inteiro(int(resposta.stdout.split(b"\t", 1)[0]))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def serie_segura(serie, limite=30):
    if not isinstance(serie, list):
        return None
    retorno = []
    for ponto in serie[-limite:]:
        if isinstance(ponto, dict):
            dia = data_iso(ponto.get("data"), date)
            total = inteiro(ponto.get("total"))
            if dia and total is not None:
                retorno.append({"data": dia, "total": total})
    return retorno or None


def coletar_cliente(cliente, anterior, raiz, script, agora, consultar_cobranca):
    estado = cliente["estado"]
    sonda = sondar(cliente, script) if estado == "ativo" else {}
    serie = serie_segura(sonda.get("mensagens_por_dia"))
    if serie is None and estado == "suspenso":
        serie = serie_segura(anterior.get("mensagens_por_dia"))
    cobranca = consultar_cobranca(cliente["slug"])
    vencimentos = [data_iso(v.get("data"), date) for v in cobranca.get("vencimentos", [])
                   if isinstance(v, dict)] if isinstance(cobranca.get("vencimentos"), list) else []
    vencimentos.append(data_iso(cobranca.get("proximo_vencimento"), date))
    return {
        "criado_em": cliente["criado_em"],
        "coletado_em": agora,
        "sonda_em": agora if sonda else (anterior.get("sonda_em") if estado == "suspenso" else None),
        "whatsapp_conectados": 0 if estado == "suspenso" else inteiro(sonda.get("whatsapp_conectados"), 999),
        "usuarios": inteiro(sonda.get("usuarios", anterior.get("usuarios") if estado == "suspenso" else None)),
        "contatos": inteiro(sonda.get("contatos", anterior.get("contatos") if estado == "suspenso" else None)),
        "ultimo_acesso": inteiro(sonda.get("ultimo_acesso") or anterior.get("ultimo_acesso")),
        "disco_usado_bytes": disco_usado(raiz, cliente["slug"]),
        "mensagens_por_dia": serie,
        "cobranca_estado": cobranca.get("estado") if cobranca.get("estado") in ("inadimplente", "cancelada") else None,
        "proxima_cobranca": min((v for v in vencimentos if v), default=None),
    }


def enriquecer(dados, medicoes, cadastros, cobrancas, agora):
    resumo = dict.fromkeys(("ativos", "testes", "inadimplentes", "cancelados", "receita_centavos",
                           "disco_usado_bytes", "discos_medidos"), 0)
    contagens = {"ativo": "ativos", "teste": "testes", "inadimplente": "inadimplentes", "cancelado": "cancelados"}
    for cliente in dados["clientes"]:
        slug = cliente["slug"]
        medicao = medicoes.get(slug, {})
        cadastro = cadastros.get(slug, {})
        if medicao.get("criado_em") != cliente["criado_em"]:
            medicao = {}
        cliente.update(medicao)
        fase = medicao.get("cobranca_estado")
        remoto = "cancelado" if fase == "cancelada" else fase
        cliente["situacao"] = estado_cliente(cliente, cadastro, agora, remoto or cobrancas.get(slug))
        cliente["fim_teste"] = inteiro(cadastro.get("trial_expira_em")) if cadastro.get("estado") != "pago" else None
        cliente["exclusao_prevista"] = inteiro(cadastro.get("exclusao_prevista_em"))
        serie = cliente.get("mensagens_por_dia")
        if serie:
            cliente["mensagens_7d"] = sum(p["total"] for p in serie[-7:])
            cliente["mensagens_30d"] = sum(p["total"] for p in serie)
        classe = contagens.get(cliente["situacao"])
        if classe:
            resumo[classe] += 1
        if classe == "ativos":
            resumo["receita_centavos"] += cliente["mensal_centavos"] or 0
        if cliente.get("disco_usado_bytes") is not None:
            resumo["disco_usado_bytes"] += cliente["disco_usado_bytes"]
            resumo["discos_medidos"] += 1
    dados.update(resumo=resumo, atualizado_em=agora)


MEDICAO = ("criado_em", "coletado_em", "sonda_em", "whatsapp_conectados", "usuarios", "contatos", "ultimo_acesso",
           "disco_usado_bytes", "mensagens_por_dia", "cobranca_estado", "proxima_cobranca")


def medicoes_anteriores(destino):
    return {cliente["slug"]: {campo: cliente[campo] for campo in MEDICAO if campo in cliente}
            for cliente in ler_json(destino / "clientes.json").get("clientes", [])
            if isinstance(cliente, dict) and isinstance(cliente.get("slug"), str)}


def carregar_config(caminho=CONFIG):
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    banco = dados.get("banco_cobranca")
    if banco and not Path(banco).is_absolute():
        raise ValueError("Configure um caminho absoluto para o banco de cobrança.")
    return {"matriz": dados["matriz"], "dominio": dados["dominio"],
            "banco_cobranca": Path(banco) if banco else None,
            "alterar_plano": dados.get("alterar_plano"),
            "entrada_unica": dados.get("entrada_unica", True) is True}


def publicar(registro, matriz, dominio, destino=SAIDA, entrada_unica=True, banco_cobranca=None, *, medicoes=None):
    anteriores = medicoes_anteriores(destino)
    banco = banco_cobranca or caminho_banco(ler_cobranca(COBRANCA_CONF))
    dados = catalogo(registro, matriz, dominio, banco_cobranca=banco, medicoes=anteriores | (medicoes or {}))
    dados["entrada_unica"] = entrada_unica
    destino.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=destino, encoding="utf-8", delete=False) as arquivo:
            temporario = Path(arquivo.name)
            json.dump(dados, arquivo, ensure_ascii=False)
            os.fchmod(arquivo.fileno(), 0o640)
            os.fchown(arquivo.fileno(), 0, 10001)
        temporario.replace(destino / "clientes.json")
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)
    return dados


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    if not args.config.exists():
        return
    config = carregar_config(args.config)
    import fcntl
    from cobranca_matriz import Gestao
    from regras import ErroCadastro

    try:
        valores = ler_cobranca(COBRANCA_CONF)
        gestao = Gestao.configurar(valores)
        banco = config["banco_cobranca"] or caminho_banco(valores)
    except (OSError, ValueError):
        gestao, banco = None, None

    def consultar(slug):
        if gestao:
            try:
                dados = gestao.status(slug)
                if dados["simulacao"] is False:
                    return dados
            except ErroCadastro:
                pass
        return {}

    registro = APP / "registro.tsv"
    with open(TRAVA, "a", encoding="utf-8") as trava:
        fcntl.flock(trava, fcntl.LOCK_SH)
        # Publique a entrada do cadastro sem esperar pelas medições de cada contêiner.
        clientes = publicar(registro, config["matriz"], config["dominio"], entrada_unica=config["entrada_unica"],
                            banco_cobranca=banco)["clientes"]
    anteriores = medicoes_anteriores(SAIDA)
    agora = int(time.time())
    pendentes = [c for c in clientes if anteriores.get(c["slug"], {}).get("criado_em") != c["criado_em"]
                 or agora - (anteriores.get(c["slug"], {}).get("coletado_em") or 0) >= INTERVALO_METRICAS]
    if not pendentes:
        return
    script = Path(__file__).with_name("sonda.py").read_bytes()

    def colher(cliente):
        slug = cliente["slug"]
        anterior = anteriores.get(slug, {})
        if anterior.get("criado_em") != cliente["criado_em"]:
            anterior = {}
        return slug, coletar_cliente(cliente, anterior, APP, script, agora, consultar)

    with ThreadPoolExecutor(max_workers=4) as grupo:
        medicoes = dict(grupo.map(colher, pendentes))
    with open(TRAVA, "a", encoding="utf-8") as trava:
        fcntl.flock(trava, fcntl.LOCK_SH)
        publicar(registro, config["matriz"], config["dominio"], entrada_unica=config["entrada_unica"],
                 banco_cobranca=banco, medicoes=medicoes)


if __name__ == "__main__":
    main()
