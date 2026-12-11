"""Atualiza o código do painel primário com a imagem e inicia as seis rotinas."""
import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

os.umask(0o077)
origem = Path("/app/painel")
destino = Path("/home/whats/WhatsApp-Assistente/painel")
for item in origem.rglob("*"):
    relativo = item.relative_to(origem)
    if not item.is_file() or "__pycache__" in relativo.parts:
        continue
    arquivo = destino / relativo
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    if not arquivo.parent.resolve().is_relative_to(destino):
        raise RuntimeError("Pasta de código fora do painel.")
    with NamedTemporaryFile(dir=arquivo.parent, delete=False) as temporario:
        with item.open("rb") as dado:
            shutil.copyfileobj(dado, temporario)
        Path(temporario.name).replace(arquivo)

os.execvp("supervisord", ["supervisord", "-c", "/opt/markcloud/migracao/supervisord.conf"])
