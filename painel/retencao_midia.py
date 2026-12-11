"""Expiração de cópias recebidas e identificadas pela ponte QR (tenant Linux)."""
import errno
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

UID_MATRIZ = 0
EXTENSOES = {"image": {".jpg", ".jpeg", ".png", ".webp"}, "sticker": {".webp"},
             "audio": {".ogg", ".opus", ".mp3", ".m4a", ".aac"}, "video": {".mp4", ".3gp", ".webm"}}
CHAT = re.compile(r"[0-9]+(?:[-:][0-9]+)?@(?:s\.whatsapp\.net|lid|g\.us)")
ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")


def prazo(arquivo, slug):
    if not slug or slug == "marcos":
        return 0
    try:
        fd = os.open(arquivo, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as politica:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != UID_MATRIZ or st.st_mode & 0o022 or st.st_nlink != 1:
                return 0
            d = json.loads(politica.read(4097)) if st.st_size <= 4096 else {}
        if (d.get("retencao_conta") == slug and type(d.get("retencao_midia_dias")) is int
                and d["retencao_midia_dias"] in (30, 90, 180)
                and type(d.get("retencao_valida_ate")) is int
                and time.time() < d["retencao_valida_ate"] <= time.time() + 120):
            return d["retencao_midia_dias"]
    except (OSError, ValueError, AttributeError):
        pass
    return 0


def assinatura(tipo, cab):
    if tipo == "sticker":
        return cab[:4] == b"RIFF" and cab[8:12] == b"WEBP"
    if tipo == "image":
        return cab.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")) or assinatura("sticker", cab)
    if tipo == "audio":
        return (cab.startswith((b"OggS", b"ID3")) or cab[:2] in (b"\xff\xfb", b"\xff\xf1", b"\xff\xf9")
                or cab[4:8] == b"ftyp")
    return cab[4:8] == b"ftyp" or cab.startswith(b"\x1a\x45\xdf\xa3")


def mesma_revisao(a, b):
    return (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns, a.st_nlink) == (
            b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns, b.st_nlink)


def expirar_arquivo(pasta_fd, nome, tipo, tamanho, sha, corte, autorizado):
    fd = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=pasta_fd)
    with os.fdopen(fd, "rb") as arquivo:
        a = os.fstat(fd)
        if (not stat.S_ISREG(a.st_mode) or a.st_size != tamanho or a.st_nlink != 1
                or a.st_mtime >= corte or not assinatura(tipo, arquivo.read(16))):
            return False
        arquivo.seek(0)
        digest = hashlib.sha256()
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
        if digest.digest() != sha or not autorizado():
            return False
        if not mesma_revisao(a, os.stat(nome, dir_fd=pasta_fd, follow_symlinks=False)):
            return False
        # Isole a entrada antes de remover. Uma substituição concorrente feita
        # pela ponte nunca pode fazer unlink atingir o novo arquivo no nome público.
        isolado = ".retencao-" + uuid.uuid4().hex
        os.rename(nome, isolado, src_dir_fd=pasta_fd, dst_dir_fd=pasta_fd)
        if mesma_revisao(a, os.stat(isolado, dir_fd=pasta_fd, follow_symlinks=False)) and autorizado():
            os.unlink(isolado, dir_fd=pasta_fd)
            return True
        # Restaure sem sobrescrever um download novo; em conflito preserve as duas cópias.
        os.link(isolado, nome, src_dir_fd=pasta_fd, dst_dir_fd=pasta_fd, follow_symlinks=False)
        os.unlink(isolado, dir_fd=pasta_fd)
        return False


def executar(store, quota, slug):
    dias = prazo(quota, slug)
    if not dias:
        return 0
    corte = int(time.time()) - dias * 86400
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    raiz = os.open(store, flags)
    removidos = 0
    try:
        banco = Path("/proc/self/fd") / str(raiz) / "messages.db"
        if not stat.S_ISREG(banco.lstat().st_mode):
            return 0
        with closing(sqlite3.connect(banco.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            ultimo = 0
            while prazo(quota, slug) == dias:
                # Páginas curtas liberam a transação de leitura antes de ler os arquivos.
                rows = db.execute("""SELECT rowid,chat_jid,id,media_type,filename,file_length,file_sha256
                    FROM messages WHERE rowid>? AND is_from_me=0 AND length(file_sha256)=32
                    AND file_length>0 AND media_type IN ('image','sticker','video','audio')
                    AND unixepoch(timestamp) BETWEEN 1 AND ? - 1 ORDER BY rowid LIMIT 100""", (ultimo, corte)).fetchall()
                if not rows:
                    break
                for ultimo, jid, mid, tipo, filename, tamanho, sha in rows:
                    if not isinstance(jid, str) or not CHAT.fullmatch(jid) or not isinstance(mid, str) or not ID.fullmatch(mid):
                        continue
                    ext = Path(filename or "").suffix
                    if ext.lower() not in EXTENSOES[tipo] or not isinstance(sha, bytes):
                        continue
                    try:
                        chat = os.open(jid.replace(":", "_"), flags, dir_fd=raiz)
                        try:
                            removidos += expirar_arquivo(chat, mid + ext, tipo, tamanho, sha, corte,
                                                        lambda: prazo(quota, slug) == dias)
                        finally:
                            os.close(chat)
                    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
                        continue
                    except OSError as erro:
                        if erro.errno != errno.ELOOP:
                            raise
    finally:
        os.close(raiz)
    return removidos


def agendar():
    while True:
        try:
            total = executar(Path(os.environ.get("BRIDGE_STORE", "/data/store")), Path("/data/quota-plano.json"),
                             os.getenv("MARK_TENANT_SLUG") or os.getenv("SLUG"))
            if total:
                print(f"Mídias recebidas expiradas: {total}", flush=True)
        except (OSError, sqlite3.Error, ValueError) as erro:
            print(f"Retenção adiada: {type(erro).__name__}", file=sys.stderr, flush=True)
        time.sleep(3600)


if __name__ == "__main__" and sys.argv[1:] == ["--agendar"]:
    agendar()
