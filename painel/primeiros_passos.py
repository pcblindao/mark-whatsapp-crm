"""Marcos de primeiro uso no volume da empresa. Nunca guarda conteúdo de conversas."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import quota_plano

PASSOS = ("whatsapp", "conversas", "crm", "tarefas", "agenda", "ia")


def elegivel():
    if os.getenv("MARK_SAAS_MATRIZ_LOCAL") == "1" or any(
            os.getenv(k) in ("marcos", "matriz") for k in ("SLUG", "MARK_TENANT_SLUG")):
        return False
    # A franquia identifica contas sem marcador. Um plano explícito prevalece.
    if os.getenv("MARK_PLANO") not in (None, "", "gratis"):
        return False
    try:
        q = quota_plano.documento()
    except ValueError:
        return False
    return all(type(q.get(k)) is int and q[k] > 0
               for k in ("contatos_incluidos", "agendas_incluidas"))


def conectado(g):
    with g["_whatsapp_oficial"].db() as db:
        if db.execute("SELECT 1 FROM numeros WHERE status='ok' LIMIT 1").fetchone():
            return True
    return any(g["_situacao_numero"](aid).get("logged_in") is True
               for aid in g["ACCOUNT_IDS_TODOS"])


def existe(pasta, arquivo, tabela):
    uri = (pasta / arquivo).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        return bool(db.execute("SELECT 1 FROM " + tabela + " LIMIT 1").fetchone())


def atualizar(g, dados):
    acao, passo = dados.get("acao"), dados.get("passo")
    if acao in ("pular", "voltar", "dica"):
        if passo not in PASSOS:
            raise ValueError
    elif acao not in ("ler", "verificar", "fechar", "retomar", "conversa"):
        raise ValueError
    pasta = Path(g["AQUI"])
    with closing(sqlite3.connect(pasta / "primeiros-passos.db")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS marcas (nome TEXT PRIMARY KEY)")
        def ler():
            return {r[0] for r in db.execute("SELECT nome FROM marcas")}

        marcas = ler()
        adicionar, remover = set(), set()
        if acao == "verificar":
            # Não segurar transação enquanto o WhatsApp responde.
            provas = {
                "crm": lambda: existe(pasta, "crm.db", "oportunidades"),
                "tarefas": lambda: existe(pasta, "crm.db", "tarefas"),
                "agenda": lambda: existe(pasta, "agendamento.db", "reunioes"),
                "ia": lambda: any(g["ia_conectada"](p) for p in g["ia_ordem"]()),
                "whatsapp": lambda: conectado(g),
            }
            for chave, prova in provas.items():
                if chave not in marcas:
                    try:
                        if prova():
                            adicionar.add(chave)
                    except (sqlite3.Error, OSError, ValueError):
                        continue
        elif acao == "conversa":
            adicionar.add("conversas")
        elif acao == "fechar":
            adicionar.add("fechado")
        elif acao == "retomar":
            remover.add("fechado")
        elif acao == "dica":
            adicionar.add("dica:" + passo)
        elif acao == "pular":
            adicionar.add("pular:" + passo)
        elif acao == "voltar":
            remover.add("pular:" + passo)
        with db:
            db.executemany("INSERT OR IGNORE INTO marcas VALUES (?)", [(k,) for k in adicionar])
            db.executemany("DELETE FROM marcas WHERE nome=?", [(k,) for k in remover])
        marcas = ler()
        return dict(ativo=True, fechado="fechado" in marcas,
                    feitos=[p for p in PASSOS if p in marcas],
                    pulados=[p for p in PASSOS if p not in marcas and "pular:" + p in marcas],
                    dicas=[p for p in PASSOS if "dica:" + p in marcas])
