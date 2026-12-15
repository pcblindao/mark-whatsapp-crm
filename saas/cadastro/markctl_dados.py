"""Fornece operações privadas do cadastro para o markctl."""
import hashlib
import json
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from cobranca_cliente import Cobranca
from configuracao import Config
from regras import ErroCadastro, validar_identidade, validar_slug


def ler(slug):
    entrada = sys.stdin.buffer.read(4097)
    if len(entrada) > 4096:
        raise ValueError
    dados = json.loads(entrada)
    if not isinstance(dados, dict) or set(dados) != {"pedido", "email", "empresa", "nome", "senha_hash"}:
        raise ValueError
    _, empresa, nome, email = validar_identidade(dados | {"slug": slug})
    pedido, senha = dados["pedido"], dados["senha_hash"]
    if not re.fullmatch(r"[0-9a-f]{64}", pedido) or not re.fullmatch(
        r"pbkdf2_sha256\$600000\$[0-9a-f]{32}\$[0-9a-f]{64}", senha
    ):
        raise ValueError
    sys.stdout.buffer.write("\0".join((pedido, email, empresa, nome, senha, "")).encode())


def gravar(caminho, convite=None):
    linhas = sys.stdin.buffer.read().decode("utf-8").splitlines()
    # O markctl anterior ainda envia apenas os três campos das credenciais.
    if len(linhas) not in (3, 4):
        raise ValueError
    senha, email, pedido = linhas[:3]
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("x", encoding="utf-8") as arquivo:
        json.dump({"senha_hash": senha, "email_login": email}, arquivo)
    if len(linhas) == 4:
        with caminho.with_name("perfil.json").open("x", encoding="utf-8") as arquivo:
            json.dump({"nome": linhas[3]}, arquivo, ensure_ascii=False)
    if convite:
        token = secrets.token_urlsafe(32)
        expira = int(time.time()) + 900
        marca = hashlib.sha256(senha.encode()).hexdigest()[:16]
        with caminho.with_name("sessoes.json").open("x", encoding="utf-8") as arquivo:
            json.dump({hashlib.sha256(token.encode()).hexdigest(): [expira, marca]}, arquivo)
        with convite.open("x", encoding="utf-8") as arquivo:
            json.dump({"pedido": pedido, "nativa": token, "expira": expira}, arquivo)


def franquia_gratis(catalogo):
    plano = json.loads(catalogo.read_text(encoding="utf-8"))["gratis"]
    campos = ("usuarios_incluidos", "contatos_incluidos", "disco_limite_bytes", "agendas_incluidas",
              "numeros_incluidos")
    quota = {campo: plano[campo] for campo in campos}
    if any(type(valor) is not int or valor < 1 for valor in quota.values()):
        raise ValueError
    modulos = plano["modulos"]
    if not isinstance(modulos, list) or not modulos or not all(isinstance(m, str) and m for m in modulos):
        raise ValueError("Módulos do plano Grátis inválidos.")
    json.dump(dict(quota, modulos=modulos), sys.stdout, sort_keys=True)


def confirmar_exclusao(slug, pedido, trava, caminho=Path("/etc/markcloud/cadastro.conf")):
    validar_slug(slug)
    config = Config.carregar(caminho)
    if config.trava_cobranca != trava or not trava.is_file():
        return False
    banco = (config.dados / "cadastro.sqlite3").as_uri()
    with closing(sqlite3.connect(f"{banco}?mode=ro", uri=True, timeout=5)) as conn:
        liberado = conn.execute(
            "SELECT 1 FROM cadastros WHERE slug=? AND token_hash=? AND estado='encerrando'",
            (slug, pedido),
        ).fetchone()
    return liberado is not None and Cobranca(config).confirmar_exclusao(slug)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "confirmar-exclusao":
        try:
            permitido = confirmar_exclusao(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
        except (ErroCadastro, ValueError, OSError, KeyError, sqlite3.Error):
            permitido = False
        sys.exit(0 if permitido else 1)
    try:
        if sys.argv[1] == "ler":
            ler(sys.argv[2])
        elif sys.argv[1] == "gravar":
            gravar(Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) == 4 else None)
        elif sys.argv[1] == "franquia-gratis":
            franquia_gratis(Path(sys.argv[2]))
        else:
            raise ValueError
    except (ValueError, OSError, TypeError, KeyError, ErroCadastro):
        sys.exit("Dados inválidos ou credenciais iniciais indisponíveis.")
