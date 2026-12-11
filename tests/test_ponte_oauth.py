"""Ponte central de login (Entrar com Facebook / Google / LinkedIn sem app próprio em cada instalação)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

PAINEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'painel')
sys.path.insert(0, PAINEL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import marketing_oauth as oa  # noqa: E402
import marketing_relatorios as mk  # noqa: E402
from test_marketing_oauth import FakeRede  # noqa: E402

PONTE = 'https://ponte.exemplo.com.br'
INSTALA = 'https://cliente.exemplo.com.br'
SEGREDO = 'segredo-da-ponte-987654321'
APP = {'client_id': 'id-da-ponte-1234', 'client_secret': SEGREDO, 'developer_token': 'dev-token-da-ponte'}


class RedePonte(FakeRede):
    """Plataformas falsas + a ponte central atendendo em PONTE (chama os métodos da ponte direto)."""

    def __init__(self):
        super().__init__()
        self.ponte = None

    def __call__(self, url, **kw):
        if url.startswith(PONTE + oa.PONTE + '/'):
            self.pedidos.append((url, kw))
            nome = url[len(PONTE + oa.PONTE) + 1:]
            try:
                if nome == 'status':
                    return {'success': True, 'provedores': self.ponte.ponte_status()}
                if nome == 'resgatar':
                    return dict(self.ponte.ponte_resgatar(kw['corpo']['codigo'], kw['corpo']['verificador']), success=True)
                if nome == 'renovar':
                    return dict(self.ponte.ponte_renovar(kw['corpo']['provedor'], kw['corpo']['refresh_token']), success=True)
            except ValueError:
                raise mk.ErroPlataforma('O login central recusou o pedido (400).') from None
            raise AssertionError(url)
        return super().__call__(url, **kw)


class PonteBase(unittest.TestCase):
    def setUp(self):
        self.amb = {'MARK_PONTE_OAUTH_URL': PONTE, 'MARK_PONTE_OAUTH': ''}
        p = mock.patch.dict(os.environ, self.amb)
        p.start()
        self.addCleanup(p.stop)
        self.t1, self.t2 = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(self.t1.cleanup)
        self.addCleanup(self.t2.cleanup)
        self.rede = RedePonte()
        # a ponte (painel central) tem os apps; a instalação não tem nenhum
        self.ponte = oa.Oauth(self.t1.name, mk.Marketing(self.t1.name), mk, conta='principal', pedir=self.rede)
        self.mkcli = mk.Marketing(self.t2.name)
        self.cli = oa.Oauth(self.t2.name, self.mkcli, mk, conta='principal', pedir=self.rede)
        self.rede.ponte = self.ponte
        for prov in ('meta', 'google'):
            self.ponte.salvar_app(prov, dict(APP))
        p = mock.patch.object(mk, 'pedir', side_effect=self.rede)
        p.start()
        self.addCleanup(p.stop)
        mk._ponte_cache.clear()

    def desafio(self, verificador='v' * 60):
        return verificador, oa.desafio_de(verificador)

    def fluxo_ate_codigo(self, prov='meta'):
        """Instalação inicia -> ponte inicia -> plataforma volta para a ponte -> ponte devolve o código."""
        url = self.cli.iniciar(prov, 'dono', INSTALA)
        self.assertTrue(url.startswith(PONTE + oa.PONTE_INICIAR + '?'))
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        plataforma = self.ponte.ponte_iniciar(q['provedor'], q['volta'], q['estado'], q['desafio'])
        st_ponte = parse_qs(urlsplit(plataforma).query)['state'][0]
        _, destino = self.ponte.ponte_retorno(st_ponte, 'codigo-da-plataforma', '')
        d = parse_qs(urlsplit(destino).query)
        self.assertEqual(d['state'], [q['estado']])
        return q, destino, d['ponte'][0]


class PonteServidorTest(PonteBase):
    def test_status_sem_segredos(self):
        st = self.ponte.ponte_status()
        self.assertEqual(st, {'meta': True, 'google': True, 'linkedin': False})
        bruto = json.dumps(st)
        for v in APP.values():
            self.assertNotIn(v, bruto)

    def test_iniciar_valida_provedor(self):
        _, des = self.desafio()
        volta = INSTALA + oa.RETORNO
        for prov in ('', 'tiktok', None, 'linkedin'):     # linkedin: sem app na ponte
            with self.assertRaises(ValueError):
                self.ponte.ponte_iniciar(prov, volta, 'principal.' + 'e' * 43, des)

    def test_iniciar_valida_volta(self):
        _, des = self.desafio()
        ruins = ['http://cliente.exemplo.com.br' + oa.RETORNO,          # http fora de localhost
                 INSTALA + '/outra/rota', INSTALA + oa.RETORNO + '?x=1', INSTALA + oa.RETORNO + '#a',
                 'https://usuario:senha@cliente.exemplo.com.br' + oa.RETORNO, 'javascript:alert(1)',
                 '//cliente.exemplo.com.br' + oa.RETORNO, INSTALA + oa.RETORNO + '/', '', None,
                 'https://cliente.exemplo.com.br@outro.exemplo' + oa.RETORNO, 'ftp://cliente.exemplo.com.br' + oa.RETORNO]
        for volta in ruins:
            with self.assertRaises(ValueError, msg=volta):
                self.ponte.ponte_iniciar('meta', volta, 'principal.' + 'e' * 43, des)
        for boa in (INSTALA + oa.RETORNO, 'http://localhost:8780' + oa.RETORNO, 'http://127.0.0.1' + oa.RETORNO):
            self.assertTrue(self.ponte.ponte_iniciar('meta', boa, 'principal.' + 'e' * 43, des).startswith('https://www.facebook.com/'))

    def test_iniciar_valida_estado_e_desafio(self):
        _, des = self.desafio()
        volta = INSTALA + oa.RETORNO
        for estado, desafio in (('', des), ('a<b' * 5, des), ('x' * 300, des), ('principal.' + 'e' * 43, ''),
                                ('principal.' + 'e' * 43, 'curto'), ('principal.' + 'e' * 43, des + '=')):
            with self.assertRaises(ValueError):
                self.ponte.ponte_iniciar('meta', volta, estado, desafio)

    def test_iniciar_usa_retorno_da_propria_ponte(self):
        _, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        q = parse_qs(urlsplit(url).query)
        self.assertEqual(q['redirect_uri'], [PONTE + oa.RETORNO])
        self.assertTrue(q['state'][0].startswith('ponte.'))
        self.assertEqual(q['client_id'], [APP['client_id']])
        self.assertNotIn(SEGREDO, url)
        self.assertNotIn(q['state'][0].split('.', 1)[1].encode(), Path(self.t1.name, 'marketing_oauth.db').read_bytes())

    def test_retorno_devolve_so_codigo_e_resgate_devolve_token(self):
        q, destino, codigo = self.fluxo_ate_codigo()
        self.assertTrue(destino.startswith(INSTALA + oa.RETORNO + '?'))
        self.assertNotIn('meta-longo', destino)
        self.assertNotIn('meta-longo'.encode(), Path(self.t1.name, 'marketing_oauth.db').read_bytes())
        # a troca do código foi feita pela ponte, com o retorno dela
        troca = [u for u, _ in self.rede.pedidos if 'oauth/access_token' in u and 'fb_exchange_token' not in u][0]
        self.assertEqual(parse_qs(urlsplit(troca).query)['redirect_uri'], [PONTE + oa.RETORNO])

    def test_resgate_com_verificador_errado_queima_o_codigo(self):
        v, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        _, destino = self.ponte.ponte_retorno(st, 'cod', '')
        codigo = parse_qs(urlsplit(destino).query)['ponte'][0]
        with self.assertRaises(ValueError):
            self.ponte.ponte_resgatar(codigo, 'w' * 60)
        with self.assertRaises(ValueError):          # uso único, mesmo depois de erro
            self.ponte.ponte_resgatar(codigo, v)

    def test_resgate_certo_uma_vez_so(self):
        v, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        codigo = parse_qs(urlsplit(self.ponte.ponte_retorno(st, 'cod', '')[1]).query)['ponte'][0]
        d = self.ponte.ponte_resgatar(codigo, v)
        self.assertEqual((d['provedor'], d['access_token']), ('meta', 'meta-longo-ABCDEF123456'))
        self.assertNotIn(SEGREDO, json.dumps(d))
        with self.assertRaises(ValueError):
            self.ponte.ponte_resgatar(codigo, v)
        with self.assertRaises(ValueError):          # o state da ponte também é de uso único
            self.ponte.ponte_retorno(st, 'cod', '')

    def test_resgate_vencido(self):
        v, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        codigo = parse_qs(urlsplit(self.ponte.ponte_retorno(st, 'cod', '')[1]).query)['ponte'][0]
        with mock.patch.object(oa.time, 'time', return_value=time.time() + oa.PONTE_VALIDADE_CODIGO + 5):
            with self.assertRaises(ValueError):
                self.ponte.ponte_resgatar(codigo, v)

    def test_pedido_da_ponte_vence_em_10_minutos(self):
        _, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        with mock.patch.object(oa.time, 'time', return_value=time.time() + oa.VALIDADE + 5):
            with self.assertRaises(ValueError):
                self.ponte.ponte_retorno(st, 'cod', '')

    def test_retorno_cancelado_volta_com_erro(self):
        _, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        _, destino = self.ponte.ponte_retorno(st, '', 'access_denied')
        q = parse_qs(urlsplit(destino).query)
        self.assertEqual((q['error'], q['state']), (['access_denied'], ['principal.' + 'e' * 43]))
        self.assertNotIn('ponte', q)

    def test_google_resgate_sem_chave_secreta(self):
        v, des = self.desafio()
        url = self.ponte.ponte_iniciar('google', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        cod = parse_qs(urlsplit(self.ponte.ponte_retorno(st, 'cod', '')[1]).query)['ponte'][0]
        d = self.ponte.ponte_resgatar(cod, v)
        self.assertEqual(d['refresh_token'], 'g-refresh-ZZZZ987654')
        self.assertEqual(d['developer_token'], APP['developer_token'])
        self.assertNotIn(SEGREDO, json.dumps(d))
        self.assertNotIn('client_secret', d)

    def test_renovar(self):
        with self.assertRaises(ValueError) as e:
            self.ponte.ponte_renovar('meta', 'qualquer-refresh-123')
        self.assertIn('Entrar com Facebook', str(e.exception))
        d = self.ponte.ponte_renovar('google', 'g-refresh-ZZZZ987654')
        self.assertEqual(d['access_token'], 'g-acesso')
        pedido = [kw for u, kw in self.rede.pedidos if u == 'https://oauth2.googleapis.com/token'][-1]
        self.assertEqual(pedido['corpo']['client_secret'], SEGREDO)     # só a ponte usa a chave secreta
        for ruim in ('', 'tem espaço no meio', None, 'x' * 5000):
            with self.assertRaises(ValueError):
                self.ponte.ponte_renovar('google', ruim)
        with self.assertRaises(ValueError):          # LinkedIn sem app na ponte
            self.ponte.ponte_renovar('linkedin', 'li-refresh-1234567')
        self.ponte.salvar_app('linkedin', dict(APP))
        d = self.ponte.ponte_renovar('linkedin', 'li-refresh-1234567')
        self.assertEqual(d['access_token'], 'li-token-QQQQ654321')
        self.assertGreater(int(d['expira']), time.time())


class PonteClienteTest(PonteBase):
    def test_sem_app_proprio_usa_a_ponte(self):
        url = self.cli.iniciar('meta', 'dono', INSTALA)
        q = parse_qs(urlsplit(url).query)
        self.assertEqual(q['volta'], [INSTALA + oa.RETORNO])
        self.assertTrue(q['estado'][0].startswith('principal.'))
        self.assertTrue(oa.FORMATO_DESAFIO.fullmatch(q['desafio'][0]))
        self.assertNotIn('verificador', url)
        prov = self.cli.apps(INSTALA)
        self.assertEqual((prov['meta']['ponte'], prov['google']['ponte'], prov['linkedin']['ponte']), (True, True, False))
        self.assertFalse(prov['meta']['configurado'])

    def test_com_app_proprio_usa_o_login_direto(self):
        self.cli.salvar_app('meta', {'client_id': 'id-proprio-1234', 'client_secret': 'segredo-proprio-1234'})
        url = self.cli.iniciar('meta', 'dono', INSTALA)
        self.assertTrue(url.startswith('https://www.facebook.com/'))
        self.assertEqual(parse_qs(urlsplit(url).query)['redirect_uri'], [INSTALA + oa.RETORNO])
        self.assertFalse(self.cli.apps(INSTALA)['meta']['ponte'])

    def test_sem_ponte_e_sem_app_nao_inicia(self):
        with self.assertRaises(ValueError):          # a ponte não atende LinkedIn
            self.cli.iniciar('linkedin', 'dono', INSTALA)
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH_URL': ''}):
            self.cli._ponte_cache = None
            with self.assertRaises(ValueError):
                self.cli.iniciar('meta', 'dono', INSTALA)
            self.assertFalse(self.cli.apps(INSTALA)['meta']['ponte'])

    def test_nunca_chama_a_si_mesma(self):
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH': '1'}):     # esta instalação é a ponte
            self.assertEqual(self.cli.ponte_cliente(INSTALA), '')
        self.assertEqual(self.cli.ponte_cliente(PONTE), '')              # mesmo site da ponte
        self.assertEqual(self.cli.ponte_cliente(INSTALA), PONTE)
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH_URL': 'http://ponte.exemplo.com.br'}):
            self.assertEqual(self.cli.ponte_cliente(INSTALA), '')        # ponte sem https é ignorada

    def test_fluxo_completo_meta(self):
        q, _, codigo = self.fluxo_ate_codigo('meta')
        con = self.cli.concluir(q['estado'], '', 'dono', ponte=codigo)
        self.assertEqual(con['status'], 'ok')
        self.assertEqual(con['nome'], 'Meta Ads · Dr. Teste')
        self.assertEqual(con['publico']['origem'], 'ponte')
        _, cred = self.mkcli.credenciais(con['id'])
        self.assertEqual(cred['token'], 'meta-longo-ABCDEF123456')
        self.assertGreater(int(cred['expira']), time.time())
        # o resgate foi de servidor para servidor, com o verificador no corpo (nunca na URL)
        url, kw = [p for p in self.rede.pedidos if p[0].endswith(oa.PONTE_RESGATAR)][0]
        self.assertEqual(url, PONTE + oa.PONTE_RESGATAR)
        self.assertEqual(oa.desafio_de(kw['corpo']['verificador']), q['desafio'])
        for u, _ in self.rede.pedidos:
            self.assertNotIn(kw['corpo']['verificador'], u)
        # state da instalação: uso único
        with self.assertRaises(ValueError):
            self.cli.concluir(q['estado'], '', 'dono', ponte=codigo)

    def test_fluxo_completo_google_renova_pela_ponte(self):
        q, _, codigo = self.fluxo_ate_codigo('google')
        con = self.cli.concluir(q['estado'], '', 'dono', ponte=codigo)
        self.assertEqual(con['status'], 'ok', con['erro'])
        _, cred = self.mkcli.credenciais(con['id'])
        self.assertNotIn('client_secret', cred)
        self.assertEqual((cred['origem'], cred['refresh_token']), ('ponte', 'g-refresh-ZZZZ987654'))
        renovou = [kw for u, kw in self.rede.pedidos if u == PONTE + oa.PONTE_RENOVAR]
        self.assertEqual(renovou[0]['corpo'], {'provedor': 'google', 'refresh_token': 'g-refresh-ZZZZ987654'})
        # o acesso renovado fica guardado na memória por um tempo
        n = len(renovou)
        mk.google_cab(cred)
        self.assertEqual(len([1 for u, _ in self.rede.pedidos if u == PONTE + oa.PONTE_RENOVAR]), n)

    def test_concluir_pela_ponte_exige_codigo_e_verificador_certo(self):
        q, _, codigo = self.fluxo_ate_codigo('meta')
        with self.assertRaises(ValueError):          # sem o código da ponte
            self.cli.concluir(q['estado'], 'codigo-da-plataforma', 'dono')
        q, _, codigo = self.fluxo_ate_codigo('meta')
        # código de outra instalação (outro verificador) é recusado pela ponte
        v, des = self.desafio()
        url = self.ponte.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
        st = parse_qs(urlsplit(url).query)['state'][0]
        alheio = parse_qs(urlsplit(self.ponte.ponte_retorno(st, 'cod', '')[1]).query)['ponte'][0]
        with self.assertRaises(mk.ErroPlataforma):
            self.cli.concluir(q['estado'], '', 'dono', ponte=alheio)
        self.assertEqual(self.mkcli.conexoes(), [])

    def test_linkedin_vencido_renova_pela_ponte(self):
        cred = {'token': 'li-velho-123456789', 'refresh_token': 'li-refresh-1234567', 'expira': str(int(time.time()) - 10),
                'origem': 'ponte'}
        self.ponte.salvar_app('linkedin', dict(APP))
        cab = mk.linkedin_cab(cred)
        self.assertEqual(cab['Authorization'], 'Bearer li-token-QQQQ654321')
        cred['expira'] = str(int(time.time()) + 86400)
        self.assertEqual(mk.linkedin_cab(cred)['Authorization'], 'Bearer li-velho-123456789')


class FakeHandler:
    def do_GET(self):
        pass

    def do_POST(self):
        pass


class PonteRotasTest(PonteBase):
    def setUp(self):
        super().setUp()
        self.reg = []
        g = {'AQUI': self.t1.name, 'CONTA_ID': 'principal', 'ACCOUNT_IDS': ('principal',), '_mkrel_mod': mk,
             '_marketing_relatorios': mk.Marketing(self.t1.name), 'registrar': lambda *a, **k: self.reg.append((a, k)),
             'csp_com_scripts': lambda html: "default-src 'none'",
             '_acessos_mod': mock.Mock(nivel=lambda quem, area: quem.get('nivel', 0))}
        self.base = oa.instalar(FakeHandler, g)
        self.base.pedir = self.rede
        self.rede.ponte = self.base
        for prov in ('meta', 'google'):
            self.base.salvar_app(prov, dict(APP))

    def req(self, metodo, caminho, corpo=None, ip='203.0.113.5', encaminhado=None):
        r = mock.Mock()
        r.path = caminho
        dados = json.dumps(corpo).encode() if corpo is not None else b''
        r.headers = {'Content-Length': str(len(dados))}
        if encaminhado:
            r.headers['X-Forwarded-Host'] = encaminhado
        r.rfile.read = lambda n: dados
        r.client_address = (ip, 5000)
        r.portaria = mock.Mock(side_effect=AssertionError('rota da ponte não pede login'))
        resp = {}
        r.json = lambda d, c=200, extra=None: resp.update(d=d, c=c)
        r.enviar = lambda c, corpo, tipo, cab=None: resp.update(c=c, html=corpo, cab=cab or {})
        (FakeHandler.do_POST if metodo == 'POST' else FakeHandler.do_GET)(r)
        return resp

    def test_desligada_sem_a_variavel(self):
        self.assertEqual(self.req('GET', oa.PONTE_STATUS)['c'], 404)
        self.assertEqual(self.req('POST', oa.PONTE_RESGATAR, {'codigo': 'x'})['c'], 404)

    def test_fluxo_http(self):
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH': '1'}):
            r = self.req('GET', oa.PONTE_STATUS)
            self.assertEqual((r['c'], r['d']['provedores']), (200, {'meta': True, 'google': True, 'linkedin': False}))
            self.assertNotIn(SEGREDO, json.dumps(r['d']))
            v, des = self.desafio()
            from urllib.parse import urlencode
            qs = urlencode({'provedor': 'meta', 'volta': INSTALA + oa.RETORNO, 'estado': 'principal.' + 'e' * 43, 'desafio': des})
            r = self.req('GET', oa.PONTE_INICIAR + '?' + qs)
            self.assertEqual(r['c'], 302)
            st = parse_qs(urlsplit(r['cab']['Location']).query)['state'][0]
            r = self.req('GET', oa.RETORNO + '?code=abc&state=' + st)
            self.assertEqual(r['c'], 302)
            destino = r['cab']['Location']
            self.assertTrue(destino.startswith(INSTALA + oa.RETORNO + '?'))
            codigo = parse_qs(urlsplit(destino).query)['ponte'][0]
            r = self.req('POST', oa.PONTE_RESGATAR, {'codigo': codigo, 'verificador': 'z' * 60})
            self.assertEqual(r['c'], 400)
            self.assertEqual(r['d']['erro'], oa.MSG_PONTE_CODIGO)
            # volta de iniciar inválida: página de erro, sem redirecionar
            r = self.req('GET', oa.PONTE_INICIAR + '?' + qs.replace('cliente.exemplo.com.br', 'x.exemplo.com.br%2Foutra'))
            self.assertEqual(r['c'], 400)
            r = self.req('POST', oa.PONTE_RENOVAR, {'provedor': 'google', 'refresh_token': 'g-refresh-ZZZZ987654'})
            self.assertEqual((r['c'], r['d']['access_token']), (200, 'g-acesso'))
        # nada de token nos registros
        self.assertNotIn('g-acesso', json.dumps(self.reg, default=str))
        self.assertNotIn(codigo, json.dumps(self.reg, default=str))

    def test_fluxo_http_resgate_certo(self):
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH': '1'}):
            v, des = self.desafio()
            url = self.base.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
            st = parse_qs(urlsplit(url).query)['state'][0]
            r = self.req('GET', oa.RETORNO + '?error=access_denied&state=' + st)
            self.assertEqual(r['c'], 302)
            self.assertIn('error=access_denied', r['cab']['Location'])
            url = self.base.ponte_iniciar('meta', INSTALA + oa.RETORNO, 'principal.' + 'e' * 43, des)
            st = parse_qs(urlsplit(url).query)['state'][0]
            codigo = parse_qs(urlsplit(self.req('GET', oa.RETORNO + '?code=abc&state=' + st)['cab']['Location']).query)['ponte'][0]
            r = self.req('POST', oa.PONTE_RESGATAR, {'codigo': codigo, 'verificador': v})
            self.assertEqual((r['c'], r['d']['access_token']), (200, 'meta-longo-ABCDEF123456'))
            self.assertEqual(self.req('POST', oa.PONTE_RESGATAR, {'codigo': codigo, 'verificador': v})['c'], 400)

    def test_instalacao_recebe_codigo_e_leva_ao_painel(self):
        st = self.base.iniciar('meta', 'dono', INSTALA)   # app próprio cadastrado aqui: fluxo direto
        st = parse_qs(urlsplit(st).query)['state'][0]
        r = self.req('GET', oa.RETORNO + '?ponte=' + 'c' * 43 + '&state=' + st)
        self.assertEqual(r['c'], 200)
        self.assertIn('location.replace("/#mkoauth=', r['html'])
        self.assertIn('ponte=' + 'c' * 43, r['html'])
        r = self.req('GET', oa.RETORNO + '?ponte=%3Cx%3E&state=' + st)
        self.assertEqual(r['c'], 400)

    def test_retorno_da_sessao_oficial_abre_o_painel(self):
        url = self.base.iniciar('meta', 'dono', 'https://crm.markcloud.com.br')
        estado = parse_qs(urlsplit(url).query)['state'][0]
        for parametros in ('ponte=' + 'c' * 43, 'code=ficticio', 'error=access_denied'):
            with self.subTest(parametros=parametros):
                r = self.req('GET', oa.RETORNO + '?' + parametros + '&state=' + estado,
                             encaminhado='crm.markcloud.com.br')
                self.assertEqual(r['c'], 200)
                self.assertIn('location.replace("/app/#mkoauth=', r['html'])
                self.assertIn('href="/app/"', r['html'])

    def test_freio_por_ip(self):
        with mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH': '1'}):
            maximo = oa.PONTE_FREIO['status'][0]
            for _ in range(maximo):
                self.assertEqual(self.req('GET', oa.PONTE_STATUS)['c'], 200)
            self.assertEqual(self.req('GET', oa.PONTE_STATUS)['c'], 429)
            self.assertEqual(self.req('GET', oa.PONTE_STATUS, ip='203.0.113.9')['c'], 200)


if __name__ == '__main__':
    unittest.main()
