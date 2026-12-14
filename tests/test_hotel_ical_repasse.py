import http.server
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "painel"))

import hotel_canais as hc  # noqa: E402


class _FakeReq:
    def __init__(self, path, headers=None):
        self.path = path
        self.headers = headers or {}
        self.respostas = []

    def enviar(self, status, body, ctype, extra_headers=None):
        self.respostas.append((status, body, ctype, extra_headers or {}))


class TestHotelIcalRepasse(unittest.TestCase):
    def setUp(self):
        with hc._REPASSE_NEG_LOCK:
            hc._REPASSE_NEG.clear()
        self.orig_g = dict(hc._G)
        self.orig_hotel = hc._HOTEL

    def tearDown(self):
        hc._G.clear()
        hc._G.update(self.orig_g)
        hc._HOTEL = self.orig_hotel

    def test_token_inexistente_limitado_sem_bloquear_valido(self):
        chamadas = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                chamadas.append(self.path)
                if self.path.endswith("token_valido_012345678901234567890123.ics"):
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *_args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            hc._G["PAINEL_ACCOUNT_BACKENDS"] = {"contaB": f"http://127.0.0.1:{srv.server_port}"}
            inexistente = "/hotel/ical/token_inexistente_012345678901234567.ics"
            valido = "/hotel/ical/token_valido_012345678901234567890123.ics"

            self.assertIsNone(hc._pedir_em_outra_conta(inexistente))
            self.assertEqual(len(chamadas), 1)
            # Repetição imediata não deve bater na conta B
            self.assertIsNone(hc._pedir_em_outra_conta(inexistente))
            self.assertEqual(len(chamadas), 1)

            # Calendário válido não é bloqueado
            corpo = hc._pedir_em_outra_conta(valido)
            self.assertIn(b"BEGIN:VCALENDAR", corpo)
            self.assertEqual(len(chamadas), 2)

            # Chave no cache negativo é digest, nunca o caminho com token
            with hc._REPASSE_NEG_LOCK:
                chaves = list(hc._REPASSE_NEG.keys())
            self.assertEqual(len(chaves), 1)
            self.assertNotIn("token_inexistente", chaves[0])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_recuperacao_imediata_apos_503_e_expiracao_cache(self):
        chamadas = []
        estado = {"passo": 0}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                chamadas.append(self.path)
                estado["passo"] += 1
                if "recupera" in self.path:
                    if estado["passo"] == 1:
                        self.send_response(503)
                        self.end_headers()
                    else:
                        self.send_response(200)
                        self.end_headers()
                        self.wfile.write(b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *_args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        orig_ttl = hc._REPASSE_NEG_TTL
        try:
            hc._G["PAINEL_ACCOUNT_BACKENDS"] = {"contaB": f"http://127.0.0.1:{srv.server_port}"}
            caminho_rec = "/hotel/ical/recupera_012345678901234567890123456.ics"
            # 1ª chamada: 503 -> não grava no cache negativo
            self.assertIsNone(hc._pedir_em_outra_conta(caminho_rec))
            # 2ª chamada imediata: faz nova conexão e recupera 200
            corpo = hc._pedir_em_outra_conta(caminho_rec)
            self.assertIn(b"BEGIN:VCALENDAR", corpo)
            self.assertEqual(len(chamadas), 2)

            # Expiração do cache negativo após 404
            hc._REPASSE_NEG_TTL = 0.05
            caminho_exp = "/hotel/ical/expira_01234567890123456789012345678.ics"
            self.assertIsNone(hc._pedir_em_outra_conta(caminho_exp))
            self.assertEqual(len(chamadas), 3)
            import time as _t
            _t.sleep(0.08)
            self.assertIsNone(hc._pedir_em_outra_conta(caminho_exp))
            self.assertEqual(len(chamadas), 4)
        finally:
            hc._REPASSE_NEG_TTL = orig_ttl
            srv.shutdown()
            srv.server_close()

    def test_limite_2mb_e_sem_redirect(self):
        chamadas = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                chamadas.append(self.path)
                if "grande" in self.path:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"A" * (hc.MAX_ICAL + 1))
                elif "redir" in self.path:
                    self.send_response(302)
                    self.send_header("Location", "/hotel/ical/outro_0123456789012345678901234567.ics")
                    self.end_headers()
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *_args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            hc._G["PAINEL_ACCOUNT_BACKENDS"] = {"contaB": f"http://127.0.0.1:{srv.server_port}"}
            self.assertIsNone(hc._pedir_em_outra_conta("/hotel/ical/grande_01234567890123456789012345678.ics"))
            self.assertIsNone(hc._pedir_em_outra_conta("/hotel/ical/redir_012345678901234567890123456789.ics"))
            # Não seguiu o Location do 302 (apenas 2 chamadas no total)
            self.assertEqual(len(chamadas), 2)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_sem_laco_e_sem_expor_token_ou_url(self):
        hc._HOTEL = None
        hc._G["PAINEL_ACCOUNT_BACKENDS"] = {"contaB": "http://127.0.0.1:1"}
        token = "token_secreto_01234567890123456789012345"
        req = _FakeReq(f"/hotel/ical/{token}.ics", headers={hc.REPASSE_ICAL: "1"})
        hc._acao_publica(req)
        self.assertEqual(len(req.respostas), 1)
        status, body, _ctype, _hdrs = req.respostas[0]
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")
        self.assertNotIn(token.encode(), body)


if __name__ == "__main__":
    unittest.main()
