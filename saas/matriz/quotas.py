"""Entrega os limites comerciais aos volumes já montados, sem provisionamento."""
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from publicar import APP, CONFIG, TRAVA, carregar_config, data_iso, entradas_registro

NOME = "quota-plano.json"


def limites(estado, cliente):
    vinculo = estado["vinculos"].get(cliente["slug"])
    if not vinculo or vinculo["criado_em"] != data_iso(cliente.get("criado_em"), datetime):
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


def entregar(pasta, quota):
    destino = pasta / NOME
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
            if anterior.read(len(conteudo) + 1) == conteudo:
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
        if not banco.is_file():
            return
        with closing(sqlite3.connect(banco.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            linha = db.execute("SELECT dados FROM registro WHERE id=1").fetchone()
        if not linha:
            return
        estado = json.loads(linha[0])
        falhas = []
        for cliente in clientes:
            slug = cliente["slug"]
            if slug == "marcos" or cliente["estado"] not in ("ativo", "suspenso"):
                continue
            try:
                entregar(app / "tenants" / slug / "data", limites(estado, cliente))
            except OSError:
                falhas.append(slug)
        if falhas:
            raise OSError("Entrega de quotas pendente: " + ", ".join(falhas))


if __name__ == "__main__":
    sincronizar()
