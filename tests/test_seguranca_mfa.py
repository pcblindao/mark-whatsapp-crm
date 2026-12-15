import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch


RAIZ = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(RAIZ / "painel"), *sys.path]):
    import seguranca_mfa as mfa

INICIO = 2_000_000_010
EMAIL = "dono@example.invalid"
SENHA = "SenhaFicticia45!"
ROTA = "/api/saas/clientes"
LAUNCHER = r'''
import json, os, sys, time, types
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

for nome in ("pty", "fcntl", "termios"):
    sys.modules.setdefault(nome, types.ModuleType(nome))
pasta, porta = Path(sys.argv[1]), int(sys.argv[2])
sys.path.insert(0, str(pasta))
os.environ.update({"PAINEL_PORTA": str(porta), "PAINEL_HOST": "127.0.0.1", "PAINEL_PROXY": "",
                   "PAINEL_SEM_AMOSTRADOR": "1", "PAINEL_SEM_CADENCIAS": "1", "SLUG": "matriz",
                   "BRIDGE_STORE": str(pasta.parent), "GESTAO_DB": str(pasta / "gestao.db")})
import server
server.MFA.relogio = lambda: int((pasta / "agora.txt").read_text())
server.ip_local = lambda ip: False
(pasta / "config.json").write_text(json.dumps({"email_login": "dono@example.invalid",
    "senha_hash": server._hash_senha("SenhaFicticia45!")}))
acc = server._acessos_mod
arquivo_sessao = pasta / "agora-sessao.txt"
relogio_sessao = Mock(wraps=time)
relogio_sessao.time.side_effect = lambda: int(arquivo_sessao.read_text()) if arquivo_sessao.exists() else time.time()
server.time = acc.time = relogio_sessao
estado = acc._ler()
pessoa = {"id":"teste-equipe", "nome":"Pessoa Fictícia", "email":"equipe@example.invalid",
          "funcao":"__inexistente__", "ativo":True, "contas":["*"], "ultimo_acesso":0}
acc._def_senha(pessoa, "SenhaFicticia45!", False)
estado["pessoas"].append(pessoa)
acc._gravar(estado)
server.gestao_mod.create_user("gestao-ficticia", "SenhaFicticia45!", {"estoque":["read"]})
server.saas_matriz.CATALOGO = pasta / "catalogo.json"
server.saas_matriz.CATALOGO.write_text(json.dumps({"matriz":"matriz","dominio":"crm.example.invalid","clientes":[]}))
server.saas_matriz.SOQUETE = Mock(is_socket=Mock(return_value=True))
server.saas_matriz.sincronizar_quotas = Mock(return_value=True)

def operacao(matriz, corpo):
    dados = json.loads(corpo)
    with (pasta / "operacoes.txt").open("a", encoding="utf-8") as log:
        log.write(dados["acao"] + "\n")
    return (409, {"erro":"Operação bloqueada no exemplo."}) if dados["acao"] == "excluir" else (200, {"mensagem":"OK"})

server.saas_matriz.encaminhar = operacao
ThreadingHTTPServer(("127.0.0.1", porta), server.Handler).serve_forever()
'''


