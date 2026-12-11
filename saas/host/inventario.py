"""Inventário de código em uso. Consulta o Docker e um clone Git local."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath


REGISTRO = Path("/srv/markcloud/markcrm/registro.tsv")
CLIENTE = re.compile(r"crm-[a-z][a-z0-9-]{2,30}")
VERSAO_GIT = re.compile(r"(?:git-)?([0-9a-f]{7,40})(?:-.*)?")
VERSAO = re.compile(r"[A-Za-z0-9._-]{1,120}")
MATRIZ = "/home/whats/WhatsApp-Assistente/painel"
CONTA2 = "/home/whats/WhatsApp-Assistente-conta2/painel"
CLIENTE_PAINEL = "/data/WhatsApp-Assistente/painel"
RELEASE = "release_painel.json"
TEXTO = {".css", ".html", ".js", ".json", ".md", ".py", ".svg", ".tpl", ".txt"}


def executar(*args, timeout=30):
    return subprocess.run(args, capture_output=True, timeout=timeout, check=False)


def comando(*args):
    resposta = executar(*args)
    if resposta.returncode:
        raise RuntimeError(f"Falha ao executar {args[0]} {args[1]}.")
    return resposta.stdout


def digest(nome, conteudo):
    if PurePosixPath(nome).suffix in TEXTO:
        conteudo = conteudo.replace(b"\r\n", b"\n")
    return hashlib.sha256(conteudo).hexdigest()


class Repositorio:
    def __init__(self, pasta):
        self.prefixo = ("git", "-C", str(pasta))
        self.arvores = {}
        self.hashes = {}

    def resolver(self, ref):
        resposta = executar(*self.prefixo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        return resposta.stdout.decode().strip() if resposta.returncode == 0 else None

    def painel(self, commit):
        if commit not in self.arvores:
            arvores = {}
            blobs = comando(*self.prefixo, "ls-tree", "-rz", commit, "--", "painel")
            for item in blobs.decode().split("\0"):
                if not item:
                    continue
                info, nome = item.split("\t", 1)
                modo, tipo, oid = info.split(" ")
                if tipo != "blob" or modo not in ("100644", "100755"):
                    continue
                nome = nome.removeprefix("painel/")
                chave = (oid, PurePosixPath(nome).suffix in TEXTO)
                if chave not in self.hashes:
                    self.hashes[chave] = digest(nome, comando(*self.prefixo, "cat-file", "blob", oid))
                arvores[nome] = self.hashes[chave]
            self.arvores[commit] = arvores
        return self.arvores[commit]


def arquivo_docker(container, raiz, nome):
    # docker cp para stdout funciona também em contêiner parado. Sem -L, não
    # segue o link do arquivo. A lista de nomes vem do Git, mais RELEASE.
    resposta = executar("docker", "cp", f"{container}:{raiz}/{nome}", "-")
    if resposta.returncode:
        if b"could not find the file" in resposta.stderr.lower() or b"no such file" in resposta.stderr.lower():
            return None, "ausente"
        return None, "leitura_falhou"
    with tarfile.open(fileobj=io.BytesIO(resposta.stdout)) as tar:
        membros = tar.getmembers()
        if len(membros) != 1 or not membros[0].isfile() or PurePosixPath(membros[0].name).name != PurePosixPath(nome).name:
            return None, "arquivo_irregular"
        with tar.extractfile(membros[0]) as conteudo:
            return conteudo.read(), None


def versao_painel(container, raiz):
    conteudo, erro = arquivo_docker(container, raiz, RELEASE)
    if erro:
        return None, erro
    try:
        versao = json.loads(conteudo).get("versao")
    except (ValueError, AttributeError):
        return None, "versao_invalida"
    if isinstance(versao, str) and VERSAO.fullmatch(versao):
        return versao, None
    return None, "versao_invalida"


def comparar(referencias, arquivos):
    hashes = {nome: item["sha256"] for nome, item in arquivos.items() if "sha256" in item}
    if any(item.get("estado") in {"leitura_falhou", "arquivo_irregular"} for item in arquivos.values()):
        iguais = []
    else:
        iguais = [commit for commit, esperados in referencias.items() if esperados and hashes == esperados]
    for nome, item in arquivos.items():
        if nome in hashes:
            item["refs"] = [commit for commit, esperado in referencias.items() if esperado.get(nome) == hashes[nome]]
    return iguais


def painel(repo, refs, container, raiz, imagem, papel):
    versao, erro = versao_painel(container, raiz)
    refs = list(refs)
    for candidata in (versao, imagem["tag"].rsplit(":", 1)[-1], imagem.get("revisao_oci")):
        trecho = VERSAO_GIT.fullmatch(candidata or "")
        if trecho and (commit := repo.resolver(trecho[1])) and commit not in refs:
            refs.append(commit)
    referencias = {commit: repo.painel(commit) for commit in refs}
    arquivos = {}
    for nome in sorted(set().union(*referencias.values())):
        conteudo, estado = arquivo_docker(container, raiz, nome)
        arquivos[nome] = {"estado": estado} if estado else {"sha256": digest(nome, conteudo)}
    iguais = comparar(referencias, arquivos)
    return {
        "papel": papel, "diretorio": raiz, "versao": versao, "estado_versao": erro,
        "refs_consultadas": refs, "refs_painel": iguais, "arquivos": arquivos,
    }


def inventario(repo, refs, registro):
    nomes = comando("docker", "ps", "-a", "--filter", "label=markcloud.app=markcrm", "--format", "{{.Names}}")
    containers = {n for n in nomes.decode().splitlines() if CLIENTE.fullmatch(n)}
    cadastrados = set()
    if registro.exists():
        for linha in registro.read_text(encoding="utf-8").splitlines():
            nome = "crm-" + linha.split("\t", 1)[0]
            if CLIENTE.fullmatch(nome) and nome != "crm-slug":
                cadastrados.add(nome)
    resultado = []
    for nome in sorted(containers | cadastrados):
        if nome not in containers:
            resultado.append({"container": nome, "estado": "sem_container"})
            continue
        estado, tag, ident, entrada = json.loads(comando(
            "docker", "inspect", "--format",
            "[{{json .State.Status}},{{json .Config.Image}},{{json .Image}},{{json .Config.Entrypoint}}]", nome,
        ))
        digests, revisao = json.loads(comando(
            "docker", "image", "inspect", "--format",
            '[{{json .RepoDigests}},{{json (index .Config.Labels "org.opencontainers.image.revision")}}]', ident,
        ))
        imagem = {"tag": tag, "id": ident, "digests": digests or [], "revisao_oci": revisao}
        if entrada and any(p.startswith("/opt/markcloud/migracao/") for p in entrada):
            perfis = (("matriz", MATRIZ), ("conta2", CONTA2))
        elif entrada == ["python", "/app/deploy/start.py"]:
            perfis = (("cliente", CLIENTE_PAINEL),)
        else:
            perfis = ()
        paineis = [painel(repo, refs, nome, caminho, imagem, papel) for papel, caminho in perfis]
        resultado.append({
            "container": nome, "estado": estado, "imagem": imagem, "paineis": paineis,
            "layout_reconhecido": bool(perfis),
        })
    return resultado


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="clone local (padrão: diretório atual)")
    parser.add_argument("--ref", action="append", default=[], help="commit, tag ou branch adicional; pode repetir")
    args = parser.parse_args()
    repo = Repositorio(args.repo)
    refs = []
    for ref in ["HEAD", *args.ref]:
        commit = repo.resolver(ref)
        if not commit:
            parser.error(f"referência não encontrada no repositório: {ref}")
        if commit not in refs:
            refs.append(commit)
    try:
        dados = inventario(repo, refs, REGISTRO)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired, tarfile.TarError) as erro:
        print(f"Inventário incompleto: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(dados, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
