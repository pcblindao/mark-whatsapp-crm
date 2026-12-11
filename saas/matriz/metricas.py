#!/usr/bin/env python3
"""Coleta métricas do host para o catálogo privado da única matriz."""
import csv
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from publicar import APP, SAIDA, SLUG

ESTADO = Path("/var/lib/markcloud-markcrm-metricas")
GIB = 1024 ** 3


def ler_json(caminho, padrao):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return padrao


def gravar(caminho, dados, modo, grupo=0):
    fd, nome = tempfile.mkstemp(dir=caminho.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            os.fchmod(arquivo.fileno(), modo)
            os.fchown(arquivo.fileno(), 0, grupo)
            json.dump(dados, arquivo, separators=(",", ":"), allow_nan=False)
        os.replace(nome, caminho)
    finally:
        Path(nome).unlink(missing_ok=True)


def soma_cpu():
    valores = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    return sum(valores), valores[3] + valores[4]


def cpu_percentual(atual, anterior):
    if anterior is None:
        return None
    total, parado = (valor - passado for valor, passado in zip(atual, anterior))
    return round(100 * (total - parado) / total, 2) if total > 0 and 0 <= parado <= total else None


def memoria():
    campos = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
    valores = {}
    for linha in Path("/proc/meminfo").read_text().splitlines():
        nome, _, valor = linha.partition(":")
        if nome in campos:
            valores[nome] = int(valor.split()[0]) * 1024
    return bytes_uso(valores["MemTotal"], valores["MemAvailable"]), bytes_uso(valores["SwapTotal"], valores["SwapFree"])


def bytes_uso(total, livre):
    return {"usado_bytes": total - livre, "livre_bytes": livre, "total_bytes": total}


def rede():
    interfaces = {
        linha.split()[0] for linha in Path("/proc/net/route").read_text().splitlines()[1:]
        if linha.split()[1] == "00000000"
    }
    recebidos = enviados = 0
    for linha in Path("/proc/net/dev").read_text().splitlines()[2:]:
        nome, _, contadores = linha.partition(":")
        if nome.strip() in interfaces:
            valores = contadores.split()
            recebidos += int(valores[0])
            enviados += int(valores[8])
    return {"recebidos_bytes": recebidos, "enviados_bytes": enviados}


def percentual(dados):
    return round(100 * dados["usado_bytes"] / dados["total_bytes"], 2) if dados["total_bytes"] else 0


def docker_stats(nomes):
    if not nomes:
        return {}
    resultado = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", *nomes],
                               capture_output=True, text=True, timeout=20, check=True)
    dados = {}
    unidades = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": GIB, "TiB": 1024 ** 4}
    for linha in resultado.stdout.splitlines():
        info = json.loads(linha)
        mem = re.fullmatch(r"([0-9.]+)\s*(\w+)", info["MemUsage"].split("/", 1)[0].strip())
        dados[info["Name"]] = {
            "cpu_percentual": float(info["CPUPerc"].removesuffix("%")) if info["CPUPerc"].endswith("%") else None,
            "ram_bytes": round(float(mem[1]) * unidades[mem[2]]) if mem and mem[2] in unidades else None,
        }
    return dados


