"""Fila dos webhooks recebidos e leitura comum para monitoramento."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path


AQUI = Path(__file__).resolve().parent
ENTRADA_DB = os.environ.get("PAINEL_WEBHOOKS_DB", AQUI / "webhooks.db")
SAIDA_DB = os.environ.get("PAINEL_INTEGRACOES_DB", AQUI / "integracoes.db")
RETENCAO = 30 * 86400
JANELA_SEM_CHAVE = 5 * 60


@contextmanager
def entrada():
    with closing(sqlite3.connect(ENTRADA_DB, timeout=10)) as c, c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.executescript("""
            CREATE TABLE IF NOT EXISTS ganchos (
                id TEXT PRIMARY KEY, origem TEXT NOT NULL, evento TEXT NOT NULL,
                criado REAL NOT NULL, pronto REAL NOT NULL, expira REAL NOT NULL,
                trabalho TEXT NOT NULL, concluido REAL);
            CREATE INDEX IF NOT EXISTS gancho_evento ON ganchos(origem, evento, expira);
            CREATE INDEX IF NOT EXISTS gancho_pronto ON ganchos(concluido, pronto);
            CREATE INDEX IF NOT EXISTS gancho_criado ON ganchos(criado);
            CREATE TABLE IF NOT EXISTS gancho_passos (
                gancho TEXT NOT NULL REFERENCES ganchos(id) ON DELETE CASCADE,
                passo TEXT NOT NULL, resultado TEXT, PRIMARY KEY(gancho, passo));
        """)
        yield c


def origem_gancho(token):
    return hashlib.sha256(token.encode()).hexdigest()


def receber(origem, evento, alvos, corpo, por_origem, total):
    agora = time.time()
    trabalho = json.dumps({"alvos": alvos, "corpo": corpo}, ensure_ascii=True, separators=(",", ":"))
    ttl = RETENCAO if evento else JANELA_SEM_CHAVE
    if evento:
        evento = "id:" + hashlib.sha256(evento.encode()).hexdigest()
    else:
        canonico = json.dumps(corpo, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        evento = "corpo:" + hashlib.sha256(canonico.encode()).hexdigest()
    with entrada() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM ganchos WHERE concluido < ?", (agora - RETENCAO,))
        if c.execute("""SELECT 1 FROM ganchos WHERE origem=? AND evento=?
                      AND (concluido IS NULL OR expira>?)""", (origem, evento, agora)).fetchone():
            return True
        n, mesma_origem = c.execute("SELECT COUNT(*), COALESCE(SUM(origem=?),0) FROM ganchos WHERE criado>?",
                                     (origem, agora - 60)).fetchone()
        pendentes = c.execute("SELECT COUNT(*) FROM ganchos WHERE concluido IS NULL").fetchone()[0]
        if n >= total or mesma_origem >= por_origem or pendentes >= 200:
            return False
        c.execute("INSERT INTO ganchos VALUES(?,?,?,?,?,?,?,NULL)",
                  (secrets.token_hex(12), origem, evento, agora, agora, agora + ttl, trabalho))
    return True


def processar_ganchos(executar, registrar):
    """Consumido pelo único laço de automações do painel. O trabalho fica na fila até finalizar."""
    with entrada() as c:
        pedidos = c.execute("""SELECT id, origem, trabalho FROM ganchos WHERE concluido IS NULL AND pronto<=?
                               ORDER BY criado LIMIT 20""", (time.time(),)).fetchall()
    for pedido in pedidos:
        id_ = pedido["id"]
        try:
            executar(id_, pedido["origem"], **json.loads(pedido["trabalho"]))
        except Exception as e:
            with entrada() as c:
                c.execute("UPDATE ganchos SET pronto=? WHERE id=?", (time.time() + 30, id_))
            registrar("automacoes_gancho_erro", repetir=60, erro=type(e).__name__)
        else:
            with entrada() as c:
                c.execute("UPDATE ganchos SET concluido=?, trabalho='' WHERE id=?", (time.time(), id_))


def passo_gancho(chave, fluxo, no, executar, efeito):
    """Retoma passos confirmados. Ações interrompidas podem ter surtido efeito e não são chamadas de novo."""
    if not chave.startswith("w:"):
        return executar()
    id_ = chave[2:].partition("#")[0]
    passo = "|".join((fluxo, chave, no))
    with entrada() as c:
        c.execute("BEGIN IMMEDIATE")
        anterior = c.execute("SELECT resultado FROM gancho_passos WHERE gancho=? AND passo=?", (id_, passo)).fetchone()
        if anterior:
            if anterior[0] is not None:
                return tuple(json.loads(anterior[0]))
            if efeito:
                return False, "interrompido: efeito a confirmar"
        elif efeito:
            c.execute("INSERT INTO gancho_passos VALUES(?,?,NULL)", (id_, passo))
    resultado = executar()
    with entrada() as c:
        c.execute("""INSERT INTO gancho_passos VALUES(?,?,?) ON CONFLICT(gancho,passo)
                     DO UPDATE SET resultado=excluded.resultado""", (id_, passo, json.dumps(resultado)))
    return resultado


def _idade(arquivo, tabela, coluna, filtro, agora):
    arquivo = Path(arquivo)
    if not arquivo.is_file():
        return 0
    with closing(sqlite3.connect(arquivo.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabela,)).fetchone():
            return 0
        mais_antigo = c.execute(f"SELECT MIN({coluna}) FROM {tabela} WHERE {filtro}").fetchone()[0]
    return max(0, int(agora - mais_antigo)) if mais_antigo is not None else 0


def filas_idade():
    """Idade em segundos do trabalho ainda ativo em cada fila deste painel. Vazia retorna zero."""
    agora = time.time()
    return {
        "automacoes": _idade(ENTRADA_DB, "ganchos", "criado", "concluido IS NULL", agora),
        "integracoes": _idade(SAIDA_DB, "webhook_fila", "created", "state IN ('pending','sending')", agora),
    }
