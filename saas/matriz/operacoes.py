"""Recebe operações de provisionamento pelo socket privado da matriz."""
import http.client
import json
import os
import socket
import subprocess
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from publicar import APP, CONFIG, SAIDA, catalogo, carregar_config, publicar
from regras import ErroCadastro, SLUG, validar_identidade


SOQUETE = SAIDA / "operacoes.sock"
CADASTRO = "/srv/markcloud/edge/cadastro-run/cadastro.sock"
TRAVA = "/run/lock/markcloud-markcrm.lock"
MARKCTL = "/usr/local/bin/markctl"
LIMITE = 4096


def executar(*args):
    subprocess.run([MARKCTL, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=150, check=True)


def sob_trava(func, *args):
    import fcntl
    with open(TRAVA, "a", encoding="utf-8") as arquivo:
        fcntl.flock(arquivo, fcntl.LOCK_SH)
        return func(*args)


def teste_aberto(slug):
    conexao = http.client.HTTPConnection("localhost", timeout=4)
    try:
        with socket.socket(socket.AF_UNIX) as canal:
            canal.settimeout(conexao.timeout)
            canal.connect(CADASTRO)
            conexao.sock = canal
            conexao.request("GET", "/interno/acesso", headers={"X-Cadastro-Conta": slug})
            return conexao.getresponse().status == 204
    finally:
        conexao.close()


class Operacoes:
    def __init__(self, app=APP, config=CONFIG, comando=executar, trava=sob_trava,
                 verificar_teste=teste_aberto, atualizar=publicar):
        self.app, self.config = app, config
        self.comando, self.trava = comando, trava
        self.verificar_teste, self.atualizar = verificar_teste, atualizar

    def agir(self, matriz, dados):
        config = carregar_config(self.config)
        if matriz != config["matriz"]:
            raise ErroCadastro(404, "Rota inexistente.")
        acao = dados.get("acao")
        if acao not in ("criar", "suspender", "reativar"):
            raise ErroCadastro(400, "Escolha uma operação válida.")
        slug = dados.get("slug")
        if not isinstance(slug, str):
            raise ErroCadastro(400, "Informe o endereço da conta.", "slug")
        slug = slug.strip().lower()
        if not SLUG.fullmatch(slug):
            raise ErroCadastro(400, "Confira o endereço da conta.", "slug")
        if slug == matriz:
            raise ErroCadastro(409, "A matriz é gerenciada na instalação.")
        registro = self.app / "registro.tsv"
        entradas = self.trava(catalogo, registro, matriz, config["dominio"])["clientes"]
        cliente = next((um for um in entradas if um["slug"] == slug), None)

        if acao == "criar":
            _, empresa, _, email = validar_identidade({**dados, "nome": "Conta criada pela matriz"})
            if cliente:
                raise ErroCadastro(409, "Esse endereço já possui uma conta.", "slug")
            comando = ("novo", slug, "--plano", "essencial", "--email", email, "--empresa", empresa)
            estado = 201
            mensagem = "Conta criada. As credenciais iniciais ficam disponíveis ao responsável pelo servidor."
        else:
            if not cliente:
                raise ErroCadastro(404, "Conta não encontrada.")
            novo_estado = "ativo" if acao == "reativar" else "suspenso"
            if cliente["estado"] == novo_estado:
                return 200, {"mensagem": "A conta já está no estado solicitado."}
            if cliente["estado"] not in ("ativo", "suspenso"):
                raise ErroCadastro(409, "Esta conta está em manutenção.")
            if acao == "reativar":
                marcadores = self.app / "tenants" / slug
                if (marcadores / "suspensao-teste").is_file():
                    raise ErroCadastro(409, "O teste venceu. A liberação depende do pagamento.")
                if cliente["plano"] == "teste" and not self.verificar_teste(slug):
                    raise ErroCadastro(409, "O teste não está ativo. Confira a situação no cadastro.")
            comando = (acao, slug)
            estado = 200
            mensagem = "Conta reativada." if acao == "reativar" else "Conta suspensa."

        self.comando(*comando)
        try:
            self.trava(self.atualizar, registro, matriz, config["dominio"],
                       self.app / "matriz" / "catalogo", config["entrada_unica"])
        except (OSError, ValueError):
            mensagem += " A lista será atualizada em instantes."
        return estado, {"mensagem": mensagem}


class Handler(BaseHTTPRequestHandler):
    timeout = 12

    def log_message(self, *_):
        pass

    def do_POST(self):
        try:
            if self.path != "/interno/clientes":
                raise ErroCadastro(404, "Rota inexistente.")
            tamanhos = self.headers.get_all("Content-Length") or []
            if (self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding") or len(tamanhos) != 1
                    or not tamanhos[0].isascii() or not tamanhos[0].isdigit()
                    or len(tamanhos[0]) > 4 or not 0 < int(tamanhos[0]) <= LIMITE):
                raise ErroCadastro(400, "Confira os dados do pedido.")
            dados = json.loads(self.rfile.read(int(tamanhos[0])))
            if not isinstance(dados, dict):
                raise ErroCadastro(400, "Confira os dados do pedido.")
            codigo, retorno = self.server.operacoes.agir(self.headers.get("X-MarkCRM-Matriz"), dados)
        except ErroCadastro as erro:
            codigo, retorno = erro.status, {"erro": erro.mensagem, "campo": erro.campo}
        except (json.JSONDecodeError, UnicodeDecodeError):
            codigo, retorno = 400, {"erro": "Confira os dados do pedido."}
        except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException, subprocess.SubprocessError):
            codigo, retorno = 503, {"erro": "Não foi possível confirmar a operação. Atualize a lista antes de tentar novamente."}
        corpo = json.dumps(retorno, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def main():
    from socketserver import UnixStreamServer
    os.umask(0o077)
    if SOQUETE.is_socket():
        SOQUETE.unlink()
    with UnixStreamServer(str(SOQUETE), Handler) as servidor:
        os.chown(SOQUETE, 0, 10001)
        os.chmod(SOQUETE, 0o660)
        servidor.operacoes = Operacoes()
        servidor.serve_forever()


if __name__ == "__main__":
    main()
