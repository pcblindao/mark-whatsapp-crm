"""Inicia o perfil da matriz com o mesmo código e bridge da imagem do cliente."""

import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile


ORIGEM = Path("/app/painel")
DESTINOS = (
    Path("/home/whats/WhatsApp-Assistente/painel"),
    Path("/home/whats/WhatsApp-Assistente-conta2/painel"),
)


def sincronizar(origem, destino):
    if destino.resolve() != destino:
        raise RuntimeError(f"Diretório de painel inesperado: {destino}")
    for item in sorted(origem.rglob("*")):
        relativo = item.relative_to(origem)
        if not item.is_file() or "__pycache__" in relativo.parts:
            continue
        if item.is_symlink():
            raise RuntimeError(f"Link inesperado na imagem: {relativo}")
        arquivo = destino / relativo
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if arquivo.is_symlink() or not arquivo.parent.resolve().is_relative_to(destino):
            raise RuntimeError(f"Destino de código inesperado: {relativo}")
        parcial = None
        try:
            with NamedTemporaryFile(dir=arquivo.parent, delete=False) as temporario:
                parcial = Path(temporario.name)
                with item.open("rb") as dado:
                    shutil.copyfileobj(dado, temporario)
                temporario.flush()
            # O Windows exige que o arquivo esteja fechado antes da troca.
            parcial.replace(arquivo)
        finally:
            if parcial is not None:
                parcial.unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    for painel in DESTINOS:
        sincronizar(ORIGEM, painel)
    os.environ["MARK_MATRIZ_BRIDGE_IMAGEM"] = "1"
    os.execvp("supervisord", ["supervisord", "-c", "/opt/markcloud/migracao/supervisord.conf"])
