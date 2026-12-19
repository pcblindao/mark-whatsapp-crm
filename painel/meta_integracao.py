"""[meta-integracao 19/12] Marketing > Conexões > "Pixel e eventos": Meta Pixel + Conversions API.

Manda para a Meta, pelo servidor, os eventos Lead e CompleteRegistration que chegam no webhook
POST /gancho/<código> (Automações) quando o corpo traz `meta_evento`. Usa a conexão Meta de
Marketing > Conexões (marketing_relatorios.py: token cifrado e o pixel escolhido em meta_selecoes);
o token nunca sai do servidor nem vai para o navegador.

Rotas (Marketing > Conexões):
  GET  /api/marketing/pixel          -> ligado, pixel em uso, código de teste, últimos envios
  POST /api/marketing/pixel {acao}   -> salvar | testar | desconectar   (Configurações nível 3, como nas conexões)

Webhook: server.py chama receber_webhook(corpo, ip, user_agent) depois de aceitar o pedido. Campos do corpo:
  meta_evento (Lead | CompleteRegistration), event_id (o mesmo do pixel na página: a Meta conta uma vez só),
  telefone, email, fbclid, fbc, fbp, url, ip, user_agent. O envio sai por uma fila em segundo plano; nada aqui
  muda a resposta do webhook. Erros ficam em meta_pixel_envios sem dados pessoais e sem o token.
"""

import hashlib
import ipaddress
import json
import queue
import re
import sqlite3
import threading
import time
import uuid
from urllib.parse import quote, urlsplit

import marketing_relatorios as mk

API = '/api/marketing/pixel'
MAX_CORPO = 8_000
EVENTOS = {'lead': 'Lead', 'completeregistration': 'CompleteRegistration'}   # nome normalizado -> nome na Meta
FBC = re.compile(r'fb\.[0-9]\.[0-9]{9,16}\.[A-Za-z0-9_\-.%]{8,600}')
FBP = re.compile(r'fb\.[0-9]\.[0-9]{9,16}\.[A-Za-z0-9_\-.]{5,64}')
EMAIL = re.compile(r'[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}')
TESTE = re.compile(r'[A-Za-z0-9_-]{1,64}')
EVENT_ID = re.compile(r'[!-~]{1,100}')
PIXEL = re.compile(r'[0-9]{1,30}')
FICTICIO = {'email': 'pessoa.teste@example.com', 'telefone': '+5511999999999', 'url': 'https://example.com/'}
GUARDAR = 2000   # envios lembrados (depois disso os mais antigos saem; a Meta só junta eventos próximos)


def nome_evento(valor):
    """'Lead' ou 'CompleteRegistration' (sem ligar para maiúsculas, '_' ou '-'); '' se não for um dos dois."""
    return EVENTOS.get(re.sub(r'[\s_-]+', '', str(valor or '')).lower(), '')


def normalizar_email(valor):
    return str(valor or '').strip().lower()


def normalizar_telefone(valor):
    """Só dígitos, sem zeros à frente e com o código do país: o formato que a Meta pede antes do hash.
    Número nacional (DDD + número, sem "+") ganha o 55."""
    bruto = str(valor or '').strip()
    fone = re.sub(r'\D', '', bruto).lstrip('0')
    return '55' + fone if len(fone) in (10, 11) and not bruto.startswith('+') else fone


def sha256(texto):
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def fbc_de_fbclid(fbclid):
    """Sem o cookie _fbc, a Meta aceita fbc montado assim: fb.<índice do domínio>.<horário em ms>.<fbclid>."""
    fbclid = str(fbclid or '').strip()
    return f'fb.1.{int(time.time() * 1000)}.{fbclid}' if re.fullmatch(r'[A-Za-z0-9_\-.]{8,600}', fbclid) else ''


def url_valida(valor, limite=2000):
    """Endereço http(s) sem espaços nem controles; '' se não servir."""
    valor = str(valor or '').strip()
    try:
        u = urlsplit(valor)
    except ValueError:
        return ''
    if len(valor) > limite or re.search(r'[\s\x00-\x1f\x7f]', valor) or u.scheme not in ('http', 'https') or not u.netloc:
        return ''
    return valor


def ip_valido(valor):
    try:
        return str(ipaddress.ip_address(str(valor or '').strip()))
    except ValueError:
        return ''


