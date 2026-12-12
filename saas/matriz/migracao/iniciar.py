"""Inicia as rotinas da matriz usando o código publicado nos volumes."""
import os

if __name__ == "__main__":
    os.umask(0o077)
    os.execvp("supervisord", ["supervisord", "-c", "/opt/markcloud/migracao/supervisord.conf"])
