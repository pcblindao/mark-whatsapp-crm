import hashlib
import hmac
import io
import json
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlparse

from tests.test_responsavel import carregar

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import integracoes
import modulos
import webhooks_fila as fila


class Interrupcao(BaseException):
    """Simula a saída do processo sem executar o tratamento de erros."""


class FilasTest(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(fila, ENTRADA_DB=self.pasta / "entrada.db", SAIDA_DB=self.pasta / "saida.db"))
        self.enterContext(patch.object(integracoes, "DB", fila.SAIDA_DB))
        self.tempo = 1000
        self.enterContext(patch.object(fila.time, "time", side_effect=lambda: self.tempo))

    def colocar(self, evento="", corpo=None):
        return fila.receber("origem", evento, ["fluxo"], corpo or {}, 20, 120)

    def dados_saida(self):
        with integracoes._db() as c:
            trabalho = dict(c.execute("SELECT * FROM webhook_fila").fetchone())
            tentativas = [dict(r) for r in c.execute("SELECT * FROM webhook_tentativas ORDER BY number")]
        return trabalho, tentativas

    def cadastro(self, evento="crm.updated"):
        with integracoes._db() as c:
            c.execute("INSERT INTO webhooks(id,label,url,events,created) VALUES(?,?,?,?,?)",
                      ("destino", "Integração de teste", "https://example.invalid", json.dumps([evento]), self.tempo))

    def gerenciador(self, dono=True):
        return SimpleNamespace(path="/api/integrations", _integration_authorized=True,
                               _integration_manager={"id": 42}, _integration_full_admin=dono,
                               json=lambda corpo, estado=200: (estado, corpo))

    def test_gancho_so_responde_sucesso_apos_gravar(self):
        codigo = "a" * 32
        g = carregar({"_fx_gancho", "fx_gancho_receber"}, {
            "modulos_comerciais": modulos, "AQUI": self.pasta,
            "urlparse": urlparse, "json": json, "re": re, "hmac": hmac, "sqlite3": sqlite3, "_webhooks_fila": fila,
            "FX_GANCHO_MIN": 20, "FX_GANCHO_MIN_TOTAL": 120, "_fx_evento": threading.Event(), "registrar": Mock(),
            "_fx_dados": lambda: {"fluxos": [{"id": "f1", "ativo": True,
                                              "gatilhos": [{"tipo": "webhook", "token": codigo}]}]}})

        def chamar():
            req = SimpleNamespace(path="/gancho/" + codigo, headers={"Content-Length": "2", "Idempotency-Key": "pedido-1"},
                                  rfile=io.BytesIO(b"{}"), json=lambda corpo, estado: (estado, corpo))
            return g["_fx_gancho"](req)

        with patch.object(modulos, "contratados", return_value={"crm"}), patch.object(fila, "receber") as receber:
            self.assertEqual(chamar()[0], 404)
            receber.assert_not_called()
        with patch.object(fila, "receber", side_effect=sqlite3.OperationalError):
            self.assertEqual(chamar()[0], 503)
            self.assertFalse(g["_fx_evento"].is_set())
        self.assertEqual(chamar(), (200, {"success": True, "ok": "recebido"}))
        self.assertEqual(chamar()[0], 200)
        with fila.entrada() as c:
            linha, = c.execute("SELECT * FROM ganchos").fetchall()
            self.assertEqual(json.loads(linha["trabalho"]), {"alvos": ["f1"], "corpo": {}})
            self.assertNotIn(codigo, " ".join(str(v) for v in linha))

    def test_duplicatas_concorrentes_e_corpos_com_chaves_distintas(self):
        with ThreadPoolExecutor(5) as pool:
            self.assertTrue(all(pool.map(self.colocar, ["a"] * 12)))
        self.colocar("b")
        self.colocar(corpo={"a": 1, "b": 2})
        self.colocar(corpo={"b": 2, "a": 1})
        executar = Mock()
        fila.processar_ganchos(executar, Mock())
        self.assertEqual(executar.call_count, 3)
        self.tempo += fila.JANELA_SEM_CHAVE + 1
        self.colocar("a")
        self.colocar(corpo={"b": 2, "a": 1})
        fila.processar_ganchos(executar, Mock())
        self.assertEqual(executar.call_count, 4)

    def test_reinicio_mantem_trabalho_e_nao_repete_acao_interrompida(self):
        chave = "a" * 32
        fluxo = {"id": "fluxo", "ativo": True, "gatilhos": [{"tipo": "webhook", "token": chave}]}
        nos = {i: {"tipo": "acao", "acao": {"tipo": i}} for i in ("primeira", "segunda", "terceira")}
        lig = {("inicio", ""): "primeira", ("primeira", ""): "segunda", ("segunda", ""): "terceira"}
        hist, acoes = Mock(), Mock(side_effect=[(True, "feito"), Interrupcao(), (True, "feito")])
        g = carregar({"_fx_varrer_ganchos", "_fx_executar_gancho", "_fx_rodar", "_fx_exec", "_fx_acao_segura", "_fx_resultado"}, {
            "_webhooks_fila": fila, "_fx_dados": lambda: {"fluxos": [fluxo]}, "_fx_gancho_ctx": dict,
            "_fx_gravar_estado": Mock(), "registrar": Mock(), "time": fila.time, "_fx_st": {}, "_fx_sujo": {},
            "_fx_ctx_ficha": Mock(), "_fx_mapa": lambda _: (nos, lig), "FX_MAX_PASSOS": 60, "FX_LIM_HORA_FLUXO": 20,
            "_fx_rodadas": {}, "_fx_acao": acoes, "_fx_registrar_exec": hist, "_fx_lock": threading.RLock(),
            "FX_ACOES": {}, "ErroEnvio": ValueError})
        fila.receber(fila.origem_gancho(chave), "evento", [fluxo["id"]], {}, 20, 120)
        with self.assertRaises(Interrupcao):
            g["_fx_varrer_ganchos"]()
        g["_fx_st"] = {}
        g["_fx_rodadas"] = {}
        self.tempo += 70
        self.assertEqual(fila.filas_idade(), {"automacoes": 70, "integracoes": 0})
        g["_fx_varrer_ganchos"]()
        g["_fx_varrer_ganchos"]()
        self.assertEqual([x.args[1]["tipo"] for x in acoes.call_args_list], ["primeira", "segunda", "terceira"])
        hist.assert_called_once()
        self.assertEqual(hist.call_args.args[2], "parcial")
        self.assertEqual(hist.call_args.args[3][1]["detalhe"], "interrompido: efeito a confirmar")
        self.assertEqual(fila.filas_idade()["automacoes"], 0)

    def test_saida_tem_retentativas_falha_definitiva_e_reenvio_autorizado(self):
        self.cadastro()
        self.assertTrue(integracoes.emit("crm.updated", {"id": 7}))
        dono, gestor = self.gerenciador(), self.gerenciador(False)
        self.enterContext(patch.object(integracoes, "_g", {"_pa_autorizado": lambda _: True}))
        enviar = self.enterContext(patch.object(integracoes, "_post_webhook", return_value=(503, "Falhou")))
        for atraso in (*integracoes._retry_delays, None):
            self.assertTrue(integracoes.processar_webhook())
            self.assertFalse(integracoes.processar_webhook())
            if atraso:
                self.tempo += atraso - 1
                self.assertFalse(integracoes.processar_webhook())
                self.tempo += 1
        job, tentativas = self.dados_saida()
        self.assertEqual(job["state"], "failed")
        self.assertEqual([t["status"] for t in tentativas], [503] * 6)
        listar = lambda h: integracoes.manage(h, "GET", h.path)[1]["falhas"]
        falha, = listar(dono)
        self.assertEqual(falha["id"], job["id"])
        self.assertEqual(listar(gestor), [])
        dados = {"action": "retry_webhook", "id": job["id"]}
        self.assertEqual(integracoes.manage(gestor, "POST", gestor.path, dados)[0], 403)
        self.assertEqual(integracoes.manage(dono, "POST", dono.path, dados)[0], 200)
        self.assertEqual(integracoes.manage(dono, "POST", dono.path, dados)[0], 409)
        self.assertEqual(listar(dono), [])
        enviar.return_value = 204, "Entregue"
        self.assertTrue(integracoes.processar_webhook())
        novo, tentativas = self.dados_saida()
        self.assertEqual((novo["state"], novo["cycle_attempts"], novo["body"]), ("delivered", 1, ""))
        self.assertEqual([t["status"] for t in tentativas], [503] * 6 + [204])
        self.assertEqual([chamada.args for chamada in enviar.call_args_list], [enviar.call_args.args] * 7)

    def test_saida_recupera_tentativa_interrompida_com_mesmo_identificador(self):
        self.cadastro("conversas.sent")
        integracoes.emit("conversas.sent", {"jid": "conteúdo omitido"})
        with patch.object(integracoes, "_post_webhook", side_effect=Interrupcao):
            with self.assertRaises(Interrupcao):
                integracoes.processar_webhook()
        job, tentativas = self.dados_saida()
        self.assertIsNone(tentativas[0]["status"])
        self.assertEqual(job["state"], "sending")
        self.tempo += integracoes._delivery_lease - 1
        self.assertEqual(fila.filas_idade()["integracoes"], integracoes._delivery_lease - 1)
        self.assertFalse(integracoes.processar_webhook())
        self.tempo += 1
        with patch.object(integracoes, "_post_webhook", return_value=(200, "Entregue")) as enviar:
            self.assertTrue(integracoes.processar_webhook())
        self.assertEqual(enviar.call_args.args[3], job["event_id"])
        self.assertEqual(json.loads(enviar.call_args.args[2])["data"], {})
        novo, tentativas = self.dados_saida()
        self.assertEqual(novo["state"], "delivered")
        self.assertEqual([t["status"] for t in tentativas], [0, 200])
        self.assertEqual(fila.filas_idade()["integracoes"], 0)

    def test_saida_assina_corpo_e_repete_id_no_cabecalho(self):
        conexao = Mock()
        conexao.getresponse.return_value.status = 204
        url = urlparse("https://example.invalid/gancho")
        dados = b'{"id":"evento","data":{}}'
        with patch.object(integracoes, "_PinnedHTTPS", return_value=conexao), \
             patch.object(integracoes, "_validate_webhook_url", return_value=(url, ["ip-ficticio"])), \
             patch.object(integracoes, "_derive_hook_secret", return_value=b"chave-ficticia"):
            integracoes._post_webhook({"id": "teste", "url": url.geturl()}, "crm.updated", dados, "evento")
        metodo, caminho, corpo, cab = conexao.request.call_args.args
        self.assertEqual((metodo, caminho, corpo), ("POST", "/gancho", dados))
        self.assertEqual(cab["X-Webhook-Event-Id"], "evento")
        self.assertEqual(cab["X-Webhook-Signature"], "sha256=" + hmac.new(b"chave-ficticia", dados, hashlib.sha256).hexdigest())


if __name__ == "__main__":
    unittest.main()
