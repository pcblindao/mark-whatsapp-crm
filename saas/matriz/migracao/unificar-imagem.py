"""Primeira troca da matriz para a imagem validada no cliente piloto."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath


RAIZ = Path("/srv/markcloud/markcrm")
AQUI = Path(__file__).resolve().parent
LAYOUT = ("WhatsApp-Assistente/painel", "WhatsApp-Assistente-conta2/painel")
RUNTIME_LEGADO = {
    "iniciar.py": "a1dfc8a92f5e541a0f1e7835f885289aab0c7860420ba0fcd77fb85b78eb618e",
    "worker.py": "ed35e08276afa6752555be72752ba15f18c59f4c992f175d5994cc29de69db7c",
    "supervisord.conf": "11cdb27e205f4319f6a13c188c54778d15d06c7b7fcf837d5bfe9a59b404f14c",
}
SONDA = """
import hashlib
import json
from urllib.request import urlopen

def ler(porta, rota):
    with urlopen(f"http://127.0.0.1:{porta}{rota}", timeout=3) as resposta:
        return resposta.status == 200 if rota == "/login" else json.load(resposta)

try:
    paineis = [ler(p, "/login") for p in (8780, 8781)]
    pontes = [ler(p, "/api/me") for p in (8080, 8081)]
    if not all(paineis) or not all(isinstance(p.get("connected"), bool) for p in pontes):
        raise ValueError("resposta incompleta")
    print(json.dumps([
        {
            "conectado": p["connected"],
            "sessao": hashlib.sha256(p["jid"].encode()).hexdigest() if p.get("jid") else None,
        }
        for p in pontes
    ]))
except Exception:
    raise SystemExit(1)
