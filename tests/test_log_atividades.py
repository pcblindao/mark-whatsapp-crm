"""Configurações > Log de atividades: registro das ações, privacidade, filtros, CSV, permissão e retenção."""
import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import log_atividades as la  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    """Handler mínimo com a mesma interface do painel (portaria, json, enviar)."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def portaria(self, post):
        self.remoto = True
        quem = self.headers.get("X-Teste-Quem", "")
        if quem == "dono":
            self._ac_quem = {"tipo": "dono", "gestor": True, "nome": "Dono do painel"}
        elif quem.startswith("pessoa:"):
            _, nome, gestor = quem.split(":")
            self._ac_quem = {"tipo": "pessoa", "gestor": gestor == "1", "nome": nome}
        else:
            self._ac_quem = None
        return True

    def enviar(self, code, corpo, tipo="text/plain; charset=utf-8", extra=None, gz=None):
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)

    def json(self, obj, code=200, extra=None):
        return self.enviar(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", extra)

    def do_GET(self):
        self.portaria(False)
        return self.json({"success": True, "rota": self.path})

    def do_POST(self):
        self.portaria(True)
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n) if n else b""
        if self.path.startswith("/api/falha"):
            return self.json({"success": False, "erro": "Não deu certo"}, 400)
        return self.json({"success": True, "eco": corpo.decode("utf-8")})


class LogAtividadesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.enviados = []
        self.Handler = type("H", (_Handler,), {})
        self.g = {"AQUI": self.tmp.name, "CONTA_ID": "principal", "ACCOUNT_IDS": ("principal",),
                  "PAINEL_ACCOUNT_NAMES": {}, "enviar_mensagem": lambda d: self.enviados.append(d) or {"success": True}}
        self.reg = la.instalar(self.Handler, self.g)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), self.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def pedir(self, metodo, rota, corpo=None, quem="dono", extra=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        h = {"Content-Type": "application/json"}
        if quem:
            h["X-Teste-Quem"] = quem
        h.update(extra or {})
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        c.request(metodo, rota, body=dados, headers=h)
        r = c.getresponse()
        texto = r.read().decode("utf-8-sig")
        c.close()
        return r.status, texto

    def linhas(self, esperadas=None):
        """O registro é gravado logo depois da resposta sair: espera um instante pelas linhas pedidas."""
        fim = time.time() + 3
        while True:
            itens = self.reg.consultar({}, 1, 500)["itens"]
            if esperadas is None or len(itens) >= esperadas or time.time() > fim:
                return itens
            time.sleep(0.02)

    def test_post_e_anotado_e_get_nao(self):
        st, txt = self.pedir("POST", "/api/crm", {"entidade": "clientes", "acao": "salvar", "nome": "Cliente Exemplo"})
        self.assertEqual(st, 200)
        self.assertIn("Cliente Exemplo", json.loads(txt)["eco"])     # o corpo continua chegando inteiro ao handler
        self.pedir("GET", "/api/chats")
        itens = self.linhas(1)
        time.sleep(0.1)
        itens = self.linhas()
        self.assertEqual(len(itens), 1)
        it = itens[0]
        self.assertEqual((it["usuario"], it["area"], it["resultado"], it["status"]), ("Dono do painel", "crm", "ok", 200))
        self.assertEqual(it["acao"], "Criou cliente no CRM")
        self.assertEqual(it["alvo"], "Cliente Exemplo")
        self.assertEqual(it["metodo"], "POST")

    def test_erro_rota_desconhecida_e_sem_sessao(self):
        self.pedir("POST", "/api/falha", {"x": 1}, quem="pessoa:Dr. Teste:0")
        self.linhas(1)  # O servidor grava o log depois de responder ao primeiro pedido.
        self.pedir("POST", "/api/qualquer-coisa", {"x": 1})
        self.pedir("POST", "/api/crm", {"x": 1}, quem="")      # sem sessão: não é ação feita no painel
        self.pedir("POST", "/api/presenca", {"x": 1})          # barulho
        self.linhas(2)
        time.sleep(0.1)
        itens = self.linhas()
        self.assertEqual(len(itens), 2)
        self.assertEqual(itens[0]["acao"], "Ação em /api/qualquer-coisa")
        self.assertEqual(itens[1]["usuario"], "Dr. Teste")
        self.assertEqual((itens[1]["resultado"], itens[1]["status"]), ("erro", 400))
        self.assertEqual(itens[1]["detalhe"]["_erro"], "Não deu certo")

    def test_convite_registra_acao_sem_codigo(self):
        pedido = {"tipo": "grupo", "codigo": "ConviteDeExemplo"}
        self.pedir("POST", "/api/convites/previa", pedido)
        self.pedir("POST", "/api/convites/participar", dict(pedido, confirmar=True))
        linhas = self.linhas(1)
        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0]["detalhe"], {"tipo": "grupo"})
        self.assertNotIn("ConviteDeExemplo", json.dumps(linhas))

    def test_redacao_e_corte(self):
        longo = "a b " * 200
        self.pedir("POST", "/api/config-painel", {
            "senha": "s3gr3d0", "api_key": "abc", "Authorization": "Bearer x", "token_acesso": "t", "cpf": "000",
            "texto": "mensagem privada do cliente", "titulo": longo, "foto": "data:image/png;base64,AAAA",
            "opaco": "A" * 64, "aninhado": {"nova_senha": "x", "ok": 1}})
        det = self.linhas(1)[0]["detalhe"]
        bruto = json.dumps(det, ensure_ascii=False)
        for k in ("senha", "api_key", "Authorization", "token_acesso", "cpf"):
            self.assertEqual(det[k], "[oculto]")
        self.assertEqual(det["aninhado"]["nova_senha"], "[oculto]")
        for segredo in ("s3gr3d0", "mensagem privada", "base64", "AAAAAAAAAA"):
            self.assertNotIn(segredo, bruto)
        self.assertEqual(det["texto"], "[27 caracteres]")
        self.assertLessEqual(len(det["titulo"]), la.MAX_TXT)
        self.assertLess(len(self.reg.consultar({}, 1)["itens"][0]["alvo"]), 81)
        grande = {"campo%d" % i: "x" * 100 for i in range(14)}
        self.pedir("POST", "/api/config-painel", grande)
        self.linhas(2)
        with self.reg.db() as c:
            tam = max(len(r[0].encode("utf-8")) for r in c.execute("SELECT detalhe FROM log"))
        self.assertLessEqual(tam, la.MAX_DETALHE)

    def test_login_sem_senha_e_email_mascarado(self):
        self.pedir("POST", "/api/login", {"email": "pessoa@exemplo.com", "senha": "nao-guardar"}, quem="")
        it = self.linhas(1)[0]
        self.assertEqual(it["area"], "acesso")
        self.assertEqual(it["usuario"], "pe***@exemplo.com")
        self.assertIsNone(it["detalhe"])
        with self.reg.db() as c:
            self.assertNotIn("nao-guardar", json.dumps([tuple(r) for r in c.execute("SELECT * FROM log")]))

    def test_filtros_e_paginacao(self):
        agora = int(time.time())
        self.reg.inserir("Dr. Teste", "Salvou contato", "contatos", "/api/contatos", alvo="Cliente Exemplo", ts=agora - 10 * 86400)
        self.reg.inserir("Dono do painel", "Alterou o CRM", "crm", "/api/crm", resultado="erro", status=500, ts=agora)
        for i in range(60):
            self.reg.inserir("Dono do painel", "Enviou mensagem", "conversas", "/api/enviar", ts=agora)
        st, txt = self.pedir("GET", "/api/log-atividades?usuario=Dr.%20Teste")
        r = json.loads(txt)
        self.assertEqual((st, r["total"]), (200, 1))
        self.assertIn("Dr. Teste", r["usuarios"])
        self.assertIn({"id": "crm", "nome": "CRM"}, r["areas"])
        r = json.loads(self.pedir("GET", "/api/log-atividades?resultado=erro")[1])
        self.assertEqual([i["acao"] for i in r["itens"]], ["Alterou o CRM"])
        r = json.loads(self.pedir("GET", "/api/log-atividades?area=conversas")[1])
        self.assertEqual((r["total"], len(r["itens"]), r["tem_mais"]), (60, 50, True))
        r = json.loads(self.pedir("GET", "/api/log-atividades?area=conversas&pagina=2")[1])
        self.assertEqual((len(r["itens"]), r["tem_mais"]), (10, False))
        r = json.loads(self.pedir("GET", "/api/log-atividades?q=exemplo")[1])
        self.assertEqual(r["total"], 1)
        r = json.loads(self.pedir("GET", "/api/log-atividades?q=100%25")[1])
        self.assertEqual(r["total"], 0)
        r = json.loads(self.pedir("GET", "/api/log-atividades?de=%d" % (agora - 86400))[1])
        self.assertEqual(r["total"], 61)
        st, _ = self.pedir("GET", "/api/log-atividades?de=ontem")
        self.assertEqual(st, 400)
        self.assertEqual(self.reg.consultar({})["total"], 62)   # consultar o log não é anotado

    def test_csv(self):
        self.reg.inserir("Dr. Teste", "=Fórmula perigosa", "crm", "/api/crm", alvo="Cliente Exemplo")
        self.reg.inserir("Dono do painel", "Salvou contato", "contatos", "/api/contatos")
        st, txt = self.pedir("GET", "/api/log-atividades/exportar.csv?usuario=Dr.%20Teste")
        self.assertEqual(st, 200)
        linhas = txt.strip().splitlines()
        self.assertEqual(len(linhas), 2)
        self.assertTrue(linhas[0].startswith("Quando;Quem;O que"))
        self.assertIn("'=Fórmula perigosa", linhas[1])
        self.assertNotIn("Salvou contato", txt)

    def test_so_gestor_ve(self):
        self.reg.inserir("Dono do painel", "Salvou contato", "contatos", "/api/contatos")
        st, txt = self.pedir("GET", "/api/log-atividades", quem="pessoa:Dr. Teste:0")
        self.assertEqual(st, 403)
        self.assertTrue(json.loads(txt)["sem_permissao"])
        self.assertEqual(self.pedir("GET", "/api/log-atividades/exportar.csv", quem="pessoa:Dr. Teste:0")[0], 403)
        self.assertEqual(self.pedir("GET", "/api/log-atividades", quem="")[0], 403)   # acesso remoto sem sessão
        self.assertEqual(self.pedir("GET", "/api/log-atividades", quem="pessoa:Gestora Teste:1")[0], 200)

    def test_repasse_do_painel_central_nao_duplica(self):
        self.pedir("POST", "/api/contatos", {"nome": "Cliente Exemplo"}, extra={"X-Painel-Repasse": "1"})
        time.sleep(0.2)
        self.assertEqual(self.linhas(), [])

    def test_automacao(self):
        self.g["enviar_mensagem"]({"jid": "5500000000000@s.whatsapp.net", "texto": "olá, texto privado"})
        self.assertEqual(len(self.enviados), 1)
        it = self.linhas()[0]
        self.assertEqual((it["usuario"], it["area"]), ("Automação", "automacoes"))
        self.assertNotIn("texto privado", json.dumps(it, ensure_ascii=False))

    def test_retencao(self):
        agora = time.time()
        self.reg.inserir("Dono do painel", "antiga", ts=agora - 91 * 86400)
        self.reg.inserir("Dono do painel", "recente", ts=agora - 89 * 86400)
        self.reg.podar(agora)
        self.assertEqual([i["acao"] for i in self.linhas()], ["recente"])
        velho = la.LIMITE_LINHAS
        la.LIMITE_LINHAS = 5
        try:
            for i in range(9):
                self.reg.inserir("Dono do painel", "n%d" % i)
            self.reg.podar()
        finally:
            la.LIMITE_LINHAS = velho
        self.assertEqual([i["acao"] for i in self.linhas()], ["n8", "n7", "n6", "n5", "n4"])

    def test_classificar(self):
        self.assertEqual(la.classificar("/api/crm", {"entidade": "oportunidades", "acao": "arquivar"}),
                         ("crm", "Arquivou oportunidade no CRM"))
        self.assertEqual(la.classificar("/api/gestao/estoque", {"action": "delete"}),
                         ("estoque", "Alterou produtos e serviços (apagar)"))
        self.assertEqual(la.classificar("/api/xyz/abc"), ("outros", "Ação em /api/xyz/abc"))
        self.assertTrue(la.eh_leitura({"action": "list"}))


if __name__ == "__main__":
    unittest.main()
