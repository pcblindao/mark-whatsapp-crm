import io
import socketserver
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

with patch.object(socketserver, 'UnixStreamServer', getattr(socketserver, 'UnixStreamServer', socketserver.TCPServer), create=True):
    from servico import Handler


class TestEntradaMapa(unittest.TestCase):
    def setUp(self):
        self.token = 'x' * 43
        self.rota = '/mapa-publico/loja-teste/' + self.token
        self.conta = dict(ip='192.0.2.1', host='loja-teste.example.invalid', teste=False)
        self.h = Handler.__new__(Handler)
        self.h.path = '/interno/leitor-mapa'
        self.h.headers = {'X-MarkCloud-Leitura': self.rota, 'Cookie': 'exemplo=teste',
                          'X-WhatsApp-Account-ID': 'outro', 'Authorization': 'valor-de-teste'}
        self.h.server = SimpleNamespace(controle=Mock())
        self.h.server.controle.indice.return_value = {'loja-teste': self.conta}
        self.h.send_response, self.h.send_header, self.h.end_headers = Mock(), Mock(), Mock()
        self.h.wfile = io.BytesIO()

    @patch('servico.http.client.HTTPConnection')
    def test_rota_fixa_sem_sessao_nem_cabecalhos_do_visitante(self, http):
        conn = http.return_value
        resposta = conn.getresponse.return_value
        resposta.status = 200
        resposta.getheader.side_effect = {'Content-Type':'text/html; charset=utf-8', 'X-Robots-Tag':'noindex',
                                         'Content-Security-Policy':"default-src 'none'"}.get
        resposta.read.return_value = b'<html>Exemplo</html>'
        self.h.do_GET()
        http.assert_called_once_with('192.0.2.1', 8780, timeout=8)
        conn.request.assert_called_once_with('GET', self.rota, headers={'Host': self.conta['host']})
        self.h.send_response.assert_called_once_with(200)
        self.h.server.controle.sessao.assert_not_called()
        self.assertEqual(self.h.wfile.getvalue(), resposta.read.return_value)

    @patch('servico.http.client.HTTPConnection')
    def test_indisponivel_nao_distingue_empresa_suspensa_inexistente_e_codigo_errado(self, http):
        http.return_value.getresponse.return_value.status = 404
        self.h.do_GET()
        erro = self.h.wfile.getvalue()
        self.assertIn('Este link não está mais disponível'.encode(), erro)
        http.reset_mock()
        self.h.server.controle.indice.return_value['suspensa'] = {'bloqueado':True}
        for rota in [self.rota.replace('loja-teste','sem-conta'), self.rota.replace('loja-teste','suspensa'),
                     self.rota+'?account_id=outro','/api/mapas-mentais','/app/']:
            self.h.headers['X-MarkCloud-Leitura'] = rota
            self.h.wfile = io.BytesIO()
            self.h.do_GET()
            self.h.send_response.assert_called_with(404)
            self.assertEqual(self.h.wfile.getvalue(), erro)
        http.assert_not_called()
