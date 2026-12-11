"""Usuário individual de estoque/financeiro entrando pela rede, sem a senha principal do painel."""
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

PANEL = Path(__file__).resolve().parents[1] / "painel"
SENHA = "senha-sintetica-123"
LAUNCHER = r'''
import os, sys, types
for name in ("pty", "fcntl", "termios"):
    sys.modules.setdefault(name, types.ModuleType(name))
panel_dir, port = sys.argv[1], int(sys.argv[2])
sys.path.insert(0, panel_dir)
os.environ.update({"PAINEL_HOST": "127.0.0.1", "PAINEL_PORTA": str(port), "PAINEL_PROXY": "",
                   "PAINEL_SEM_AMOSTRADOR": "1", "PAINEL_SEM_CADENCIAS": "1",
                   "PAINEL_SEM_ORCAMENTO_AUTO": "1", "PAINEL_ACCOUNT_BACKENDS_JSON": "{}",
                   "GESTAO_DB": os.path.join(panel_dir, "gestao.db")})
import server
server.gestao_mod.create_user("maria", "''' + SENHA + r'''", {"estoque": ["write"], "financeiro": ["read"]})
server.ip_local = lambda ip: False  # trata o cliente do teste como alguém vindo da rede
from http.server import ThreadingHTTPServer
ThreadingHTTPServer(("127.0.0.1", port), server.Handler).serve_forever()
'''


class TestLoginDeUsuarioDaGestao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        shutil.copytree(PANEL, base / "painel", ignore=shutil.ignore_patterns("__pycache__", "cache", "*.db*"))
        (base / "servir.py").write_text(LAUNCHER, encoding="utf-8")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.cookie = ""
        self.proc = subprocess.Popen([sys.executable, str(base / "servir.py"), str(base / "painel"), str(port)],
                                     cwd=str(base / "painel"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(200):
            self.assertIsNone(self.proc.poll(), "o painel de teste encerrou antes de responder")
            try:
                self.pedir("/gestao")
                return
            except OSError:
                time.sleep(0.05)
        self.fail("o painel de teste não respondeu")

    def tearDown(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.tmp.cleanup()

    def pedir(self, caminho, corpo=None, conta=None):
        """Faz o pedido como a tela /gestao faz: sem cabeçalho de conta do WhatsApp."""
        headers = {"Cookie": self.cookie} if self.cookie else {}
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            headers.update({"Content-Type": "application/json", "X-Painel": "1", "Origin": self.url})
        if conta:
            headers["X-WhatsApp-Account-ID"] = conta
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + caminho, dados, headers), timeout=5) as r:
                if r.headers.get("Set-Cookie"):
                    self.cookie = r.headers["Set-Cookie"].split(";")[0]
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_usuario_entra_usa_so_o_que_tem_permissao(self):
        self.assertEqual(self.pedir("/gestao")[0], 200)
        self.assertEqual(self.pedir("/api/gestao/eu")[0], 401)
        self.assertEqual(self.pedir("/api/gestao/login", {"username": "maria", "password": "errada-errada"})[0], 401)

        status, corpo = self.pedir("/api/gestao/login", {"username": "maria", "password": SENHA})
        self.assertEqual(status, 200, corpo)
        self.assertEqual(self.pedir("/api/gestao/eu")[0], 200)
        produto = {"action": "product", "sku": "T-1", "name": "Produto", "unit": "un", "warehouse": "Principal"}
        status, corpo = self.pedir("/api/gestao/estoque", produto)
        self.assertEqual(status, 200, corpo)
        self.assertEqual(self.pedir("/api/gestao/financeiro")[0], 200)
        lancamento = {"action": "entry", "kind": "payable", "description": "x", "amount_cents": 100,
                      "due_date": "2030-01-01"}
        self.assertEqual(self.pedir("/api/gestao/financeiro", lancamento)[0], 403)

        # a sessão individual não abre o WhatsApp nem o CRM
        self.assertIn(self.pedir("/api/chats")[0], (401, 403))
        self.assertIn(self.pedir("/api/crm", {"entidade": "clientes", "nome": "x"})[0], (401, 403, 409))

        self.assertEqual(self.pedir("/api/gestao/logout", {})[0], 200)
        self.assertEqual(self.pedir("/api/gestao/eu")[0], 401)

    def test_nome_do_perfil_na_saudacao_do_dono(self):
        pasta = Path(self.tmp.name) / "painel"
        email = "dono@example.invalid"
        nome = "Pessoa Fictícia " + "Á" * 84
        sal = b"\0" * 16
        digest = hashlib.pbkdf2_hmac("sha256", SENHA.encode(), sal, 600_000).hex()
        config = {"email_login": email, "senha_hash": "$".join(("pbkdf2_sha256", "600000", sal.hex(), digest))}
        (pasta / "config.json").write_text(json.dumps(config), encoding="utf-8")
        (pasta / "perfil.json").write_text(json.dumps({"nome": nome}), encoding="utf-8")
        self.assertEqual(self.pedir("/api/sessao")[0], 401)
        self.assertEqual(self.pedir("/api/perfil")[0], 401)
        self.assertEqual(self.pedir("/api/login", {"email": email, "senha": SENHA})[0], 200)

        for caminho in ("/api/perfil", "/api/sessao"):
            status, corpo = self.pedir(caminho)
            self.assertEqual(status, 200, corpo)
            self.assertEqual(json.loads(corpo)["nome"], nome)

        self.assertEqual(self.pedir("/api/perfil", {"nome": nome, "cargo": "Atendimento"}, conta="principal")[0], 200)
        self.assertEqual(self.pedir("/api/perfil", {"nome": nome + "X"}, conta="principal")[0], 400)
        self.assertEqual(json.loads(self.pedir("/api/sessao")[1])["nome"], nome)


    def test_entregaveis_do_servico_persistem_no_catalogo(self):
        self.assertEqual(self.pedir("/api/gestao/login", {"username": "maria", "password": SENHA})[0], 200)
        catalogo = "/api/gestao/estoque"
        servico = {"kind": "service", "name": "Implementação", "billing_unit": "project"}
        status, corpo = self.pedir(catalogo, dict(servico, action="product", deliverables=" Configuração  \r\n\r\n Treinamento "))
        self.assertEqual(status, 200, corpo)
        id_servico = json.loads(corpo)["id"]

        def entregaveis():
            status, corpo = self.pedir(catalogo)
            self.assertEqual(status, 200, corpo)
            return next(p["deliverables"] for p in json.loads(corpo)["products"] if p["id"] == id_servico)

        self.assertEqual(entregaveis(), "Configuração\nTreinamento")
        atualizar = dict(servico, action="product_update", product_id=id_servico, name="Implementação CRM")
        self.assertEqual(self.pedir(catalogo, atualizar)[0], 200)
        self.assertEqual(entregaveis(), "Configuração\nTreinamento")
        self.assertEqual(self.pedir(catalogo, dict(atualizar, deliverables="x" * 2001))[0], 400)
        self.assertEqual(entregaveis(), "Configuração\nTreinamento")
        self.assertEqual(self.pedir(catalogo, dict(atualizar, deliverables=""))[0], 200)
        self.assertEqual(entregaveis(), "")


if __name__ == "__main__":
    unittest.main()