def montar_evento(evento, corpo, event_id, event_time, ip='', ua='', site=''):
    """Um evento no formato de /{pixel_id}/events. ValueError quando falta o essencial."""
    corpo = corpo if isinstance(corpo, dict) else {}

    def txt(k, n):
        v = corpo.get(k)
        return re.sub(r'[\x00-\x1f\x7f]', '', str(v))[:n].strip() if isinstance(v, (str, int)) and not isinstance(v, bool) else ''

    ud = {}
    em = normalizar_email(txt('email', 320))
    if EMAIL.fullmatch(em):
        ud['em'] = [sha256(em)]
    fone = normalizar_telefone(txt('telefone', 40))
    if 8 <= len(fone) <= 15:
        ud['ph'] = [sha256(fone)]
    fbc, fbp = txt('fbc', 600), txt('fbp', 64)
    if not FBC.fullmatch(fbc):
        fbc = fbc_de_fbclid(txt('fbclid', 600))
    if FBC.fullmatch(fbc):
        ud['fbc'] = fbc
    if FBP.fullmatch(fbp):
        ud['fbp'] = fbp
    ip, ua = ip_valido(txt('ip', 64)) or ip_valido(ip), txt('user_agent', 600) or re.sub(r'[\x00-\x1f\x7f]', '', str(ua or ''))[:600].strip()
    if ip:
        ud['client_ip_address'] = ip
    if ua:
        ud['client_user_agent'] = ua
    if not any(k in ud for k in ('em', 'ph', 'fbc', 'fbp')) and not (ip and ua):
        raise ValueError('Evento sem dados para identificar a pessoa (e-mail, telefone, fbc/fbp ou IP e navegador).')
    url = url_valida(txt('url', 2000)) or url_valida(site)
    if not url:
        raise ValueError('Evento sem o endereço da página (url) e sem site cadastrado no pixel.')
    return {'event_name': evento, 'event_time': event_time, 'event_id': event_id, 'action_source': 'website',
            'event_source_url': url, 'user_data': ud}


def events_url(pixel):
    """/{pixel_id}/events na mesma versão da Graph das outras chamadas de Marketing (meta_url já põe o '?')."""
    return mk.meta_url(pixel + '/events').rstrip('?')


def mascarar(erro, token=''):
    """Mensagem de erro em uma linha, sem o token (nem a forma dele na URL) e com até 300 caracteres."""
    texto = re.sub(r'\s+', ' ', str(erro or '')).strip()
    for t in {token, quote(token, safe='')} if token else ():
        if t:
            texto = texto.replace(t, '••••')
    return texto[:300]


