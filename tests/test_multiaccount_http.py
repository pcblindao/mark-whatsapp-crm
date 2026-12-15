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
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "painel"
LAUNCHER = r'''\
import json, os, sys, time, types
if os.name == "posix":
    import fcntl
for name in ("pty", "fcntl", "termios"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.path.insert(0, sys.argv[1])
panel_dir, port, account, number, other_id, other_port, log_path = sys.argv[1:8]
port, other_port = int(port), int(other_port)
backends = {other_id: f"http://127.0.0.1:{other_port}"} if account == "synthetic-a" else {}
os.environ.update({"ACCOUNT_ID": account, "PAINEL_HOST": "127.0.0.1", "PAINEL_PORTA": str(port),
                  "PAINEL_SEM_AMOSTRADOR": "1", "PAINEL_SEM_CADENCIAS": "1", "PAINEL_PROXY": "",
                  "BRIDGE_STORE": os.path.join(panel_dir, "store-sintetico"), "BRIDGE_URL": "http://127.0.0.1:1",
                  "TRANSCRICOES_DB": os.path.join(panel_dir, "transcricoes-sinteticas.db"),
                  "PAINEL_ACCOUNT_BACKENDS_JSON": json.dumps(backends),
                  "PAINEL_ACCOUNT_NAMES_JSON": json.dumps({"synthetic-a":"Principal sintética", "synthetic-b":"Segunda conta"})})
os.environ["MARK_TENANT_SLUG"] = "loja-teste"
import server
from pathlib import Path
server._whatsapp_oficial.pedir = lambda *args, **kwargs: {}
server.quota_plano.ARQUIVO = Path(log_path).parent / "quota-teste.json"
server.disco_conta.VOLUME = Path(log_path).parent
def record(kind, route, body=None):
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"kind":kind,"route":route,"body":body})+"\n")
def fake_bridge(method, route, body=None, timeout=8):
    record("bridge", route, body)
    if route == "/api/me":
        connected = account == "synthetic-a"
        data = {"success":True,"connected":connected,"jid":number+"@s.whatsapp.net","push_name":"Synthetic "+account,
                "oldest_pending_at":0,"last_activity_at":1700000000,"state_since":1699999999,
                "state":"connected" if connected else "disconnected","pair_state":"idle"}
    elif route == "/api/pair/qr.png":
        return 200, b"\x89PNG\r\n\x1a\nsynthetic-qr-"+account.encode(), "image/png"
    else:
        data = {"success":True}
    return 200, json.dumps(data).encode(), "application/json"
server._pa_ponte = fake_bridge
def fake_canais(aid, method, route, body=None, timeout=6):
    if route == "/api/pair/status":
        return 200, json.dumps({"logged_in": aid == "synthetic-a", "active": False}).encode()
    if aid == account:
        status, data, _ = fake_bridge(method, route, body, timeout)
        return status, data
    other_number = "15550000002"
    return 200, json.dumps({"success": True, "connected": False, "state_since": int(time.time()),
                            "jid": "" if server.quota_plano.ARQUIVO.exists() else other_number + ":2@s.whatsapp.net"}).encode()
server._cn_req = fake_canais
server.jid_conhecido = lambda jid: True
server.numero_liberado = lambda jid: True
def fake_stream(self):
    self.enviar(200, "data: "+account+"\\n\\n", "text/event-stream; charset=utf-8",
                {"Cache-Control":"no-cache"})
server.Handler.stream = fake_stream
media_path=os.path.join(os.path.dirname(log_path),account+".jpg")
with open(media_path,"wb") as f: f.write(("synthetic-media-"+account).encode())
server.baixar_midia=lambda mid,jid,timeout=120:(media_path,"image","synthetic.jpg")
def fake_send(route, body, timeout=20):
    record("send", route, body)
    return {"success":True}
server.chamar_ponte = fake_send
server.ia_config_publica = lambda: {"opcoes": [{"id": "openai", "nome": "IA sintética", "conectada": True}],
                                    "modelos": {"openai": ["modelo-sintetico"]}}
server.ia_chamar = lambda instrucao, dados, max_tokens: '{"acao":"responder","texto":"Resposta sintética"}'
from http.server import ThreadingHTTPServer
ThreadingHTTPServer(("127.0.0.1",port),server.Handler).serve_forever()
'''


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TestSinglePanelMultiAccountHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.processes = []
        self.ports = [free_port(), free_port()]
        self.ids = ["synthetic-a", "synthetic-b"]
        self.numbers = ["15550000001", "15550000002"]
        self.urls = [f"http://127.0.0.1:{p}" for p in self.ports]
        self.log_paths = [base / (account + ".jsonl") for account in self.ids]
        self.launcher = base / "serve_synthetic.py"
        self.launcher.write_text(LAUNCHER, encoding="utf-8")
        for i, account in enumerate(self.ids):
            panel_dir = base / account / "painel"
            shutil.copytree(PANEL, panel_dir, ignore=shutil.ignore_patterns("__pycache__", "cache"))
            proc = subprocess.Popen(
                [sys.executable, str(self.launcher), str(panel_dir), str(self.ports[i]), account,
                 self.numbers[i], self.ids[1-i], str(self.ports[1-i]), str(self.log_paths[i])],
                cwd=str(panel_dir), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=os.environ.copy())
            self.processes.append(proc)
        for url in self.urls:
            self.wait_ready(url + "/api/conta")

    def tearDown(self):
        for proc in self.processes:
            proc.terminate()
        for proc in self.processes:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.tmp.cleanup()

    def wait_ready(self, url):
        for _ in range(120):
            if any(p.poll() is not None for p in self.processes):
                self.fail("synthetic panel process exited before starting")
            try:
                urllib.request.urlopen(url, timeout=1).close()
                return
            except (OSError, urllib.error.HTTPError):
                time.sleep(0.05)
        self.fail("synthetic panel did not become ready")

    def request(self, path, account=None, payload=None, *, timeout=3):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Host": urlsplit(self.urls[0]).netloc}
        if account:
            headers["X-WhatsApp-Account-ID"] = account
        if payload is not None:
            headers.update({"Origin": self.urls[0], "X-Painel": "1", "Content-Type": "application/json"})
        req = urllib.request.Request(self.urls[0] + path, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                body = response.read()
                return response.status, json.loads(body or b"{}") if body.startswith((b"{", b"[")) else body
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return exc.code, json.loads(body or b"{}") if body.startswith((b"{", b"[")) else body

    def test_link_de_leitura_do_segundo_numero_abre_sem_selecionar_conta(self):
        api = "/api/mapas-mentais"
        mapa = {"titulo": "Plano de exemplo", "nos": [
            {"id": "centro", "titulo": "Projeto sintético", "pai": None, "x": 0, "y": 0}]}
        status, salvo = self.request(api, self.ids[1], {"acao": "salvar", "mapa": mapa})
        self.assertEqual(status, 200)
        status, link = self.request(api, self.ids[1], {"acao": "compartilhar", "id": salvo["id"],
                                                       "revisao": salvo["revisao"]})
        self.assertEqual(status, 200)
        rota = "/mapa-publico/loja-teste/" + link["partilha"]
        status, pagina = self.request(rota)
        self.assertEqual(status, 200)
        self.assertIn(b"Feito com Mark CRM", pagina)
        self.assertEqual(self.request(rota.replace("loja-teste", "outra-empresa"))[0], 404)
        self.assertEqual(self.request(api, self.ids[0], {"acao": "revogar", "id": salvo["id"],
                                                        "revisao": salvo["revisao"]})[0], 200)
        self.assertEqual(self.request(rota)[0], 404)

    def test_prontidao_local_e_recusa_antes_do_repasse(self):
        status, dados = self.request("/api/prontidao")
        self.assertEqual(status, 200)
        primeiro = dados["numeros"][0]
        self.assertEqual((primeiro["estado"], primeiro["final"], primeiro["desde"]),
                         ("conectado", "0001", 1699999999))
        self.assertEqual(primeiro["ultimo_evento"], 1700000000)
        self.assertEqual(primeiro["fila_bridge_s"], 0)
        self.assertEqual(len(dados["numeros"]), 2)
        self.assertNotIn(self.numbers[0], json.dumps(dados))
        self.assertNotIn("push_name", json.dumps(dados))
        req = urllib.request.Request(self.urls[0] + "/api/prontidao?account_id=synthetic-b",
                                     headers={"X-Forwarded-For": "127.0.0.1"})
        with self.assertRaises(urllib.error.HTTPError) as erro:
            urllib.request.urlopen(req)
        self.assertEqual(erro.exception.code, 403)
        self.assertNotIn(b"numeros", erro.exception.read())

    def logs(self, i):
        path = self.log_paths[i]
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    @unittest.skipUnless(os.name == "posix", "Quota comercial roda no tenant Linux.")
    def test_guia_so_na_franquia_e_compartilhado_entre_numeros(self):
        rota = "/api/primeiros-passos"
        a, b = self.ids
        self.assertEqual(self.request(rota, a, {"acao":"ler"}), (200, {"ativo":False}))
        (self.log_paths[0].parent / "quota-teste.json").write_text(
            '{"contatos_incluidos":500,"agendas_incluidas":1}')
        self.assertEqual(self.request(rota, a, {"acao":"verificar"})[1]["feitos"], ["whatsapp"])
        self.assertTrue(self.request(rota, b, {"acao":"fechar"})[1]["fechado"])
        self.assertTrue(self.request(rota, a, {"acao":"ler"})[1]["fechado"])
        self.assertEqual(self.request(rota, a, {"acao":"feito","passo":"ia"})[0], 400)

    @unittest.skipUnless(os.name == "posix", "Quota comercial roda no tenant Linux.")
    def test_rotas_bloqueiam_qr_e_oficial_quando_primeiro_numero_ocupa_vaga(self):
        (self.log_paths[0].parent / "quota-teste.json").write_text('{"numeros_incluidos":1}')
        aid = self.ids[1]
        for path, conta, payload in [
            ("/api/pareamento/iniciar", aid, {}),
            ("/api/canais/whatsapp", None, {"acao": "conectar_qr", "conta": aid}),
            ("/api/canais/whatsapp/qr.png?conta=" + aid, None, None),
            ("/api/qr", aid, None), ("/api/pareamento", aid, None),
            ("/api/pareamento/qr.png", aid, None),
            ("/api/canais/oficial", None, {"acao": "salvar", "nome": "Teste", "phone_id": "123456",
                                          "token": "t" * 30, "app_secret": "x" * 20})]:
            with self.subTest(path=path):
                code, body = self.request(path, conta or self.ids[0], payload)
                self.assertIn(code, (400, 409), body)
                self.assertIn("1 número de WhatsApp", body["erro"])
        self.assertFalse(any(x["route"] == "/api/pair/start" for i in (0, 1) for x in self.logs(i)))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Volume SaaS Linux")
    def test_cota_cheia_recusa_upload_e_permite_enviar_texto(self):
        (self.log_paths[0].parent / "quota-teste.json").write_text('{"disco_limite_bytes":1}')
        code, estado = self.request("/api/disco/estado", self.ids[0])
        self.assertEqual((code, estado["estado"]), (200, "bloqueado"))
        code, erro = self.request("/api/upload?nome=teste.jpg", self.ids[0], payload="conteúdo")
        self.assertEqual(code, 507, erro)
        self.assertIn("Mensagens de texto", erro["erro"])
        code, enviado = self.request("/api/enviar", self.ids[0], payload={
            "jid": "15550000099@s.whatsapp.net", "texto": "Mensagem de teste", "sem_ler": True})
        self.assertEqual(code, 200, enviado)
        self.assertTrue(enviado["success"])

    def test_agentes_sao_isolados_por_numero_e_simulacao_nao_envia(self):
        code, page = self.request("/agentes")
        self.assertEqual(code, 200)
        self.assertIn(b"Testar atendimento", page)
        cfg = {"nome": "Atendimento da segunda conta", "objetivo": "Responder dúvidas",
               "canais": ["whatsapp", "instagram"],
               "modo": "revisao", "provedor": "openai", "modelo": "modelo-sintetico"}
        code, criado = self.request("/api/agentes", self.ids[1], {"acao": "salvar", "config": cfg})
        self.assertEqual(code, 200, criado)
        self.assertFalse(criado["agente"]["ativo"])
        self.assertEqual(criado["agente"]["canais"], cfg["canais"])
        for i, account in enumerate(self.ids):
            code, estado = self.request("/api/agentes", account)
            self.assertEqual((code, estado["conta"], len(estado["agentes"])), (200, account, i))
        code, resultado = self.request("/api/agentes", self.ids[1],
                                       {"acao": "testar", "config": cfg, "mensagem": "Quanto custa?",
                                        "canal_teste": "instagram"})
        self.assertEqual((code, resultado.get("acao"), resultado.get("texto")),
                         (200, "responder", "Resposta sintética"))
        code, _ = self.request("/api/agentes", self.ids[1],
                               {"acao": "testar", "config": cfg, "mensagem": "Quanto custa?",
                                "canal_teste": "messenger"})
        self.assertEqual(code, 400)
        self.assertFalse(any(log["kind"] == "send" for i in range(2) for log in self.logs(i)))

    def test_agente_pode_mudar_para_numero_conectado_mesmo_em_outro_painel(self):
        rota = "/api/agentes"
        code, lista = self.request(rota + "/numeros", self.ids[1], timeout=15)
        self.assertEqual(code, 200, lista)
        self.assertEqual([(n["id"], n["numero"], n["conectado"]) for n in lista["numeros"]],
                         [(self.ids[0], self.numbers[0], True), (self.ids[1], self.numbers[1], False)])
        cfg = dict(nome="Agente de teste", objetivo="Responder dúvidas", modo="revisao",
                   provedor="openai", modelo="modelo-sintetico", numero_whatsapp=self.numbers[0])
        code, falha = self.request(rota, self.ids[1], dict(acao="salvar", config=cfg), timeout=15)
        self.assertEqual(code, 400, falha)
        cfg_legado = {k: v for k, v in cfg.items() if k != "numero_whatsapp"}
        code, resultado = self.request(rota, self.ids[1], dict(acao="salvar", config=cfg_legado), timeout=15)
        self.assertEqual(code, 200, resultado)
        item = resultado["agente"]
        mover = dict(origem=self.ids[1], destino=self.ids[0], id=item["id"], revisao=item["revisao"], config=cfg)
        code, resultado = self.request(rota + "/mover", self.ids[0], mover, timeout=15)
        self.assertEqual(code, 200, resultado)
        self.assertEqual(resultado["agente"]["id"], item["id"])
        self.assertEqual(resultado["agente"]["numero_whatsapp"], self.numbers[0])
        self.assertFalse(resultado["agente"]["ativo"])
        self.assertEqual(self.request(rota, self.ids[1])[1]["agentes"], [])
        self.assertEqual(self.request(rota, self.ids[0])[1]["agentes"], [resultado["agente"]])

        code, falha = self.request(rota + "/mover", self.ids[0], dict(mover,
            origem=self.ids[0], destino=self.ids[1], revisao=resultado["agente"]["revisao"],
            config=dict(cfg, numero_whatsapp=self.numbers[1])), timeout=15)
        self.assertEqual(code, 400, falha)
        self.assertEqual(self.request(rota, self.ids[0])[1]["agentes"], [resultado["agente"]])

    def test_single_spa_context_switch_and_account_isolation(self):
        code, config = self.request("/api/contas")
        self.assertEqual(code, 200, config)
        self.assertEqual(set(config["contas"]), set(self.ids))
        self.assertEqual(config["nomes"][self.ids[1]], "Segunda conta")
        self.assertNotIn("127.0.0.1", json.dumps(config))

        with urllib.request.urlopen(self.urls[0] + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
        self.assertIn('id="seletor-conta"', html)
        self.assertIn('id="adicionar-conta"', html)
        self.assertIn("Adicionar número", html)
        self.assertIn("function rascCarregarContaNova", html)
        self.assertIn("window.__waSelectAccount", html)
        self.assertIn("window.__WA_STREAM=es", html)
        self.assertIn('new EventSource("/api/stream")', html)
        self.assertNotIn("location.assign(destino)", html)
        self.assertIn("window.__waApiUrl", html)

        for rota in ("/crm", "/crm.html"):
            with urllib.request.urlopen(self.urls[0] + rota + "?oportunidade=teste", timeout=5) as response:
                self.assertEqual(response.geturl(), self.urls[0] + "/?modulo=crm&oportunidade=teste")
                self.assertIn('id="aba-crm"', response.read().decode("utf-8"))

        req = urllib.request.Request(self.urls[0] + "/modulos/funil", headers={"Sec-Fetch-Dest": "iframe"})
        with urllib.request.urlopen(req, timeout=5) as response:
            crm_html = response.read().decode("utf-8")
        self.assertNotIn("__WA_ACCOUNT_ID__", crm_html)
        self.assertNotIn("Voltar ao WhatsApp", crm_html)
        self.assertIn("X-WhatsApp-Account-ID", crm_html)

        code, prospeccao = self.request("/api/prospeccao", account=self.ids[1])
        self.assertEqual(code, 200, prospeccao)
        self.assertEqual(prospeccao["permissoes"]["conta_crm"], self.ids[0])
        self.assertFalse(prospeccao["catalogo"])

        code, account_a = self.request("/api/conta", account=self.ids[0])
        self.assertEqual(code, 200, account_a)
        code, account_b = self.request("/api/conta", account=self.ids[1])
        self.assertEqual(code, 200, account_b)
        self.assertEqual(account_a["numero"], self.numbers[0])
        self.assertEqual(account_b["numero"], self.numbers[1])
        self.assertTrue(account_a["connected"])
        self.assertFalse(account_b["connected"])
        self.assertEqual(self.logs(0)[-1]["route"], "/api/me")
        self.assertEqual(self.logs(1)[-1]["route"], "/api/me")

        mismatch, _ = self.request("/api/conta?account_id="+self.ids[1], account=self.ids[0])
        self.assertEqual(mismatch, 409)
        unknown, _ = self.request("/api/conta", account="forged")
        self.assertEqual(unknown, 404)
        missing, _ = self.request("/api/enviar", payload={"jid":"15550000099@s.whatsapp.net","texto":"sem contexto"})
        self.assertEqual(missing, 409)

        code, crm_main = self.request("/api/crm", account=self.ids[0])
        self.assertEqual(code, 200, crm_main)
        code, created = self.request("/api/crm", account=self.ids[1], payload={"entidade":"clientes","nome":"Somente B"})
        self.assertEqual(code, 200, created)
        self.assertTrue(created.get("success"))
        _, data_a = self.request("/api/crm", account=self.ids[0])
        _, data_b = self.request("/api/crm", account=self.ids[1])
        self.assertFalse(any(x["nome"] == "Somente B" for x in data_a["clientes"]))
        self.assertTrue(any(x["nome"] == "Somente B" for x in data_b["clientes"]))

        code, oportunidade = self.request("/api/crm", account=self.ids[1], payload={
            "entidade": "oportunidades", "cliente_id": created["id"], "titulo": "Proposta anexada"})
        self.assertEqual(code, 200, oportunidade)
        rota = "/api/crm/arquivos?oportunidade=" + oportunidade["id"]
        corpo = b"%PDF-1.4\nDocumento de teste\n%%EOF"
        upload = urllib.request.Request(self.urls[0]+rota+"&acao=anexar", data=corpo, headers={
            "X-WhatsApp-Account-ID": self.ids[1], "Origin": self.urls[0], "X-Painel": "1",
            "Content-Type": "application/octet-stream", "X-Mark-Arquivo": "Proposta%20de%20teste.pdf"})
        try:
            with urllib.request.urlopen(upload, timeout=3) as resposta:
                arquivo = json.load(resposta)["arquivos"][0]
        except urllib.error.HTTPError as erro:
            self.fail(erro.read().decode())
        self.assertEqual(arquivo["nome"], "Proposta de teste.pdf")
        self.assertEqual(arquivo["tamanho"], len(corpo))
        self.assertEqual(self.request(rota, account=self.ids[0])[0], 404)
        self.assertEqual(self.request(rota+"&account_id="+self.ids[0], account=self.ids[1])[0], 404)
        download = rota + "&arquivo=" + arquivo["id"] + "&account_id=" + self.ids[1]
        with urllib.request.urlopen(self.urls[0]+download, timeout=3) as resposta:
            self.assertEqual(resposta.read(), corpo)
            self.assertEqual(resposta.headers["Content-Type"], "application/octet-stream")
            self.assertIn("attachment", resposta.headers["Content-Disposition"])
            self.assertIn("private", resposta.headers["Cache-Control"])
        excluir = urllib.request.Request(self.urls[0]+download+"&acao=excluir", data=b"", headers={
            "X-WhatsApp-Account-ID": self.ids[1], "Origin": self.urls[0], "X-Painel": "1"})
        with urllib.request.urlopen(excluir, timeout=3) as resposta:
            self.assertEqual(json.load(resposta)["arquivos"], [])
        self.assertEqual(self.request(download, account=self.ids[1])[0], 404)

        code, sent = self.request("/api/enviar", account=self.ids[1],
                                  payload={"jid":"15550000099@s.whatsapp.net","texto":"Sintético B","sem_ler":True})
        self.assertEqual(code, 200, sent)
        self.assertTrue(sent.get("success"))
        self.assertTrue(any(x["kind"]=="send" and x["route"]=="/api/send" for x in self.logs(1)))
        self.assertFalse(any(x["kind"]=="send" for x in self.logs(0)))

        code, paired = self.request("/api/pareamento/iniciar", account=self.ids[1], payload={})
        self.assertEqual(code, 200, paired)
        self.assertTrue(paired.get("success"))
        self.assertTrue(any(x["kind"]=="bridge" and x["route"]=="/api/pair/start" for x in self.logs(1)))
        self.assertFalse(any(x["route"]=="/api/pair/start" for x in self.logs(0)))

        with urllib.request.urlopen(self.urls[0]+"/api/pareamento/qr.png?account_id="+self.ids[1], timeout=3) as response:
            self.assertEqual(response.headers.get("Content-Type", "").split(";")[0], "image/png")
            self.assertTrue(response.read().startswith(bytes([137])+b"PNG"))
        self.assertTrue(any(x["route"]=="/api/pair/qr.png" for x in self.logs(1)))

        code, media = self.request("/api/midia?account_id="+self.ids[1]+"&id=m1&jid=chat@s.whatsapp.net")
        self.assertEqual(code, 200)
        self.assertIn(self.ids[1].encode(), media)

        conn = urllib.request.urlopen(self.urls[0]+"/api/stream?account_id="+self.ids[1], timeout=3)
        self.assertEqual(conn.status, 200)
        self.assertIn("text/event-stream", conn.headers.get("Content-Type", ""))
        self.assertIn(self.ids[1], conn.read().decode("utf-8"))
        conn.close()


if __name__ == "__main__":
    unittest.main()
