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

Ponte central (para instalações sem app próprio):
  Cada instalação fica no próprio domínio, mas não precisa cadastrar app na Meta/Google/LinkedIn: o painel central
  (com MARK_PONTE_OAUTH=1) tem os apps e faz o login em nome dela. A chave secreta nunca sai do painel central e o
  token nunca passa pela barra de endereço do navegador:
    1. a instalação cria o state dela + um verificador aleatório e manda o navegador para
       <ponte>/ponte/oauth/iniciar?provedor&volta&estado&desafio   (desafio = sha256 do verificador)
    2. a ponte guarda o pedido (10 min, uso único) e manda para a plataforma com o retorno DELA e state "ponte.<token>"
    3. a plataforma volta para <ponte>/marketing/oauth/retorno; a ponte troca o código pelos tokens no servidor,
       guarda o resultado sob um código de uso único (5 min) e devolve o navegador para <volta>?ponte=<código>&state=<estado>
    4. a instalação conclui (já com a sessão da pessoa) pedindo POST <ponte>/ponte/oauth/resgatar {codigo, verificador},
       de servidor para servidor, e grava a conexão como no login direto (origem "ponte")
    5. Google/LinkedIn renovam o acesso por POST <ponte>/ponte/oauth/renovar (a chave secreta está só na ponte)
  GET /ponte/oauth/status -> quais plataformas a ponte atende (sem segredo nenhum)
