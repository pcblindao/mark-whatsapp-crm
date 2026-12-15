"""Entrega os limites comerciais aos volumes já montados, sem provisionamento."""
import json
import os
import re
import time
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from publicar import APP, CONFIG, TRAVA, carregar_config, data_iso, entradas_registro, ler_json, numero_tsv

NOME = "quota-plano.json"

# Com o MCP avulso, a lista precisa ser explícita também no legado. Preserve
# os direitos anteriores sem incluir automaticamente novos módulos comerciais.
MODULOS_LEGADO = ("crm", "prospeccao", "hotel", "tarefas", "contatos", "agenda", "estoque",
                  "financeiro", "automacoes", "campanhas", "relatorios", "agentes", "mapas",
                  "ia", "integracao", "oficial", "sociais")


def limites(estado, cliente):
    vinculo = estado["vinculos"].get(cliente["slug"])
    if not vinculo or vinculo.get("plano") is None or vinculo["criado_em"] != data_iso(cliente.get("criado_em"), datetime):
        return {}
    plano = estado["planos"][vinculo["plano"]]
    quota = {}
    for campo in ("usuarios_incluidos", "numeros_incluidos"):
        if campo in plano:
            n = plano[campo]
            if type(n) is not int or not 1 <= n <= 999:
                raise ValueError("Limite comercial inválido.")
            quota[campo] = n
    if "prospeccao" in plano.get("modulos", ()):
        for campo in ("prospeccao_buscas", "prospeccao_contatos"):
            if campo in plano:
                n = plano[campo]
                if type(n) is not int or not 1 <= n <= 999:
                    raise ValueError("Limite comercial de Prospecção inválido.")
                quota[campo] = n
    if "numeros_incluidos" in quota:
        extra = vinculo["extras"].get("whatsapp", 0)
        if type(extra) is not int or not 0 <= extra <= 99999:
            raise ValueError("Adicional inválido.")
        quota["numeros_incluidos"] += extra
    return quota


def disco_contratado(cliente, planos, tenant):
    base = cliente.get("disco_limite_bytes")
    if type(base) is int and base > 0:
        return base
    gib = planos.get(cliente["plano"], {}).get("disco_gb")
    if type(gib) is int and gib > 0:
        return (gib + 10 * numero_tsv(cliente.get("armaz_extra_10gb"), 0, 0)) * 1024**3
    try:
        with (tenant / "tenant.env").open(encoding="utf-8") as arq:
            for linha in arq:
                valor = re.fullmatch(r"MARK_DISCO_GB=([1-9][0-9]{0,4})", linha.strip())
                if valor:
                    return int(valor[1]) * 1024**3
    except FileNotFoundError:
        pass
    return None


