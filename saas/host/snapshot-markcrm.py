#!/usr/bin/env python3
"""Prepara uma cópia do cliente sem desligar os processos que escrevem em SQLite."""
import argparse
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path


def copiar_banco(origem, copia):
    fim = time.monotonic() + 120

    def conferir_prazo(*_):
        if time.monotonic() > fim:
            raise TimeoutError("A cópia de uma base ultrapassou dois minutos.")

    estatistica = origem.stat()
    fd, caminho = tempfile.mkstemp(prefix=".sqlite-", dir=copia.parent)
    os.close(fd)
    temporario = Path(caminho)
    try:
        with closing(sqlite3.connect(f"{origem.as_uri()}?mode=ro", uri=True, timeout=5)) as fonte:
            with closing(sqlite3.connect(temporario, timeout=5)) as destino:
                fonte.backup(destino, pages=512, progress=conferir_prazo, sleep=0.05)
                if destino.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("A verificação de integridade de uma base falhou.")
        os.chown(temporario, estatistica.st_uid, estatistica.st_gid)
        os.chmod(temporario, estatistica.st_mode & 0o777)
        temporario.replace(copia)
        for sufixo in ("-wal", "-shm", "-journal"):
            copia.with_name(copia.name + sufixo).unlink(missing_ok=True)
    finally:
        temporario.unlink(missing_ok=True)


def snapshot(origem, destino, arquivos):
    etapa = destino / origem.name
    etapa.mkdir(mode=0o700)
    tamanho = subprocess.run(["du", "-csxB1", "--", *(str(origem / nome) for nome in arquivos)],
                             capture_output=True, text=True, timeout=60, check=True)
    estimativa = int(tamanho.stdout.splitlines()[-1].split()[0])
    if shutil.disk_usage(destino).free < 2 * estimativa + 2 * 1024 ** 3:
        raise RuntimeError("Disco sem margem para o backup. As cópias anteriores foram preservadas.")
    # -aH conserva permissões, links e donos. Um arquivo efêmero pode sumir durante a leitura.
    comando = ["rsync", "-aH", "--numeric-ids", "--", *(str(origem / nome) for nome in arquivos), str(etapa)]
    resultado = subprocess.run(comando, timeout=300, capture_output=True, check=False)
    if resultado.returncode not in (0, 24):
        raise RuntimeError(f"A cópia dos arquivos falhou (rsync {resultado.returncode}).")
    total = 0
    for base, _, nomes in os.walk(etapa):
        for nome in nomes:
            if nome.endswith(("-wal", "-shm", "-journal")):
                continue
            copia = Path(base) / nome
            if copia.is_symlink() or not copia.is_file():
                continue
            with copia.open("rb") as arquivo:
                sqlite = arquivo.read(16) == b"SQLite format 3\x00"
            if sqlite:
                caminho = origem / copia.relative_to(etapa)
                if caminho.resolve(strict=True) != caminho:
                    raise ValueError("O caminho de uma base mudou durante a cópia.")
                copiar_banco(caminho, copia)
                total += 1
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("origem", type=Path)
    parser.add_argument("destino", type=Path)
    parser.add_argument("arquivos", nargs="+")
    args = parser.parse_args()
    origem, destino = args.origem.resolve(strict=True), args.destino.resolve(strict=True)
    if any(nome in ("", ".", "..") or "/" in nome for nome in args.arquivos):
        parser.error("Os arquivos precisam estar diretamente na pasta de origem.")
    print(f"Bases SQLite verificadas na cópia: {snapshot(origem, destino, args.arquivos)}.")


if __name__ == "__main__":
    main()
