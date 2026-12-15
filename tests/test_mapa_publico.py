"""Exercita o leitor e a gestão do link com dois donos e sem serviços externos."""
import http.client
import json
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

PAINEL = Path(__file__).resolve().parents[1] / 'painel'
sys.path.insert(0, str(PAINEL))
from mapas_mentais import MapasMentais, instalar


class PainelDeTeste(BaseHTTPRequestHandler):
    def enviar(self, status, corpo, tipo, extra=None):
        b = corpo.encode()
        self.send_response(status)
        self.send_header('Content-Type', tipo)
        for nome, valor in (extra or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(b)

    def json(self, dados, status=200):
        self.enviar(status, json.dumps(dados), 'application/json')

    def portaria(self, post):
        if self.headers.get('Cookie') != 'exemplo=dono':
            self.json({}, 401)
            return False
        self._ac_quem = {'tipo': 'dono'}
        return True

    def do_GET(self):
        self.json({}, 401)

    do_POST = do_GET

    def log_message(self, *_):
        pass


class TestMapaPublico(unittest.TestCase):
    def setUp(self):
        temporario = tempfile.TemporaryDirectory()
        self.addCleanup(temporario.cleanup)
        raiz = Path(temporario.name)
        for nome in ['mapas_mentais.html', 'mapa_publico.html']:
            shutil.copy(PAINEL / nome, raiz / nome)
        class Handler(PainelDeTeste):
            pass
        with patch.dict('os.environ', MARK_TENANT_SLUG='empresa-exemplo'):
            instalar(Handler, {'AQUI': raiz, 'CONTA_ID': 'principal', 'csp_com_scripts': lambda html: ''})
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.mapas = MapasMentais(raiz / 'mapas_mentais.db')
        mapa = {'titulo':'Plano de lançamento','nos':[
            dict(id='centro',pai=None,x=0,y=0,titulo='Projeto Aurora'),
            dict(id='ramo1',pai='centro',x=270,y=-82,titulo='Planejamento',cor='azul'),
            dict(id='ramo2',pai='centro',x=270,y=82,titulo='Entrega',cor='lilas')]}
        self.alvo = self.mapas.alterar('dono', dict(acao='salvar', mapa=mapa))
        self.outro = self.mapas.alterar('p:2', dict(acao='salvar', mapa=dict(mapa, titulo='Outro privado')))
        self.prefixo = '/mapa-publico/empresa-exemplo/'

    def req(self, metodo, caminho, dados=None, dono=False):
        conexao = http.client.HTTPConnection(*self.http.server_address)
        try:
            conexao.request(metodo, caminho, json.dumps(dados) if dados else None,
                         headers={'Cookie': 'exemplo=dono'} if dono else {})
            r = conexao.getresponse()
            return r.status, r.read().decode(), dict(r.getheaders())
        finally:
            conexao.close()

    def compartilhar(self):
        status, corpo, _ = self.req('POST', '/api/mapas-mentais', dict(acao='compartilhar', **self.alvo), True)
        self.assertEqual(status, 200)
        return json.loads(corpo)['partilha']

    def test_leitura_sem_sessao_e_revogacao(self):
        self.mapas.vincular('dono', self.alvo['id'], 'secundario', 'negocio-interno')
        token = self.compartilhar()
        url = self.prefixo + token
        status, corpo, h = self.req('GET', url)
        self.assertEqual(status, 200)
        for texto in ['Projeto Aurora','Feito com Mark CRM','name="robots" content="noindex"']:
            self.assertIn(texto, corpo)
        for privado in ['negocio-interno','Outro privado','/api/',self.alvo['id'],self.outro['id'],token]:
            self.assertNotIn(privado, corpo)
        self.assertEqual(h['Cache-Control'], 'private, no-store')
        self.assertEqual(h['Referrer-Policy'], 'no-referrer')
        self.assertEqual(h['X-Robots-Tag'], 'noindex')
        armazenado = self.mapas.obter('dono', self.alvo['id'])['partilha']
        self.assertTrue(armazenado.startswith('publico:'))
        self.assertNotIn(token, armazenado)
        novo = self.compartilhar()
        erro = self.req('GET', url)[:2]
        self.assertEqual(erro[0], 404)
        self.assertIn('Este link não está mais disponível', erro[1])
        for invalido in [self.prefixo+armazenado,self.prefixo+'x'*43, '/mapa-publico/outra-conta/'+novo]:
            self.assertEqual(self.req('GET', invalido)[:2], erro)
        self.assertEqual(self.req('GET', self.prefixo+novo)[0], 200)
        self.req('POST','/api/mapas-mentais',dict(acao='revogar',**self.alvo),True)
        self.assertEqual(self.req('GET', self.prefixo+novo)[:2], erro)

    def test_limites_da_rota_e_link_anterior_privado(self):
        token = self.compartilhar()
        for metodo in ['POST','PUT','DELETE']:
            self.assertIn(self.req(metodo, self.prefixo+token, dict(acao='arquivar',**self.alvo))[0], (405,501))
        for caminho in ['/mapas-mentais','/api/mapas-mentais?partilha='+token,'/api/mapas-mentais?id='+self.outro['id']]:
            self.assertEqual(self.req('GET', caminho)[0], 401)
        self.assertEqual(self.req('POST','/api/mapas-mentais',dict(acao='revogar',**self.alvo))[0], 401)
        with self.mapas.db() as db:
            db.execute('UPDATE mapas_links SET token=?', ('a'*32,))
        self.assertEqual(self.req('GET', self.prefixo+'a'*32)[0], 404)
        self.assertEqual(self.mapas.abrir_partilha('a'*32)['titulo'], 'Plano de lançamento')
