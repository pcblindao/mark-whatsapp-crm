"""Credenciais MCP independentes das sessões do painel e das chaves da API."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import re
import secrets
import sqlite3


def _agora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash(empresa, token):
    return sha256((empresa + ":" + token).encode("utf-8")).hexdigest()


class Chaves:
    def __init__(self, pasta, empresa):
        self.arquivo = Path(pasta) / "mcp_chaves.db"
        self.empresa = empresa

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS chaves (
                id TEXT PRIMARY KEY, empresa TEXT NOT NULL, nome TEXT NOT NULL,
                resumo TEXT UNIQUE NOT NULL, permissoes TEXT NOT NULL,
                criada_em TEXT NOT NULL, ultimo_uso TEXT)""")
            yield db

    def listar(self):
        with self._db() as db:
            linhas = db.execute("""SELECT id,nome,permissoes,criada_em,ultimo_uso FROM chaves
                                WHERE empresa=? ORDER BY rowid DESC""", (self.empresa,))
            return [dict(r, permissoes=json.loads(r["permissoes"])) for r in linhas]

    def criar(self, nome, permissoes, areas):
        if not isinstance(nome, str) or not nome.isprintable() or not 1 <= len(nome.strip()) <= 80:
            raise ValueError("Dê um nome de até 80 caracteres para a conexão.")
        if not isinstance(permissoes, dict) or not permissoes:
            raise ValueError("Escolha pelo menos uma área.")
        for area, modo in permissoes.items():
            if area not in areas or modo not in ("ler", "editar") or (modo == "editar" and not areas[area]):
                raise ValueError("Confira as permissões escolhidas.")
        token = "mark_mcp_" + secrets.token_urlsafe(32)
        chave = secrets.token_hex(16)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM chaves WHERE empresa=?", (self.empresa,)).fetchone()[0] >= 25:
                raise ValueError("Revogue uma das 25 chaves antes de criar outra.")
            db.execute("INSERT INTO chaves VALUES (?,?,?,?,?,?,NULL)",
                       (chave, self.empresa, nome.strip(), _hash(self.empresa, token),
                        json.dumps(permissoes), _agora()))
        return chave, token

    def revogar(self, chave):
        if not isinstance(chave, str) or not re.fullmatch("[a-f0-9]{32}", chave):
            raise ValueError("Identificador inválido.")
        with self._db() as db:
            db.execute("DELETE FROM chaves WHERE empresa=? AND id=?", (self.empresa, chave))

    def autenticar(self, cabecalho):
        if not re.fullmatch(r"(?i:Bearer) mark_mcp_[A-Za-z0-9_-]{43}", cabecalho or ""):
            return None
        if not self.arquivo.is_file():
            return None
        with self._db() as db:
            linha = db.execute("SELECT id,permissoes FROM chaves WHERE empresa=? AND resumo=?",
                               (self.empresa, _hash(self.empresa, cabecalho[7:]))).fetchone()
            if linha:
                return linha["id"], json.loads(linha["permissoes"])

    def registrar_uso(self, chave):
        with self._db() as db:
            return db.execute("UPDATE chaves SET ultimo_uso=? WHERE empresa=? AND id=?",
                              (_agora(), self.empresa, chave)).rowcount == 1
