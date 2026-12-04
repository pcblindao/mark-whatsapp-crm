"""Caixa de entrada social por instalação, usando somente APIs oficiais."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cryptography.fernet import Fernet, InvalidToken


NOMES = {'instagram': 'Instagram', 'messenger': 'Messenger', 'tiktok': 'TikTok'}
PREFIXO = {'instagram': 'MARK_INSTAGRAM', 'messenger': 'MARK_MESSENGER', 'tiktok': 'MARK_TIKTOK'}
TIKTOK = 'https://business-api.tiktok.com/open_api/v1.3'
ID = re.compile(r'[a-zA-Z0-9_+=:./~-]{1,420}')


class ProvedorIndisponivel(ValueError):
    pass


class SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def url_query(url, **params):
    return url + ('&' if '?' in url else '?') + urlencode({k: v for k, v in params.items() if v is not None})


def identificador(v):
    if not isinstance(v, str) or not ID.fullmatch(v) or v in ('.', '..'):
        raise ValueError('Identificador de conversa inválido.')
    return v


def formato_data(v):
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v/1000 if v > 100000000000 else v, timezone.utc).isoformat()
        return datetime.fromisoformat(v).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ''


class Provedor:
    def __init__(self, canal, env=os.environ):
        self.canal = canal
        self.env = env
        prefixo = PREFIXO[canal]
        self.app = env.get(prefixo+'_APP_ID', '').strip()
        self.segredo = env.get(prefixo+'_APP_SECRET', '').strip()
        self.base = env.get('MARK_SOCIAL_PUBLIC_URL', '').strip().rstrip('/')
        self.versao = env.get('MARK_META_GRAPH_VERSION', 'v27.0').strip()
        self.tiktok_autorizar = env.get('MARK_TIKTOK_AUTHORIZE_URL', '').strip()
        self.config_id = env.get('MARK_MESSENGER_CONFIG_ID', '').strip()
        base = urlsplit(self.base)
        tt = urlsplit(self.tiktok_autorizar)
        tt_ok = tt.scheme == 'https' and tt.hostname in ('www.tiktok.com', 'business-api.tiktok.com', 'business.tiktok.com', 'ads.tiktok.com') and not tt.username and not tt.password
        self.liberado = bool(self.app and self.segredo and base.scheme == 'https' and base.hostname and not base.path and
                             not base.query and not base.fragment and not base.username and not base.password and
                             re.fullmatch(r'v\d+\.\d+', self.versao) and (canal != 'tiktok' or tt_ok))
        self.retorno = self.base+'/social/retorno'
        host = 'graph.instagram.com' if canal == 'instagram' else 'graph.facebook.com'
        self.graph = f'https://{host}/{self.versao}'

    def iniciar(self, state):
        if not self.liberado:
            raise ValueError(f'Configure o aplicativo de {NOMES[self.canal]} nesta instalação.')
        comuns = dict(client_id=self.app,redirect_uri=self.retorno,response_type='code',state=state)
        if self.canal == 'instagram':
            return url_query('https://www.instagram.com/oauth/authorize', **comuns, enable_fb_login=0,
                             scope='instagram_business_basic,instagram_business_manage_messages')
        if self.canal == 'messenger':
            return url_query(f'https://www.facebook.com/{self.versao}/dialog/oauth', **comuns,
                             config_id=self.config_id or None,
                             scope=None if self.config_id else 'pages_show_list,pages_messaging,pages_manage_metadata')
        u = urlsplit(self.tiktok_autorizar)
        query = {k: v[-1] for k, v in parse_qs(u.query).items() if k not in ('redirect_uri','state')}
        return url_query(u._replace(query='',fragment='').geturl(), **query, redirect_uri=self.retorno, state=state)

    def pedir(self, url, *, token='', corpo=None, formulario=False):
        cab = {'Accept': 'application/json'}
        if token:
            cab['Access-Token' if self.canal == 'tiktok' else 'Authorization'] = token if self.canal == 'tiktok' else 'Bearer '+token
        dados = None
        if corpo is not None:
            cab['Content-Type'] = 'application/x-www-form-urlencoded' if formulario else 'application/json'
            dados = (urlencode(corpo) if formulario else json.dumps(corpo,ensure_ascii=False)).encode()
        try:
            with build_opener(SemRedirecionamento()).open(Request(url,data=dados,headers=cab),timeout=14) as r:
                resposta = json.loads(r.read(2_000_000))
        except HTTPError as e:
            if e.code == 429:
                raise ProvedorIndisponivel('O canal pediu uma pausa. Aguarde antes de tentar novamente.') from None
            raise ProvedorIndisponivel(f'{NOMES[self.canal]} recusou a operação ({e.code}). Confira o acesso e a janela de atendimento.') from None
        except (URLError, TimeoutError, ValueError, OSError):
            raise ProvedorIndisponivel(f'{NOMES[self.canal]} não respondeu como esperado.') from None
        if not isinstance(resposta, dict) or resposta.get('error') or resposta.get('code',0) not in (0,'0'):
            raise ProvedorIndisponivel(f'{NOMES[self.canal]} recusou a operação. Confira a autorização da conta.')
        return resposta.get('data',{}) if self.canal == 'tiktok' else resposta

    def autorizar(self, codigo):
        if not self.liberado:
            raise ValueError('A integração precisa ser configurada nesta instalação.')
        if self.canal == 'instagram':
            t = self.pedir('https://api.instagram.com/oauth/access_token', formulario=True,
                           corpo=dict(client_id=self.app,client_secret=self.segredo,grant_type='authorization_code',redirect_uri=self.retorno,code=codigo))
            t = self.pedir(url_query('https://graph.instagram.com/access_token',grant_type='ig_exchange_token',
                                     client_secret=self.segredo,access_token=t['access_token']))
            token = t['access_token']
            perfil = self.pedir(url_query(self.graph+'/me',fields='user_id,username'), token=token)
            return [(str(perfil['user_id']),perfil.get('username','Instagram'),token,'',int(t['expires_in']))]
        if self.canal == 'messenger':
            t = self.pedir(url_query(self.graph+'/oauth/access_token',client_id=self.app,client_secret=self.segredo,redirect_uri=self.retorno,code=codigo))
            t = self.pedir(url_query(self.graph+'/oauth/access_token',grant_type='fb_exchange_token',client_id=self.app,client_secret=self.segredo,fb_exchange_token=t['access_token']))
            a = self.pedir(url_query(self.graph+'/me/accounts',fields='id,name,tasks,access_token',limit=100),token=t['access_token'])
            return [(str(p['id']),p['name'],p['access_token'],'',0) for p in a['data'] if p.get('access_token') and 'MESSAGING' in p.get('tasks',[])]
        t = self.pedir(TIKTOK+'/tt_user/oauth2/token/', corpo=dict(grant_type='authorization_code',auth_code=codigo,client_secret=self.segredo,client_id=self.app,redirect_uri=self.retorno))
        return [(str(t['open_id']),'TikTok',t['access_token'],t.get('refresh_token',''),int(t['expires_in']))]

    def renovar(self, conta):
        if self.canal == 'instagram':
            t = self.pedir(url_query('https://graph.instagram.com/refresh_access_token',grant_type='ig_refresh_token',access_token=conta['token']))
        elif self.canal == 'tiktok' and conta['renovacao']:
            t = self.pedir(TIKTOK+'/tt_user/oauth2/refresh_token/',corpo=dict(grant_type='refresh_token',refresh_token=conta['renovacao'],client_secret=self.segredo,client_id=self.app))
        else:
            raise ProvedorIndisponivel('Reconecte a conta para renovar a autorização.')
        return t['access_token'],t.get('refresh_token',conta['renovacao']),int(t['expires_in'])

    def conversas(self, conta):
        id_, token = conta['externo'], conta['token']
        if self.canal == 'tiktok':
            saida = []
            for tipo in ('SINGLE','STRANGER'):
                r = self.pedir(url_query(TIKTOK+'/business/message/conversation/list/',business_id=id_,conversation_type=tipo,limit=50),token=token)
                saida += [dict(id=str(m['conversation_id']), nome=(m.get('participant') or {}).get('display_name') or 'Conversa no TikTok',
                               resumo='',data=formato_data(m.get('update_time'))) for m in r['conversations']]
            return sorted({r['id']:r for r in saida}.values(),key=lambda r:r['data'],reverse=True)
        url=f'{self.graph}/{quote(id_,safe="")}/conversations'
        try:
            r = self.pedir(url_query(url,platform=self.canal,fields='id,updated_time,participants',limit=50),token=token)
        except ProvedorIndisponivel:
            if self.canal != 'instagram': raise
            r = self.pedir(url_query(url,platform='instagram',limit=50),token=token)
        return [dict(id=str(a['id']),nome=self._nome(a,id_),resumo='',data=formato_data(a.get('updated_time'))) for a in r['data']]

    @staticmethod
    def _pessoas(d, eu):
        return [p for p in (d.get('participants') or {}).get('data',[]) if str(p.get('id')) != eu]

    def _nome(self,d,eu):
        p = next(iter(self._pessoas(d,eu)),{})
        return p.get('name') or p.get('username') or ('Conversa · '+str(d.get('id',''))[-8:])

    def _mensagens_ig(self, conversa, token, limite=20):
        url=f'{self.graph}/{quote(conversa,safe="")}'
        campos='id,created_time,from,to,message'
        try:
            r=self.pedir(url_query(url,fields=f'messages.limit({limite}){{{campos}}}'),token=token)
        except ProvedorIndisponivel:
            r=self.pedir(url_query(url,fields='messages'),token=token)
        dados=(r.get('messages') or {}).get('data',[])[:limite]

        def detalhes(m):
            if 'from' in m or 'message' in m:return m
            destino=f'{self.graph}/{quote(str(m["id"]),safe="")}'
            return self.pedir(url_query(destino,fields=campos),token=token)

        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(detalhes,dados))

    def mensagens(self, conta, conversa):
        id_, token = conta['externo'], conta['token']
        if self.canal == 'tiktok':
            r = self.pedir(url_query(TIKTOK+'/business/message/content/list/',business_id=id_,conversation_id=conversa),token=token)
            return [dict(id=str(m['message_id']),texto=(m.get('text') or {}).get('body') or '',tipo=m.get('message_type',''),
                         minha=str(m.get('sender'))==id_,data=formato_data(m.get('timestamp'))) for m in r['messages']]
        if self.canal=='instagram':
            msgs=self._mensagens_ig(conversa,token)
        else:
            r = self.pedir(url_query(f'{self.graph}/{quote(conversa,safe="")}/messages',fields='id,message,from,created_time',limit=20),token=token)
            msgs=r['data']
        return [dict(id=str(m['id']),texto=m.get('message') or '',tipo='Mídia',minha=str((m.get('from') or {}).get('id'))==id_,
                     data=formato_data(m.get('created_time'))) for m in msgs]

    def enviar(self, conta, conversa, mensagem):
        id_, token = conta['externo'], conta['token']
        if self.canal == 'tiktok':
            return self.pedir(TIKTOK+'/business/message/send/',token=token,corpo=dict(business_id=id_,recipient_type='CONVERSATION',
                              recipient=conversa,message_type='TEXT',text={'body':mensagem}))
        if self.canal=='instagram':
            msgs=self._mensagens_ig(conversa,token,1)
            msg=msgs[0] if msgs else {}
            outros=[p for p in [msg.get('from',{}),*((msg.get('to') or {}).get('data') or [])] if p.get('id') and str(p['id'])!=id_]
        else:
            dados = self.pedir(url_query(f'{self.graph}/{quote(conversa,safe="")}',fields='participants'),token=token)
            outros = self._pessoas(dados,id_)
        if len(outros) != 1:
            raise ValueError('A resposta exige uma conversa individual.')
        corpo = dict(recipient={'id':outros[0]['id']},message={'text':mensagem})
        if self.canal == 'messenger': corpo['messaging_type']='RESPONSE'
        return self.pedir(f'{self.graph}/{quote(id_,safe="")}/messages',token=token,corpo=corpo)


class CanaisSociais:
    def __init__(self, diretorio):
        self.arquivo = diretorio/'canais_sociais.db'
        self.chave = diretorio/'canais_sociais.key'
        self.renovar_lock = threading.Lock()
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS social_contas (
                id TEXT PRIMARY KEY, dono TEXT NOT NULL, canal TEXT NOT NULL, externo TEXT NOT NULL,
                nome TEXT NOT NULL, token BLOB NOT NULL, renovacao BLOB NOT NULL, expira INTEGER NOT NULL,
                UNIQUE(dono, canal, externo));
                CREATE TABLE IF NOT EXISTS social_oauth (
                state TEXT PRIMARY KEY, dono TEXT NOT NULL, canal TEXT NOT NULL, expira INTEGER NOT NULL);''')

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo,timeout=15)) as c,c:
            c.row_factory=sqlite3.Row
            yield c

    def criptografia(self):
        if not self.chave.exists():
            # O rename não sobrescreve uma chave criada por outro processo.
            temporaria = self.chave.with_name(self.chave.name+'.'+secrets.token_hex(8))
            try:
                with os.fdopen(os.open(temporaria,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
                    f.write(Fernet.generate_key())
                try: os.link(temporaria,self.chave)
                except FileExistsError: pass
            finally:
                temporaria.unlink(missing_ok=True)
        return Fernet(self.chave.read_bytes())

    def estado(self,dono):
        with self.db() as c:
            contas=[dict(r) for r in c.execute('SELECT id,canal,nome,expira FROM social_contas WHERE dono=? ORDER BY canal,nome',(dono,))]
        return dict(contas=contas,canais=[dict(id=k,nome=v,configurado=Provedor(k).liberado) for k,v in NOMES.items()])

    def iniciar(self,dono,canal):
        if canal not in NOMES: raise ValueError('Canal inválido.')
        state = secrets.token_urlsafe(32)
        url = Provedor(canal).iniciar(state)
        with self.db() as c:
            c.execute('DELETE FROM social_oauth WHERE expira<=? OR dono=?',(int(time.time()),dono))
            c.execute('INSERT INTO social_oauth VALUES(?,?,?,?)',(hashlib.sha256(state.encode()).hexdigest(),dono,canal,int(time.time())+540))
        return url

    def concluir(self,dono,state,code):
        if not isinstance(state,str) or not 30<=len(state)<=100 or not isinstance(code,str) or not 1<=len(code)<=2048:
            raise ValueError('Autorização incompleta. Conecte a conta novamente.')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            chave=hashlib.sha256(state.encode()).hexdigest()
            r=c.execute('SELECT canal FROM social_oauth WHERE state=? AND dono=? AND expira>?',(chave,dono,int(time.time()))).fetchone()
            if r is None: raise PermissionError('A autorização expirou ou pertence a outra sessão.')
            c.execute('DELETE FROM social_oauth WHERE state=?',(chave,))
        canal=r['canal']
        provedor=Provedor(canal)
        novas=provedor.autorizar(code)
        if not novas: raise ValueError('Nenhuma conta com permissão de mensagens foi autorizada.')
        validas=[]
        for nova in novas:
            externo,nome,token,renovacao,validade=nova
            try: provedor.conversas({'externo':externo,'token':token})
            except ProvedorIndisponivel: continue
            validas.append(nova)
        if not validas: raise ProvedorIndisponivel('A conta autorizou o login, mas a API recusou o acesso às conversas. Confira a permissão de mensagens.')
        cifra=self.criptografia()
        with self.db() as c:
            for externo,nome,token,renovacao,validade in validas:
                c.execute('''INSERT INTO social_contas VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(dono,canal,externo)
                    DO UPDATE SET nome=excluded.nome,token=excluded.token,renovacao=excluded.renovacao,expira=excluded.expira''',
                    (secrets.token_hex(16),dono,canal,identificador(externo),str(nome)[:120],cifra.encrypt(token.encode()),
                     cifra.encrypt(renovacao.encode()),int(time.time())+validade if validade else 0))
        return canal

    def excluir(self,dono,id_):
        with self.db() as c:
            return c.execute('DELETE FROM social_contas WHERE dono=? AND id=?',(dono,id_)).rowcount

    def _conta(self,dono,id_):
        with self.db() as c:
            r=c.execute('SELECT * FROM social_contas WHERE dono=? AND id=?',(dono,id_)).fetchone()
        if r is None: raise FileNotFoundError('Conta não vinculada a este usuário.')
        r=dict(r); cifra=self.criptografia()
        try:
            r['token']=cifra.decrypt(r['token']).decode();r['renovacao']=cifra.decrypt(r['renovacao']).decode()
        except InvalidToken:
            raise ProvedorIndisponivel('A chave local mudou. Reconecte a conta.') from None
        return r,cifra

    def conta(self,dono,id_):
        r,cifra=self._conta(dono,id_)
        prov=Provedor(r['canal'])
        if r['expira'] and r['expira']<time.time()+300:
            with self.renovar_lock:
                r,cifra=self._conta(dono,id_)
                if r['expira'] and r['expira']<time.time()+300:
                    token,renovacao,segundos=prov.renovar(r)
                    with self.db() as c:
                        c.execute('UPDATE social_contas SET token=?,renovacao=?,expira=? WHERE id=? AND dono=? AND expira=?',
                                  (cifra.encrypt(token.encode()),cifra.encrypt(renovacao.encode()),int(time.time())+segundos,id_,dono,r['expira']))
                    r['token']=token
        return prov,r


def instalar(Handler,g):
    pasta=Path(g['AQUI']); canal=CanaisSociais(pasta)
    get0,post0=Handler.do_GET,Handler.do_POST

    def quem(req,admin=False):
        q=getattr(req,'_ac_quem',None)
        if not q: raise PermissionError('Entre no painel para continuar.')
        if admin and q['tipo']!='dono' and g['_acessos_mod'].nivel(q,'configuracoes')<3:
            raise PermissionError('Seu perfil não pode conectar canais nesta instalação.')
        return 'dono' if q['tipo']=='dono' else 'p:'+str(q['pessoa']['id'])

    def erro(req,e):
        if isinstance(e,(PermissionError,FileNotFoundError,ProvedorIndisponivel,ValueError)):
            code=403 if isinstance(e,PermissionError) else 404 if isinstance(e,FileNotFoundError) else 502 if isinstance(e,ProvedorIndisponivel) else 400
            return req.json({'success':False,'erro':str(e)},code)
        return req.json({'success':False,'erro':'O canal retornou dados indisponíveis. Confira a conexão e tente novamente.'},502)

    def pagina(req,html):
        return req.enviar(200,html,'text/html; charset=utf-8',{'Content-Security-Policy':g['csp_com_scripts'](html)})

    def get(req):
        u=urlsplit(req.path)
        if u.path not in ('/conversas-sociais','/social/retorno','/api/social','/api/social/conversas','/api/social/mensagens'):
            return get0(req)
        if not req.portaria(False):return
        try:
            if u.path=='/social/retorno':
                return pagina(req,"<!doctype html><meta charset=utf-8><title>Conexão de canal</title><p>Voltando às Conversas…</p><script>location.replace('/conversas-sociais#retorno='+encodeURIComponent(location.search.slice(1)))</script>")
            dono=quem(req)
            if u.path=='/conversas-sociais':
                return pagina(req,(pasta/'canais_sociais.html').read_text(encoding='utf-8-sig').replace('__WA_ACCOUNT_ID__',g['CONTA_ID']))
            if u.path=='/api/social':
                return req.json(dict(canal.estado(dono),success=True))
            q=parse_qs(u.query)
            prov,c=canal.conta(dono,identificador(q.get('conta',[''])[0]))
            if u.path.endswith('/mensagens'):
                return req.json(dict(success=True,mensagens=prov.mensagens(c,identificador(q.get('conversa',[''])[0]))))
            return req.json(dict(success=True,conversas=prov.conversas(c)))
        except (OSError,ValueError,sqlite3.Error,KeyError,TypeError) as e:return erro(req,e)

    def post(req):
        u=urlsplit(req.path)
        if u.path not in ('/api/social/conectar','/api/social/enviar'):return post0(req)
        if not req.portaria(True):return
        try:
            n=int(req.headers.get('Content-Length','0'))
            if not 0<n<=20000:
                req.close_connection=True;raise ValueError('Pedido inválido.')
            d=json.loads(req.rfile.read(n))
            if not isinstance(d,dict):raise ValueError('Pedido inválido.')
            if u.path.endswith('/conectar'):
                dono=quem(req,admin=True)
                if d.get('acao')=='iniciar':return req.json(dict(success=True,url=canal.iniciar(dono,d.get('canal'))))
                if d.get('acao')=='concluir':return req.json(dict(success=True,canal=canal.concluir(dono,d.get('state'),d.get('code'))))
                if d.get('acao')=='excluir':return req.json(dict(success=True,excluiu=bool(canal.excluir(dono,identificador(d.get('conta'))))))
                raise ValueError('Ação inválida.')
            msg=d.get('texto')
            if not isinstance(msg,str) or not msg.strip() or len(msg)>1000:raise ValueError('Escreva uma resposta de até 1.000 caracteres.')
            prov,c=canal.conta(quem(req),identificador(d.get('conta')))
            r=prov.enviar(c,identificador(d.get('conversa')),msg.strip())
            return req.json(dict(success=True,id=str(r.get('message_id',''))))
        except (OSError,ValueError,sqlite3.Error,KeyError,TypeError) as e:return erro(req,e)

    Handler.do_GET,Handler.do_POST=get,post