class Mfa(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.agora = INICIO
        self.seguranca = mfa.Seguranca(pasta.name, lambda: self.agora)

    def test_vetor_rfc_e_codigo_usado_apenas_uma_vez_entre_requisicoes(self):
        self.assertEqual(mfa.totp(b"12345678901234567890", 1), "287082")
        resposta = self.seguranca.iniciar("pessoa:demo", "sessao", EMAIL)
        self.assertTrue(base64.b64decode(resposta["qr"]).startswith(b"\x89PNG"))
        chave = base64.b32decode(resposta["chave"])
        with self.assertRaises(mfa.Erro):
            self.seguranca.ativar("pessoa:demo", "outra", mfa.totp(chave, self.agora // 30))
        versao, codigos = self.seguranca.ativar("pessoa:demo", "sessao", mfa.totp(chave, self.agora // 30))
        self.assertEqual(versao, 1)
        self.assertEqual(len(set(codigos)), 8)
        with self.seguranca.banco_aberto() as db:
            gravado = dict(self.seguranca.ler(db, "pessoa:demo"))
        self.assertNotIn(resposta["chave"], repr(gravado))
        self.assertNotIn(codigos[0], repr(gravado))
        self.agora += 30
        codigo = mfa.totp(chave, self.agora // 30)

        def entrar():
            try:
                return self.seguranca.login("pessoa:demo", codigo)
            except mfa.Erro:
                return 0

        with ThreadPoolExecutor(max_workers=2) as grupo:
            self.assertCountEqual(grupo.map(lambda _: entrar(), range(2)), [0, 1])
        self.assertEqual(self.seguranca.login("pessoa:demo", codigos[0]), 1)
        with self.assertRaises(mfa.Erro):
            self.seguranca.login("pessoa:demo", codigos[0])

    def test_bloqueia_tentativas_e_chave_ausente_e_preparo_expirado(self):
        resposta = self.seguranca.iniciar(mfa.DONO, "sessao", EMAIL)
        chave = base64.b32decode(resposta["chave"])
        self.agora += mfa.JANELA
        with self.assertRaises(mfa.Erro) as erro:
            self.seguranca.ativar(mfa.DONO, "sessao", mfa.totp(chave, self.agora // 30))
        self.assertEqual(erro.exception.status, 409)
        resposta = self.seguranca.iniciar(mfa.DONO, "sessao", EMAIL)
        chave = base64.b32decode(resposta["chave"])
        self.seguranca.ativar(mfa.DONO, "sessao", mfa.totp(chave, self.agora // 30))
        for _ in range(8):
            with self.assertRaises(mfa.Erro):
                self.seguranca.login(mfa.DONO, "abcdef")
        with self.assertRaises(mfa.Erro) as erro:
            self.seguranca.login(mfa.DONO, "abcdef")
        self.assertEqual(erro.exception.status, 429)
        self.agora += 901
        self.seguranca.chave.unlink()
        with self.assertRaises(mfa.Erro) as erro:
            self.seguranca.login(mfa.DONO, mfa.totp(chave, self.agora // 30))
        self.assertEqual(erro.exception.status, 503)


class PainelMfaHTTP(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.painel = Path(pasta.name) / "painel"
        shutil.copytree(RAIZ / "painel", self.painel, ignore=shutil.ignore_patterns("*.db*", "seguranca-mfa.key", "__pycache__"))
        self.relogio(INICIO)
        with socket.socket() as net:
            net.bind(("127.0.0.1", 0))
            porta = net.getsockname()[1]
        self.url = f"http://127.0.0.1:{porta}"
        self.proc = subprocess.Popen(
            [sys.executable, "-B", "-c", LAUNCHER, str(self.painel), str(porta)],
            cwd=self.painel, env={**os.environ, "MARK_MFA_KEY_FILE": ""},
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        self.addCleanup(self.parar)
        for _ in range(200):
            if self.proc.poll() is not None:
                self.fail(self.proc.stderr.read().decode("utf-8", errors="replace"))
            try:
                self.pedir("/login")
                break
            except OSError:
                time.sleep(0.05)
        else:
            self.fail("Painel de teste indisponível.")

    def parar(self):
        self.proc.terminate()
        self.proc.communicate(timeout=5)

    def relogio(self, agora):
        self.agora = agora
        (self.painel / "agora.txt").write_text(str(agora))

    def pedir(self, rota, dados=None, token="", origem=None):
        cabecalhos = {"Cookie": token} if token else {}
        corpo = None
        if dados is not None:
            corpo = json.dumps(dados).encode()
            cabecalhos.update({"Content-Type": "application/json", "X-Painel": "1", "Origin": origem or self.url,
                               "X-WhatsApp-Account-ID": "principal"})
        req = urllib.request.Request(self.url + rota, corpo, cabecalhos)
        try:
            resposta = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as erro:
            resposta = erro
        with resposta:
            bruto = resposta.read()
            dados = json.loads(bruto) if resposta.headers.get_content_type() == "application/json" else {}
            return resposta.code, dados, resposta.headers.get("Set-Cookie", "").split(";")[0]

    def login(self, email=EMAIL, **dados):
        return self.pedir("/api/login", {"email": email, "senha": SENHA, **dados})

    def ativar(self, token):
        status, dados, _ = self.pedir(mfa.ROTA_MFA, {"acao": "iniciar", "senha": SENHA}, token)
        self.assertEqual(status, 200)
        chave = base64.b32decode(dados["chave"])
        status, dados, _ = self.pedir(mfa.ROTA_MFA, {"acao": "ativar", "codigo": self.codigo(chave)}, token)
        self.assertEqual(status, 200)
        return chave, dados["recuperacao"]

    def codigo(self, chave):
        return mfa.totp(chave, self.agora // 30)

    def test_mcp_contratacao_avulsa_confirmada_e_auditada(self):
        cliente = dict(slug="loja-ficticia", criado_em="2026-12-15T10:00:00", empresa="Exemplo",
                       estado="ativo", plano="gratis")
        (self.painel / "catalogo.json").write_text(json.dumps(
            dict(matriz="matriz", dominio="crm.example.invalid", clientes=[cliente])))
        rota = ROTA + "?vista=planos"
        pedido = dict(acao="mcp", contratado=True, revisao=0, slug=cliente["slug"], criado_em=cliente["criado_em"])
        _, _, token = self.login()
        self.assertEqual(self.pedir(rota, pedido, token)[0], 428)
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"senha": SENHA}, token)[0], 200)
        status, salvo, _ = self.pedir(rota, pedido, token)
        self.assertEqual(status, 200, salvo)
        self.assertEqual(salvo["mcp"], {"loja-ficticia": True})
        self.assertEqual(self.pedir(ROTA, token=token)[1]["comercial"]["mcp"], salvo["mcp"])
        self.assertEqual(self.pedir(rota, pedido, token)[0], 400)
        pedido.update(revisao=salvo["revisao"], contratado=False)
        self.assertEqual(self.pedir(rota, pedido, token)[1]["mcp"], {})
        eventos = self.pedir(mfa.ROTA_AUDITORIA, token=token)[1]["eventos"]
        self.assertEqual([(e["acao"], e["resultado"]) for e in eventos], [("mcp", 200), ("mcp", 400), ("mcp", 200)])

    def test_saas_confirma_na_sessao_audita_e_expira(self):
        _, _, token = self.login()
        _, _, outra = self.login()
        cargos = {"acao": "backup", "slug": "loja-ficticia"}
        self.assertEqual(self.pedir(ROTA, cargos, token)[0], 428)
        self.assertFalse((self.painel / "operacoes.txt").exists())
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"senha": SENHA}, token, "https://example.invalid")[0], 403)
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"senha": "errada"}, token)[0], 403)
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"senha": SENHA}, token)[1]["validade"], 600)
        self.assertEqual(self.pedir(ROTA, cargos, outra)[0], 428)
        self.assertEqual(self.pedir(ROTA, cargos, token)[0], 200)
        self.assertEqual(self.pedir(ROTA, {**cargos, "acao": "excluir"}, token)[0], 409)
        self.assertEqual(self.pedir(ROTA, {"acao":"sincronizar-quotas"}, token)[0], 400)
        _, eventos, _ = self.pedir(mfa.ROTA_AUDITORIA, token=token)
        self.assertEqual([(x["acao"], x["resultado"]) for x in eventos["eventos"]], [("excluir", 409), ("backup", 200)])
        self.assertEqual(eventos["eventos"][1]["ator"], EMAIL)
        self.assertEqual(eventos["eventos"][1]["cliente"], "loja-ficticia")
        self.assertEqual(eventos["eventos"][1]["quando"], self.agora)
        self.relogio(INICIO + 600)
        self.assertEqual(self.pedir(ROTA, cargos, token)[0], 428)
        self.assertEqual(self.pedir(ROTA + "?vista=planos", {"acao": "vinculo"}, token)[0], 428)
        _, _, equipe = self.login("equipe@example.invalid")
        self.assertIn(self.pedir(mfa.ROTA_AUDITORIA, token=equipe)[0], (403, 404))

    def test_ativar_revoga_sessoes_e_politica_impede_desativar(self):
        _, _, token = self.login()
        _, _, outra = self.login()
        chave, codigos = self.ativar(token)
        self.assertEqual(self.pedir("/api/sessao", token=token)[0], 401)
        self.assertEqual(self.pedir("/api/sessao", token=outra)[0], 401)
        self.assertEqual(self.login(), (428, {"erro": "Informe o código do aplicativo ou um código de recuperação.", "mfa": True}, ""))
        self.assertEqual(self.login(codigo=self.codigo(chave))[0], 401)
        self.relogio(INICIO + 30)
        self.assertEqual(self.login(codigo=self.codigo(chave))[0], 200)
        _, _, recuperada = self.login(codigo=codigos[0])
        self.assertTrue(recuperada)
        self.assertEqual(self.login(codigo=codigos[0])[0], 401)
        estado = self.pedir(mfa.ROTA_MFA, token=recuperada)[1]
        self.assertFalse(estado["obrigatorio"])
        self.assertNotIn("recuperacao", estado)
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"senha": SENHA}, recuperada)[0], 403)
        self.relogio(INICIO + 60)
        self.assertEqual(self.pedir(mfa.ROTA_CONFIRMAR, {"codigo": self.codigo(chave)}, recuperada)[0], 200)
        self.assertEqual(self.pedir(ROTA, {"acao": "backup", "slug": "loja-ficticia"}, recuperada)[0], 200)
        self.relogio(INICIO + 90)
        payload = {"acao": "exigir", "senha": SENHA, "codigo": self.codigo(chave), "exigir": True}
        self.assertEqual(self.pedir(mfa.ROTA_MFA, payload, recuperada)[0], 200)
        self.relogio(INICIO + 120)
        desligar = {"acao": "desativar", "senha": SENHA, "codigo": self.codigo(chave)}
        self.assertEqual(self.pedir(mfa.ROTA_MFA, desligar, recuperada)[0], 409)
        self.assertEqual(self.pedir(mfa.ROTA_MFA, {**payload, "codigo": self.codigo(chave), "exigir": False}, recuperada)[0], 200)
        self.relogio(INICIO + 150)
        self.assertEqual(self.pedir(mfa.ROTA_MFA, {**desligar, "codigo": self.codigo(chave)}, recuperada)[0], 200)
        self.assertEqual(self.pedir("/api/sessao", token=recuperada)[0], 401)
        self.assertEqual(self.login()[0], 200)

    def test_pessoa_da_equipe_pode_ativar_mfa_sem_alterar_dono(self):
        _, _, equipe = self.login("equipe@example.invalid")
        chave, _ = self.ativar(equipe)
        self.assertEqual(self.login("equipe@example.invalid")[0], 428)
        self.assertEqual(self.login()[0], 200)
        self.relogio(INICIO + 30)
        _, _, equipe = self.login("equipe@example.invalid", codigo=self.codigo(chave))
        estado = self.pedir(mfa.ROTA_MFA, token=equipe)[1]
        self.assertTrue(estado["ativo"])
        self.assertFalse(estado["matriz"])

    def test_link_de_outro_site_faz_uma_volta_antes_do_login(self):
        # [samesite] sem cookie, a primeira visita volta ao próprio site para o navegador mandar o cookie Strict
        req = urllib.request.Request(self.url + "/mapas-mentais")
        with urllib.request.urlopen(req, timeout=5) as resposta:
            corpo = resposta.read().decode()
        self.assertEqual(resposta.headers.get("Cache-Control"), "no-store")
        self.assertIn('content="0;url=/mapas-mentais?entrar=1"', corpo)
        # sem cookie de novo: aí sim vai ao login, levando o destino
        class SemSeguir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        abrir = urllib.request.build_opener(SemSeguir)
        with self.assertRaises(urllib.error.HTTPError) as erro:
            abrir.open(self.url + "/mapas-mentais?entrar=1", timeout=5)
        self.assertEqual(erro.exception.code, 302)
        self.assertEqual(erro.exception.headers.get("Location"), "/login?voltar=mapas")
        # com sessão válida, abre direto
        _, _, token = self.login()
        status, _, _ = self.pedir("/?entrar=1", token=token)
        self.assertEqual(status, 200)

    def test_pessoa_da_equipe_renova_sessao_e_expira_apos_inatividade(self):
        dia = 86400
        arquivo_sessao = self.painel / "agora-sessao.txt"
        arquivo_sessao.write_text(str(INICIO))
        status, _, equipe = self.login("equipe@example.invalid")
        self.assertEqual(status, 200)
        arquivo_sessao.write_text(str(INICIO + 20 * dia))
        self.assertEqual(self.pedir("/api/sessao", token=equipe)[0], 200)
        arquivo_sessao.write_text(str(INICIO + 49 * dia))
        self.assertEqual(self.pedir("/api/sessao", token=equipe)[0], 200)
        arquivo_sessao.write_text(str(INICIO + 79 * dia))
        self.assertEqual(self.pedir("/api/sessao", token=equipe)[0], 401)

    def test_pessoa_da_equipe_precisa_entrar_de_novo_ao_trocar_senha(self):
        email = "equipe@example.invalid"
        _, _, primeira = self.login(email)
        _, _, outra = self.login(email)
        nova = "NovaSenhaFicticia47!"
        self.assertEqual(self.pedir("/api/acessos/minha-senha", {"atual": SENHA, "nova": nova}, primeira)[0], 200)
        self.assertEqual(self.pedir("/api/sessao", token=primeira)[0], 401)
        self.assertEqual(self.pedir("/api/sessao", token=outra)[0], 401)
        self.assertEqual(self.login(email, senha=nova)[0], 200)

    def test_login_individual_da_gestao_exige_mfa_depois_de_ativar(self):
        login = {"username": "gestao-ficticia", "password": SENHA}
        _, _, token = self.pedir("/api/gestao/login", login)
        self.assertTrue(token)
        _, preparado, _ = self.pedir(mfa.ROTA_GESTAO, {"acao": "iniciar", "senha": SENHA}, token)
        chave = base64.b32decode(preparado["chave"])
        status, _, _ = self.pedir(mfa.ROTA_GESTAO, {"acao": "ativar", "codigo": self.codigo(chave)}, token)
        self.assertEqual(status, 200)
        self.assertEqual(self.pedir("/api/gestao/eu", token=token)[0], 401)
        self.assertEqual(self.pedir("/api/gestao/login", login)[0], 428)
        self.relogio(INICIO + 30)
        status, _, token = self.pedir("/api/gestao/login", {**login, "codigo": self.codigo(chave)})
        self.assertEqual(status, 200)
        self.assertTrue(self.pedir("/api/gestao/eu", token=token)[1]["mfa_gestao"])
        self.assertIn(self.pedir(mfa.ROTA_AUDITORIA, token=token)[0], (401, 403, 404))


if __name__ == "__main__":
    unittest.main()
