"""Modo SaaS: e-mail/senha iniciais por ambiente, proxy confiável, backup interno e nomes do cliente."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PANEL = RAIZ / "painel"
STUB = '''
import os, sys, types, json, runpy
for name in ("pty", "fcntl", "termios"):
    sys.modules.setdefault(name, types.ModuleType(name))
os.environ.update({"PAINEL_HOST": "127.0.0.1", "PAINEL_PROXY": "", "PAINEL_SEM_AMOSTRADOR": "1",
                   "PAINEL_SEM_CADENCIAS": "1", "PAINEL_SEM_ORCAMENTO_AUTO": "1", "PAINEL_ACCOUNT_BACKENDS_JSON": "{}"})
sys.path.insert(0, os.getcwd())
'''
VARS_SAAS = ("MARK_EMPRESA_NOME", "MARK_ATENDENTE_NOME", "PAINEL_OPERADOR_NOME", "PAINEL_OPERADOR_SITE",
             "PAINEL_CONTATO_EMAIL", "PAINEL_LOGIN_EMAIL", "MARK_ADMIN_SENHA_INICIAL", "PAINEL_PROXY_CONFIAVEL",
             "CRM_PROXY_CONFIAVEL", "PAINEL_BACKUP_INTERNO")


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.painel = Path(cls.tmp.name) / "painel"
        shutil.copytree(PANEL, cls.painel, ignore=shutil.ignore_patterns("__pycache__", "cache", "*.db*", "config.json"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rodar(self, codigo, env=None, limpar_config=True):
        if limpar_config:
            for n in ("config.json", "ACESSO.txt"):
                (self.painel / n).unlink(missing_ok=True)
        amb = {k: v for k, v in os.environ.items() if k not in VARS_SAAS}
        amb.update(env or {})
        r = subprocess.run([sys.executable, "-c", STUB + codigo], cwd=self.painel, env=amb,
                           capture_output=True, text=True, timeout=120)
        return r

    def saida(self, codigo, env=None, **kw):
        r = self.rodar(codigo, env, **kw)
        linhas = [x for x in r.stdout.splitlines() if x.startswith("@@")]
        self.assertTrue(linhas, r.stdout[-500:] + r.stderr[-1500:])
        return json.loads(linhas[-1][2:])

    def config(self):
        return json.loads((self.painel / "config.json").read_text(encoding="utf-8"))


class TestAcessoInicial(Base):
    def test_email_do_ambiente_vira_login_e_nao_sobrescreve(self):
        cod = "import server; server.aplicar_env_inicial(); print('@@' + json.dumps(server._cfg_painel().get('email_login')))"
        self.assertEqual(self.saida(cod, {"PAINEL_LOGIN_EMAIL": "Dono@Exemplo.com.br"}), "dono@exemplo.com.br")
        # segunda partida com outro valor no ambiente: o que já está salvo vence
        self.assertEqual(self.saida(cod, {"PAINEL_LOGIN_EMAIL": "outro@exemplo.com.br"}, limpar_config=False), "dono@exemplo.com.br")

    def test_email_invalido_no_ambiente_e_ignorado(self):
        cod = "import server; server.aplicar_env_inicial(); print('@@' + json.dumps(server._cfg_painel().get('email_login')))"
        self.assertIsNone(self.saida(cod, {"PAINEL_LOGIN_EMAIL": "nao-e-email"}))

    def test_senha_inicial_do_ambiente(self):
        cod = ("import server; criou = server.aplicar_env_inicial(); cfg = server._cfg_painel(); "
               "print('@@' + json.dumps([criou, server.senha_confere('senha-inicial-123', cfg), server.senha_confere('outra-coisa-1', cfg)]))")
        self.assertEqual(self.saida(cod, {"MARK_ADMIN_SENHA_INICIAL": "senha-inicial-123"}), [True, True, False])
        # já existe senha: a variável não troca
        self.assertEqual(self.saida(cod, {"MARK_ADMIN_SENHA_INICIAL": "senha-inicial-123"}, limpar_config=False)[0], False)

    def test_sem_variavel_gera_senha_aleatoria(self):
        cod = "import server; server.aplicar_env_inicial(); print('@@' + json.dumps(bool(server._cfg_painel().get('senha_hash'))))"
        self.assertTrue(self.saida(cod))

    def test_cli_definir_email(self):
        cod = "sys.argv = ['server.py', '--definir-email', 'Cliente@Exemplo.com.br']\ntry:\n    runpy.run_path('server.py', run_name='__main__')\nexcept SystemExit as e:\n    print('@@' + json.dumps(e.code))"
        self.assertEqual(self.saida(cod), 0)
        self.assertEqual(self.config()["email_login"], "cliente@exemplo.com.br")

    def test_cli_definir_email_invalido(self):
        cod = "sys.argv = ['server.py', '--definir-email', 'xxx']\ntry:\n    runpy.run_path('server.py', run_name='__main__')\nexcept SystemExit as e:\n    print('@@' + json.dumps(e.code))"
        self.assertEqual(self.saida(cod), 1)

    def test_politica_na_troca_e_recuperacao_sem_consumir_link_em_caso_de_erro(self):
        codigo = '''
import hashlib, time
import server
server.aplicar_env_inicial()
email = "teste2@example.invalid"
server.definir_email_login(email)
auth = server._auth_recovery_mod
token = "exemplo-ficticio-de-recuperacao"
digest = hashlib.sha256(token.encode()).hexdigest()
with auth._db() as db:
    db.execute("INSERT OR REPLACE INTO reset_tokens(token_hash, expires, used) VALUES(?,?,0)",
               (digest, int(time.time()) + 60))
rejeitadas = []
for senha in ("password123", email, "Empresa2Ficticia"):
    try:
        server.atualizar_acesso({"senha_atual": "SenhaOriginal727", "senha_nova": senha})
    except server.ErroEnvio:
        rejeitadas.append(senha)
    try:
        auth.confirm_reset(token, email, senha)
    except auth._RecoveryError:
        rejeitadas.append(senha)
resultado = auth.confirm_reset(token, email, "MaterialNovo81")
print("@@" + json.dumps([len(rejeitadas), resultado["success"], server.senha_confere("MaterialNovo81")]))
'''
        self.assertEqual(self.saida(codigo, {"MARK_ADMIN_SENHA_INICIAL": "SenhaOriginal727",
                                            "MARK_EMPRESA_NOME": "Empresa2Ficticia"}), [6, True, True])

    def test_pagina_saas_privada_inclui_a_ficha_e_as_metricas(self):
        codigo = '''
import http.client, re, threading
import base64, hashlib
from http.server import ThreadingHTTPServer
import server
with ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as servidor:
    ciclo = threading.Thread(target=servidor.serve_forever, daemon=True)
    ciclo.start()
    def ler(caminho):
        conn = http.client.HTTPConnection("127.0.0.1", servidor.server_port, timeout=3)
        try:
            conn.request("GET", caminho, headers={"Host": "127.0.0.1:8780"})
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8"), resp.getheader("Content-Security-Policy"), resp.getheader("ETag")
        finally:
            conn.close()
    try:
        os.environ.update({"MARK_SAAS_MATRIZ_LOCAL": "1", "SLUG": "outra-conta"})
        comum, _, _, _ = ler("/saas")
        _, html_comum, _, etag_comum = ler("/")
        os.environ["SLUG"] = "matriz"
        matriz, html, csp, etag_matriz = ler("/saas?suporte=DEMO")
        _, html_inicio, _, _ = ler("/")
        os.environ["SLUG"] = "outra-conta"
        _, html_cliente, _, etag_cliente = ler("/")
        scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
        script_saas = next(s for s in scripts if 'const areaInicial' in s)
        normalizado = script_saas.replace("\\r\\n", "\\n").replace("\\r", "\\n")
        assinatura = base64.b64encode(hashlib.sha256(normalizado.encode()).digest()).decode()
        print("@@" + json.dumps([comum, matriz, 'id="saas-ficha"' in html, "window.MarkSaasMetricas" in html,
                                "sha256-" + assinatura in csp, html_inicio == html,
                                html_comum == html_cliente and 'id="saas-painel"' not in html_cliente,
                                etag_matriz != etag_comum == etag_cliente]))
    finally:
        servidor.shutdown()
        ciclo.join()
'''
        self.assertEqual(self.saida(codigo), [404, 200, True, True, True, True, True, True])


class TestProxyEBackup(Base):
    def test_proxy_confiavel_por_ambiente(self):
        cod = "import server; print('@@' + json.dumps(server._pa_confiavel()))"
        self.assertFalse(self.saida(cod))
        self.assertTrue(self.saida(cod, {"PAINEL_PROXY_CONFIAVEL": "1"}))
        self.assertTrue(self.saida(cod, {"CRM_PROXY_CONFIAVEL": "1"}))
        self.assertFalse(self.saida(cod, {"CRM_PROXY_CONFIAVEL": "0"}))

    def test_proxy_confiavel_continua_no_config(self):
        (self.painel / "config.json").write_text('{"proxy_confiavel": true}', encoding="utf-8")
        cod = "import server; print('@@' + json.dumps(server._pa_confiavel()))"
        self.assertTrue(self.saida(cod, limpar_config=False))

    def test_backup_interno_desligado(self):
        cod = ("import server, tempfile, os\n"
               "pasta = tempfile.mkdtemp()\n"
               "server._backup_completo(pasta, '2026-01-01')\n"
               "print('@@' + json.dumps([server._backup_interno_ligado(), sorted(os.listdir(pasta))]))")
        self.assertEqual(self.saida(cod, {"PAINEL_BACKUP_INTERNO": "0"}), [False, []])
        ligado = self.saida(cod)
        self.assertTrue(ligado[0])
        self.assertEqual(ligado[1], ["completo-2026-01-01.zip"])


class TestIdentidadeDoCliente(Base):
    def tenant(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("tenant_teste", PANEL / "tenant.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def setUp(self):
        self.antigo = {k: os.environ.pop(k, None) for k in VARS_SAAS}

    def tearDown(self):
        for k, v in self.antigo.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_sem_variaveis_nada_muda(self):
        t = self.tenant()
        self.assertFalse(t.saas_ativo())
        self.assertEqual(t.personalizar("Ajuda o Fulano e fala do Fulano", "Fulano"), "Ajuda o Fulano e fala do Fulano")
        self.assertEqual(t.rotulo("Fulano"), "Fulano")
        self.assertEqual(t.operador("Padrão X"), "Padrão X")
        self.assertEqual(t.atendente("Fulano"), "Fulano")

    def test_com_variaveis_usa_os_nomes_do_cliente(self):
        os.environ.update({"MARK_EMPRESA_NOME": "Loja Azul", "MARK_ATENDENTE_NOME": "Ana",
                           "PAINEL_OPERADOR_SITE": "azul.exemplo.com.br"})
        t = self.tenant()
        self.assertEqual(t.personalizar("Ajuda o Fulano, dono de uma agência. Resposta do Fulano", "Fulano", ", dono de uma agência"),
                         "Ajuda Ana, da empresa Loja Azul. Resposta de Ana")
        self.assertEqual(t.rotulo("Fulano"), "Ana")
        self.assertEqual(t.operador("Padrão X"), "Loja Azul (azul.exemplo.com.br)")

    def test_sem_nome_do_atendente_fica_neutro(self):
        os.environ["MARK_EMPRESA_NOME"] = "Loja Azul"
        t = self.tenant()
        self.assertEqual(t.personalizar("Resumo para o Fulano", "Fulano"), "Resumo para quem atende")
        self.assertEqual(t.rotulo("Fulano"), "Atendente")

    def test_paginas_legais_e_prompt_no_servidor(self):
        cod = ("import server\n"
               "print('@@' + json.dumps({'sobre': server.PAGINAS_LEGAIS['/sobre'], 'priv': server.PAGINAS_LEGAIS['/privacidade'], 'ia': server.IA_SISTEMA}))")
        base = self.saida(cod)
        operador = re.search(r"usada por (.+?) para", base["sobre"]).group(1)
        quem = re.search(r"Você ajuda (.+?), dono", base["ia"]).group(1)
        env = {"MARK_EMPRESA_NOME": "Loja Azul", "MARK_ATENDENTE_NOME": "Ana", "PAINEL_OPERADOR_SITE": "azul.exemplo.com.br",
               "PAINEL_CONTATO_EMAIL": "contato@azul.exemplo.com.br"}
        novo = self.saida(cod, env)
        for chave in ("sobre", "priv"):
            self.assertIn("Loja Azul (azul.exemplo.com.br)", novo[chave])
            self.assertIn("contato@azul.exemplo.com.br", novo[chave])
            self.assertNotIn(operador, novo[chave])
        self.assertIn("Ana", novo["ia"])
        self.assertIn("Loja Azul", novo["ia"])
        self.assertNotIn(quem, novo["ia"])
        self.assertNotIn("agência", novo["ia"])


if __name__ == "__main__":
    unittest.main()
