#!/usr/bin/env python3
"""Publica os campos do registro de operação que o dono da matriz precisa."""
import argparse
import csv
import json
import os
import re
import tempfile
from pathlib import Path

from cobranca_matriz import caminho_banco, ler_cobranca
from dados_matriz import (
    CADASTROS, COBRANCA_CONF, cadastro_resumo, centavos, cobranca_resumo, data_iso, estado_cliente, hora_atual, inteiro,
)

APP = Path("/srv/markcloud/markcrm")
CONFIG = Path("/etc/markcloud/markcrm-matriz.conf")
SAIDA = APP / "matriz" / "catalogo"
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)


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


def catalogo(registro, matriz, dominio, banco=CADASTROS, banco_cobranca=None):
    entradas = entradas_registro(registro, matriz, dominio)
    testes = cadastro_resumo(banco)
    cobranca = cobranca_resumo(banco_cobranca)
    agora = hora_atual()
    clientes = []
    for linha in entradas:
        cadastro = testes.get(linha["slug"], {})
        publico = {campo: linha[campo] for campo in ("slug", "empresa", "estado", "plano")}
        publico.update(
            situacao=estado_cliente(linha, cadastro, agora, cobranca.get(linha["slug"])),
            exclusao_prevista=cadastro.get("exclusao_prevista_em"),
            fim_teste=cadastro.get("trial_expira_em"),
            criado_em=data_iso(linha.get("criado_em")),
            whatsapp_contratados=inteiro(linha.get("numeros")),
            mensal_centavos=centavos(linha.get("mensal")),
        )
        clientes.append(publico)
    return {"matriz": matriz, "dominio": dominio, "clientes": clientes, "atualizado_em": agora}


def carregar_config(caminho=CONFIG):
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    banco = dados.get("banco_cobranca")
    if banco and not Path(banco).is_absolute():
        raise ValueError("Configure um caminho absoluto para o banco de cobrança.")
    return {"matriz": dados["matriz"], "dominio": dados["dominio"],
            "banco_cobranca": Path(banco) if banco else None,
            "alterar_plano": dados.get("alterar_plano"),
            "entrada_unica": dados.get("entrada_unica", True) is True}


def publicar(registro, matriz, dominio, destino=SAIDA, entrada_unica=True, banco_cobranca=None):
    banco = banco_cobranca or caminho_banco(ler_cobranca(COBRANCA_CONF))
    dados = catalogo(registro, matriz, dominio, banco_cobranca=banco)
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    if not args.config.exists():
        return
    config = carregar_config(args.config)
    publicar(APP / "registro.tsv", config["matriz"], config["dominio"], entrada_unica=config["entrada_unica"],
             banco_cobranca=config["banco_cobranca"])


if __name__ == "__main__":
    main()