def quota_conta(estado, cliente, planos, tenant):
    quota = limites(estado, cliente)
    if cliente.get("plano") == "gratis":
        franquia = planos["gratis"]
        vinculo = estado["vinculos"].get(cliente["slug"])
        if vinculo and vinculo["criado_em"] != data_iso(cliente.get("criado_em"), datetime):
            vinculo = None
        extras = vinculo["extras"] if vinculo else {}
        def adicional(campo):
            valor = extras.get(campo, 0)
            if type(valor) is not int or not 0 <= valor <= 99999:
                raise ValueError("Adicional inválido.")
            return valor
        for campo, extra, unidades in (("usuarios_incluidos", "usuario_adicional", 1),
                                       ("contatos_incluidos", "bloco_contatos", 1000),
                                       ("numeros_incluidos", "whatsapp", 1),
                                       ("disco_limite_bytes", "bloco_disco", 10_000_000_000)):
            quota[campo] = franquia[campo] + adicional(extra) * unidades
        quota["agendas_incluidas"] = quota["usuarios_incluidos"] + adicional("agenda_adicional")
        aliases = {"produtos-e-servicos": "estoque", "marketing": "campanhas",
                   "canais-sociais": "sociais", "mapa-mental": "mapas", "pergunte-a-ia": "ia"}
        comprados = estado["planos"][vinculo["plano"]]["modulos"] if vinculo and vinculo["plano"] else []
        quota["modulos"] = sorted({aliases.get(m, m) for m in comprados + franquia["modulos"]} - {"mcp"})
    base = disco_contratado(cliente, planos, tenant)
    criado = data_iso(cliente.get("criado_em"), datetime)
    slug = cliente["slug"]
    if criado and estado.get("mcp", {}).get(slug) == criado and slug != "marcos":
        quota["modulos"] = sorted(set(quota.get("modulos", MODULOS_LEGADO)) | {"mcp"})
        # Mesma janela da retenção. Uma entrega interrompida não perpetua o acesso.
        quota.update(mcp_conta=slug, mcp_valido_ate=(int(time.time()) // 60 + 2) * 60)
    vinculo = estado["vinculos"].get(cliente["slug"])
    if base and cliente.get("plano") != "gratis":
        extra = vinculo["extras"].get("disco", 0) if vinculo and vinculo["criado_em"] == criado else 0
        if type(extra) is not int or not 0 <= extra <= 99999:
            raise ValueError("Adicional de disco inválido.")
        quota["disco_limite_bytes"] = base + extra * 1024**3
    r = estado.get("retencoes", {}).get(cliente["slug"])
    if r and criado and r["criado_em"] == criado and r["dias"] in (30, 90, 180):
        quota.update(retencao_midia_dias=r["dias"], retencao_conta=cliente["slug"],
                     retencao_valida_ate=(int(time.time()) // 60 + 2) * 60)
    return quota


def entregar(pasta, quota, nome=NOME):
    destino = pasta / nome
    if not quota:
        destino.unlink(missing_ok=True)
        return
    conteudo = json.dumps(quota, sort_keys=True).encode()
    # O volume é gravável pelo cliente. Não siga links ao comparar o arquivo.
    try:
        fd = os.open(destino, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        pass
    else:
        with os.fdopen(fd, "rb") as anterior:
            st = os.fstat(fd)
            if st.st_uid == os.geteuid() and not st.st_mode & 0o022 and st.st_nlink == 1 and anterior.read(len(conteudo) + 1) == conteudo:
                return
    with tempfile.NamedTemporaryFile(dir=pasta, delete=False) as saida:
        temporario = Path(saida.name)
        try:
            saida.write(conteudo)
            saida.flush()
            os.fchmod(saida.fileno(), 0o644)
            os.fsync(saida.fileno())
            temporario.replace(destino)
        finally:
            temporario.unlink(missing_ok=True)


def sincronizar(app=APP, config=CONFIG, trava=TRAVA):
    import fcntl
    cfg = carregar_config(config)
    matriz = cfg["matriz"]
    with open(trava, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        clientes = entradas_registro(app / "registro.tsv", matriz, cfg["dominio"])
        banco = app / "tenants" / matriz / "data/store/saas-planos.db"
        estado = {"vinculos": {}, "planos": {}}
        if banco.is_file():
            with closing(sqlite3.connect(banco.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                tabela = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='registro'").fetchone()
                linha = db.execute("SELECT dados FROM registro WHERE id=1").fetchone() if tabela else None
            if linha:
                estado = json.loads(linha[0])
        planos = ler_json(app / "templates/planos.json")
        falhas = []
        destino = app / "matriz/catalogo"
        indice = {}
        anterior = ler_json(destino / "quotas-disco.json")
        for cliente in clientes:
            slug = cliente["slug"]
            if slug == "marcos" or cliente["estado"] not in ("ativo", "suspenso"):
                continue
            try:
                tenant = app / "tenants" / slug
                quota = quota_conta(estado, cliente, planos, tenant)
                entregar(tenant / "data", quota)
                indice[slug] = {"criado_em": data_iso(cliente.get("criado_em"), datetime),
                                "disco_limite_bytes": quota.get("disco_limite_bytes")}
            except (OSError, KeyError, ValueError, TypeError):
                falhas.append(slug)
                if slug in anterior:
                    indice[slug] = anterior[slug]
        destino.mkdir(parents=True, exist_ok=True)
        entregar(destino, indice, "quotas-disco.json")
        if falhas:
            raise OSError("Entrega de quotas pendente: " + ", ".join(falhas))


if __name__ == "__main__":
    sincronizar()