class Pixel:
    def __init__(self, base, registrar=None):
        self.base = base                  # marketing_relatorios.Marketing: mesmo banco da instância, mesmo token cifrado
        self.registrar = registrar or (lambda *a, **k: None)
        self.fila = queue.Queue(maxsize=1000)
        self.sincrono = False             # testes: envia na hora, sem a thread
        self._trava = threading.Lock()
        self._thread = None
        self._pronto = False        # as tabelas nascem no primeiro uso, não ao carregar o módulo

    def db(self):
        """Conexão ao banco da instância (o mesmo de Marketing), com as tabelas do pixel garantidas."""
        if not self._pronto:
            with self.base.db() as c:
                c.executescript('''
                CREATE TABLE IF NOT EXISTS meta_pixel(id INTEGER PRIMARY KEY CHECK(id=1), ligado INTEGER NOT NULL DEFAULT 0,
                  conexao_id TEXT NOT NULL DEFAULT '', test_event_code TEXT NOT NULL DEFAULT '', site TEXT NOT NULL DEFAULT '',
                  atualizado INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS meta_pixel_envios(event_id TEXT PRIMARY KEY, evento TEXT NOT NULL,
                  criado INTEGER NOT NULL, status TEXT NOT NULL, erro TEXT NOT NULL DEFAULT '');''')
            self._pronto = True
        return self.base.db()

    # ---- configuração (uma linha por instância; desligada por padrão)
    def config(self):
        with self.db() as c:
            r = c.execute('SELECT * FROM meta_pixel WHERE id=1').fetchone()
        return dict(r) if r else {'ligado': 0, 'conexao_id': '', 'test_event_code': '', 'site': '', 'atualizado': 0}

    def conexoes_meta(self):
        """Conexões Meta com o pixel escolhido nelas (sem token)."""
        saida = []
        for x in self.base.conexoes():
            if x['plataforma'] == 'meta':
                s = self.base.meta_selecao(x['id'])
                saida.append({'conexao_id': x['id'], 'nome': x['nome'], 'status': x['status'], 'pixel_id': s['pixel_id'],
                              'pixel_nome': s['pixel_nome'], 'conta_nome': s['conta_nome']})
        return saida

    def status(self):
        cfg = self.config()
        opcoes = self.conexoes_meta()
        atual = next((o for o in opcoes if o['conexao_id'] == cfg['conexao_id'] and o['pixel_id']), None)
        if atual is None and not cfg['conexao_id']:   # nada escolhido ainda: mostra a única conexão Meta com pixel
            atual = next((o for o in opcoes if o['pixel_id']), None)
        escolhida = atual is not None and atual['conexao_id'] == cfg['conexao_id']
        return {'ligado': bool(cfg['ligado']), 'conectado': atual is not None, 'pode_enviar': bool(cfg['ligado']) and escolhida,
                'removida': bool(cfg['conexao_id']) and not escolhida, 'conexao': atual, 'opcoes': opcoes,
                'test_event_code': cfg['test_event_code'], 'site': cfg['site'], 'atualizado': cfg['atualizado'], 'ultimos': self.ultimos()}

    def salvar(self, dados):
        """{ligado, conexao_id, test_event_code, site}. Ligado só com uma conexão Meta que tem pixel."""
        conexao_id = str(dados.get('conexao_id') or '')
        if conexao_id:
            conexao_id = mk.identificador(conexao_id, 'Conexão')
            plataforma, _ = self.base.credenciais(conexao_id)
            if plataforma != 'meta':
                raise ValueError('Escolha uma conexão Meta Ads.')
            if not self.base.meta_selecao(conexao_id)['pixel_id']:
                raise ValueError('Esta conexão ainda não tem pixel. Clique em "Trocar conta/pixel" nela.')
        ligado = 1 if dados.get('ligado') else 0
        if ligado and not conexao_id:
            raise ValueError('Escolha a conexão Meta (com pixel) antes de ligar o envio.')
        codigo = mk.texto(dados.get('test_event_code'), 64, 'Código de teste')
        if codigo and not TESTE.fullmatch(codigo):
            raise ValueError('Código de teste inválido: use letras, números, - ou _.')
        site = mk.texto(dados.get('site'), 300, 'Endereço do site')
        if site and not url_valida(site, 300):
            raise ValueError('Endereço do site inválido: comece com https://')
        with self.db() as c:
            c.execute('''INSERT INTO meta_pixel(id,ligado,conexao_id,test_event_code,site,atualizado) VALUES(1,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET ligado=excluded.ligado, conexao_id=excluded.conexao_id,
                         test_event_code=excluded.test_event_code, site=excluded.site, atualizado=excluded.atualizado''',
                      (ligado, conexao_id, codigo, site, int(time.time())))
        return self.status()

    def desconectar(self):
        """Para de enviar e esquece o pixel desta seção; a conexão Meta e os relatórios continuam."""
        with self.db() as c:
            c.execute("UPDATE meta_pixel SET ligado=0, conexao_id='', atualizado=? WHERE id=1", (int(time.time()),))
        return self.status()

    # ---- envios
    def ultimos(self, n=20):
        with self.db() as c:
            return [{'event_id': r['event_id'], 'evento': r['evento'], 'criado': r['criado'], 'status': r['status'], 'erro': r['erro']}
                    for r in c.execute('SELECT * FROM meta_pixel_envios ORDER BY criado DESC, rowid DESC LIMIT ?', (n,))]

    def envio(self, event_id):
        with self.db() as c:
            r = c.execute('SELECT * FROM meta_pixel_envios WHERE event_id=?', (event_id,)).fetchone()
        return dict(r) if r else None

    def _reservar(self, event_id, evento, agora):
        """Grava o event_id antes de enviar; repetido devolve False (a Meta não pode receber o mesmo duas vezes)."""
        with self.db() as c:
            novo = c.execute('INSERT INTO meta_pixel_envios(event_id,evento,criado,status) VALUES(?,?,?,?) '
                             'ON CONFLICT(event_id) DO NOTHING', (event_id, evento, agora, 'na_fila')).rowcount
            if novo:
                c.execute('DELETE FROM meta_pixel_envios WHERE rowid NOT IN (SELECT rowid FROM meta_pixel_envios '
                          'ORDER BY rowid DESC LIMIT ?)', (GUARDAR,))
        return bool(novo)

    def _marcar(self, event_id, status, erro=''):
        with self.db() as c:
            c.execute('UPDATE meta_pixel_envios SET status=?, erro=? WHERE event_id=?', (status, erro[:300], event_id))

    def receber_webhook(self, corpo, ip='', ua=''):
        """Chamado pelo POST /gancho/<código>. Nunca levanta exceção nem mexe na resposta do webhook."""
        try:
            if not isinstance(corpo, dict) or not corpo.get('meta_evento'):
                return 'sem_evento'
            item = (corpo, ip, ua, int(time.time()))
            if self.sincrono:
                return self.processar(*item)
            self.fila.put_nowait(item)
            self._garantir_thread()
            return 'enfileirado'
        except queue.Full:
            self.registrar('meta_pixel_fila_cheia', repetir=60)
        except Exception as e:
            self.registrar('meta_pixel_erro', repetir=60, classe=type(e).__name__)
        return 'erro'

    def _garantir_thread(self):
        with self._trava:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._trabalhar, name='meta-pixel', daemon=True)
                self._thread.start()

    def _trabalhar(self):
        while True:
            item = self.fila.get()
            try:
                self.processar(*item)
            except Exception as e:
                self.registrar('meta_pixel_erro', repetir=60, classe=type(e).__name__)
            finally:
                self.fila.task_done()

    def processar(self, corpo, ip, ua, agora):
        """Um pedido da fila: confere a chave, reserva o event_id e envia."""
        bruto = corpo.get('meta_evento')
        evento = nome_evento(bruto)
        cfg = self.config()
        if not cfg['ligado']:
            return 'desligado'
        event_id = str(corpo.get('event_id') or '').strip()
        if not EVENT_ID.fullmatch(event_id):
            event_id = uuid.uuid4().hex
        if not evento:
            if self._reservar(event_id, re.sub(r'[^A-Za-z]', '', str(bruto))[:40] or '?', agora):
                self._marcar(event_id, 'erro', 'Evento fora da lista: a Meta só recebe Lead ou CompleteRegistration.')
                self.registrar('meta_pixel_evento_invalido', repetir=60)
            return 'evento_invalido'
        if not self._reservar(event_id, evento, agora):
            return 'repetido'
        try:
            ev = montar_evento(evento, corpo, event_id, agora, ip, ua, cfg['site'])
        except ValueError as e:
            self._marcar(event_id, 'erro', str(e))
            return 'sem_dados'
        return self.enviar(event_id, evento, ev)

    def enviar(self, event_id, evento, ev):
        """POST em /{pixel_id}/events com o token no cabeçalho. Grava ok ou erro; nunca levanta."""
        token = ''
        try:
            cfg = self.config()
            try:
                _, cred = self.base.credenciais(cfg['conexao_id'])
            except FileNotFoundError:
                raise mk.ErroPlataforma('A conexão Meta escolhida foi removida. Escolha outra em "Pixel e eventos".') from None
            token = str((cred or {}).get('token') or '')
            pixel = self.base.meta_selecao(cfg['conexao_id'])['pixel_id']
            if not token or not PIXEL.fullmatch(pixel):
                raise mk.ErroPlataforma('Conexão Meta sem token ou sem pixel escolhido.')
            corpo = {'data': [ev]}
            if cfg['test_event_code']:
                corpo['test_event_code'] = cfg['test_event_code']
            r = mk.pedir(events_url(pixel), cab={'Authorization': 'Bearer ' + token}, corpo=corpo, nome='A Meta', timeout=20)
            r = r if isinstance(r, dict) else {}
            msgs = ' '.join(str(m) for m in r.get('messages') or [])[:200]
            if not str(r.get('events_received') or '0').isdigit() or int(r['events_received']) < 1:
                raise mk.ErroPlataforma('A Meta recebeu o pedido mas não contou o evento.' + (f' ({msgs})' if msgs else ''))
            self._marcar(event_id, 'ok')
            return 'ok'
        except (mk.ErroPlataforma, FileNotFoundError, ValueError, OSError, sqlite3.Error) as e:
            self._marcar(event_id, 'erro', mascarar(e, token))
            self.registrar('meta_pixel_erro', repetir=60, evento=evento, classe=type(e).__name__)
            return 'erro'
        except Exception as e:   # imprevisto: não quebra a fila; a mensagem fica só no log (classe), nunca o dado
            self._marcar(event_id, 'erro', f'Falha inesperada ao enviar ({type(e).__name__}). Veja o log do painel.')
            self.registrar('meta_pixel_erro', repetir=60, evento=evento, classe=type(e).__name__)
            return 'erro'

    def testar(self, codigo=''):
        """Evento de teste com dados fictícios. Exige o código de teste; devolve o envio (ok ou erro)."""
        codigo = mk.texto(codigo, 64, 'Código de teste')
        if codigo and not TESTE.fullmatch(codigo):
            raise ValueError('Código de teste inválido: use letras, números, - ou _.')
        cfg = self.config()
        if not cfg['conexao_id']:
            raise ValueError('Escolha a conexão Meta (com pixel) e salve antes de testar.')
        codigo = codigo or cfg['test_event_code']
        if not codigo:
            raise ValueError('Preencha o código de teste antes de enviar o evento de teste.')
        if codigo != cfg['test_event_code']:
            with self.db() as c:
                c.execute('UPDATE meta_pixel SET test_event_code=?, atualizado=? WHERE id=1', (codigo, int(time.time())))
        agora = int(time.time())
        event_id = 'teste-' + uuid.uuid4().hex
        self._reservar(event_id, 'Lead', agora)
        self.enviar(event_id, 'Lead', montar_evento('Lead', FICTICIO, event_id, agora))
        return self.envio(event_id)


