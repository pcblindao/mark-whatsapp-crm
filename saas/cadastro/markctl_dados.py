"""Valida e materializa as credenciais iniciais do cadastro."""
import json
import re
import sys
from pathlib import Path

from regras import ErroCadastro, validar_identidade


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


def gravar(caminho):
    senha, email = sys.stdin.read().splitlines()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("x", encoding="utf-8") as arquivo:
        json.dump({"senha_hash": senha, "email_login": email}, arquivo)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "ler":
            ler(sys.argv[2])
        elif sys.argv[1] == "gravar":
            gravar(Path(sys.argv[2]))
        else:
            raise ValueError
    except (ValueError, OSError, TypeError, ErroCadastro):
        sys.exit("Dados inválidos ou credenciais iniciais indisponíveis.")
