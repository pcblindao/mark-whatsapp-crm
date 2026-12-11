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

import acessos  # noqa: E402
import marketing_oauth as oa  # noqa: E402
import marketing_relatorios as mk  # noqa: E402

REDIRECT = 'https://painel.exemplo.com.br'
SEGREDO = 'segredo-do-app-123456789'


class FakeRede:
    """Troca a camada HTTP: guarda os pedidos e responde como Meta, Google e LinkedIn."""

    def __init__(self, google_sem_refresh=False):
        self.pedidos = []
        self.google_sem_refresh = google_sem_refresh

    def __call__(self, url, **kw):
        self.pedidos.append((url, kw))
        if 'graph.facebook.com' in url and 'oauth/access_token' in url:
            q = parse_qs(urlsplit(url).query)
            if q.get('grant_type') == ['fb_exchange_token']:
                return {'access_token': 'meta-longo-ABCDEF123456', 'expires_in': 5183944}
            return {'access_token': 'meta-curto-xyz'}
        if '/me/adaccounts' in url:
            return {'data': [{'id': 'act_9', 'name': 'Conta Exemplo', 'currency': 'BRL', 'account_status': 1}]}
        if url.endswith('fields=name'):
            return {'name': 'Dr. Teste'}
        if url == 'https://oauth2.googleapis.com/token':
            if kw['corpo']['grant_type'] == 'refresh_token':
                return {'access_token': 'g-acesso'}
            r = {'access_token': 'g-acesso'}
            if not self.google_sem_refresh:
                r['refresh_token'] = 'g-refresh-ZZZZ987654'
            return r
        if 'listAccessibleCustomers' in url:
            return {'resourceNames': []}
        if url == 'https://www.linkedin.com/oauth/v2/accessToken':
            return {'access_token': 'li-token-QQQQ654321', 'expires_in': 5184000, 'refresh_token': 'li-refresh-1234567'}
        if 'adAccounts' in url:
            return {'elements': []}
        raise AssertionError(url)


