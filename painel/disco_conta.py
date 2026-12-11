"""Admissão de mídia no volume compartilhado pelos processos de uma empresa."""
from contextlib import contextmanager
from pathlib import Path
import os
import subprocess
import sys
import threading
import time

import quota_plano

VOLUME = Path("/data")
COTA = "O armazenamento da conta atingiu o limite ou não comporta este arquivo. Mensagens de texto continuam disponíveis."
OCUPADO = "Já há downloads em andamento nesta conta. Tente novamente em instantes."


class Recusa(ValueError):
    def __init__(self, mensagem, codigo=507):
        super().__init__(mensagem)
        self.code = codigo


def downloads():
    try:
        return max(1, min(8, int(os.getenv("MARK_DOWNLOADS_SIMULTANEOS", "2"))))
    except ValueError:
        return 2


def tenant():
    return os.getenv("MARK_TENANT_SLUG") or os.getenv("SLUG")


def limite():
    if not tenant() or tenant() == "marcos":
        return None
    try:
        efetivo = quota_plano.limite("disco_limite_bytes")
        if efetivo is not None:
            return efetivo
        gb = os.getenv("MARK_DISCO_GB")
        if gb:
            if not gb.isdecimal() or int(gb) <= 0:
                raise ValueError
            return int(gb) * 1024**3
    except ValueError:
        raise Recusa("Não foi possível conferir a cota de disco.", 503) from None


def medir():
    try:
        medicao = subprocess.run(["du", "-sxB1", "--", str(VOLUME)], capture_output=True,
                                 check=True, timeout=15)
        return int(medicao.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        raise Recusa("Não foi possível medir o armazenamento da conta.", 503) from None


_medicao = (0, None)
_trava_medicao = threading.Lock()


def estado():
    global _medicao
    teto = limite()
    if teto is None:
        return {"estado": "normal", "usado_bytes": None, "limite_bytes": None}
    with _trava_medicao:
        instante, usado = _medicao
        if usado is None or time.monotonic() - instante >= 30:
            usado = medir()
            _medicao = (time.monotonic(), usado)
    faixa = "bloqueado" if usado >= teto else "aviso" if 10 * usado >= 9 * teto else "normal"
    return {"estado": faixa, "usado_bytes": usado, "limite_bytes": teto}


_downloads_locais = threading.BoundedSemaphore(downloads())


@contextmanager
def reservar(tamanho, download=False):
    if tamanho < 0:
        raise Recusa("Tamanho de arquivo inválido.", 400)
    teto = limite()
    if not download and teto is None:
        yield
        return
    if not tenant() or (not VOLUME.exists() and teto is None):
        if download and not _downloads_locais.acquire(blocking=False):
            raise Recusa(OCUPADO, 429)
        try:
            yield
        finally:
            if download:
                _downloads_locais.release()
        return
    import fcntl
    pasta = VOLUME / ".reservas-midia"
    pasta.mkdir(mode=0o700, exist_ok=True)
    # O descritor fica travado durante a transferência. Uma queda do processo
    # libera a vaga sem deixar saldo pendente, inclusive entre painel e ponte.
    vaga = None
    try:
        with (pasta / "admissao").open("a") as trava:
            fcntl.flock(trava, fcntl.LOCK_EX)
            pendente = ativos = 0
            for arquivo in pasta.glob("vaga-*"):
                f = arquivo.open("r+")
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    with f:
                        quantidade, tipo = f.read().split()
                        pendente += int(quantidade)
                        ativos += int(tipo)
                else:
                    if vaga is None:
                        vaga = f
                    else:
                        f.close()
            if download and ativos >= downloads():
                raise Recusa(OCUPADO, 429)
            teto = limite()
            if teto is not None:
                usado = medir()
                if usado >= teto or usado + pendente + tamanho > teto:
                    raise Recusa(COTA)
            if vaga is None:
                import tempfile
                vaga = tempfile.NamedTemporaryFile(mode="w+", dir=pasta, prefix="vaga-", delete=False)
                fcntl.flock(vaga, fcntl.LOCK_EX)
            vaga.seek(0)
            vaga.truncate()
            vaga.write(f"{tamanho} {int(download)}")
            vaga.flush()
        yield
    finally:
        if vaga is not None:
            vaga.close()


if __name__ == "__main__":
    # A ponte mantém stdin aberto enquanto grava. EOF também cobre sua queda.
    try:
        with reservar(int(sys.argv[1]), download=True):
            print("OK", flush=True)
            sys.stdin.buffer.read(1)
    except Recusa as erro:
        print(f"{erro.code} {erro}", flush=True)