Variáveis: MARK_PONTE_OAUTH=1 liga o papel de ponte; MARK_PONTE_OAUTH_URL é a ponte usada ('' desliga).
Nunca envia mensagem a ninguém.
"""
import saas_matriz

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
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

# ---- ponte central
PONTE = '/ponte/oauth'
PONTE_STATUS, PONTE_INICIAR = PONTE + '/status', PONTE + '/iniciar'
PONTE_RESGATAR, PONTE_RENOVAR = PONTE + '/resgatar', PONTE + '/renovar'
PONTE_VALIDADE_CODIGO = 300   # segundos que o código de resgate vale
PONTE_MAX = 500               # pedidos/códigos pendentes guardados na ponte
PONTE_CORPO = 8_000
PONTE_CACHE = 300             # segundos que a instalação guarda o /status da ponte
FORMATO_ESTADO = re.compile(r'[A-Za-z0-9_.~-]{8,200}')     # estado da instalação: opaco para a ponte
FORMATO_DESAFIO = re.compile(r'[A-Za-z0-9_-]{43}')          # sha256 em base64url, sem "="
FORMATO_VERIFICADOR = re.compile(r'[A-Za-z0-9_-]{43,128}')
FORMATO_CODIGO = re.compile(r'[A-Za-z0-9_-]{30,100}')
FORMATO_REFRESH = re.compile(r'[A-Za-z0-9_\-.~:/+=]{10,4096}')
HOST = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}))*')
MSG_PONTE_CODIGO = 'Código de login inválido, já usado ou vencido.'
# rota: (pedidos, por segundos) por IP
PONTE_FREIO = {'status': (60, 60), 'iniciar': (20, 60), 'retorno': (30, 60), 'resgatar': (20, 60), 'renovar': (120, 60)}

# campo: (chave, rótulo)
PROVEDORES = {
    'meta': {
        'nome': 'Facebook', 'plataforma': 'meta', 'botao': 'Entrar com Facebook',
        'campos': [('client_id', 'ID do app'), ('client_secret', 'Chave secreta do app')],
        'escopos': ['ads_read', 'ads_management', 'business_management'],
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


def ponte_ativa():
    """Esta instalação é a ponte central (MARK_PONTE_OAUTH=1)."""
    return os.environ.get('MARK_PONTE_OAUTH', '').strip() == '1'


def desafio_de(verificador):
    return base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b'=').decode()


def volta_valida(volta):
    """Para onde a ponte devolve o navegador: só https://<host>/marketing/oauth/retorno (http só em localhost).
    Nada de usuário/senha, query ou fragmento: a ponte não vira um redirecionador aberto."""
    if not isinstance(volta, str) or len(volta) > 300:
        raise ValueError('Endereço de volta inválido.')
    try:
        u = urlsplit(volta)
        host, porta = (u.hostname or ''), u.port
    except ValueError:
        raise ValueError('Endereço de volta inválido.') from None
    local = host in ('localhost', '127.0.0.1')
    if (u.scheme != 'https' and not (u.scheme == 'http' and local)) or u.username or u.password \
            or u.query or u.fragment or u.path != RETORNO or not HOST.fullmatch(host) or '@' in u.netloc:
        raise ValueError('Endereço de volta inválido.')
    return f'{u.scheme}://{host}{":" + str(porta) if porta else ""}{RETORNO}'


def ponte_origem_propria(mk):
    """Endereço público da própria ponte (o retorno já cadastrado nos apps): o mesmo de MARK_PONTE_OAUTH_URL."""
    return mk.ponte_url() or ORIGEM_PADRAO


class Freio:
    """Limite simples por IP e rota, na memória."""

    def __init__(self, regras):
        self.regras, self.vezes, self.trava = regras, {}, threading.Lock()

    def deixa(self, rota, ip):
        maximo, janela = self.regras[rota]
        agora = time.monotonic()
        with self.trava:
            if len(self.vezes) > 5000:
                self.vezes = {k: v for k, v in self.vezes.items() if v and v[-1] > agora - 300}
            lista = [t for t in self.vezes.get((rota, ip), []) if t > agora - janela]
            if len(lista) >= maximo:
                self.vezes[(rota, ip)] = lista
                return False
            lista.append(agora)
            self.vezes[(rota, ip)] = lista
            return True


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
        self._ponte_cache = None      # (base, vale_ate, {provedor: bool})
        self._ponte_trava = threading.Lock()
        with self.db() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS apps(provedor TEXT PRIMARY KEY, credenciais BLOB NOT NULL,
              publico TEXT NOT NULL DEFAULT '{}', atualizado INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS estados(hash TEXT PRIMARY KEY, provedor TEXT NOT NULL, autor TEXT NOT NULL,
              conexao_id TEXT NOT NULL DEFAULT '', retorno TEXT NOT NULL, criado INTEGER NOT NULL, expira INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS ponte_pedidos(hash TEXT PRIMARY KEY, provedor TEXT NOT NULL, volta TEXT NOT NULL,
              estado TEXT NOT NULL, desafio TEXT NOT NULL, criado INTEGER NOT NULL, expira INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS ponte_codigos(hash TEXT PRIMARY KEY, desafio TEXT NOT NULL, resultado BLOB NOT NULL,
              criado INTEGER NOT NULL, expira INTEGER NOT NULL);''')
            colunas = {r['name'] for r in c.execute('PRAGMA table_info(estados)')}
            if 'ponte' not in colunas:      # login pela ponte central: guarda o verificador (criptografado)
                c.execute('ALTER TABLE estados ADD COLUMN ponte INTEGER NOT NULL DEFAULT 0')
            if 'verificador' not in colunas:
                c.execute('ALTER TABLE estados ADD COLUMN verificador BLOB')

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

    def apps(self, origem=None):
        """Estado de cada plataforma para a tela: nunca devolve o valor, só a máscara.
        'ponte': sem app próprio, o login funciona pelo painel central."""
        with self.db() as c:
            pub = {r['provedor']: json.loads(r['publico'] or '{}') for r in c.execute('SELECT provedor, publico FROM apps')}
        saida = {}
        for k, p in PROVEDORES.items():
            cadastro = pub.get(k, {})
            saida[k] = {'nome': p['nome'], 'botao': p['botao'], 'escopos': p['escopos'],
                        'configurado': all(c[0] in cadastro for c in p['campos']), 'ponte': False,
                        'campos': [{'chave': c[0], 'rotulo': c[1], 'publico': cadastro.get(c[0], '')} for c in p['campos']]}
        if not all(x['configurado'] for x in saida.values()):
            base = self.ponte_cliente(origem)
            atende = self.ponte_provedores(base) if base else {}
            for k, x in saida.items():
                x['ponte'] = not x['configurado'] and bool(atende.get(k))
        return saida

    # ---- papel de cliente da ponte central
    def ponte_cliente(self, origem=None):
        """Endereço da ponte que esta instalação pode usar, ou '' (desligada, ela mesma é a ponte, ou é o mesmo site)."""
        if ponte_ativa():
            return ''
        base = self.mk.ponte_url()
        if not base:
            return ''
        if origem and urlsplit(origem_valida(origem)).netloc.lower() == urlsplit(base).netloc.lower():
            return ''
        return base

    def ponte_provedores(self, base):
        """Quais plataformas a ponte atende (GET /ponte/oauth/status), guardado por alguns minutos."""
        agora = time.time()
        with self._ponte_trava:
            c = self._ponte_cache
            if c and c[0] == base and c[1] > agora:
                return c[2]
        try:
            d = self.pedir(base + PONTE_STATUS, nome='O login central', timeout=6)
            pv = d.get('provedores') if isinstance(d, dict) else None
            atende = {k: pv.get(k) is True for k in PROVEDORES} if isinstance(pv, dict) else {}
            vale = PONTE_CACHE
        except self.mk.ErroPlataforma:
            atende, vale = {}, 60
        with self._ponte_trava:
            self._ponte_cache = (base, agora + vale, atende)
        return atende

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
        ponte = ''
        if not all(app.get(c[0]) for c in PROVEDORES[provedor]['campos']):
            # sem app próprio: usa a ponte central, se ela atende esta plataforma
            ponte = self.ponte_cliente(origem)
            if not ponte or not self.ponte_provedores(ponte).get(provedor):
                raise ValueError(f'Cadastre primeiro o app do {PROVEDORES[provedor]["nome"]} (ID e chave secreta).')
        if conexao_id:
            plataforma, _ = self.marketing.credenciais(conexao_id)
            if plataforma != PROVEDORES[provedor]['plataforma']:
                raise ValueError('Essa conexão é de outra plataforma.')
        retorno = origem_valida(origem) + RETORNO
        state = f'{self.conta}.{secrets.token_urlsafe(32)}'
        verificador = secrets.token_urlsafe(48) if ponte else ''
        agora = int(time.time())
        with self.db() as c:
            c.execute('DELETE FROM estados WHERE expira<=?', (agora,))
            if c.execute('SELECT count(*) FROM estados').fetchone()[0] >= MAX_PENDENTES:
                c.execute('DELETE FROM estados WHERE hash IN (SELECT hash FROM estados ORDER BY criado LIMIT 10)')
            c.execute('INSERT INTO estados(hash, provedor, autor, conexao_id, retorno, criado, expira, ponte, verificador) '
                      'VALUES(?,?,?,?,?,?,?,?,?)',
                      (self._hash(state), provedor, autor, conexao_id or '', retorno, agora, agora + VALIDADE,
                       1 if ponte else 0, self.cripto().encrypt(verificador.encode()) if ponte else None))
        if ponte:
            return ponte + PONTE_INICIAR + '?' + urlencode({
                'provedor': provedor, 'volta': retorno, 'estado': state, 'desafio': desafio_de(verificador)})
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
    def concluir(self, state, code, autor, ponte=''):
        r = self._gastar(state, autor)
        provedor = r['provedor']
        if r['ponte']:
            if not isinstance(ponte, str) or not FORMATO_CODIGO.fullmatch(ponte):
                raise ValueError('O login central não devolveu o código de acesso. Tente entrar de novo.')
            from cryptography.fernet import InvalidToken
            try:
                verificador = self.cripto().decrypt(r['verificador']).decode()
            except (InvalidToken, TypeError):
                raise ValueError(MSG_ESTADO) from None
            cred, nome = self._resgatar(provedor, ponte, verificador)
        else:
            if not isinstance(code, str) or not 1 <= len(code) <= 2048:
                raise ValueError('A plataforma não devolveu o código de acesso. Tente entrar de novo.')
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

    # ---- cliente: buscar na ponte, de servidor para servidor, o resultado do login
    def _resgatar(self, provedor, codigo, verificador):
        base = self.ponte_cliente()
        if not base:
            raise ValueError('O login central está desligado nesta instalação. Cadastre o app próprio.')
        d = self.pedir(base + PONTE_RESGATAR, corpo={'codigo': codigo, 'verificador': verificador}, nome='O login central')
        if not isinstance(d, dict) or d.get('provedor') != provedor:
            raise self.mk.ErroPlataforma('O login central respondeu algo inesperado. Tente entrar de novo.')
        um = lambda k: d[k] if isinstance(d.get(k), str) and 0 < len(d[k]) <= 4000 else ''
        cred = {'origem': 'ponte'}
        if provedor == 'google':
            if not (um('refresh_token') and um('developer_token') and um('client_id')):
                raise self.mk.ErroPlataforma('O Google não deu o acesso contínuo. Tente "Entrar com Google" de novo.')
            cred.update(client_id=um('client_id'), developer_token=um('developer_token'), refresh_token=um('refresh_token'))
        else:
            if not um('access_token'):
                raise self.mk.ErroPlataforma('O login central não liberou o acesso. Tente entrar de novo.')
            cred['token'] = um('access_token')
            if provedor == 'linkedin' and um('refresh_token'):
                cred['refresh_token'] = um('refresh_token')
        if str(d.get('expira') or '').isdigit() and provedor != 'google':
            cred['expira'] = str(int(d['expira']))
        nome = re.sub(r'[\x00-\x1f<>]', '', um('nome')).strip()[:80] or PROVEDORES[provedor]['nome']
        return cred, nome

    # ---- papel de ponte central (MARK_PONTE_OAUTH=1)
    def ponte_status(self):
        """Sem segredo nenhum: só se cada plataforma tem app cadastrado aqui."""
        return {k: all(self._app(k).get(c[0]) for c in p['campos']) for k, p in PROVEDORES.items()}

    def ponte_iniciar(self, provedor, volta, estado, desafio):
        if provedor not in PROVEDORES:
            raise ValueError('Plataforma inválida.')
        app = self._app(provedor)
        if not all(app.get(c[0]) for c in PROVEDORES[provedor]['campos']):
            raise ValueError(f'O login com {PROVEDORES[provedor]["nome"]} não está disponível no painel central.')
        volta = volta_valida(volta)
        if not isinstance(estado, str) or not FORMATO_ESTADO.fullmatch(estado):
            raise ValueError('Pedido de login inválido.')
        if not isinstance(desafio, str) or not FORMATO_DESAFIO.fullmatch(desafio):
            raise ValueError('Pedido de login inválido.')
        token = secrets.token_urlsafe(32)
        agora = int(time.time())
        with self.db() as c:
            c.execute('DELETE FROM ponte_pedidos WHERE expira<=?', (agora,))
            if c.execute('SELECT count(*) FROM ponte_pedidos').fetchone()[0] >= PONTE_MAX:
                c.execute('DELETE FROM ponte_pedidos WHERE hash IN (SELECT hash FROM ponte_pedidos ORDER BY criado LIMIT 50)')
            c.execute('INSERT INTO ponte_pedidos(hash, provedor, volta, estado, desafio, criado, expira) VALUES(?,?,?,?,?,?,?)',
                      (self._hash(token), provedor, volta, estado, desafio, agora, agora + VALIDADE))
        return self.url_autorizacao(provedor, app, 'ponte.' + token, ponte_origem_propria(self.mk) + RETORNO)

    def ponte_retorno(self, state, code, error):
        """Volta da plataforma na ponte. Devolve (provedor, url para onde mandar o navegador).
        Pedido inexistente/vencido/repetido: ValueError (página de erro, sem redirecionar)."""
        token = state.split('.', 1)[1] if isinstance(state, str) and state.startswith('ponte.') else ''
        if not FORMATO_CODIGO.fullmatch(token):
            raise ValueError(MSG_ESTADO)
        h = self._hash(token)
        with self.db() as c:
            r = c.execute('SELECT * FROM ponte_pedidos WHERE hash=?', (h,)).fetchone()
            if not r or c.execute('DELETE FROM ponte_pedidos WHERE hash=?', (h,)).rowcount != 1:
                raise ValueError(MSG_ESTADO)
        if r['expira'] <= int(time.time()):
            raise ValueError(MSG_ESTADO)
        volta = lambda **q: r['volta'] + '?' + urlencode(dict(q, state=r['estado']))
        if error:
            negado = error in ('access_denied', 'user_cancelled_login', 'user_cancelled_authorize')
            return r['provedor'], volta(error='access_denied' if negado else 'server_error')
        if not isinstance(code, str) or not 1 <= len(code) <= 2048:
            return r['provedor'], volta(error='server_error')
        app = self._app(r['provedor'])
        troca = {'meta': self._meta, 'google': self._google, 'linkedin': self._linkedin}[r['provedor']]
        try:
            if not app:
                raise self.mk.ErroPlataforma('app removido')
            cred, nome = troca(app, code, ponte_origem_propria(self.mk) + RETORNO)
        except self.mk.ErroPlataforma:
            return r['provedor'], volta(error='server_error')
        resultado = {'provedor': r['provedor'], 'nome': nome, 'access_token': cred.get('token', ''),
                     'refresh_token': cred.get('refresh_token', ''), 'expira': cred.get('expira', '')}
        if r['provedor'] == 'google':      # o ID do cliente e o token de desenvolvedor vão; a chave secreta, nunca
            resultado.update(client_id=app['client_id'], developer_token=app['developer_token'])
        codigo = secrets.token_urlsafe(32)
        agora = int(time.time())
        with self.db() as c:
            c.execute('DELETE FROM ponte_codigos WHERE expira<=?', (agora,))
            if c.execute('SELECT count(*) FROM ponte_codigos').fetchone()[0] >= PONTE_MAX:
                c.execute('DELETE FROM ponte_codigos WHERE hash IN (SELECT hash FROM ponte_codigos ORDER BY criado LIMIT 50)')
            c.execute('INSERT INTO ponte_codigos(hash, desafio, resultado, criado, expira) VALUES(?,?,?,?,?)',
                      (self._hash(codigo), r['desafio'], self.cripto().encrypt(json.dumps(resultado).encode()),
                       agora, agora + PONTE_VALIDADE_CODIGO))
        return r['provedor'], volta(ponte=codigo)

    def ponte_resgatar(self, codigo, verificador):
        """Uso único: lê e apaga na hora. Verificador errado também queima o código."""
        if not isinstance(codigo, str) or not FORMATO_CODIGO.fullmatch(codigo) \
                or not isinstance(verificador, str) or not FORMATO_VERIFICADOR.fullmatch(verificador):
            raise ValueError(MSG_PONTE_CODIGO)
        h = self._hash(codigo)
        with self.db() as c:
            r = c.execute('SELECT * FROM ponte_codigos WHERE hash=?', (h,)).fetchone()
            if not r or c.execute('DELETE FROM ponte_codigos WHERE hash=?', (h,)).rowcount != 1:
                raise ValueError(MSG_PONTE_CODIGO)
        if r['expira'] <= int(time.time()) or not hmac.compare_digest(desafio_de(verificador), r['desafio']):
            raise ValueError(MSG_PONTE_CODIGO)
        from cryptography.fernet import InvalidToken
        try:
            d = json.loads(self.cripto().decrypt(r['resultado']))
        except InvalidToken:
            raise ValueError(MSG_PONTE_CODIGO) from None
        return {k: v for k, v in d.items() if v not in ('', None)}

    def ponte_renovar(self, provedor, refresh_token):
        if provedor not in PROVEDORES:
            raise ValueError('Plataforma inválida.')
        if provedor == 'meta':
            raise ValueError('A Meta não renova o acesso por aqui. Clique em "Entrar com Facebook" de novo.')
        if not isinstance(refresh_token, str) or not FORMATO_REFRESH.fullmatch(refresh_token):
            raise ValueError('Token de atualização inválido.')
        app = self._app(provedor)
        if not all(app.get(c[0]) for c in PROVEDORES[provedor]['campos']):
            raise ValueError(f'O login com {PROVEDORES[provedor]["nome"]} não está disponível no painel central.')
        if provedor == 'google':
            url, nome = 'https://oauth2.googleapis.com/token', 'O Google'
        else:
            url, nome = 'https://www.linkedin.com/oauth/v2/accessToken', 'O LinkedIn'
        t = self.pedir(url, formulario=True, nome=nome, corpo={
            'grant_type': 'refresh_token', 'refresh_token': refresh_token,
            'client_id': app['client_id'], 'client_secret': app['client_secret']})
        if not isinstance(t.get('access_token'), str) or not t['access_token']:
            raise self.mk.ErroPlataforma(f'{nome} não renovou o acesso. Clique em "Entrar" de novo.')
        saida = {'provedor': provedor, 'access_token': t['access_token']}
        if str(t.get('expires_in') or '').isdigit() and int(t['expires_in']) > 0:
            saida['expira'] = str(int(time.time()) + int(t['expires_in']))
        if provedor == 'linkedin' and isinstance(t.get('refresh_token'), str) and t['refresh_token'] != refresh_token:
            saida['refresh_token'] = t['refresh_token']
        return saida


# ---------------------------------------------------------------- HTTP do painel

def _pagina_erro(msg):
    from html import escape
    return ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Entrar na plataforma</title><body style="font:16px/1.5 Segoe UI,Arial,sans-serif;max-width:34rem;margin:12vh auto;padding:0 18px">'
            f'<h1 style="font-size:1.3rem">Não foi possível concluir o login</h1><p>{escape(msg)}</p>'
            '<p><a href="/">Voltar ao painel</a></p></body></html>')


def _pagina_volta(qs, caminho):
    alvo = json.dumps(caminho + '#mkoauth=' + qs).replace('<', '\\u003c')
    return ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Entrar na plataforma</title>'
            '<body style="font:16px/1.5 Segoe UI,Arial,sans-serif;max-width:34rem;margin:12vh auto;padding:0 18px">'
            f'<p>Voltando ao painel…</p><noscript><p><a href="{caminho}">Continuar no painel</a></p></noscript>'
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

    def configura_plataforma(req):
        return saas_matriz.autoriza_pagina(*req._sessao_matriz())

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
        if state.startswith('ponte.') and ponte_ativa():
            return retorno_ponte(req, state, um('code'), um('error'))
        conta = state.split('.', 1)[0]
        if conta == g['CONTA_ID']:
            if not base.estado_valido(state):
                g['registrar']('mkoauth_retorno_recusado', repetir=60, motivo='estado')
                return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        elif conta not in g.get('ACCOUNT_IDS', ()):
            return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        caminho = '/app/' if req.headers.get('X-Forwarded-Host') == 'crm.markcloud.com.br' else '/'
        if um('error'):
            if conta == g['CONTA_ID']:
                base.descartar(state)
            motivo = 'negado' if um('error') in ('access_denied', 'user_cancelled_login', 'user_cancelled_authorize') else 'falhou'
            return pagina(req, _pagina_volta(urlencode({'state': state, 'erro': motivo}), caminho))
        if um('ponte'):      # volta da ponte central: só um código de resgate (o token fica nos servidores)
            if not FORMATO_CODIGO.fullmatch(um('ponte')):
                return pagina(req, _pagina_erro(MSG_ESTADO), 400)
            return pagina(req, _pagina_volta(urlencode({'state': state, 'ponte': um('ponte')}), caminho))
        code = um('code')
        if not 1 <= len(code) <= 2048:
            return pagina(req, _pagina_erro('A plataforma não devolveu o código de acesso. Volte ao painel e tente de novo.'), 400)
        return pagina(req, _pagina_volta(urlencode({'state': state, 'code': code}), caminho))

    # ---- ponte central: rotas públicas (sem login do painel), só com MARK_PONTE_OAUTH=1
    freio = Freio(PONTE_FREIO)

    def ip_de(req):
        ip = str((getattr(req, 'client_address', None) or ('?',))[0])
        try:
            if g['ip_local'](ip) and g['_pa_confiavel']():
                ip = g['_pa_ip_proxy'](req) or ip
        except (KeyError, AttributeError, TypeError, ValueError):
            pass
        return ip

    def retorno_ponte(req, state, code, error):
        if not freio.deixa('retorno', ip_de(req)):
            return pagina(req, _pagina_erro('Muitas tentativas seguidas. Espere um minuto e tente de novo.'), 429)
        try:
            provedor, destino = base.ponte_retorno(state, code, error)
        except ValueError:
            g['registrar']('ponte_oauth_retorno_recusado', repetir=60)
            return pagina(req, _pagina_erro(MSG_ESTADO), 400)
        except (OSError, sqlite3.Error) as e:
            g['registrar']('ponte_oauth_erro', repetir=60, erro=type(e).__name__)
            return pagina(req, _pagina_erro('Não foi possível concluir agora. Tente novamente.'), 503)
        g['registrar']('ponte_oauth_retorno', provedor=provedor, resultado='erro' if '&error=' in destino or '?error=' in destino else 'ok')
        return req.enviar(302, '', 'text/plain; charset=utf-8',
                          {'Location': destino, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    def ponte_http(req, post):
        req.close_connection = True
        rota = urlsplit(req.path).path.rstrip('/')
        nome = rota[len(PONTE) + 1:]
        if not ponte_ativa() or nome not in PONTE_FREIO or (post != (nome in ('resgatar', 'renovar'))):
            return responder(req, {'success': False, 'erro': 'Não encontrado.'}, 404)
        if not freio.deixa(nome, ip_de(req)):
            g['registrar']('ponte_oauth_freio', repetir=60, rota=nome)
            if nome == 'iniciar':
                return pagina(req, _pagina_erro('Muitas tentativas seguidas. Espere um minuto e tente de novo.'), 429)
            return responder(req, {'success': False, 'erro': 'Muitos pedidos seguidos. Tente em um minuto.'}, 429)
        try:
            if nome == 'status':
                return responder(req, {'success': True, 'provedores': base.ponte_status()})
            if nome == 'iniciar':
                q = parse_qs(urlsplit(req.path).query, max_num_fields=10)
                um = lambda k: (q.get(k) or [''])[0]
                try:
                    url = base.ponte_iniciar(um('provedor'), um('volta'), um('estado'), um('desafio'))
                except ValueError as e:
                    g['registrar']('ponte_oauth_iniciar_recusado', repetir=60)
                    return pagina(req, _pagina_erro(str(e) + ' Volte ao painel e tente de novo.'), 400)
                g['registrar']('ponte_oauth_iniciar', provedor=um('provedor'))
                return req.enviar(302, '', 'text/plain; charset=utf-8',
                                  {'Location': url, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})
            try:
                tam = int(req.headers.get('Content-Length', '0'))
            except ValueError:
                tam = -1
            if not 0 < tam <= PONTE_CORPO:
                raise ValueError('Pedido inválido.')
            try:
                d = json.loads(req.rfile.read(tam))
            except (ValueError, RecursionError):
                raise ValueError('Pedido inválido.') from None
            if not isinstance(d, dict):
                raise ValueError('Pedido inválido.')
            if nome == 'resgatar':
                try:
                    saida = base.ponte_resgatar(d.get('codigo'), d.get('verificador'))
                except ValueError:
                    g['registrar']('ponte_oauth_resgate_recusado', repetir=60)
                    raise ValueError(MSG_PONTE_CODIGO) from None
                g['registrar']('ponte_oauth_resgatado', provedor=saida.get('provedor', ''))
                return responder(req, dict(saida, success=True))
            saida = base.ponte_renovar(d.get('provedor'), d.get('refresh_token'))
            g['registrar']('ponte_oauth_renovado', repetir=60, provedor=saida['provedor'])
            return responder(req, dict(saida, success=True))
        except (OSError, ValueError, sqlite3.Error, mk.ErroPlataforma) as e:
            return erro(req, e)

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == RETORNO:
            return retorno(self)
        if u.path.startswith(PONTE + '/'):
            return ponte_http(self, False)
        if u.path.rstrip('/') != API:
            return get0(self)
        if not self.portaria(False):
            return
        quem = getattr(self, '_ac_quem', None)
        try:
            if not (nivel(quem, 'configuracoes') >= 1 or nivel(quem, 'campanhas') >= 1):
                raise PermissionError('Seu perfil não pode ver as conexões.')
            origem = origem_valida((parse_qs(u.query).get('origem') or [''])[0])
            return responder(self, {'success': True, 'provedores': base.apps(origem), 'retorno': origem + RETORNO,
                                    'pode_configurar': configura_plataforma(self), 'pode_conectar': nivel(quem, 'configuracoes') >= 3})
        except (OSError, ValueError, sqlite3.Error) as e:
            return erro(self, e)

    def do_POST(self):
        u = urlsplit(self.path)
        caminho = u.path.rstrip('/')
        if u.path.startswith(PONTE + '/'):
            return ponte_http(self, True)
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
                if not configura_plataforma(self):
                    raise PermissionError('Apenas o dono da matriz pode configurar o app da plataforma.')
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
                con = base.concluir(d.get('state'), d.get('code'), autor(quem), d.get('ponte') or '')
                g['registrar']('mkoauth_conectado', plataforma=con['plataforma'], status=con['status'])
                return responder(self, {'success': True, 'conexao': con})
            raise ValueError('Ação inválida.')
        except (OSError, ValueError, sqlite3.Error, PermissionError, mk.ErroPlataforma) as e:
            return erro(self, e)

    Handler.do_GET, Handler.do_POST = do_GET, do_POST
    return base