class MarketingOauthTest(unittest.TestCase):
    def setUp(self):
        amb = mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH_URL': '', 'MARK_PONTE_OAUTH': ''})   # sem ponte central aqui
        amb.start()
        self.addCleanup(amb.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.rede = FakeRede()
        self.mkbase = mk.Marketing(self.tmp.name)
        self.oa = oa.Oauth(self.tmp.name, self.mkbase, mk, conta='principal', pedir=self.rede)
        self.p = mock.patch.object(mk, 'pedir', side_effect=self.rede)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def cadastrar(self, prov='meta'):
        v = {'client_id': 'id-do-app-1234', 'client_secret': SEGREDO, 'developer_token': 'dev-token-abcdef'}
        self.oa.salvar_app(prov, v)

    def iniciar(self, prov='meta', autor='dono', conexao_id=''):
        url = self.oa.iniciar(prov, autor, REDIRECT, conexao_id)
        return url, parse_qs(urlsplit(url).query)['state'][0]

    # ---- state
    def test_state_uso_unico(self):
        self.cadastrar()
        _, st = self.iniciar()
        con = self.oa.concluir(st, 'codigo-1', 'dono')
        self.assertEqual(con['status'], 'ok')
        with self.assertRaises(ValueError):
            self.oa.concluir(st, 'codigo-1', 'dono')

    def test_state_vence_em_10_minutos(self):
        self.cadastrar()
        _, st = self.iniciar()
        com_atraso = time.time() + oa.VALIDADE + 5
        with mock.patch.object(oa.time, 'time', return_value=com_atraso):
            self.assertFalse(self.oa.estado_valido(st))
            with self.assertRaises(ValueError):
                self.oa.concluir(st, 'codigo', 'dono')

    def test_state_errado_ou_malformado_recusado(self):
        self.cadastrar()
        self.iniciar()
        for ruim in ['', 'abc', 'principal.' + 'a' * 43, None, 'principal.<script>' + 'a' * 40, 123]:
            with self.assertRaises(ValueError):
                self.oa.concluir(ruim, 'codigo', 'dono')
        self.assertEqual([p for p in self.rede.pedidos if 'oauth' in p[0]], [])

    def test_state_de_outra_pessoa_recusado_e_queimado(self):
        self.cadastrar()
        _, st = self.iniciar(autor='p:1')
        with self.assertRaises(ValueError):
            self.oa.concluir(st, 'codigo', 'p:2')
        with self.assertRaises(ValueError):
            self.oa.concluir(st, 'codigo', 'p:1')

    def test_state_guardado_so_como_hash(self):
        self.cadastrar()
        _, st = self.iniciar()
        self.assertTrue(st.startswith('principal.'))
        self.assertNotIn(st.encode(), Path(self.tmp.name, 'marketing_oauth.db').read_bytes())

    def test_sem_app_cadastrado_nao_inicia(self):
        with self.assertRaises(ValueError):
            self.iniciar('meta')

    # ---- urls de autorização
    def test_urls_e_escopos(self):
        self.cadastrar('meta'); self.cadastrar('google'); self.cadastrar('linkedin')
        u, _ = self.iniciar('meta')
        self.assertTrue(u.startswith('https://www.facebook.com/'))
        q = parse_qs(urlsplit(u).query)
        self.assertEqual(q['scope'], ['ads_read,ads_management,business_management'])
        self.assertEqual(q['redirect_uri'], [REDIRECT + '/marketing/oauth/retorno'])
        q = parse_qs(urlsplit(self.iniciar('google')[0]).query)
        self.assertEqual(q['scope'], ['https://www.googleapis.com/auth/adwords'])
        self.assertEqual((q['access_type'], q['prompt']), (['offline'], ['consent']))
        q = parse_qs(urlsplit(self.iniciar('linkedin')[0]).query)
        self.assertEqual(q['scope'], ['r_ads r_ads_reporting'])

    def test_origem_invalida_cai_no_padrao(self):
        self.assertEqual(oa.origem_valida('javascript:alert(1)'), oa.ORIGEM_PADRAO)
        self.assertEqual(oa.origem_valida('https://x.exemplo.com/'), 'https://x.exemplo.com')

    # ---- troca do código
    def test_meta_troca_longa_e_extras(self):
        self.cadastrar()
        _, st = self.iniciar()
        con = self.oa.concluir(st, 'cod', 'dono')
        self.assertEqual(con['nome'], 'Meta Ads · Dr. Teste')
        _, cred = self.mkbase.credenciais(con['id'])
        self.assertEqual(cred['token'], 'meta-longo-ABCDEF123456')
        self.assertEqual(cred['origem'], 'oauth')
        self.assertGreater(int(cred['expira']), time.time())
        self.assertEqual(con['publico']['origem'], 'oauth')
        self.assertNotIn('meta-longo', json.dumps(con))

    def test_google_guarda_refresh_token(self):
        self.cadastrar('google')
        _, st = self.iniciar('google')
        con = self.oa.concluir(st, 'cod', 'dono')
        _, cred = self.mkbase.credenciais(con['id'])
        self.assertEqual(cred['refresh_token'], 'g-refresh-ZZZZ987654')
        self.assertEqual(cred['developer_token'], 'dev-token-abcdef')
        self.assertEqual(con['publico']['refresh_token'], '••••7654')

    def test_google_sem_refresh_token_da_erro_amigavel(self):
        self.rede.google_sem_refresh = True
        self.cadastrar('google')
        _, st = self.iniciar('google')
        with self.assertRaises(mk.ErroPlataforma) as e:
            self.oa.concluir(st, 'cod', 'dono')
        self.assertIn('Entrar com Google', str(e.exception))
        self.assertEqual(self.mkbase.conexoes(), [])

    def test_linkedin_guarda_extras(self):
        self.cadastrar('linkedin')
        _, st = self.iniciar('linkedin')
        con = self.oa.concluir(st, 'cod', 'dono')
        _, cred = self.mkbase.credenciais(con['id'])
        self.assertEqual((cred['token'], cred['refresh_token']), ('li-token-QQQQ654321', 'li-refresh-1234567'))
        self.assertIn('expira', cred)

    def test_reconectar_mantem_a_mesma_conexao_e_nome(self):
        self.cadastrar()
        _, st = self.iniciar()
        c1 = self.oa.concluir(st, 'cod', 'dono')
        self.mkbase.salvar_conexao({'id': c1['id'], 'plataforma': 'meta', 'nome': 'Nome da agência', 'credenciais': {}})
        _, st = self.iniciar(conexao_id=c1['id'])
        c2 = self.oa.concluir(st, 'cod', 'dono')
        self.assertEqual(c2['id'], c1['id'])
        self.assertEqual(c2['nome'], 'Nome da agência')
        self.assertEqual(len(self.mkbase.conexoes()), 1)

    # ---- segredos
    def test_segredos_criptografados_e_mascarados(self):
        self.cadastrar()
        bruto = Path(self.tmp.name, 'marketing_oauth.db').read_bytes()
        self.assertNotIn(SEGREDO.encode(), bruto)
        self.assertNotIn(b'id-do-app-1234', bruto)
        saida = json.dumps(self.oa.apps(), ensure_ascii=False)
        self.assertNotIn(SEGREDO, saida)
        self.assertIn('••••6789', saida)
        self.assertTrue(self.oa.apps()['meta']['configurado'])
        self.assertFalse(self.oa.apps()['google']['configurado'])

    def test_em_branco_ao_editar_mantem_o_valor(self):
        self.cadastrar()
        self.oa.salvar_app('meta', {'client_id': '', 'client_secret': ''})
        self.assertEqual(self.oa._app('meta')['client_secret'], SEGREDO)
        self.oa.salvar_app('meta', {'client_secret': 'outro-segredo-9999'})
        self.assertEqual(self.oa._app('meta')['client_secret'], 'outro-segredo-9999')
        with self.assertRaises(ValueError):
            self.oa.salvar_app('google', {'client_id': 'abc-12345'})
        with self.assertRaises(ValueError):
            self.oa.salvar_app('meta', {'client_id': 'tem espaço no meio'})

    def test_salvar_conexao_mantem_extras_ao_editar(self):
        id_ = self.mkbase.salvar_conexao({'plataforma': 'linkedin', 'nome': 'LI', 'credenciais': {
            'token': 'tok-linkedin-1234', 'refresh_token': 'ref-linkedin-9876', 'expira': 1999999999, 'origem': 'oauth', 'lixo': 'x'}})
        _, cred = self.mkbase.credenciais(id_)
        self.assertEqual(cred['refresh_token'], 'ref-linkedin-9876')
        self.assertNotIn('lixo', cred)
        # editar sem mexer no token: extras continuam
        self.mkbase.salvar_conexao({'id': id_, 'plataforma': 'linkedin', 'nome': 'LI 2', 'credenciais': {'token': ''}})
        self.assertEqual(self.mkbase.credenciais(id_)[1]['refresh_token'], 'ref-linkedin-9876')
        # colar um token novo à mão descarta os extras antigos
        self.mkbase.salvar_conexao({'id': id_, 'plataforma': 'linkedin', 'nome': 'LI 2', 'credenciais': {'token': 'token-colado-novo'}})
        self.assertNotIn('refresh_token', self.mkbase.credenciais(id_)[1])

    # ---- permissões (regras de acesso)
    def test_rotas_so_para_quem_pode(self):
        self.assertEqual(acessos.classificar('POST', '/api/marketing/oauth/app'), (acessos.GESTOR, 0))
        self.assertEqual(acessos.classificar('GET', '/marketing/oauth/retorno')[0], acessos.LIVRE)
        area, nivel = acessos.classificar('POST', '/api/marketing/oauth')
        self.assertEqual((area, nivel), (('campanhas', 'configuracoes'), 3))


class FakeHandler:
    def do_GET(self):
        pass

    def do_POST(self):
        pass


class RotasTest(unittest.TestCase):
    """Rotas HTTP com um 'req' falso: cadastro do app só para gestor e página de retorno sem stack trace."""

    def setUp(self):
        amb = mock.patch.dict(os.environ, {'MARK_PONTE_OAUTH_URL': '', 'MARK_PONTE_OAUTH': ''})   # sem ponte central aqui
        amb.start()
        self.addCleanup(amb.stop)
        self.tmp = tempfile.TemporaryDirectory()
        mkbase = mk.Marketing(self.tmp.name)
        self.rede = FakeRede()
        g = {'AQUI': self.tmp.name, 'CONTA_ID': 'principal', 'ACCOUNT_IDS': ('principal',), '_mkrel_mod': mk,
             '_marketing_relatorios': mkbase, 'registrar': lambda *a, **k: None,
             'csp_com_scripts': lambda html: "default-src 'none'",
             '_acessos_mod': mock.Mock(nivel=lambda quem, area: quem.get('nivel', 0))}
        with mock.patch.object(mk, 'pedir', self.rede):
            self.base = oa.instalar(FakeHandler, g)
        self.base.pedir = self.rede

    def tearDown(self):
        self.tmp.cleanup()

    def req(self, metodo, caminho, quem, corpo=None, slug="matriz"):
        r = mock.Mock()
        r.path = caminho
        dados = json.dumps(corpo).encode() if corpo is not None else b''
        r.headers = {'Content-Length': str(len(dados))}
        r.rfile.read = lambda n: dados
        r.portaria = lambda post: True
        r._sessao_matriz.return_value = (slug, (quem or {}).get("tipo") == "dono", True)
        r._ac_quem = quem
        resp = {}
        r.json = lambda d, c=200, extra=None: resp.update(d=d, c=c)
        r.enviar = lambda c, html, tipo, cab=None: resp.update(c=c, html=html)
        (FakeHandler.do_POST if metodo == 'POST' else FakeHandler.do_GET)(r)
        return resp

    def test_so_dono_da_matriz_configura_app(self):
        corpo = {'acao': 'salvar', 'provedor': 'meta', 'credenciais': {'client_id': 'id-1234567', 'client_secret': SEGREDO}}
        comum = {'tipo': 'pessoa', 'gestor': False, 'nivel': 3, 'pessoa': {'id': 7}}
        self.assertEqual(self.req('POST', oa.API_APP, comum, corpo)['c'], 403)
        self.assertFalse(self.base.apps()['meta']['configurado'])
        gestor = dict(comum, gestor=True)
        dono = {'tipo': 'dono'}
        self.assertEqual(self.req('POST', oa.API_APP, gestor, corpo)['c'], 403)
        for slug, autorizado in [('cliente', False), ('matriz', True)]:
            dados = self.req('GET', oa.API, dono, slug=slug)['d']
            self.assertEqual(dados['pode_configurar'], autorizado)
            self.assertTrue(dados['pode_conectar'])
        self.assertEqual(self.req('POST', oa.API_APP, dono, corpo, slug='cliente')['c'], 403)
        r = self.req('POST', oa.API_APP, dono, corpo)
        self.assertEqual(r['c'], 200)
        self.assertNotIn(SEGREDO, json.dumps(r['d']))
        self.assertEqual(self.req('POST', oa.API_APP, {'tipo': 'dono'}, dict(corpo, acao='remover'))['c'], 200)

    def test_conectar_exige_nivel_3(self):
        fraco = {'tipo': 'pessoa', 'gestor': False, 'nivel': 1, 'pessoa': {'id': 7}}
        r = self.req('POST', oa.API, fraco, {'acao': 'iniciar', 'provedor': 'meta'})
        self.assertEqual(r['c'], 403)

    def test_retorno_com_state_falso_mostra_erro_amigavel(self):
        r = self.req('GET', oa.RETORNO + '?code=x&state=principal.' + 'a' * 43, None)
        self.assertEqual(r['c'], 400)
        self.assertIn('Volte ao painel', r['html'])
        self.assertNotIn('Traceback', r['html'])
        r = self.req('GET', oa.RETORNO + '?code=x&state=lixo', None)
        self.assertEqual(r['c'], 400)

    def test_retorno_com_state_valido_volta_ao_painel(self):
        self.base.salvar_app('meta', {'client_id': 'id-1234567', 'client_secret': SEGREDO})
        url = self.base.iniciar('meta', 'dono', REDIRECT)
        st = parse_qs(urlsplit(url).query)['state'][0]
        r = self.req('GET', oa.RETORNO + '?code=abc&state=' + st, None)
        self.assertEqual(r['c'], 200)
        self.assertIn('#mkoauth=', r['html'])
        self.assertTrue(self.base.estado_valido(st))   # a página de retorno não gasta o state
        r = self.req('GET', oa.RETORNO + '?error=access_denied&state=' + st, None)
        self.assertIn('negado', r['html'])
        self.assertFalse(self.base.estado_valido(st))


if __name__ == '__main__':
    unittest.main()
