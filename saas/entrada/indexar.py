"""Publica uma lista privada de destinos e e-mails protegidos por chave."""
import csv
import hashlib
import hmac
import json
import os
import re
import subprocess
import tempfile
from ipaddress import IPv4Address
from pathlib import Path

APP = Path("/srv/markcloud/markcrm")
ARQUIVO = Path("/var/lib/markcloud-entrada-indice/contas.json")
CHAVE = Path("/etc/markcloud/entrada.key")
DOMINIO = "crm.markcloud.com.br"
SLUG = re.compile(r"[a-z][a-z0-9-]{1,29}[a-z0-9]")
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+")


def email_id(chave, email):
    return hmac.digest(chave, b"email:" + email.strip().lower().encode(), hashlib.sha256).hex()


def ler_json(arquivo):
    try:
        if arquivo.resolve(strict=True) != arquivo:
            return {}
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def destino(slug):
    nome = f"crm-{slug}"
    resultado = subprocess.run(
        ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", nome],
        check=False, capture_output=True, text=True, timeout=8,
    )
    if resultado.returncode:
        return None
    rede = json.loads(resultado.stdout).get(f"mk-{slug}")
    if rede and rede["IPAddress"]:
        return str(IPv4Address(rede["IPAddress"]))


def contas():
    chave = bytes.fromhex(CHAVE.read_text().strip())
    try:
        registro = (APP / "registro.tsv").open(encoding="utf-8")
    except FileNotFoundError:
        return {}
    destinos = {}
    with registro:
        for linha in csv.DictReader(registro, delimiter="\t"):
            slug = linha["slug"]
            if not SLUG.fullmatch(slug):
                continue
            if linha["estado"] != "ativo":
                motivo = APP / "tenants" / slug / "suspensao-matriz"
                if linha["estado"] == "suspenso" and motivo.is_file() and motivo.read_text().strip() == "bloqueio":
                    destinos[slug] = {"bloqueado": True, "emails": [], "teste": False}
                continue
            ip = destino(slug)
            if not ip:
                continue
            tenant = APP / "tenants" / slug
            painel = tenant / "data/WhatsApp-Assistente/painel"
            if (tenant / "compose.matriz.yaml").is_file():
                painel = tenant / "data/origem/home/whats/WhatsApp-Assistente/painel"
            email_admin = ler_json(painel / "config.json").get("email_login")
            pessoas = ler_json(painel / "acessos.json").get("pessoas", [])
            emails = [email_admin, *(p.get("email") for p in pessoas if p.get("ativo"))]
            ambiente = (tenant / "tenant.env").read_text(encoding="utf-8").splitlines()
            host = next((v.split("=", 1)[1] for v in ambiente if v.startswith("CRM_DOMAIN=")), DOMINIO)
            if host not in (DOMINIO, f"{slug}.{DOMINIO}"):
                continue
            veio_do_cadastro = (APP / "pedidos-cadastro" / slug).is_file()
            gratis = linha["plano"] == "gratis"
            destinos[slug] = {
                "ip": ip,
                "host": host,
                "empresa": linha["empresa"] or slug,
                "emails": sorted({email_id(chave, e) for e in emails if isinstance(e, str) and EMAIL.fullmatch(e)}),
                "teste": veio_do_cadastro and not gratis and not (tenant / "assinatura-ativa").is_file(),
                "cadastro_gratis": veio_do_cadastro and gratis,
            }
    return destinos


def gravar(arquivo, dados):
    dados = json.dumps(dados, ensure_ascii=False, sort_keys=True)
    if arquivo.exists() and arquivo.read_text(encoding="utf-8") == dados:
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=arquivo.parent, delete=False) as temp:
        temp.write(dados)
    caminho = Path(temp.name)
    try:
        os.chown(caminho, 0, arquivo.parent.stat().st_gid)
        os.chmod(caminho, 0o640)
        caminho.replace(arquivo)
    finally:
        caminho.unlink(missing_ok=True)

def publicar():
    gravar(ARQUIVO, contas())
    config = Path("/etc/markcloud/markcrm.conf")
    conf = config.read_text() if config.is_file() else ""
    valor = re.search(r"^MAX_TENANTS=([1-9][0-9]{0,2})$", conf, re.M)
    limite = int(valor.group(1)) if valor else 2
    try:
        with (APP / "registro.tsv").open(encoding="utf-8") as arquivo:
            ativos = sum(row["estado"] == "ativo" for row in csv.DictReader(arquivo, delimiter="\t"))
    except FileNotFoundError:
        ativos = 0
    gravar(ARQUIVO.with_name("capacidade.json"), {"ativos": ativos, "limite": limite})
    concessoes = Path("/var/lib/markcloud-entrada-grants")
    if concessoes.is_dir():
        import time
        for arquivo in concessoes.glob("*.json"):
            if arquivo.stat().st_mtime < time.time() - 900:
                arquivo.unlink(missing_ok=True)


if __name__ == "__main__":
    publicar()
