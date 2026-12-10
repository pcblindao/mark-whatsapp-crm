"""[marketing-oauth 10/12] Marketing > Conexões: "Entrar com Facebook / Google / LinkedIn" (OAuth 2.0).

Em vez de colar um token à mão, a pessoa clica em "Entrar com ..." e autoriza o painel na própria plataforma.
  - o gestor cadastra o app de cada plataforma (ID e chave secreta); ficam criptografados (Fernet) e só voltam
    para o navegador mascarados (•••• + 4 últimos caracteres);
  - "Entrar com ..." cria um `state` aleatório, de uso único e válido por 10 minutos, preso à pessoa e à plataforma;
  - a plataforma devolve a pessoa para /marketing/oauth/retorno (rota pública: só confere o formato do state e leva
    de volta ao painel); o painel então conclui pela API, já com a sessão da pessoa, troca o código pelos tokens
    e grava a conexão (Meta: token de longa duração; Google: refresh token) com o mesmo cadastro das conexões manuais.

Rotas:
  GET  /api/marketing/oauth?origem=...      -> plataformas, se o app está cadastrado (mascarado) e o endereço de retorno
  POST /api/marketing/oauth {acao}          -> iniciar | concluir   (quem administra Configurações)
  POST /api/marketing/oauth/app {acao}      -> salvar | remover     (só gestor)
  GET  /marketing/oauth/retorno             -> volta da plataforma, pública
Nunca envia mensagem a ninguém.
"""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

API = '/api/marketing/oauth'
API_APP = '/api/marketing/oauth/app'
RETORNO = '/marketing/oauth/retorno'
VALIDADE = 600            # segundos que o state vale
MAX_PENDENTES = 30
MAX_CORPO = 16_000
FORMATO_STATE = re.compile(r'[A-Za-z0-9_-]{1,40}\.[A-Za-z0-9_-]{30,100}')
VALOR_APP = re.compile(r'[A-Za-z0-9_\-.~:/+=]{6,512}')
ORIGEM = re.compile(r'https?://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?')
ORIGEM_PADRAO = 'https://whatsapp.mktcommarcos.com.br'
MSG_ESTADO = ('Este login não vale mais: já foi usado, passou de 10 minutos ou não saiu deste painel. '
              'Volte ao painel e clique em "Entrar com..." de novo.')

# campo: (chave, rótulo)
PROVEDORES = {
    'meta': {
        'nome': 'Facebook', 'plataforma': 'meta', 'botao': 'Entrar com Facebook',
        'campos': [('client_id', 'ID do app'), ('client_secret', 'Chave secreta do app')],
        'escopos': ['ads_read', 'business_management'],
    },
    'google': {
        'nome': 'Google', 'plataforma': 'google', 'botao': 'Entrar com Google',
        'campos': [('client_id', 'ID do cliente OAuth'), ('client_secret', 'Chave secreta do cliente OAuth'),
                   ('developer_token', 'Token de desenvolvedor do Google Ads')],
        'escopos': ['https://www.googleapis.com/auth/adwords'],
    },
    'linkedin': {
        'nome': 'LinkedIn', 'plataforma': 'linkedin', 'botao': 'Entrar com LinkedIn',
        'campos': [('client_id', 'ID do cliente (Client ID)'), ('client_secret', 'Chave secreta (Primary Client Secret)')],
        'escopos': ['r_ads', 'r_ads_reporting'],
    },
}


def _mascara(v):
    return ('••••' + v[-4:]) if len(v) > 8 else '••••'


def _graph():
    return os.environ.get('MARK_META_GRAPH_VERSION', 'v27.0')


def origem_valida(origem):
    origem = str(origem or '').strip().rstrip('/')
    return origem if ORIGEM.fullmatch(origem) else ORIGEM_PADRAO