def medir_clientes(registro):
    resultado = subprocess.run(
        ["docker", "ps", "--filter", "label=markcloud.app=markcrm", "--format", "{{.Names}}"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    nomes = sorted(set(resultado.stdout.splitlines()) & {f"crm-{slug}" for slug in registro})
    try:
        stats = docker_stats(nomes)
    except (subprocess.SubprocessError, ValueError, KeyError):
        stats = {}
    clientes = {}
    for slug in registro:
        pasta = APP / "tenants" / slug / "data"
        ativo = f"crm-{slug}" in nomes
        dados = stats.get(f"crm-{slug}", {"cpu_percentual": None if ativo else 0, "ram_bytes": None if ativo else 0})
        try:
            if pasta.resolve(strict=True) != pasta:
                raise ValueError("Pasta de dados fora do cliente")
            uso = subprocess.run(["du", "-sxB1", "--", str(pasta)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 check=True, timeout=8, text=True)
            disco = int(uso.stdout.split()[0])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            disco = None
        limite = None
        try:
            config = (pasta.parent / "tenant.env").read_text(encoding="utf-8")
            valor = re.search(r"^MARK_DISCO_GB=([1-9][0-9]{0,4})$", config, re.M)
            if valor:
                limite = int(valor[1]) * GIB
        except (OSError, UnicodeError):
            pass
        clientes[slug] = dados | {
            "disco_bytes": disco, "disco_limite_bytes": limite, "ativo": ativo,
            "disco_alerta": disco is not None and limite is not None and disco * 10 >= 9 * limite,
        }
    return clientes


def mtime(caminho):
    try:
        return int(caminho.stat().st_mtime)
    except FileNotFoundError:
        return None


def estado_backups(registro):
    raiz = APP / "backups"
    clientes = {}
    for slug in registro:
        def ultima(pasta):
            return max((m for p in pasta.glob(f"{slug}-*.tar.zst") if (m := mtime(p)) is not None), default=None)
        diaria = ultima(raiz / slug)
        publicacao = ultima(raiz / slug / "deploy")
        estado = ler_json(raiz / slug / ".estado.json", {})
        clientes[slug] = {
            "ultimo_em": diaria,
            "publicacao_em": publicacao,
            "externo_em": estado.get("externo_em"),
            "falha_em": estado.get("falha_em"),
        }
    return {campo: max((c[campo] for c in clientes.values() if c[campo] is not None), default=None)
            for campo in ("ultimo_em", "publicacao_em", "externo_em", "falha_em")} | {"clientes": clientes}


def resumir(historico, agora, janela, intervalo):
    grupos = {}
    for ponto in historico:
        if agora - janela <= ponto["em"] <= agora:
            grupos[ponto["em"] // intervalo] = ponto
    return list(grupos.values())


def atualizar_disco_diario(anterior, clientes, hoje):
    inicio = (hoje - timedelta(days=29)).isoformat()
    fim = hoje.isoformat()
    historico = {}
    for slug, medicao in clientes.items():
        dias = {p["data"]: p["usado_bytes"] for p in anterior.get(slug, [])
                if inicio <= p["data"] <= fim}
        if medicao["disco_bytes"] is not None:
            dias[fim] = medicao["disco_bytes"]
        historico[slug] = [{"data": dia, "usado_bytes": dias[dia]} for dia in sorted(dias)]
    return historico


def capacidade(registro, ram, disco, cpu):
    conf = Path("/etc/markcloud/markcrm.conf").read_text(encoding="utf-8")
    valor = re.search(r"^MAX_TENANTS=([1-9][0-9]{0,2})$", conf, re.M)
    limite = int(valor[1]) if valor else 2
    ativos = sum(estado == "ativo" for estado in registro.values())
    espaco = max(0, (ram["livre_bytes"] - 768 * 1024 ** 2) // GIB)
    seguro = percentual(disco) < 85 and (cpu is None or cpu < 85)
    return {"clientes_ativos": ativos, "limite_configurado": limite,
            "clientes_restantes": min(max(0, limite - ativos), espaco) if seguro else 0,
            "ocupacao_percentual": round(100 * ativos / limite, 2)}


def main():
    with (APP / "registro.tsv").open(encoding="utf-8") as arquivo:
        linhas = [c for c in csv.DictReader(arquivo, delimiter="\t") if SLUG.fullmatch(c.get("slug") or "")]
    registro = {c["slug"]: c["estado"] for c in linhas}
    criacoes = {c["slug"]: c.get("criado_em") for c in linhas}
    caminho = ESTADO / "historico.json"
    estado = ler_json(caminho, {})
    agora = int(time.time())
    atual = soma_cpu()
    cpu = cpu_percentual(atual, estado.get("cpu"))
    ram, swap = memoria()
    fs = os.statvfs(APP)
    disco = bytes_uso(fs.f_blocks * fs.f_frsize, fs.f_bavail * fs.f_frsize)
    carga = [round(n, 2) for n in os.getloadavg()]
    ponto = {"em": agora, "cpu_percentual": cpu, "ram_percentual": percentual(ram), "disco_percentual": percentual(disco)}
    pontos = resumir([*estado.get("pontos", ()), ponto], agora, 7 * 86400, 300)
    clientes = medir_clientes(registro)
    hoje = datetime.fromtimestamp(agora, ZoneInfo("America/Sao_Paulo")).date()
    anteriores = {slug: serie for slug, serie in estado.get("disco_diario", {}).items()
                  if slug in criacoes and criacoes[slug] == estado.get("criacoes", {}).get(slug)}
    diario = atualizar_disco_diario(anteriores, clientes, hoje)
    for slug, pontos_cliente in diario.items():
        clientes[slug]["disco_diario"] = pontos_cliente
    resumo = {
        "coletado_em": agora, "cpu_percentual": cpu, "carga": carga, "ram": ram, "swap": swap, "disco": disco,
        "rede": rede(), "capacidade": capacidade(registro, ram, disco, cpu), "clientes": clientes,
        "backups": estado_backups(registro),
        "historico": {"24h": resumir(pontos, agora, 86400, 900), "7d": resumir(pontos, agora, 7 * 86400, 3600)},
    }
    gravar(caminho, {"cpu": atual, "pontos": pontos, "disco_diario": diario, "criacoes": criacoes}, 0o600)
    gravar(SAIDA / "servidor.json", resumo, 0o640, 10001)


if __name__ == "__main__":
    main()