"""


def comando(*args, capturar=False, timeout=180):
    return subprocess.run(
        args, check=True, text=True, encoding="utf-8", timeout=timeout,
        stdout=subprocess.PIPE if capturar else None, stderr=subprocess.DEVNULL if capturar else None,
        env={k: v for k, v in os.environ.items() if k != "MARK_VERSION"},
    ).stdout


def imagem(tag):
    return comando("docker", "image", "inspect", "-f", "{{.Id}}", f"mark-crm:{tag}", capturar=True).strip()


def atual(slug):
    return comando("docker", "inspect", "-f", "{{.Image}}", f"crm-{slug}", capturar=True).strip()


def atual_se_existir(slug):
    nomes = comando("docker", "ps", "-a", "--filter", f"name=^/crm-{slug}$", "--format", "{{.Names}}", capturar=True)
    return atual(slug) if f"crm-{slug}" in nomes.splitlines() else None


def sonda(slug):
    return json.loads(comando("docker", "exec", f"crm-{slug}", "python", "-B", "-c", SONDA, capturar=True, timeout=20))


def sessoes_preservadas(atuais, anteriores):
    return len(atuais) == len(anteriores) == 2 and all(
        (not antes["conectado"] or agora["conectado"]) and antes["sessao"] == agora["sessao"]
        for agora, antes in zip(atuais, anteriores)
    )


def aguardar(slug, digest, conexoes):
    limite = time.monotonic() + 180
    while time.monotonic() < limite:
        try:
            achado = sonda(slug)
            if atual(slug) == digest and sessoes_preservadas(achado, conexoes):
                return
        except (subprocess.SubprocessError, ValueError):
            pass
        time.sleep(3)
    raise RuntimeError("A matriz não recuperou os dois painéis e as conexões QR esperadas.")


def compose(slug, pasta, *args):
    return comando(
        "docker", "compose", "-p", f"crm-{slug}", "--env-file", str(pasta / "tenant.env"),
        "-f", str(pasta / "compose.yaml"), "-f", str(pasta / "compose.matriz.yaml"), *args,
    )


def validar_layout(slug, pasta):
    formato = '{{json .Mounts}}'
    montagens = json.loads(comando("docker", "inspect", "-f", formato, f"crm-{slug}", capturar=True))
    pares = {m["Destination"]: m["Source"] for m in montagens}
    home = pasta / "data/origem/home/whats"
    runtime = pasta / "migracao-runtime"
    if pares.get("/home/whats") != str(home) or pares.get("/opt/markcloud/migracao") != str(runtime):
        raise RuntimeError("As montagens da matriz diferem do layout ensaiado.")
    arquivos = comando(
        "docker", "inspect", "-f", '{{index .Config.Labels "com.docker.compose.project.config_files"}}',
        f"crm-{slug}", capturar=True,
    ).strip()
    if arquivos != f"{pasta / 'compose.yaml'},{pasta / 'compose.matriz.yaml'}":
        raise RuntimeError("Os arquivos Compose em uso diferem do layout ensaiado.")
    for painel in LAYOUT:
        seguro(home, painel)
    for nome in ("whatsapp-bridge", "whatsapp-bridge-conta2"):
        db = seguro(home, f"whatsapp-mcp/{nome}/store/whatsapp.db")
        if not db.is_file():
            raise RuntimeError("Banco de sessão QR ausente; confira a montagem antes da troca.")
    return home, runtime


def seguro(raiz, nome):
    caminho = raiz / nome
    if caminho.resolve() != caminho or not caminho.is_relative_to(raiz):
        raise RuntimeError(f"Caminho inesperado: {nome}")
    return caminho


def trocar(destino, fonte=None, dados=None):
    ref = fonte if fonte is not None else destino
    meta = ref.stat() if ref.exists() else None
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False) as f:
        parcial = Path(f.name)
        try:
            if fonte is None:
                f.write(dados)
            else:
                with fonte.open("rb") as original:
                    shutil.copyfileobj(original, f)
            f.flush()
            if meta:
                os.fchmod(f.fileno(), meta.st_mode & 0o777)
                os.fchown(f.fileno(), meta.st_uid, meta.st_gid)
            parcial.replace(destino)
        finally:
            parcial.unlink(missing_ok=True)


def versao_env(pasta, versao=None):
    arquivo = seguro(pasta, "tenant.env")
    texto = arquivo.read_bytes()
    padrao = re.compile(rb"(?m)^MARK_VERSION=([A-Za-z0-9][A-Za-z0-9._-]*)\r?$")
    encontrados = list(padrao.finditer(texto))
    if len(encontrados) != 1:
        raise RuntimeError("MARK_VERSION ausente ou ambígua.")
    trecho = encontrados[0]
    antiga = trecho[1].decode("ascii")
    if versao is not None:
        trocar(arquivo, dados=texto[:trecho.start(1)] + versao.encode("ascii") + texto[trecho.end(1):])
    return antiga


def registrar(slug, versao):
    caminho = seguro(RAIZ, "registro.tsv")
    linhas = caminho.read_bytes().splitlines(keepends=True)
    for i, linha in enumerate(linhas):
        colunas = linha.split(b"\t")
        if colunas[0] == slug.encode("ascii") and len(colunas) >= 7:
            colunas[5] = versao.encode("ascii")
            linhas[i] = b"\t".join(colunas)
            trocar(caminho, dados=b"".join(linhas))
            return
    raise RuntimeError("Matriz ausente do registro de versões.")


def nomes_imagem(digest):
    lista = comando(
        "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
        "--entrypoint", "python", digest, "-B", "-c",
        "import json; from pathlib import Path; p=Path('/app/painel'); "
        "assert not any(f.is_symlink() for f in p.rglob('*')); "
        "print(json.dumps(sorted(str(f.relative_to(p)) for f in p.rglob('*') if f.is_file())))",
        capturar=True,
    )
    nomes = json.loads(lista)
    if not {"server.py", "index.html", "release_painel.json"}.issubset(nomes):
        raise RuntimeError("Imagem sem o painel esperado.")
    for nome in nomes:
        caminho = PurePosixPath(nome)
        if caminho.is_absolute() or ".." in caminho.parts or "__pycache__" in caminho.parts:
            raise RuntimeError("Arquivo inesperado na imagem.")
    return nomes


@contextmanager
def travar():
    with ExitStack() as stack:
        for arquivo in (Path("/var/lib/markcloud-cobranca/markctl.lock"), Path("/run/lock/markcloud-markcrm.lock")):
            if arquivo.parent.is_dir():
                trava = stack.enter_context(arquivo.open("a"))
                fcntl.flock(trava, fcntl.LOCK_EX)
        yield


def salvar(home, runtime, copia, nomes):
    for painel in LAYOUT:
        for nome in nomes:
            chave = f"{painel}/{nome}"
            origem = seguro(home, chave)
            if origem.exists():
                if not origem.is_file():
                    raise RuntimeError(f"Arquivo de código irregular: {chave}")
                trocar(copia / "painel" / chave, fonte=origem)
    for nome, esperado in RUNTIME_LEGADO.items():
        origem = seguro(runtime, nome)
        if hashlib.sha256(origem.read_bytes()).hexdigest() != esperado:
            raise RuntimeError(f"Runtime legado diferente da versão inspecionada: {nome}")
        trocar(copia / "runtime" / nome, fonte=origem)


def restaurar(slug, pasta, home, runtime, copia, dados):
    atual_id = atual_se_existir(slug)
    if atual_id not in {None, dados["anterior_id"], dados["nova_id"]} or imagem(dados["anterior"]) != dados["anterior_id"]:
        raise RuntimeError("O contêiner atual ou a tag anterior mudou; confira antes do retorno.")
    if atual_id:
        compose(slug, pasta, "stop", "crm")
    for painel in LAYOUT:
        for nome in dados["arquivos"]:
            chave = f"{painel}/{nome}"
            origem = seguro(copia / "painel", chave)
            destino = seguro(home, chave)
            if origem.is_file():
                trocar(destino, fonte=origem)
            else:
                destino.unlink(missing_ok=True)
    trocar(seguro(runtime, "worker.py"), fonte=copia / "runtime/worker.py")
    # A inicialização legada copiava o painel da imagem antiga por cima do código restaurado.
    trocar(seguro(runtime, "iniciar.py"), dados=(
        b'import os\nos.execvp("supervisord", ["supervisord", "-c", "/opt/markcloud/migracao/supervisord.conf"])\n'
    ))
    versao_env(pasta, dados["anterior"])
    compose(slug, pasta, "up", "-d", "--pull", "never", "crm")
    aguardar(slug, dados["anterior_id"], dados["qr"])
    registrar(slug, dados["anterior"])


def clientes(alvos, matriz, versao, digest):
    if not alvos or len(set(alvos)) != len(alvos) or matriz in alvos:
        raise RuntimeError("Informe clientes distintos com --cliente; a matriz tem o modo aplicar.")
    for slug in alvos:
        pasta = seguro(RAIZ, f"tenants/{slug}")
        if not pasta.is_dir() or (pasta / "compose.matriz.yaml").exists():
            raise RuntimeError(f"Cliente comum não encontrado: {slug}")
    for slug in alvos:
        if imagem(versao) != digest:
            raise RuntimeError("A tag da imagem aprovada mudou durante a troca.")
        if atual(slug) == digest and versao_env(RAIZ / "tenants" / slug) == versao:
            print(f"{slug} já está na imagem aprovada.", flush=True)
            continue
        comando("markctl", "atualizar", versao, slug, "--somente-ativo", timeout=1800)
        if atual(slug) != digest:
            raise RuntimeError(f"Não foi possível confirmar a imagem aprovada em {slug}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modo", choices=("planejar", "aplicar", "voltar", "clientes"))
    parser.add_argument("matriz")
    parser.add_argument("--versao")
    parser.add_argument("--id", help="ID sha256 da imagem que passou no piloto")
    parser.add_argument("--confirmar", help="slug da matriz, após aprovação da janela")
    parser.add_argument("--registro", type=Path, help="diretório da execução para voltar")
    parser.add_argument("--cliente", action="append", default=[], help="slug de cliente ativo; pode repetir")
    args = parser.parse_args()
    slug = args.matriz
    if not all(re.fullmatch(r"[a-z][a-z0-9-]{2,30}", item) for item in [slug, *args.cliente]):
        parser.error("slug inválido")
    if args.modo != "planejar" and (os.geteuid() != 0 or args.confirmar != slug):
        parser.error("a operação exige root e --confirmar com o slug da matriz aprovada")
    if args.modo != "voltar" and (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", args.versao or "")
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", args.id or "")
    ):
        parser.error("informe --versao e --id da imagem testada no piloto")
    if args.modo == "clientes":
        clientes(args.cliente, slug, args.versao, args.id)
        return
    pasta = seguro(RAIZ, f"tenants/{slug}")
    registros = RAIZ / "releases" / "unificacao" / slug
    if args.modo == "voltar":
        copia = args.registro.resolve() if args.registro else None
        if not copia or copia.parent != registros:
            parser.error("informe um --registro gerado pelo modo aplicar")
        with travar():
            if atual_se_existir(slug):
                home, runtime = validar_layout(slug, pasta)
            else:
                home = seguro(pasta, "data/origem/home/whats")
                runtime = seguro(pasta, "migracao-runtime")
            dados = json.loads((copia / "troca.json").read_text(encoding="utf-8"))
            restaurar(slug, pasta, home, runtime, copia, dados)
        print("Retorno verificado nos dois painéis e nas conexões QR anteriores.")
        return
    home, runtime = validar_layout(slug, pasta)
    antiga = atual(slug)
    if imagem(args.versao) != args.id or imagem(versao_env(pasta)) != antiga or antiga == args.id:
        raise RuntimeError("As tags não correspondem às imagens esperadas para esta primeira troca.")
    for nome, esperado in RUNTIME_LEGADO.items():
        if hashlib.sha256(seguro(runtime, nome).read_bytes()).hexdigest() != esperado:
            raise RuntimeError(f"Runtime legado diferente da versão inspecionada: {nome}")
    print(f"Imagem atual {antiga}. Imagem aprovada {args.id}.")
    if args.modo == "planejar":
        return
    nomes = nomes_imagem(args.id)
    backup = comando("markctl", "backup", slug, "--deploy", capturar=True, timeout=1800).strip()
    if not Path(backup).is_file() or not Path(backup + ".sha256").is_file():
        raise RuntimeError("Backup de publicação sem arquivo ou checksum.")
    with travar():
        home, runtime = validar_layout(slug, pasta)
        if atual(slug) != antiga or imagem(args.versao) != args.id or imagem(versao_env(pasta)) != antiga:
            raise RuntimeError("As imagens mudaram durante a preparação.")
        os.umask(0o077)
        registros.mkdir(parents=True, exist_ok=True)
        copia = Path(tempfile.mkdtemp(prefix="troca-", dir=registros))
        dados = {
            "anterior": versao_env(pasta), "anterior_id": antiga, "nova": args.versao, "nova_id": args.id,
            "arquivos": nomes, "qr": sonda(slug), "backup": backup,
        }
        salvar(home, runtime, copia, nomes)
        (copia / "troca.json").write_text(json.dumps(dados, indent=2), encoding="utf-8")
        print(f"Registro da troca em {copia}.", flush=True)
        def interromper(_sinal, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, interromper)
        try:
            trocar(seguro(runtime, "worker.py"), fonte=AQUI / "worker.py")
            trocar(seguro(runtime, "iniciar.py"), fonte=AQUI / "iniciar-unificado.py")
            versao_env(pasta, args.versao)
            compose(slug, pasta, "up", "-d", "--pull", "never", "crm")
            aguardar(slug, args.id, dados["qr"])
            registrar(slug, args.versao)
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            restaurar(slug, pasta, home, runtime, copia, dados)
            raise RuntimeError("A troca falhou. Retorno verificado nos dois painéis e nas conexões QR anteriores.")
    print("Troca verificada nos dois painéis e nas conexões QR anteriores.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as erro:
        print(f"Erro: {type(erro).__name__}" + (f". {erro}" if isinstance(erro, RuntimeError) else "."), file=sys.stderr)
        sys.exit(1)
