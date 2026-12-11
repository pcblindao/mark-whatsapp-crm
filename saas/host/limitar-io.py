#!/usr/bin/env python3
"""Reaplica os limites de disco aos contêineres do Mark CRM após reinícios."""
import os
import re
import subprocess
from pathlib import Path

TENANTS = "/srv/markcloud/markcrm/tenants"
CGROUP = Path("/sys/fs/cgroup")
LEITURA = 64 * 1024 ** 2
ESCRITA = 32 * 1024 ** 2


def ler_comando(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=10, check=True).stdout.strip()


def dispositivo():
    particao = Path(ler_comando("findmnt", "-n", "-o", "SOURCE", "--target", TENANTS))
    if not particao.is_block_device():
        raise ValueError("O armazenamento de clientes não usa um dispositivo de bloco.")
    pai = ler_comando("lsblk", "-dn", "-o", "PKNAME", str(particao))
    disco = Path("/dev", pai) if pai else particao
    dev = disco.stat().st_rdev
    return f"{os.major(dev)}:{os.minor(dev)}"


def executar():
    dev = dispositivo()
    alvo = f"{dev} rbps={LEITURA} wbps={ESCRITA}"
    ids = ler_comando("docker", "ps", "--no-trunc", "--filter", "label=markcloud.app=markcrm", "-q").splitlines()
    for id_ in ids:
        if not re.fullmatch(r"[0-9a-f]{64}", id_):
            raise ValueError("Identificador de contêiner inválido.")
        try:
            pid = int(ler_comando("docker", "inspect", "-f", "{{.State.Pid}}", id_))
            if not pid:
                continue
            caminho = next(c[3:] for c in Path(f"/proc/{pid}/cgroup").read_text().splitlines() if c.startswith("0::"))
            grupo = (CGROUP / caminho.lstrip("/")).resolve()
            if not grupo.is_relative_to(CGROUP) or grupo.name not in (id_, f"docker-{id_}.scope"):
                raise ValueError("Limite recusado para um grupo que não pertence ao contêiner.")
            controle = grupo / "io.max"
            linha = next((l for l in controle.read_text().splitlines() if l.split()[0] == dev), "")
            if not {f"rbps={LEITURA}", f"wbps={ESCRITA}"} <= set(linha.split()):
                controle.write_text(alvo + "\n", encoding="ascii")
        except FileNotFoundError:
            # Em uma troca de contêiner, o grupo antigo pode sumir entre a consulta e a escrita.
            if not Path(f"/proc/{pid}/cgroup").is_file():
                continue
            raise


if __name__ == "__main__":
    executar()