# ---------------------------------------------------------------- HTTP do painel

def instalar(Handler, g):
    px = Pixel(g['_marketing_relatorios'], g['registrar'])
    g['_meta_integracao'] = px
    get0, post0 = Handler.do_GET, Handler.do_POST

    def nivel(quem, area):
        if not quem:
            return 0
        if quem['tipo'] == 'dono':
            return 3
        return g['_acessos_mod'].nivel(quem, area)   # só existe no painel com equipe: buscar na hora do pedido

    def responder(req, dados, codigo=200):
        return req.json(dados, codigo, extra={'Cache-Control': 'no-store, private'})

    def erro(req, causa):
        if isinstance(causa, PermissionError):
            codigo = 403
        elif isinstance(causa, FileNotFoundError):
            codigo = 404
        elif isinstance(causa, mk.ErroPlataforma):
            codigo = 502
        elif isinstance(causa, ValueError):
            codigo = 400
        else:
            return responder(req, {'success': False, 'erro': 'Pixel indisponível. Tente novamente.'}, 503)
        return responder(req, {'success': False, 'erro': str(causa)}, codigo)

    def get(req):
        url = urlsplit(req.path)
        if url.path != API:
            return get0(req)
        if not req.portaria(False):
            return
        quem = getattr(req, '_ac_quem', None)
        try:
            if nivel(quem, 'configuracoes') < 1 and nivel(quem, 'campanhas') < 1:
                raise PermissionError('Seu perfil não pode ver as conexões.')
            return responder(req, dict(px.status(), success=True, permissoes={'editar': nivel(quem, 'configuracoes') >= 3}))
        except (OSError, ValueError, sqlite3.Error) as causa:
            return erro(req, causa)

    def post(req):
        url = urlsplit(req.path)
        if url.path != API:
            return post0(req)
        if not req.portaria(True):
            return
        quem = getattr(req, '_ac_quem', None)
        try:
            tamanho = int(req.headers.get('Content-Length', '0'))
        except ValueError:
            tamanho = -1
        if not 0 < tamanho <= MAX_CORPO:
            req.close_connection = True
            return erro(req, ValueError('Pedido inválido.'))
        try:
            try:
                dados = json.loads(req.rfile.read(tamanho))
            except (ValueError, RecursionError):
                raise ValueError('Pedido inválido.') from None
            if not isinstance(dados, dict):
                raise ValueError('Pedido inválido.')
            if nivel(quem, 'configuracoes') < 3:
                raise PermissionError('Só quem administra Configurações pode mexer no Pixel.')
            acao = dados.get('acao')
            if acao == 'salvar':
                return responder(req, {'success': True, 'config': px.salvar(dados)})
            if acao == 'testar':
                return responder(req, {'success': True, 'envio': px.testar(dados.get('test_event_code'))})
            if acao == 'desconectar':
                return responder(req, {'success': True, 'config': px.desconectar()})
            raise ValueError('Ação inválida.')
        except (OSError, ValueError, sqlite3.Error) as causa:
            return erro(req, causa)

    Handler.do_GET, Handler.do_POST = get, post
    return px