class Oauth:
    def __init__(self, pasta, marketing, mk, conta='principal', pedir=None):
        pasta = Path(pasta)
        self.arquivo = pasta / 'marketing_oauth.db'
        self.chave = pasta / 'marketing_oauth.key'
        self.marketing = marketing      # Marketing (conexões)
        self.mk = mk                    # módulo marketing_relatorios (pedir, ErroPlataforma)
        self.conta = conta
        self.pedir = pedir or mk.pedir
        self._f = None
        with self.db() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS apps(provedor TEXT PRIMARY KEY, credenciais BLOB NOT NULL,
              publico TEXT NOT NULL DEFAULT '{}', atualizado INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS estados(hash TEXT PRIMARY KEY, provedor TEXT NOT NULL, autor TEXT NOT NULL,
              conexao_id TEXT NOT NULL DEFAULT '', retorno TEXT NOT NULL, criado INTEGER NOT NULL, expira INTEGER NOT NULL);''')

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def cripto(self):
        if self._f is None:
            from cryptography.fernet import Fernet
            if not self.chave.exists():
                temp = self.chave.with_name(self.chave.name + '.' + secrets.token_hex(8))
                try:
                    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                        f.write(Fernet.generate_key())
                    try:
                        os.link(temp, self.chave)
                    except FileExistsError:
                        pass
                finally:
                    temp.unlink(missing_ok=True)
            self._f = Fernet(self.chave.read_bytes())
        return self._f

    # ---- cadastro do app de cada plataforma
    def _app(self, provedor):
        from cryptography.fernet import InvalidToken
        with self.db() as c:
            r = c.execute('SELECT credenciais FROM apps WHERE provedor=?', (provedor,)).fetchone()
        if not r:
            return {}
        try:
            return json.loads(self.cripto().decrypt(r['credenciais']))
        except InvalidToken:
            return {}

    def apps(self):
        """Estado de cada plataforma para a tela: nunca devolve o valor, só a máscara."""
        with self.db() as c:
            pub = {r['provedor']: json.loads(r['publico'] or '{}') for r in c.execute('SELECT provedor, publico FROM apps')}
        saida = {}
        for k, p in PROVEDORES.items():
            cadastro = pub.get(k, {})
            saida[k] = {'nome': p['nome'], 'botao': p['botao'], 'escopos': p['escopos'],
                        'configurado': all(c[0] in cadastro for c in p['campos']),
                        'campos': [{'chave': c[0], 'rotulo': c[1], 'publico': cadastro.get(c[0], '')} for c in p['campos']]}
        return saida

    def salvar_app(self, provedor, valores):
        if provedor not in PROVEDORES:
            raise ValueError('Escolha a plataforma.')
        if not isinstance(valores, dict):
            raise ValueError('Dados inválidos.')
        antigos = self._app(provedor)
        novos, publico = {}, {}
        for chave, rotulo in PROVEDORES[provedor]['campos']:
            v = valores.get(chave)
            v = v.strip() if isinstance(v, str) else ''
            if not v:
                v = antigos.get(chave, '')      # em branco ao editar = manter o atual
            if not v:
                raise ValueError(f'Preencha: {rotulo}.')
            if not VALOR_APP.fullmatch(v):
                raise ValueError(f'{rotulo}: cole o valor inteiro, sem espaços.')
            novos[chave] = v
            publico[chave] = _mascara(v)
        bloco = self.cripto().encrypt(json.dumps(novos).encode())
        with self.db() as c:
            c.execute('INSERT OR REPLACE INTO apps(provedor, credenciais, publico, atualizado) VALUES(?,?,?,?)',
                      (provedor, bloco, json.dumps(publico), int(time.time())))

    def remover_app(self, provedor):
        if provedor not in PROVEDORES:
            raise ValueError('Escolha a plataforma.')
        with self.db() as c:
            c.execute('DELETE FROM apps WHERE provedor=?', (provedor,))
            c.execute('DELETE FROM estados WHERE provedor=?', (provedor,))

    # ---- state
    @staticmethod
    def _hash(state):
        return hashlib.sha256(state.encode()).hexdigest()

    def iniciar(self, provedor, autor, origem, conexao_id=''):
        if provedor not in PROVEDORES:
            raise ValueError('Escolha a plataforma.')
        app = self._app(provedor)
        if not all(app.get(c[0]) for c in PROVEDORES[provedor]['campos']):
            raise ValueError(f'Cadastre primeiro o app do {PROVEDORES[provedor]["nome"]} (ID e chave secreta).')
        if conexao_id:
            plataforma, _ = self.marketing.credenciais(conexao_id)
            if plataforma != PROVEDORES[provedor]['plataforma']:
                raise ValueError('Essa conexão é de outra plataforma.')
        retorno = origem_valida(origem) + RETORNO
        state = f'{self.conta}.{secrets.token_urlsafe(32)}'
        agora = int(time.time())
        with self.db() as c:
            c.execute('DELETE FROM estados WHERE expira<=?', (agora,))
            if c.execute('SELECT count(*) FROM estados').fetchone()[0] >= MAX_PENDENTES:
                c.execute('DELETE FROM estados WHERE hash IN (SELECT hash FROM estados ORDER BY criado LIMIT 10)')
            c.execute('INSERT INTO estados(hash, provedor, autor, conexao_id, retorno, criado, expira) VALUES(?,?,?,?,?,?,?)',
                      (self._hash(state), provedor, autor, conexao_id or '', retorno, agora, agora + VALIDADE))
        return self.url_autorizacao(provedor, app, state, retorno)

    @staticmethod
    def url_autorizacao(provedor, app, state, retorno):
        e = PROVEDORES[provedor]['escopos']
        if provedor == 'meta':
            return f'https://www.facebook.com/{_graph()}/dialog/oauth?' + urlencode({
                'client_id': app['client_id'], 'redirect_uri': retorno, 'state': state, 'response_type': 'code',
                'scope': ','.join(e)})
        if provedor == 'google':
            return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode({
                'client_id': app['client_id'], 'redirect_uri': retorno, 'state': state, 'response_type': 'code',
                'scope': ' '.join(e), 'access_type': 'offline', 'prompt': 'consent', 'include_granted_scopes': 'true'})
        return 'https://www.linkedin.com/oauth/v2/authorization?' + urlencode({
            'response_type': 'code', 'client_id': app['client_id'], 'redirect_uri': retorno, 'state': state,
            'scope': ' '.join(e)})

    def estado_valido(self, state):
        """Só confere (não gasta): usado pela página de retorno para avisar cedo de um link vencido."""
        if not isinstance(state, str) or not FORMATO_STATE.fullmatch(state):
            return False
        with self.db() as c:
            return c.execute('SELECT 1 FROM estados WHERE hash=? AND expira>?', (self._hash(state), int(time.time()))).fetchone() is not None

    def descartar(self, state):
        if isinstance(state, str) and FORMATO_STATE.fullmatch(state):
            with self.db() as c:
                c.execute('DELETE FROM estados WHERE hash=?', (self._hash(state),))

    def _gastar(self, state, autor):
        """Uso único: lê e apaga na mesma hora. Estado inexistente, vencido, de outra pessoa ou repetido = recusado."""
        if not isinstance(state, str) or not FORMATO_STATE.fullmatch(state):
            raise ValueError(MSG_ESTADO)
        h = self._hash(state)
        with self.db() as c:
            r = c.execute('SELECT * FROM estados WHERE hash=?', (h,)).fetchone()
            if not r or c.execute('DELETE FROM estados WHERE hash=?', (h,)).rowcount != 1:
                raise ValueError(MSG_ESTADO)
        if r['expira'] <= int(time.time()):
            raise ValueError(MSG_ESTADO)
        if r['autor'] != autor:
            raise ValueError(MSG_ESTADO)
        return r

    # ---- troca do código pelos tokens
    def concluir(self, state, code, autor):
        r = self._gastar(state, autor)
        if not isinstance(code, str) or not 1 <= len(code) <= 2048:
            raise ValueError('A plataforma não devolveu o código de acesso. Tente entrar de novo.')
        provedor = r['provedor']
        app = self._app(provedor)
        if not app:
            raise ValueError('O app desta plataforma não está mais cadastrado.')
        troca = {'meta': self._meta, 'google': self._google, 'linkedin': self._linkedin}[provedor]
        cred, nome = troca(app, code, r['retorno'])
        existente = None
        if r['conexao_id']:
            existente = next((x for x in self.marketing.conexoes() if x['id'] == r['conexao_id']), None)
        dados = {'plataforma': PROVEDORES[provedor]['plataforma'], 'credenciais': cred,
                 'nome': existente['nome'] if existente else nome}
        if existente:
            dados['id'] = existente['id']
        id_ = self.marketing.salvar_conexao(dados)
        return self.marketing.testar(id_)

    def _meta(self, app, code, retorno):
        t = self.pedir(f'https://graph.facebook.com/{_graph()}/oauth/access_token?' + urlencode({
            'client_id': app['client_id'], 'client_secret': app['client_secret'], 'redirect_uri': retorno, 'code': code}),
            nome='A Meta')
        curto = t.get('access_token')
        if not curto:
            raise self.mk.ErroPlataforma('A Meta não liberou o acesso. Tente entrar de novo.')
        t = self.pedir(f'https://graph.facebook.com/{_graph()}/oauth/access_token?' + urlencode({
            'grant_type': 'fb_exchange_token', 'client_id': app['client_id'], 'client_secret': app['client_secret'],
            'fb_exchange_token': curto}), nome='A Meta')
        token = t.get('access_token') or curto
        cred = {'token': token, 'origem': 'oauth'}
        if str(t.get('expires_in') or '').isdigit() and int(t['expires_in']) > 0:
            cred['expira'] = str(int(time.time()) + int(t['expires_in']))
        nome = 'Meta Ads'
        try:
            eu = self.pedir(f'https://graph.facebook.com/{_graph()}/me?fields=name', cab={'Authorization': 'Bearer ' + token}, nome='A Meta')
            n = re.sub(r'[\x00-\x1f<>]', '', str(eu.get('name') or '')).strip()[:50]
            if n:
                nome = f'Meta Ads · {n}'
        except self.mk.ErroPlataforma:
            pass
        return cred, nome

    def _google(self, app, code, retorno):
        t = self.pedir('https://oauth2.googleapis.com/token', formulario=True, nome='O Google', corpo={
            'grant_type': 'authorization_code', 'code': code, 'client_id': app['client_id'],
            'client_secret': app['client_secret'], 'redirect_uri': retorno})
        if not t.get('refresh_token'):
            raise self.mk.ErroPlataforma('O Google não deu o acesso contínuo. Em myaccount.google.com/permissions remova '
                                         'o acesso deste app e clique em "Entrar com Google" de novo.')
        return {'client_id': app['client_id'], 'client_secret': app['client_secret'],
                'developer_token': app['developer_token'], 'refresh_token': t['refresh_token'], 'origem': 'oauth'}, 'Google Ads'

    def _linkedin(self, app, code, retorno):
        t = self.pedir('https://www.linkedin.com/oauth/v2/accessToken', formulario=True, nome='O LinkedIn', corpo={
            'grant_type': 'authorization_code', 'code': code, 'client_id': app['client_id'],
            'client_secret': app['client_secret'], 'redirect_uri': retorno})
        if not t.get('access_token'):
            raise self.mk.ErroPlataforma('O LinkedIn não liberou o acesso. Tente entrar de novo.')
        cred = {'token': t['access_token'], 'origem': 'oauth'}
        if str(t.get('expires_in') or '').isdigit() and int(t['expires_in']) > 0:
            cred['expira'] = str(int(time.time()) + int(t['expires_in']))
        if t.get('refresh_token'):
            cred['refresh_token'] = t['refresh_token']
        return cred, 'LinkedIn Ads'


# ---------------------------------------------------------------- HTTP do painel

def _pagina_erro(msg):
    from html import escape
    return ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Entrar na plataforma</title><body style="font:16px/1.5 Segoe UI,Arial,sans-serif;max-width:34rem;margin:12vh auto;padding:0 18px">'
            f'<h1 style="font-size:1.3rem">Não foi possível concluir o login</h1><p>{escape(msg)}</p>'
            '<p><a href="/">Voltar ao painel</a></p></body></html>')


def _pagina_volta(qs):
    alvo = json.dumps('/#mkoauth=' + qs).replace('<', '\\u003c')
    return ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Entrar na plataforma</title>'
            '<body style="font:16px/1.5 Segoe UI,Arial,sans-serif;max-width:34rem;margin:12vh auto;padding:0 18px">'
            '<p>Voltando ao painel…</p><noscript><p><a href="/">Continuar no painel</a></p></noscript>'
            f'<script>location.replace({alvo})</script></body></html>')


def instalar(Handler, g):
    pasta = Path(g['AQUI'])
    mk = g['_mkrel_mod']
    base = Oauth(pasta, g['_marketing_relatorios'], mk, conta=g['CONTA_ID'])
    g['_marketing_oauth'] = base
    get0, post0 = Handler.do_GET, Handler.do_POST
    nc = {'Cache-Control': 'no-store, private'}

    def nivel(quem, area):
        if not quem:
            return 0
        if quem['tipo'] == 'dono':
            return 3
        return g['_acessos_mod'].nivel(quem, area)

    def gestor(quem):
        return bool(quem) and (quem['tipo'] == 'dono' or bool(quem.get('gestor')))

    def autor(quem):
        return 'dono' if quem and quem['tipo'] == 'dono' else 'p:' + str(((quem or {}).get('pessoa') or {}).get('id', ''))

    def responder(req, dados, codigo=200):
        return req.json(dados, codigo, extra=nc)

    def erro(req, e):
        if isinstance(e, PermissionError):
            cod = 403
        elif isinstance(e, FileNotFoundError):
            cod = 404
        elif isinstance(e, mk.ErroPlataforma):
            cod = 502
        elif isinstance(e, ValueError):
            cod = 400
        else:
            g['registrar']('mkoauth_erro', repetir=60, erro=type(e).__name__)
            return responder(req, {'success': False, 'erro': 'Não foi possível concluir agora. Tente novamente.'}, 503)
        return responder(req, {'success': False, 'erro': str(e)}, cod)

    def pagina(req, html, codigo=200):
        return req.enviar(codigo, html, 'text/html; charset=utf-8', {
            'Content-Security-Policy': g['csp_com_scripts'](html), 'Cache-Control': 'no-store',
            'Referrer-Policy': 'no-referrer'})

    def retorno(req):
        """Pública: a plataforma manda a pessoa para cá. Só confere o formato e leva ao painel, que conclui logado."""
        req.close_connection = True
        q = parse_qs(urlsplit(req.path).query, max_num_fields=20)
        um = lambda k: (q.get(k) or [''])[0]
        state = um('state')
        if not FORMATO_STATE.fullmatch(state):
            g['registrar']('mkoauth_retorno_recusado', repetir=60, motivo='formato')
            return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        conta = state.split('.', 1)[0]
        if conta == g['CONTA_ID']:
            if not base.estado_valido(state):
                g['registrar']('mkoauth_retorno_recusado', repetir=60, motivo='estado')
                return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        elif conta not in g.get('ACCOUNT_IDS', ()):
            return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        if um('error'):
            if conta == g['CONTA_ID']:
                base.descartar(state)
            motivo = 'negado' if um('error') in ('access_denied', 'user_cancelled_login', 'user_cancelled_authorize') else 'falhou'
            return pagina(req, _pagina_volta(urlencode({'state': state, 'erro': motivo})))
        code = um('code')
        if not 1 <= len(code) <= 2048:
            return pagina(req, _pagina_erro('A plataforma não devolveu o código de acesso. Volte ao painel e tente de novo.'), 400)
        return pagina(req, _pagina_volta(urlencode({'state': state, 'code': code})))

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == RETORNO:
            return retorno(self)
        if u.path.rstrip('/') != API:
            return get0(self)
        if not self.portaria(False):
            return
        quem = getattr(self, '_ac_quem', None)
        try:
            if not (nivel(quem, 'configuracoes') >= 1 or nivel(quem, 'campanhas') >= 1):
                raise PermissionError('Seu perfil não pode ver as conexões.')
            origem = origem_valida((parse_qs(u.query).get('origem') or [''])[0])
            return responder(self, {'success': True, 'provedores': base.apps(), 'retorno': origem + RETORNO,
                                    'pode_configurar': gestor(quem), 'pode_conectar': nivel(quem, 'configuracoes') >= 3})
        except (OSError, ValueError, sqlite3.Error) as e:
            return erro(self, e)

    def do_POST(self):
        u = urlsplit(self.path)
        caminho = u.path.rstrip('/')
        if caminho not in (API, API_APP):
            return post0(self)
        if not self.portaria(True):
            return
        quem = getattr(self, '_ac_quem', None)
        try:
            try:
                tam = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                tam = -1
            if not 0 < tam <= MAX_CORPO:
                self.close_connection = True
                raise ValueError('Pedido inválido ou muito grande.')
            try:
                d = json.loads(self.rfile.read(tam))
            except (ValueError, RecursionError):
                raise ValueError('Pedido inválido.') from None
            if not isinstance(d, dict):
                raise ValueError('Pedido inválido.')
            acao = d.get('acao')
            if caminho == API_APP:
                if not gestor(quem):
                    raise PermissionError('Só o gestor cadastra o app de login das plataformas.')
                if acao == 'salvar':
                    base.salvar_app(d.get('provedor'), d.get('credenciais'))
                    g['registrar']('mkoauth_app_salvo', provedor=str(d.get('provedor'))[:12])
                    return responder(self, {'success': True, 'provedores': base.apps()})
                if acao == 'remover':
                    base.remover_app(d.get('provedor'))
                    return responder(self, {'success': True, 'provedores': base.apps()})
                raise ValueError('Ação inválida.')
            if nivel(quem, 'configuracoes') < 3:
                raise PermissionError('Só quem administra Configurações pode conectar plataformas.')
            if acao == 'iniciar':
                id_ = d.get('id') or ''
                if id_ and not isinstance(id_, str):
                    raise ValueError('Conexão inválida.')
                url = base.iniciar(d.get('provedor'), autor(quem), d.get('origem'), id_)
                return responder(self, {'success': True, 'url': url})
            if acao == 'concluir':
                con = base.concluir(d.get('state'), d.get('code'), autor(quem))
                g['registrar']('mkoauth_conectado', plataforma=con['plataforma'], status=con['status'])
                return responder(self, {'success': True, 'conexao': con})
            raise ValueError('Ação inválida.')
        except (OSError, ValueError, sqlite3.Error, PermissionError, mk.ErroPlataforma) as e:
            return erro(self, e)

    Handler.do_GET, Handler.do_POST = do_GET, do_POST
    return base
