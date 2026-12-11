"""Atualiza o código do painel primário com a imagem e inicia as seis rotinas."""
import os
import shutil
from pathlib import Path

os.umask(0o077)
origem = Path("/app/painel")
destino = Path("/home/whats/WhatsApp-Assistente/painel")
for item in origem.iterdir():
    if item.is_file():
        shutil.copyfile(item, destino / item.name)
    elif item.is_dir() and item.name != "__pycache__":
        shutil.copytree(item, destino / item.name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))

os.execvp("supervisord", ["supervisord", "-c", "/opt/markcloud/migracao/supervisord.conf"])
