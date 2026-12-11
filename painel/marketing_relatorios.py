"""Marketing para quem presta serviço: conexões (Meta Ads, GoHighLevel, Google Ads, LinkedIn Ads),
clientes atendidos com suas contas e relatórios que juntam essas fontes com os dados do próprio painel.

As credenciais ficam criptografadas (Fernet) e nunca voltam para o navegador. Nada é enviado a clientes
daqui: "Enviar ao cliente" só prepara o texto na conversa, quem envia é a pessoa.
"""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken


PAGINA = '/marketing/painel'
API_CON = '/api/marketing/conexoes'
API_CLI = '/api/marketing/clientes'
API_VISAO = '/api/marketing/visao'
API_REL = '/api/relatorios'
API_META = '/api/marketing/meta'
ROTAS = (API_CON, API_CLI, API_VISAO, API_REL, API_META)
EMPRESA = 'empresa'
MAX_CORPO = 64_000
MAX_DIAS = 400
CACHE_SEG = 30 * 60
MODELOS = {'marketing': 'Marketing', 'vendas': 'Vendas', 'completo': 'Completo'}

# campo: (chave, rótulo, obrigatório, secreto)
PLATAFORMAS = {
    'meta': {
        'nome': 'Meta Ads', 'recurso': 'Conta de anúncios',
        'campos': [('token', 'Token de acesso (usuário do sistema do Gerenciador de Negócios)', True, True)],
        'ajuda': 'Crie um usuário do sistema no Gerenciador de Negócios, dê acesso às contas de anúncios dos clientes '
                 'e gere um token com a permissão ads_read.',
    },
    'ghl': {
        'nome': 'GoHighLevel', 'recurso': 'Subconta',
        'campos': [('token', 'Token da integração privada da subconta', True, True),
                   ('location_id', 'ID da subconta (Location ID)', True, False)],
        'ajuda': 'Na subconta do cliente: Configurações › Integrações privadas › Criar. Marque leitura de contatos, '
                 'oportunidades, calendários e pagamentos. Uma conexão por subconta.',
    },
    'google': {
        'nome': 'Google Ads', 'recurso': 'Conta de anúncios',
        'campos': [('developer_token', 'Token de desenvolvedor (aprovado)', True, True),
                   ('client_id', 'ID do cliente OAuth', True, False),
                   ('client_secret', 'Chave secreta do cliente OAuth', True, True),
                   ('refresh_token', 'Token de atualização (refresh token)', True, True),
                   ('login_customer_id', 'ID da conta administradora (MCC), se usar', False, False),
                   ('versao', 'Versão da API (ex.: v27)', False, False)],
        'ajuda': 'Precisa de um token de desenvolvedor aprovado pelo Google Ads e de um acesso OAuth com o escopo adwords.',
    },
    'linkedin': {
        'nome': 'LinkedIn Ads', 'recurso': 'Conta de anúncios',
        'campos': [('token', 'Token de acesso', True, True),
                   ('versao', 'Versão da API (AAAAMM)', False, False)],
        'ajuda': 'Precisa de um app aprovado no programa de API de marketing do LinkedIn com o escopo r_ads_reporting.',
    },
}
META_LEADS = ('lead', 'onsite_conversion.lead_grouped', 'offsite_conversion.fb_pixel_lead', 'onsite_web_lead')
META_COMPRAS = ('omni_purchase', 'purchase', 'offsite_conversion.fb_pixel_purchase')
META_CONVERSAS = ('onsite_conversion.messaging_conversation_started_7d',)
ID = re.compile(r'[0-9a-f]{32}')
RECURSO = re.compile(r'[A-Za-z0-9_:.-]{1,80}')


class ErroPlataforma(ValueError):
    pass


class IAIndisponivel(RuntimeError):
    pass


class SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# ---------------------------------------------------------------- validação

def texto(valor, limite, nome, obrigatorio=False):
    if valor is None:
        valor = ''
    if not isinstance(valor, str) or len(valor) > limite or '\x00' in valor:
        raise ValueError(f'{nome} deve ter até {limite} caracteres.')
    valor = valor.strip()
    if obrigatorio and not valor:
        raise ValueError(f'Preencha o campo {nome.lower()}.')
    return valor


def identificador(valor, nome='Identificador'):
    if not isinstance(valor, str) or not ID.fullmatch(valor):
        raise ValueError(f'{nome} inválido.')
    return valor


def periodo(de, ate):
    try:
        d0, d1 = date.fromisoformat(str(de)), date.fromisoformat(str(ate))
    except ValueError:
        raise ValueError('Informe datas válidas para o período.') from None
    if d0 > d1:
        raise ValueError('A data inicial é depois da final.')
    if (d1 - d0).days > MAX_DIAS:
        raise ValueError(f'Escolha um período de até {MAX_DIAS} dias.')
    if d0 > date.today():
        raise ValueError('O período começa no futuro.')
    return d0.isoformat(), d1.isoformat()


def _num(v, padrao=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return padrao


def _div(a, b):
    return round(a / b, 4) if a and b else None


def linkedin_versao_padrao(hoje=None):
    hoje = hoje or date.today()
    ano, mes = hoje.year, hoje.month - 1
    if mes == 0:
        ano, mes = ano - 1, 12
    return f'{ano}{mes:02d}'


# ---------------------------------------------------------------- HTTP

def _detalhe(bruto):
    try:
        d = json.loads(bruto)
    except (ValueError, TypeError):
        return ''
    m = ''
    if isinstance(d, dict):
        e = d.get('error')
        if isinstance(e, dict):
            m = e.get('message') or e.get('error_user_msg') or ''
        elif isinstance(e, str):
            m = d.get('error_description') or e
        m = m or d.get('message') or ''
        if isinstance(m, list):
            m = '; '.join(map(str, m))
    m = re.sub(r'\s+', ' ', str(m)).strip()[:220]
    return f' Detalhe: {m}' if m else ''


EXTRAS_OAUTH = ('refresh_token', 'expira', 'origem')   # guardados junto das credenciais, vindos do login por OAuth


def pedir(url, *, cab=None, corpo=None, formulario=False, metodo=None, nome='A plataforma', timeout=25):
    """GET/POST JSON sem seguir redirecionamentos. Erros viram ErroPlataforma com uma mensagem legível."""
    if os.environ.get('MARK_META_MOCK') == '1' and 'graph.facebook.com' in url:
        if '/me/businesses' in url:
            return {'data': [{'id': '1001', 'name': 'BM Fictícia'}]}
        if '/owned_ad_accounts' in url or '/client_ad_accounts' in url:
            return {'data': [{'id': 'act_2001', 'name': 'Conta Demonstração BR', 'currency': 'BRL', 'account_status': 1}]}
        if '/adspixels' in url:
            return {'data': [{'id': '3001', 'name': 'Pixel Loja Exemplo'}]}
        if '/insights' in url:
            return {'data': [{'campaign_name': 'Captação Dezembro', 'adset_name': 'Brasil amplo', 'ad_name': 'Oferta A',
                              'spend': '820', 'impressions': '18000', 'reach': '12000', 'clicks': '932',
                              'inline_link_clicks': '840', 'ctr': '5.18', 'cpc': '0.88', 'cpm': '45.55',
                              'actions': [{'action_type': 'lead', 'value': '58'}], 'account_currency': 'BRL'}]}
        if '/me/adaccounts' in url:
            return {'data': [{'id': 'act_2001', 'name': 'Conta Demonstração BR', 'currency': 'BRL', 'account_status': 1}]}
        if '/owned_pixels' in url:
            return {'data': [{'id': '3001', 'name': 'Pixel Loja Exemplo'}]}
    cabecalhos = {'Accept': 'application/json', 'User-Agent': 'painel-crm/1.0'}
    cabecalhos.update(cab or {})
    dados = None
    if corpo is not None:
        cabecalhos['Content-Type'] = 'application/x-www-form-urlencoded' if formulario else 'application/json'
        dados = (urlencode(corpo) if formulario else json.dumps(corpo, ensure_ascii=False)).encode()
    try:
        with build_opener(SemRedirecionamento()).open(Request(url, data=dados, headers=cabecalhos, method=metodo),
                                                      timeout=timeout) as r:
            bruto = r.read(12_000_000)
    except HTTPError as e:
        try:
            det = _detalhe(e.read(40_000))
        except OSError:
            det = ''
        if e.code in (401, 403):
            raise ErroPlataforma(f'{nome} recusou o acesso ({e.code}). Confira o token e as permissões.{det}') from None
        if e.code == 429:
            raise ErroPlataforma(f'{nome} pediu uma pausa (limite de uso). Tente de novo em alguns minutos.') from None
        raise ErroPlataforma(f'{nome} recusou o pedido ({e.code}).{det}') from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise ErroPlataforma(f'{nome} não respondeu. Tente novamente.') from None
    try:
        return json.loads(bruto or b'{}')
    except ValueError:
        raise ErroPlataforma(f'{nome} respondeu num formato inesperado.') from None


# ---------------------------------------------------------------- ponte central de login (marketing_oauth.py)

PONTE_PADRAO = 'https://whatsapp.mktcommarcos.com.br'
PONTE_BASE = re.compile(r'(https://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?|http://(localhost|127\.0\.0\.1)(:[0-9]{1,5})?)')
_ponte_cache = {}
_ponte_trava = threading.Lock()


def ponte_url():
    """Endereço da ponte central que esta instalação usa. Vazio = desligada (MARK_PONTE_OAUTH_URL='')."""
    v = os.environ.get('MARK_PONTE_OAUTH_URL')
    v = PONTE_PADRAO if v is None else v.strip().rstrip('/')
    return v if v and PONTE_BASE.fullmatch(v) else ''


def ponte_renovar(provedor, refresh_token):
    """Conexão feita pela ponte: quem tem a chave secreta do app é o painel central, então ele renova o acesso.
    Guarda o token novo só na memória, até perto de vencer."""
    base = ponte_url()
    if not base:
        raise ErroPlataforma('Esta conexão foi feita pelo login central, que está desligado aqui. Conecte de novo.')
    chave = hashlib.sha256(f'{provedor}:{refresh_token}'.encode()).hexdigest()
    agora = time.time()
    with _ponte_trava:
        c = _ponte_cache.get(chave)
        if c and c[1] > agora + 60:
            return c[0]
    d = pedir(base + '/ponte/oauth/renovar', corpo={'provedor': provedor, 'refresh_token': refresh_token},
              nome='O login central')
    tok = d.get('access_token')
    if not isinstance(tok, str) or not tok:
        raise ErroPlataforma('O login central não renovou o acesso. Clique em "Entrar" de novo.')
    expira = int(d['expira']) if str(d.get('expira') or '').isdigit() else int(agora) + 3000
    with _ponte_trava:
        if len(_ponte_cache) > 200:
            for k in [k for k, v in _ponte_cache.items() if v[1] <= agora] or list(_ponte_cache)[:100]:
                _ponte_cache.pop(k, None)
        _ponte_cache[chave] = (tok, expira)
    return tok


# ---------------------------------------------------------------- Meta Ads

def meta_url(caminho, **params):
    versao = os.environ.get('MARK_META_GRAPH_VERSION', 'v27.0')
    return f'https://graph.facebook.com/{versao}/{caminho}?' + urlencode(params)


def meta_get(cred, caminho, **params):
    return pedir(meta_url(caminho, **params), cab={'Authorization': 'Bearer ' + cred['token']}, nome='A Meta')


def meta_lista(cred, caminho, **params):
    """Lista paginada do Graph, limitada e sem devolver tokens ao navegador."""
    saida, url = [], meta_url(caminho, limit=100, **params)
    for _ in range(8):
        r = pedir(url, cab={'Authorization': 'Bearer ' + cred['token']}, nome='A Meta')
        for item in r.get('data') or []:
            if isinstance(item, dict) and RECURSO.fullmatch(str(item.get('id') or '')):
                saida.append({'id': str(item['id']), 'nome': str(item.get('name') or item['id'])[:160]})
        url = (r.get('paging') or {}).get('next')
        if not url or not str(url).startswith('https://graph.facebook.com/'):
            break
    return saida[:500]


def meta_bms(cred):
    return meta_lista(cred, 'me/businesses', fields='id,name')


def meta_contas_bm(cred, business_id):
    identificador_meta = str(business_id or '')
    if not RECURSO.fullmatch(identificador_meta):
        raise ValueError('BM inválida.')
    saida = []
    for rel in ('owned_ad_accounts', 'client_ad_accounts'):
        try:
            saida.extend(meta_lista(cred, f'{identificador_meta}/{rel}', fields='id,name,currency,account_status'))
        except ErroPlataforma:
            if rel == 'owned_ad_accounts':
                raise
    vistos = set()
    return [x for x in saida if not (x['id'] in vistos or vistos.add(x['id']))]


def meta_pixels(cred, conta_id):
    if not RECURSO.fullmatch(str(conta_id or '')):
        raise ValueError('Conta de anúncios inválida.')
    return meta_lista(cred, f'{conta_id}/adspixels', fields='id,name')


def meta_recursos(cred):
    contas, url = [], meta_url('me/adaccounts', fields='id,name,currency,account_status', limit=200)
    for _ in range(5):
        r = pedir(url, cab={'Authorization': 'Bearer ' + cred['token']}, nome='A Meta')
        for c in r.get('data') or []:
            if RECURSO.fullmatch(str(c.get('id', ''))):
                inativa = '' if c.get('account_status') in (1, None) else ' · inativa'
                contas.append({'id': c['id'], 'nome': f"{c.get('name') or c['id']} ({c.get('currency') or '—'}){inativa}"})
        url = (r.get('paging') or {}).get('next')
        if not url or not str(url).startswith('https://graph.facebook.com/'):
            break
    return contas


def meta_linha(r):
    acoes = {a.get('action_type'): _num(a.get('value')) for a in r.get('actions') or [] if isinstance(a, dict)}
    valores = {a.get('action_type'): _num(a.get('value')) for a in r.get('action_values') or [] if isinstance(a, dict)}
    pega = lambda d, chaves: next((d[k] for k in chaves if d.get(k)), 0.0)
    gasto, leads = _num(r.get('spend')), pega(acoes, META_LEADS)
    conversas, compras, receita = pega(acoes, META_CONVERSAS), pega(acoes, META_COMPRAS), pega(valores, META_COMPRAS)
    resultados = leads + conversas
    return {
        'gasto': round(gasto, 2), 'impressoes': int(_num(r.get('impressions'))), 'alcance': int(_num(r.get('reach'))),
        'frequencia': round(_num(r.get('frequency')), 2), 'cliques': int(_num(r.get('clicks'))),
        'cliques_link': int(_num(r.get('inline_link_clicks'))), 'ctr': round(_num(r.get('ctr')), 2),
        'cpc': round(_num(r.get('cpc')), 2), 'cpm': round(_num(r.get('cpm')), 2),
        'leads': int(leads), 'conversas': int(conversas), 'compras': int(compras), 'receita': round(receita, 2),
        'resultados': int(resultados), 'custo_resultado': _div(gasto, resultados), 'custo_lead': _div(gasto, leads),
        'roas': _div(receita, gasto), 'moeda': r.get('account_currency') or '',
    }


META_CAMPOS = ('spend,impressions,reach,frequency,clicks,inline_link_clicks,ctr,cpc,cpm,actions,action_values')


def meta_metricas(cred, conta, de, ate, completo=True):
    tr = json.dumps({'since': de, 'until': ate})
    pedido = lambda **p: (meta_get(cred, f'{conta}/insights', time_range=tr, limit=100, **p).get('data') or [])
    total = pedido(level='account', fields=META_CAMPOS + ',account_currency')
    saida = {'total': meta_linha(total[0] if total else {})}
    if not completo:
        return saida
    partes = {
        'campanhas': dict(level='campaign', fields='campaign_name,' + META_CAMPOS),
        'conjuntos': dict(level='adset', fields='adset_name,campaign_name,' + META_CAMPOS),
        'anuncios': dict(level='ad', fields='ad_name,adset_name,' + META_CAMPOS),
        'idade': dict(level='account', fields=META_CAMPOS, breakdowns='age'),
        'genero': dict(level='account', fields=META_CAMPOS, breakdowns='gender'),
        'regiao': dict(level='account', fields=META_CAMPOS, breakdowns='region'),
        'posicionamento': dict(level='account', fields=META_CAMPOS, breakdowns='publisher_platform,platform_position'),
    }
    rotulo = {
        'campanhas': lambda r: r.get('campaign_name'), 'conjuntos': lambda r: r.get('adset_name'),
        'anuncios': lambda r: r.get('ad_name'), 'idade': lambda r: r.get('age'),
        'genero': lambda r: {'male': 'Masculino', 'female': 'Feminino'}.get(r.get('gender'), 'Não informado'),
        'regiao': lambda r: r.get('region'),
        'posicionamento': lambda r: f"{r.get('publisher_platform', '')} · {r.get('platform_position', '')}".replace('_', ' '),
    }
    avisos = []

    def um(chave):
        try:
            linhas = [dict(meta_linha(r), nome=str(rotulo[chave](r) or '—')[:120]) for r in pedido(**partes[chave])]
            return chave, sorted(linhas, key=lambda x: -x['gasto'])[:25]
        except ErroPlataforma as e:
            avisos.append(f'{chave}: {e}')
            return chave, None

    with ThreadPoolExecutor(max_workers=4) as ex:
        for chave, linhas in ex.map(um, partes):
            saida[chave] = linhas
    if avisos:
        saida['avisos'] = avisos
    return saida


# ---------------------------------------------------------------- GoHighLevel

GHL = 'https://services.leadconnectorhq.com'


def ghl_cab(cred):
    return {'Authorization': 'Bearer ' + cred['token'], 'Version': '2021-07-28'}


def ghl_recursos(cred):
    loc = cred['location_id']
    r = pedir(f'{GHL}/locations/{quote(loc, safe="")}', cab=ghl_cab(cred), nome='O GoHighLevel')
    nome = ((r.get('location') or {}).get('name')) or loc
    return [{'id': loc, 'nome': str(nome)[:120]}]


def _ghl_dia(valor):
    """createdAt pode vir como ISO ou milissegundos."""
    if valor in (None, ''):
        return ''
    if isinstance(valor, (int, float)) or str(valor).isdigit():
        return datetime.fromtimestamp(int(valor) / 1000).date().isoformat()
    return str(valor)[:10]


def ghl_metricas(cred, loc, de, ate, completo=True):
    cab, nome, saida, avisos = ghl_cab(cred), 'O GoHighLevel', {}, []
    try:
        r = pedir(f'{GHL}/contacts/search', cab=cab, nome=nome, corpo={
            'locationId': loc, 'page': 1, 'pageLimit': 1,
            'filters': [{'field': 'dateAdded', 'operator': 'range',
                         'value': {'gte': de + 'T00:00:00Z', 'lte': ate + 'T23:59:59Z'}}]})
        saida['contatos_novos'] = int(_num(r.get('total')))
    except ErroPlataforma as e:
        avisos.append(f'contatos: {e}')
    try:
        etapas = {}
        for p in pedir(f'{GHL}/opportunities/pipelines?' + urlencode({'locationId': loc}), cab=cab, nome=nome).get('pipelines') or []:
            for s in p.get('stages') or []:
                etapas[s.get('id')] = f"{p.get('name', '')} › {s.get('name', '')}"
        ops, cheio = [], False
        for pagina in range(1, 21):
            r = pedir(f'{GHL}/opportunities/search?' + urlencode({'location_id': loc, 'limit': 100, 'page': pagina}),
                      cab=cab, nome=nome)
            lote = r.get('opportunities') or []
            ops += lote
            if len(lote) < 100:
                break
        else:
            cheio = True
        criadas = [o for o in ops if de <= _ghl_dia(o.get('createdAt')) <= ate]
        fechou = lambda o: de <= _ghl_dia(o.get('lastStatusChangeAt') or o.get('updatedAt')) <= ate
        ganhas = [o for o in ops if o.get('status') == 'won' and fechou(o)]
        perdidas = [o for o in ops if o.get('status') in ('lost', 'abandoned') and fechou(o)]
        por_etapa = {}
        for o in ops:
            if o.get('status') == 'open':
                k = etapas.get(o.get('pipelineStageId'), 'Etapa sem nome')
                d = por_etapa.setdefault(k, {'nome': k, 'qtd': 0, 'valor': 0.0})
                d['qtd'] += 1
                d['valor'] += _num(o.get('monetaryValue'))
        saida['oportunidades'] = {
            'criadas': len(criadas), 'valor_criadas': round(sum(_num(o.get('monetaryValue')) for o in criadas), 2),
            'ganhas': len(ganhas), 'valor_ganho': round(sum(_num(o.get('monetaryValue')) for o in ganhas), 2),
            'perdidas': len(perdidas), 'valor_perdido': round(sum(_num(o.get('monetaryValue')) for o in perdidas), 2),
            'abertas_por_etapa': sorted(por_etapa.values(), key=lambda x: -x['qtd'])[:20],
        }
        if cheio:
            avisos.append('oportunidades: a subconta tem mais de 2.000 oportunidades; contamos as 2.000 mais recentes.')
    except ErroPlataforma as e:
        avisos.append(f'oportunidades: {e}')
    if completo:
        try:
            ini = int(datetime.fromisoformat(de).timestamp() * 1000)
            fim = int((datetime.fromisoformat(ate) + timedelta(days=1)).timestamp() * 1000) - 1
            cals = pedir(f'{GHL}/calendars/?' + urlencode({'locationId': loc}), cab=cab, nome=nome).get('calendars') or []
            status = {}
            for c in cals[:15]:
                eventos = pedir(f'{GHL}/calendars/events?' + urlencode({'locationId': loc, 'calendarId': c.get('id', ''),
                                                                        'startTime': ini, 'endTime': fim}),
                                cab=cab, nome=nome).get('events') or []
                for ev in eventos:
                    k = ev.get('appointmentStatus') or 'outro'
                    status[k] = status.get(k, 0) + 1
            saida['agendamentos'] = {'total': sum(status.values()), 'por_status': status}
        except ErroPlataforma as e:
            avisos.append(f'agendamentos: {e}')
        try:
            pagos, total = 0, 0.0
            for offset in range(0, 1000, 100):
                r = pedir(f'{GHL}/payments/transactions?' + urlencode({
                    'altId': loc, 'altType': 'location', 'startAt': de, 'endAt': ate, 'limit': 100, 'offset': offset}),
                    cab=cab, nome=nome)
                lote = r.get('data') or []
                for t in lote:
                    if t.get('status') in ('succeeded', 'paid', 'success'):
                        pagos += 1
                        total += _num(t.get('amount'))
                if len(lote) < 100:
                    break
            saida['pagamentos'] = {'qtd': pagos, 'valor': round(total, 2)}
        except ErroPlataforma as e:
            avisos.append(f'pagamentos: {e}')
    if avisos:
        saida['avisos'] = avisos
    if not any(k in saida for k in ('contatos_novos', 'oportunidades', 'agendamentos', 'pagamentos')):
        raise ErroPlataforma(avisos[0].split(': ', 1)[-1] if avisos else 'O GoHighLevel não devolveu dados.')
    return saida


# ---------------------------------------------------------------- Google Ads

def google_base(cred):
    versao = (cred.get('versao') or os.environ.get('MARK_GOOGLE_ADS_VERSION') or 'v27').strip()
    if not re.fullmatch(r'v\d{1,3}', versao):
        raise ValueError('Versão da API do Google Ads inválida (ex.: v27).')
    return f'https://googleads.googleapis.com/{versao}'


def google_cab(cred):
    if cred.get('origem') == 'ponte':      # login pela ponte central: a chave secreta do app fica lá
        tok = ponte_renovar('google', cred['refresh_token'])
    else:
        tok = pedir('https://oauth2.googleapis.com/token', formulario=True, nome='O Google', corpo={
            'grant_type': 'refresh_token', 'client_id': cred['client_id'], 'client_secret': cred['client_secret'],
            'refresh_token': cred['refresh_token']}).get('access_token')
    if not tok:
        raise ErroPlataforma('O Google não liberou o acesso. Confira o OAuth e o refresh token.')
    cab = {'Authorization': 'Bearer ' + tok, 'developer-token': cred['developer_token']}
    mcc = re.sub(r'\D', '', cred.get('login_customer_id') or '')
    if mcc:
        cab['login-customer-id'] = mcc
    return cab


def google_busca(cred, cab, cliente, consulta):
    linhas, token = [], None
    for _ in range(10):
        corpo = {'query': consulta}
        if token:
            corpo['pageToken'] = token
        r = pedir(f'{google_base(cred)}/customers/{cliente}/googleAds:search', cab=cab, corpo=corpo, nome='O Google Ads')
        linhas += r.get('results') or []
        token = r.get('nextPageToken')
        if not token:
            break
    return linhas


def google_recursos(cred):
    cab = google_cab(cred)
    nomes = pedir(f'{google_base(cred)}/customers:listAccessibleCustomers', cab=cab, nome='O Google Ads').get('resourceNames') or []
    contas = []
    for rn in nomes[:30]:
        cid = rn.split('/')[-1]
        if not cid.isdigit():
            continue
        nome = cid
        try:
            r = google_busca(cred, cab, cid, 'SELECT customer.descriptive_name, customer.currency_code FROM customer LIMIT 1')
            c = (r[0] if r else {}).get('customer') or {}
            nome = f"{c.get('descriptiveName') or cid} ({c.get('currencyCode') or '—'})"
        except ErroPlataforma:
            pass
        contas.append({'id': cid, 'nome': nome})
    return contas


def google_linha(r):
    m = r.get('metrics') or {}
    gasto = _num(m.get('costMicros')) / 1e6
    conv, valor = _num(m.get('conversions')), _num(m.get('conversionsValue'))
    cliques, imp = int(_num(m.get('clicks'))), int(_num(m.get('impressions')))
    return {'gasto': round(gasto, 2), 'impressoes': imp, 'cliques': cliques, 'ctr': round(_num(m.get('ctr')) * 100, 2),
            'cpc': round(_num(m.get('averageCpc')) / 1e6, 2), 'cpm': round(_num(m.get('averageCpm')) / 1e6, 2),
            'conversoes': round(conv, 2), 'valor_conversoes': round(valor, 2), 'resultados': round(conv, 2),
            'custo_resultado': _div(gasto, conv), 'roas': _div(valor, gasto)}


GOOGLE_M = ('metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.ctr, metrics.average_cpc, '
            'metrics.average_cpm, metrics.conversions, metrics.conversions_value')


def google_metricas(cred, cliente, de, ate, completo=True):
    if not re.fullmatch(r'\d{4,14}', cliente):
        raise ValueError('Conta do Google Ads inválida.')
    cab, onde = google_cab(cred), f"WHERE segments.date BETWEEN '{de}' AND '{ate}'"
    total = google_busca(cred, cab, cliente, f'SELECT customer.currency_code, {GOOGLE_M} FROM customer {onde}')
    soma = {}
    for r in total:
        for k, v in (r.get('metrics') or {}).items():
            if k in ('costMicros', 'impressions', 'clicks', 'conversions', 'conversionsValue'):
                soma[k] = soma.get(k, 0) + _num(v)
    t = google_linha({'metrics': soma})
    t['ctr'] = round(_div(t['cliques'], t['impressoes']) * 100, 2) if t['impressoes'] else 0
    t['cpc'] = _div(t['gasto'], t['cliques']) or 0
    t['cpm'] = round(t['gasto'] / t['impressoes'] * 1000, 2) if t['impressoes'] else 0
    t['moeda'] = ((total[0] if total else {}).get('customer') or {}).get('currencyCode', '')
    saida = {'total': t}
    if completo:
        avisos = []
        for chave, consulta, nome in (
                ('campanhas', f'SELECT campaign.name, {GOOGLE_M} FROM campaign {onde} ORDER BY metrics.cost_micros DESC LIMIT 25',
                 lambda r: (r.get('campaign') or {}).get('name')),
                ('dispositivos', f'SELECT segments.device, {GOOGLE_M} FROM customer {onde}',
                 lambda r: (r.get('segments') or {}).get('device'))):
            try:
                saida[chave] = [dict(google_linha(r), nome=str(nome(r) or '—')[:120])
                                for r in google_busca(cred, cab, cliente, consulta)]
            except ErroPlataforma as e:
                avisos.append(f'{chave}: {e}')
        if avisos:
            saida['avisos'] = avisos
    return saida


# ---------------------------------------------------------------- LinkedIn Ads

LI = 'https://api.linkedin.com/rest'


def linkedin_cab(cred):
    versao = (cred.get('versao') or os.environ.get('MARK_LINKEDIN_VERSION') or linkedin_versao_padrao()).strip()
    if not re.fullmatch(r'20\d{4}', versao):
        raise ValueError('Versão da API do LinkedIn inválida (use AAAAMM).')
    tok = cred['token']
    if (cred.get('origem') == 'ponte' and cred.get('refresh_token') and str(cred.get('expira') or '').isdigit()
            and int(cred['expira']) < time.time() + 300):
        tok = ponte_renovar('linkedin', cred['refresh_token'])   # venceu: a ponte central renova
    return {'Authorization': 'Bearer ' + tok,'LinkedIn-Version': versao, 'X-Restli-Protocol-Version': '2.0.0'}


def linkedin_recursos(cred):
    r = pedir(f'{LI}/adAccounts?q=search', cab=linkedin_cab(cred), nome='O LinkedIn')
    return [{'id': str(c.get('id')), 'nome': f"{c.get('name') or c.get('id')} ({c.get('currency') or '—'})"}
            for c in r.get('elements') or [] if str(c.get('id', '')).isdigit()]


def linkedin_linha(r):
    gasto = _num(r.get('costInLocalCurrency'))
    imp, cliques = int(_num(r.get('impressions'))), int(_num(r.get('clicks')))
    leads, conv = int(_num(r.get('oneClickLeads'))), int(_num(r.get('externalWebsiteConversions')))
    return {'gasto': round(gasto, 2), 'impressoes': imp, 'cliques': cliques,
            'ctr': round(cliques / imp * 100, 2) if imp else 0, 'cpc': _div(gasto, cliques) or 0,
            'cpm': round(gasto / imp * 1000, 2) if imp else 0, 'leads': leads, 'conversoes': conv,
            'resultados': leads + conv, 'custo_resultado': _div(gasto, leads + conv), 'custo_lead': _div(gasto, leads)}


def linkedin_metricas(cred, conta, de, ate, completo=True):
    if not conta.isdigit():
        raise ValueError('Conta do LinkedIn inválida.')
    d0, d1 = date.fromisoformat(de), date.fromisoformat(ate)
    faixa = (f'(start:(year:{d0.year},month:{d0.month},day:{d0.day}),'
             f'end:(year:{d1.year},month:{d1.month},day:{d1.day}))')
    urn = quote(f'urn:li:sponsoredAccount:{conta}', safe='')
    campos = 'costInLocalCurrency,impressions,clicks,oneClickLeads,externalWebsiteConversions,pivotValues'
    cab = linkedin_cab(cred)
    r = pedir(f'{LI}/adAnalytics?q=analytics&pivot=CAMPAIGN&timeGranularity=ALL&dateRange={faixa}'
              f'&accounts=List({urn})&fields={campos}', cab=cab, nome='O LinkedIn')
    linhas = r.get('elements') or []
    nomes = {}
    if completo and linhas:
        try:
            for c in pedir(f'{LI}/adAccounts/{conta}/adCampaigns?q=search', cab=cab, nome='O LinkedIn').get('elements') or []:
                nomes[f"urn:li:sponsoredCampaign:{c.get('id')}"] = c.get('name')
        except ErroPlataforma:
            pass
    soma = {}
    for x in linhas:
        for k in ('costInLocalCurrency', 'impressions', 'clicks', 'oneClickLeads', 'externalWebsiteConversions'):
            soma[k] = soma.get(k, 0) + _num(x.get(k))
    saida = {'total': linkedin_linha(soma)}
    if completo:
        saida['campanhas'] = sorted(
            (dict(linkedin_linha(x), nome=str(nomes.get((x.get('pivotValues') or [''])[0]) or (x.get('pivotValues') or ['—'])[0])[:120])
             for x in linhas), key=lambda x: -x['gasto'])[:25]
    return saida


ADAPTADORES = {
    'meta': (meta_recursos, meta_metricas), 'ghl': (ghl_recursos, ghl_metricas),
    'google': (google_recursos, google_metricas), 'linkedin': (linkedin_recursos, linkedin_metricas),
}


# ---------------------------------------------------------------- armazenamento

class Marketing:
    def __init__(self, pasta):
        pasta = Path(pasta)
        self.arquivo = pasta / 'marketing_relatorios.db'
        self.chave = pasta / 'marketing_relatorios.key'
        self._f = None
        with self.db() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS conexoes(id TEXT PRIMARY KEY, plataforma TEXT NOT NULL, nome TEXT NOT NULL,
              credenciais BLOB NOT NULL, publico TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'nova',
              erro TEXT NOT NULL DEFAULT '', recursos TEXT NOT NULL DEFAULT '[]', criado INTEGER NOT NULL, testado INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS clientes(id TEXT PRIMARY KEY, nome TEXT NOT NULL, crm_cliente_id TEXT NOT NULL DEFAULT '',
              jid TEXT NOT NULL DEFAULT '', notas TEXT NOT NULL DEFAULT '', arquivado INTEGER NOT NULL DEFAULT 0,
              criado INTEGER NOT NULL, atualizado INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS vinculos(id TEXT PRIMARY KEY, cliente_id TEXT NOT NULL, conexao_id TEXT NOT NULL,
              recurso_id TEXT NOT NULL, recurso_nome TEXT NOT NULL, UNIQUE(cliente_id, conexao_id, recurso_id));
            CREATE TABLE IF NOT EXISTS relatorios(id TEXT PRIMARY KEY, cliente_id TEXT NOT NULL, de TEXT NOT NULL, ate TEXT NOT NULL,
              modelo TEXT NOT NULL, titulo TEXT NOT NULL, dados TEXT NOT NULL, autor TEXT NOT NULL, criado INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS cache(chave TEXT PRIMARY KEY, valor TEXT NOT NULL, criado INTEGER NOT NULL);''')
            c.executescript('''
            CREATE TABLE IF NOT EXISTS meta_selecoes(
              conexao_id TEXT PRIMARY KEY, business_id TEXT NOT NULL DEFAULT '', business_nome TEXT NOT NULL DEFAULT '',
              conta_id TEXT NOT NULL DEFAULT '', conta_nome TEXT NOT NULL DEFAULT '', pixel_id TEXT NOT NULL DEFAULT '',
              pixel_nome TEXT NOT NULL DEFAULT '', atualizado INTEGER NOT NULL DEFAULT 0);
            ''')

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def cripto(self):
        if self._f is None:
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

    # ---- conexões
    @staticmethod
    def _conexao(r):
        p = PLATAFORMAS[r['plataforma']]
        return {'id': r['id'], 'plataforma': r['plataforma'], 'plataforma_nome': p['nome'], 'nome': r['nome'],
                'publico': json.loads(r['publico']), 'status': r['status'], 'erro': r['erro'],
                'recursos': json.loads(r['recursos']), 'testado': r['testado'], 'criado': r['criado']}

    def conexoes(self):
        with self.db() as c:
            return [self._conexao(r) for r in c.execute('SELECT * FROM conexoes ORDER BY plataforma, nome')]

    def credenciais(self, id_):
        with self.db() as c:
            r = c.execute('SELECT * FROM conexoes WHERE id=?', (identificador(id_, 'Conexão'),)).fetchone()
        if not r:
            raise FileNotFoundError('Conexão não encontrada.')
        try:
            cred = json.loads(self.cripto().decrypt(r['credenciais']))
        except InvalidToken:
            raise ErroPlataforma('Não foi possível abrir as credenciais. Cadastre a conexão de novo.') from None
        return r['plataforma'], cred

    def meta_selecao(self, conexao_id):
        identificador(conexao_id, 'Conexão')
        with self.db() as c:
            r = c.execute('SELECT * FROM meta_selecoes WHERE conexao_id=?', (conexao_id,)).fetchone()
        return dict(r) if r else {'conexao_id': conexao_id, 'business_id': '', 'business_nome': '',
                                  'conta_id': '', 'conta_nome': '', 'pixel_id': '', 'pixel_nome': '', 'atualizado': 0}

    def salvar_meta_selecao(self, dados):
        conexao_id = identificador(dados.get('conexao_id'), 'Conexão')
        plataforma, cred = self.credenciais(conexao_id)
        if plataforma != 'meta' or not cred.get('token'):
            raise ValueError('Conexão Meta inválida ou sem token.')
        campos = {}
        for chave, nome, limite in (
            ('business_id', 'BM', 80), ('business_nome', 'nome da BM', 160),
            ('conta_id', 'conta de anúncios', 80), ('conta_nome', 'nome da conta', 160),
            ('pixel_id', 'pixel/conjunto de dados', 80), ('pixel_nome', 'nome do pixel', 160)):
            campos[chave] = texto(dados.get(chave), limite, nome, obrigatorio=chave.endswith('_id'))
        agora = int(time.time())
        with self.db() as c:
            c.execute('''INSERT INTO meta_selecoes(conexao_id,business_id,business_nome,conta_id,conta_nome,pixel_id,pixel_nome,atualizado)
                         VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(conexao_id) DO UPDATE SET business_id=excluded.business_id,
                         business_nome=excluded.business_nome,conta_id=excluded.conta_id,conta_nome=excluded.conta_nome,
                         pixel_id=excluded.pixel_id,pixel_nome=excluded.pixel_nome,atualizado=excluded.atualizado''',
                      (conexao_id, campos['business_id'], campos['business_nome'], campos['conta_id'], campos['conta_nome'],
                       campos['pixel_id'], campos['pixel_nome'], agora))
        return self.meta_selecao(conexao_id)

    def meta_selecoes(self):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM meta_selecoes ORDER BY atualizado DESC')]

    def salvar_conexao(self, dados):
        plataforma = dados.get('plataforma')
        if plataforma not in PLATAFORMAS:
            raise ValueError('Escolha a plataforma.')
        nome = texto(dados.get('nome'), 80, 'Nome', obrigatorio=True)
        id_ = dados.get('id')
        antigas = {}
        if id_:
            p0, antigas = self.credenciais(id_)
            if p0 != plataforma:
                raise ValueError('Não dá para trocar a plataforma de uma conexão.')
        valores = dados.get('credenciais') or {}
        if not isinstance(valores, dict):
            raise ValueError('Credenciais inválidas.')
        cred, publico = {}, {}
        novo_segredo = False
        # login pela ponte central: a chave secreta do app fica no painel central, não aqui
        via_ponte = (valores.get('origem') or antigas.get('origem')) == 'ponte'
        for chave, rotulo, obrig, secreto in PLATAFORMAS[plataforma]['campos']:
            v = texto(valores.get(chave), 4000, rotulo)
            if secreto and v and v != antigas.get(chave):
                novo_segredo = True
            if not v and secreto:
                v = antigas.get(chave, '')   # campo secreto em branco ao editar = manter o atual
            if obrig and not v and not (via_ponte and chave == 'client_secret'):
                raise ValueError(f'Preencha: {rotulo}.')
            if v:
                cred[chave] = v
                publico[chave] = ('••••' + v[-4:]) if secreto and len(v) > 8 else ('••••' if secreto else v)
        # Chaves extras do login com Facebook/Google/LinkedIn (renovação, validade, origem) ficam guardadas.
        # As vindas no pedido valem; senão mantém as antigas, a não ser que a pessoa tenha colado um segredo novo.
        campos = {c[0] for c in PLATAFORMAS[plataforma]['campos']}
        for chave in EXTRAS_OAUTH:
            if chave in campos:
                continue
            v = valores.get(chave)
            v = str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) else ''
            if not v and not novo_segredo:
                v = str(antigas.get(chave) or '')
            if v and len(v) <= 4000:
                cred[chave] = v
                if chave in ('expira', 'origem'):
                    publico[chave] = v
        bloco = self.cripto().encrypt(json.dumps(cred).encode())
        agora = int(time.time())
        with self.db() as c:
            if id_:
                c.execute("UPDATE conexoes SET nome=?, credenciais=?, publico=?, status='nova', erro='' WHERE id=?",
                          (nome, bloco, json.dumps(publico), id_))
            else:
                id_ = uuid4().hex
                c.execute('INSERT INTO conexoes(id, plataforma, nome, credenciais, publico, criado) VALUES(?,?,?,?,?,?)',
                          (id_, plataforma, nome, bloco, json.dumps(publico), agora))
            c.execute('DELETE FROM cache')
        return id_

    def testar(self, id_):
        plataforma, cred = self.credenciais(id_)
        try:
            recursos = ADAPTADORES[plataforma][0](cred)
            status, erro = ('ok', '') if recursos else ('ok', 'Conectado, mas nenhuma conta apareceu para este acesso.')
        except (ErroPlataforma, ValueError, KeyError) as e:
            recursos, status, erro = None, 'erro', str(e) if not isinstance(e, KeyError) else 'Credenciais incompletas.'
        with self.db() as c:
            if recursos is None:
                c.execute('UPDATE conexoes SET status=?, erro=?, testado=? WHERE id=?', (status, erro, int(time.time()), id_))
            else:
                c.execute('UPDATE conexoes SET status=?, erro=?, recursos=?, testado=? WHERE id=?',
                          (status, erro, json.dumps(recursos[:300], ensure_ascii=False), int(time.time()), id_))
                nomes = {r['id']: r['nome'] for r in recursos}
                for v in c.execute('SELECT id, recurso_id FROM vinculos WHERE conexao_id=?', (id_,)).fetchall():
                    if v['recurso_id'] in nomes:
                        c.execute('UPDATE vinculos SET recurso_nome=? WHERE id=?', (nomes[v['recurso_id']], v['id']))
        return next(x for x in self.conexoes() if x['id'] == id_)

    def excluir_conexao(self, id_):
        identificador(id_, 'Conexão')
        with self.db() as c:
            if not c.execute('DELETE FROM conexoes WHERE id=?', (id_,)).rowcount:
                raise FileNotFoundError('Conexão não encontrada.')
            c.execute('DELETE FROM vinculos WHERE conexao_id=?', (id_,))
            c.execute('DELETE FROM cache')

    # ---- clientes
    def clientes(self, arquivados=False):
        with self.db() as c:
            vinc = {}
            for v in c.execute('''SELECT v.*, x.plataforma, x.nome conexao_nome, x.status FROM vinculos v
                                  JOIN conexoes x ON x.id=v.conexao_id ORDER BY x.plataforma, v.recurso_nome'''):
                vinc.setdefault(v['cliente_id'], []).append({
                    'id': v['id'], 'conexao_id': v['conexao_id'], 'recurso_id': v['recurso_id'], 'recurso_nome': v['recurso_nome'],
                    'plataforma': v['plataforma'], 'plataforma_nome': PLATAFORMAS[v['plataforma']]['nome'],
                    'conexao_nome': v['conexao_nome'], 'status': v['status']})
            linhas = c.execute('SELECT * FROM clientes WHERE arquivado<=? ORDER BY nome COLLATE NOCASE',
                               (1 if arquivados else 0,)).fetchall()
        empresa = {'id': EMPRESA, 'nome': 'Minha empresa', 'empresa': True, 'crm_cliente_id': '', 'jid': '', 'notas': '',
                   'arquivado': 0, 'vinculos': vinc.get(EMPRESA, [])}
        return [empresa] + [dict(dict(r), empresa=False, vinculos=vinc.get(r['id'], [])) for r in linhas]

    def cliente(self, id_):
        if id_ != EMPRESA:
            identificador(id_, 'Cliente')
        c = next((x for x in self.clientes(True) if x['id'] == id_), None)
        if not c:
            raise FileNotFoundError('Cliente não encontrado.')
        return c

    def salvar_cliente(self, dados):
        nome = texto(dados.get('nome'), 100, 'Nome', obrigatorio=True)
        crm_id = texto(dados.get('crm_cliente_id'), 80, 'Cliente do CRM')
        jid = texto(dados.get('jid'), 120, 'Conversa')
        if jid and not re.fullmatch(r'[0-9A-Za-z.:_-]+@[a-z.]+', jid):
            raise ValueError('Conversa inválida.')
        notas = texto(dados.get('notas'), 2000, 'Observações')
        agora, id_ = int(time.time()), dados.get('id')
        with self.db() as c:
            if id_:
                identificador(id_, 'Cliente')
                if not c.execute('UPDATE clientes SET nome=?, crm_cliente_id=?, jid=?, notas=?, atualizado=? WHERE id=?',
                                 (nome, crm_id, jid, notas, agora, id_)).rowcount:
                    raise FileNotFoundError('Cliente não encontrado.')
            else:
                id_ = uuid4().hex
                c.execute('INSERT INTO clientes(id, nome, crm_cliente_id, jid, notas, criado, atualizado) VALUES(?,?,?,?,?,?,?)',
                          (id_, nome, crm_id, jid, notas, agora, agora))
        return self.cliente(id_)

    def arquivar_cliente(self, id_, arquivar=True):
        identificador(id_, 'Cliente')
        with self.db() as c:
            if not c.execute('UPDATE clientes SET arquivado=?, atualizado=? WHERE id=?',
                             (1 if arquivar else 0, int(time.time()), id_)).rowcount:
                raise FileNotFoundError('Cliente não encontrado.')

    def vincular(self, cliente_id, conexao_id, recurso_id):
        cli = self.cliente(cliente_id)
        identificador(conexao_id, 'Conexão')
        con = next((x for x in self.conexoes() if x['id'] == conexao_id), None)
        if not con:
            raise FileNotFoundError('Conexão não encontrada.')
        rec = next((r for r in con['recursos'] if r['id'] == recurso_id), None)
        if not rec:
            raise ValueError('Essa conta não aparece nesta conexão. Teste a conexão para atualizar a lista.')
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO vinculos(id, cliente_id, conexao_id, recurso_id, recurso_nome) VALUES(?,?,?,?,?)',
                      (uuid4().hex, cli['id'], conexao_id, recurso_id, rec['nome']))
        return self.cliente(cli['id'])

    def desvincular(self, cliente_id, vinculo_id):
        identificador(vinculo_id, 'Vínculo')
        with self.db() as c:
            c.execute('DELETE FROM vinculos WHERE id=? AND cliente_id=?', (vinculo_id, cliente_id))
        return self.cliente(cliente_id)

    # ---- métricas das plataformas (com cache curto)
    def metricas(self, vinculo, de, ate, completo, atualizar=False):
        chave = f"{vinculo['conexao_id']}|{vinculo['recurso_id']}|{de}|{ate}|{int(completo)}"
        agora = int(time.time())
        if not atualizar:
            with self.db() as c:
                r = c.execute('SELECT valor, criado FROM cache WHERE chave=?', (chave,)).fetchone()
            if r and agora - r['criado'] < CACHE_SEG:
                return json.loads(r['valor'])
        plataforma, cred = self.credenciais(vinculo['conexao_id'])
        dados = ADAPTADORES[plataforma][1](cred, vinculo['recurso_id'], de, ate, completo)
        with self.db() as c:
            c.execute('DELETE FROM cache WHERE criado<?', (agora - CACHE_SEG,))
            c.execute('INSERT OR REPLACE INTO cache(chave, valor, criado) VALUES(?,?,?)',
                      (chave, json.dumps(dados, ensure_ascii=False), agora))
        return dados

    def coletar(self, vinculos, de, ate, completo, atualizar=False):
        def um(v):
            base = {'plataforma': v['plataforma'], 'plataforma_nome': v['plataforma_nome'], 'conexao': v['conexao_nome'],
                    'recurso_id': v['recurso_id'], 'recurso': v['recurso_nome']}
            try:
                return dict(base, ok=True, dados=self.metricas(v, de, ate, completo, atualizar))
            except (ErroPlataforma, ValueError, KeyError, FileNotFoundError) as e:
                return dict(base, ok=False, erro=str(e) if not isinstance(e, KeyError) else 'Credenciais incompletas.')
        if not vinculos:
            return []
        with ThreadPoolExecutor(max_workers=min(6, len(vinculos))) as ex:
            return list(ex.map(um, vinculos))

    # ---- relatórios salvos
    def guardar(self, rel, autor):
        with self.db() as c:
            c.execute('INSERT INTO relatorios(id, cliente_id, de, ate, modelo, titulo, dados, autor, criado) VALUES(?,?,?,?,?,?,?,?,?)',
                      (rel['id'], rel['cliente']['id'], rel['de'], rel['ate'], rel['modelo'], rel['titulo'],
                       json.dumps(rel, ensure_ascii=False), autor, int(time.time())))
            ids = [r[0] for r in c.execute('SELECT id FROM relatorios ORDER BY criado DESC LIMIT -1 OFFSET 200')]
            c.executemany('DELETE FROM relatorios WHERE id=?', [(i,) for i in ids])

    def historico(self):
        with self.db() as c:
            return [dict(r) for r in c.execute('''SELECT id, cliente_id, de, ate, modelo, titulo, autor, criado
                                                  FROM relatorios ORDER BY criado DESC LIMIT 60''')]

    def relatorio(self, id_):
        with self.db() as c:
            r = c.execute('SELECT dados FROM relatorios WHERE id=?', (identificador(id_, 'Relatório'),)).fetchone()
        if not r:
            raise FileNotFoundError('Relatório não encontrado.')
        return json.loads(r['dados'])

    def excluir_relatorio(self, id_):
        with self.db() as c:
            if not c.execute('DELETE FROM relatorios WHERE id=?', (identificador(id_, 'Relatório'),)).rowcount:
                raise FileNotFoundError('Relatório não encontrado.')


# ---------------------------------------------------------------- consolidação

def resumo_anuncios(fontes):
    """Soma o que dá para somar entre plataformas de anúncio (não soma moedas diferentes sem avisar)."""
    t = {'gasto': 0.0, 'impressoes': 0, 'cliques': 0, 'leads': 0, 'conversas': 0, 'conversoes': 0.0,
         'resultados': 0.0, 'receita': 0.0}
    moedas = set()
    for f in fontes:
        if not f.get('ok') or f['plataforma'] == 'ghl':
            continue
        x = f['dados'].get('total') or {}
        for k in t:
            t[k] += x.get(k) or 0
        t['receita'] += x.get('valor_conversoes') or 0
        if x.get('moeda'):
            moedas.add(x['moeda'])
    t = {k: round(v, 2) if isinstance(v, float) else v for k, v in t.items()}
    t['ctr'] = round(t['cliques'] / t['impressoes'] * 100, 2) if t['impressoes'] else None
    t['cpc'] = _div(t['gasto'], t['cliques'])
    t['custo_resultado'] = _div(t['gasto'], t['resultados'])
    t['roas'] = _div(t['receita'], t['gasto'])
    t['moedas'] = sorted(moedas)
    return t


def dados_internos(g, de, ate, niveis):
    """Números do próprio painel: conversas, CRM e financeiro (só o que o perfil pode ver)."""
    saida, avisos = {}, []
    if niveis.get('conversas', 0) >= 1:
        try:
            saida['conversas'] = _conversas(g, de, ate)
        except Exception:
            avisos.append('Conversas: não foi possível ler as mensagens agora.')
    if niveis.get('crm', 0) >= 1 and g.get('_crm_domain'):
        try:
            saida['crm'] = _crm(g['_crm_domain'], de, ate)
        except Exception:
            avisos.append('CRM: não foi possível ler as oportunidades agora.')
    if niveis.get('financeiro', 0) >= 1 and g.get('gestao_mod'):
        try:
            r = g['gestao_mod']._report({'from': de, 'to': ate, 'basis': 'cash'})
            saida['financeiro'] = {'entradas': r['in_cents'] / 100, 'saidas': r['out_cents'] / 100,
                                   'saldo': (r['in_cents'] - r['out_cents']) / 100,
                                   'categorias': [{'nome': c['category'], 'entradas': c['in_cents'] / 100,
                                                   'saidas': c['out_cents'] / 100} for c in r['categories'][:12]]}
        except Exception:
            avisos.append('Financeiro: não foi possível ler os lançamentos agora.')
    if avisos:
        saida['avisos'] = avisos
    return saida


def _conversas(g, de, ate):
    ini = datetime.fromisoformat(de).astimezone().isoformat(' ', 'seconds')
    fim = (datetime.fromisoformat(ate) + timedelta(days=1)).astimezone().isoformat(' ', 'seconds')
    filtro = "chat_jid not like '%@g.us' and chat_jid not like '%@broadcast' and chat_jid not like '%@newsletter'"
    db = g['ro'](g['MSG_DB'])
    try:
        r = db.execute(f'''select count(distinct case when is_from_me=0 then chat_jid end),
                                  sum(case when is_from_me=0 then 1 else 0 end), sum(case when is_from_me=1 then 1 else 0 end)
                           from messages where timestamp>=? and timestamp<? and {filtro}''', (ini, fim)).fetchone()
        novas = db.execute(f'''select count(*) from (select chat_jid, min(timestamp) primeira from messages
                               where {filtro} group by chat_jid) where primeira>=? and primeira<?''', (ini, fim)).fetchone()[0]
    finally:
        db.close()
    saida = {'atendidas': r[0] or 0, 'novas': novas or 0, 'recebidas': r[1] or 0, 'enviadas': r[2] or 0}
    dias = (date.today() - date.fromisoformat(de)).days + 1
    if g.get('api_tempos') and date.fromisoformat(ate) >= date.today() - timedelta(days=1) and dias <= 31:
        t = g['api_tempos'](max(1, min(30, dias)))
        saida['tempo_resposta'] = {'mediana_seg': t.get('mediana'), 'media_seg': t.get('media'),
                                   'amostras': t.get('amostras'), 'dias': t.get('dias')}
    return saida


def _crm(crm, de, ate):
    d = crm.listar()
    cfg = d.get('config') or {}
    tipo = lambda o: crm.tipo_etapa(cfg, o.get('funil_id'), o.get('etapa'))
    no = lambda v: de <= str(v or '')[:10] <= ate
    ops = [o for o in d.get('oportunidades') or [] if not o.get('arquivado')]
    criadas = [o for o in ops if no(o.get('criado'))]
    ganhas = [o for o in ops if tipo(o) == 'ganho' and no(o.get('atualizado'))]
    perdidas = [o for o in ops if tipo(o) == 'perdido' and no(o.get('atualizado'))]
    origem = {}
    for c in d.get('clientes') or []:
        if not c.get('arquivado') and no(c.get('criado')):
            k = (c.get('origem') or '').strip() or 'Sem origem'
            origem[k] = origem.get(k, 0) + 1
    motivos = {}
    for o in perdidas:
        k = (o.get('motivo_perda') or '').strip() or 'Sem motivo'
        motivos[k] = motivos.get(k, 0) + 1
    soma = lambda xs: sum(o.get('valor_centavos') or 0 for o in xs) / 100
    abertas = [o for o in ops if tipo(o) == 'aberta']
    return {'oportunidades_novas': len(criadas), 'valor_novas': soma(criadas),
            'vendas': len(ganhas), 'valor_vendas': soma(ganhas), 'perdidas': len(perdidas), 'valor_perdido': soma(perdidas),
            'conversao': _div(len(ganhas), len(ganhas) + len(perdidas)),
            'ticket_medio': _div(soma(ganhas), len(ganhas)), 'abertas': len(abertas), 'valor_aberto': soma(abertas),
            'clientes_novos': sum(origem.values()),
            'origem': sorted(({'nome': k, 'qtd': v} for k, v in origem.items()), key=lambda x: -x['qtd'])[:12],
            'motivos_perda': sorted(({'nome': k, 'qtd': v} for k, v in motivos.items()), key=lambda x: -x['qtd'])[:8]}


def montar_relatorio(base, g, cliente_id, de, ate, modelo, niveis, atualizar=False):
    de, ate = periodo(de, ate)
    if modelo not in MODELOS:
        raise ValueError('Escolha o modelo do relatório.')
    cli = base.cliente(cliente_id)
    anuncios = [v for v in cli['vinculos'] if v['plataforma'] != 'ghl']
    crms = [v for v in cli['vinculos'] if v['plataforma'] == 'ghl']
    usar_anuncios = modelo in ('marketing', 'completo')
    usar_vendas = modelo in ('vendas', 'completo')
    fontes = base.coletar((anuncios if usar_anuncios else []) + crms, de, ate, True, atualizar)
    rel = {'id': uuid4().hex, 'cliente': {'id': cli['id'], 'nome': cli['nome'], 'jid': cli.get('jid', '')},
           'de': de, 'ate': ate, 'modelo': modelo, 'modelo_nome': MODELOS[modelo], 'gerado': int(time.time()),
           'titulo': f"{MODELOS[modelo]} · {cli['nome']} · {date.fromisoformat(de):%d/%m/%Y} a {date.fromisoformat(ate):%d/%m/%Y}",
           'fontes': fontes, 'avisos': []}
    if usar_anuncios:
        rel['anuncios'] = resumo_anuncios(fontes)
        if len(rel['anuncios']['moedas']) > 1:
            rel['avisos'].append('As contas usam moedas diferentes; os totais somam valores sem conversão.')
    ghl = [f for f in fontes if f['plataforma'] == 'ghl' and f.get('ok')]
    if ghl:
        ops = [f['dados'].get('oportunidades') or {} for f in ghl]
        rel['crm_externo'] = {'contatos_novos': sum(f['dados'].get('contatos_novos') or 0 for f in ghl),
                              'vendas': sum(o.get('ganhas') or 0 for o in ops),
                              'valor_vendas': round(sum(o.get('valor_ganho') or 0 for o in ops), 2)}
    if cli['id'] == EMPRESA and usar_vendas:
        rel['interno'] = dados_internos(g, de, ate, niveis)
    # métrica cruzada: custo real por venda e por contato
    gasto = (rel.get('anuncios') or {}).get('gasto') or 0
    vendas = (rel.get('crm_externo') or {}).get('vendas')
    if vendas is None and cli['id'] == EMPRESA:
        vendas = ((rel.get('interno') or {}).get('crm') or {}).get('vendas')
    if usar_anuncios:
        contatos = (rel.get('crm_externo') or {}).get('contatos_novos')
        rel['cruzado'] = {'vendas': vendas, 'custo_venda': _div(gasto, vendas or 0),
                          'contatos': contatos, 'custo_contato': _div(gasto, contatos or 0)}
    if not cli['vinculos'] and cli['id'] != EMPRESA:
        rel['avisos'].append('Este cliente ainda não tem contas ligadas. Ligue as contas em Marketing › Clientes.')
    for f in fontes:
        if not f.get('ok'):
            rel['avisos'].append(f"{f['plataforma_nome']} · {f['recurso']}: {f['erro']}")
    return rel


def analisar(g, rel):
    resumo = {k: rel.get(k) for k in ('cliente', 'de', 'ate', 'modelo_nome', 'anuncios', 'crm_externo', 'cruzado', 'interno', 'avisos')}
    resumo['cliente'] = {'nome': rel['cliente']['nome']}
    resumo['contas'] = []
    for f in rel.get('fontes') or []:
        if f.get('ok'):
            d = f['dados']
            resumo['contas'].append({'plataforma': f['plataforma_nome'], 'conta': f['recurso'], 'total': d.get('total'),
                                     'campanhas': (d.get('campanhas') or [])[:8], 'idade': (d.get('idade') or [])[:8],
                                     'genero': d.get('genero'), 'posicionamento': (d.get('posicionamento') or [])[:8],
                                     'oportunidades': d.get('oportunidades'), 'contatos_novos': d.get('contatos_novos'),
                                     'agendamentos': d.get('agendamentos'), 'pagamentos': d.get('pagamentos')})
    instrucao = (
        'Você é analista de marketing e vendas. Escreva em português do Brasil, em linguagem simples, uma análise do '
        'relatório em JSON. Use exatamente estes títulos, cada um em uma linha própria começando com "## ": '
        '"## Resumo", "## O que funcionou", "## Pontos de atenção", "## Próximos passos". Em cada seção use de 2 a 5 '
        'tópicos curtos começando com "- ". Use só números que estão no JSON, com moeda e período corretos; não invente '
        'dados, metas ou comparações com períodos que não estão no JSON. Se faltar um dado importante, diga qual. '
        'Não inclua saudação nem assinatura.')
    try:
        with g.get('_ia_uso_recurso', nullcontext)('relatorios'):
            resposta = g['ia_chamar'](instrucao, json.dumps(resumo, ensure_ascii=False, default=str)[:60_000], 1800)
    except Exception:
        raise IAIndisponivel('A IA não respondeu. O relatório foi gerado sem a análise.') from None
    resposta = (resposta or '').strip()
    if not resposta:
        raise IAIndisponivel('A IA não respondeu. O relatório foi gerado sem a análise.')
    return resposta[:12_000]


def visao_geral(base, de, ate, atualizar=False):
    linhas = []
    clientes = [c for c in base.clientes() if c['vinculos']]
    for cli in clientes:
        anuncios = [v for v in cli['vinculos'] if v['plataforma'] != 'ghl']
        crms = [v for v in cli['vinculos'] if v['plataforma'] == 'ghl']
        fontes = base.coletar(anuncios, de, ate, False, atualizar)
        t = resumo_anuncios(fontes)
        erros = [f"{f['plataforma_nome']} · {f['recurso']}: {f['erro']}" for f in fontes if not f.get('ok')]
        linhas.append({'id': cli['id'], 'nome': cli['nome'], 'empresa': cli['empresa'],
                       'plataformas': sorted({v['plataforma_nome'] for v in cli['vinculos']}),
                       'tem_anuncios': bool(anuncios), 'tem_crm': bool(crms),
                       'gasto': t['gasto'], 'resultados': t['resultados'], 'leads': t['leads'], 'conversas': t['conversas'],
                       'custo_resultado': t['custo_resultado'], 'cliques': t['cliques'], 'moedas': t['moedas'], 'erros': erros})
    total = {'gasto': round(sum(x['gasto'] for x in linhas), 2), 'resultados': sum(x['resultados'] for x in linhas)}
    total['custo_resultado'] = _div(total['gasto'], total['resultados'])
    return {'de': de, 'ate': ate, 'clientes': linhas, 'total': total,
            'sem_contas': sum(1 for c in base.clientes() if not c['vinculos'] and not c['empresa'])}


# ---------------------------------------------------------------- HTTP do painel

def instalar(Handler, g):
    pasta = Path(g['AQUI'])
    base = Marketing(pasta)
    g['_marketing_relatorios'] = base
    get0, post0 = Handler.do_GET, Handler.do_POST
    trava = threading.Semaphore(3)   # no máximo 3 relatórios montando ao mesmo tempo

    def nivel(quem, area):
        if not quem:
            return 0
        if quem['tipo'] == 'dono':
            return 3
        return g['_acessos_mod'].nivel(quem, area)

    def exige(quem, area, minimo, msg):
        if nivel(quem, area) < minimo:
            raise PermissionError(msg)

    def autor(quem):
        return 'dono' if quem and quem['tipo'] == 'dono' else 'p:' + str(((quem or {}).get('pessoa') or {}).get('id', ''))

    def responder(req, dados, codigo=200):
        return req.json(dados, codigo, extra={'Cache-Control': 'no-store, private'})

    def erro(req, causa):
        if isinstance(causa, PermissionError):
            codigo = 403
        elif isinstance(causa, FileNotFoundError):
            codigo = 404
        elif isinstance(causa, (ErroPlataforma, IAIndisponivel)):
            codigo = 502
        elif isinstance(causa, ValueError):
            codigo = 400
        else:
            return responder(req, {'success': False, 'erro': 'Marketing indisponível. Tente novamente.'}, 503)
        return responder(req, {'success': False, 'erro': str(causa)}, codigo)

    def permissoes(quem):
        return {'conexoes_ver': nivel(quem, 'configuracoes') >= 1 or nivel(quem, 'campanhas') >= 1,
                'conexoes_editar': nivel(quem, 'configuracoes') >= 3,
                'clientes_editar': nivel(quem, 'campanhas') >= 2,
                'relatorios': nivel(quem, 'campanhas') >= 1,
                'ia': nivel(quem, 'ia') >= 1,
                'enviar': nivel(quem, 'conversas') >= 2}

    def catalogo():
        return {k: {'nome': p['nome'], 'recurso': p['recurso'], 'ajuda': p['ajuda'],
                    'campos': [{'chave': c[0], 'rotulo': c[1], 'obrigatorio': c[2], 'secreto': c[3]} for c in p['campos']]}
                for k, p in PLATAFORMAS.items()}

    def contatos():
        """Conversas individuais do número (sem grupos, listas e ocultas) para ligar ao cliente de Marketing."""
        try:
            chats = g['api_chats']()
        except Exception:
            return []
        saida = []
        for c in chats:
            jid = str(c.get('jid') or '')
            if c.get('oculto') or not re.fullmatch(r'[0-9A-Za-z.:_-]+@(s\.whatsapp\.net|lid)', jid):
                continue
            saida.append({'jid': jid, 'nome': str(c.get('nome') or '')[:100], 'tel': str(c.get('tel') or '')[:20]})
        return saida[:3000]

    def get(req):
        url = urlsplit(req.path)
        if url.path != PAGINA and url.path not in ROTAS:
            return get0(req)
        if not req.portaria(False):
            return
        quem = getattr(req, '_ac_quem', None)
        q = parse_qs(url.query, max_num_fields=12)
        um = lambda k, p='': q.get(k, [p])[0]
        try:
            perm = permissoes(quem)
            if url.path == PAGINA:
                if not (perm['conexoes_ver'] or perm['relatorios']):
                    raise PermissionError('Seu perfil não tem acesso a Marketing.')
                html = (pasta / 'marketing_relatorios.html').read_text(encoding='utf-8')
                html = html.replace('__WA_ACCOUNT_ID__', g['CONTA_ID'])
                return req.enviar(200, html, 'text/html; charset=utf-8',
                                  {'Content-Security-Policy': g['csp_com_scripts'](html), 'Cache-Control': 'no-store, private'})
            if url.path == API_CON:
                if not perm['conexoes_ver']:
                    raise PermissionError('Seu perfil não pode ver as conexões.')
                return responder(req, {'success': True, 'conexoes': base.conexoes(), 'plataformas': catalogo(),
                                       'permissoes': perm})
            if url.path == API_META:
                if not perm['conexoes_ver']:
                    raise PermissionError('Seu perfil não pode ver a conexão Meta.')
                conexao_id = um('conexao_id')
                conexao = next((x for x in base.conexoes() if x['id'] == conexao_id and x['plataforma'] == 'meta'), None)
                if not conexao:
                    raise FileNotFoundError('Conexão Meta não encontrada.')
                _, cred = base.credenciais(conexao_id)
                acao = um('acao', 'resumo')
                if acao == 'bms':
                    itens = meta_bms(cred)
                elif acao == 'contas':
                    itens = meta_contas_bm(cred, um('business_id'))
                elif acao == 'pixels':
                    itens = meta_pixels(cred, um('conta_id'))
                elif acao == 'resumo':
                    itens = base.meta_selecao(conexao_id)
                else:
                    raise ValueError('Ação Meta inválida.')
                return responder(req, {'success': True, 'itens': itens, 'selecao': base.meta_selecao(conexao_id),
                                       'conexao': conexao})
            exige(quem, 'campanhas', 1, 'Seu perfil não tem acesso a Marketing.')
            if url.path == API_CLI:
                return responder(req, {'success': True, 'clientes': base.clientes(um('arquivados') == '1'),
                                       'conexoes': [dict(c, recursos=c['recursos']) for c in base.conexoes()],
                                       'contatos': contatos() if nivel(quem, 'conversas') >= 1 else [],
                                       'permissoes': perm})
            if url.path == API_VISAO:
                hoje = date.today()
                de, ate = periodo(um('de', hoje.replace(day=1).isoformat()), um('ate', hoje.isoformat()))
                with trava:
                    return responder(req, dict(visao_geral(base, de, ate, um('atualizar') == '1'), success=True, permissoes=perm))
            if url.path == API_REL:
                if um('id'):
                    return responder(req, {'success': True, 'relatorio': base.relatorio(um('id')), 'permissoes': perm})
                return responder(req, {'success': True, 'historico': base.historico(), 'clientes': base.clientes(),
                                       'modelos': MODELOS, 'permissoes': perm})
        except (OSError, ValueError, sqlite3.Error) as causa:
            return erro(req, causa)

    def post(req):
        url = urlsplit(req.path)
        if url.path not in ROTAS:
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
            return erro(req, ValueError('Pedido inválido ou muito grande.'))
        try:
            try:
                dados = json.loads(req.rfile.read(tamanho))
            except (ValueError, RecursionError):
                raise ValueError('Pedido inválido.') from None
            if not isinstance(dados, dict):
                raise ValueError('Pedido inválido.')
            acao = dados.get('acao')
            if url.path == API_CON:
                exige(quem, 'configuracoes', 3, 'Só quem administra Configurações pode mexer nas conexões.')
                if acao == 'salvar':
                    id_ = base.salvar_conexao(dados)
                    return responder(req, {'success': True, 'conexao': base.testar(id_)})
                if acao == 'testar':
                    return responder(req, {'success': True, 'conexao': base.testar(dados.get('id'))})
                if acao == 'excluir':
                    base.excluir_conexao(dados.get('id'))
                    return responder(req, {'success': True})
                raise ValueError('Ação inválida.')
            if url.path == API_META:
                exige(quem, 'configuracoes', 3, 'Só quem administra Configurações pode escolher os ativos da Meta.')
                if acao == 'salvar_selecao':
                    return responder(req, {'success': True, 'selecao': base.salvar_meta_selecao(dados)})
                if acao == 'desconectar_selecao':
                    identificador(dados.get('conexao_id'), 'Conexão')
                    with base.db() as c:
                        c.execute('DELETE FROM meta_selecoes WHERE conexao_id=?', (dados['conexao_id'],))
                    return responder(req, {'success': True})
                raise ValueError('Ação Meta inválida.')
            if url.path == API_CLI:
                exige(quem, 'campanhas', 2, 'Seu perfil não pode alterar os clientes de Marketing.')
                if acao == 'salvar':
                    return responder(req, {'success': True, 'cliente': base.salvar_cliente(dados)})
                if acao in ('arquivar', 'restaurar'):
                    base.arquivar_cliente(dados.get('id'), acao == 'arquivar')
                    return responder(req, {'success': True})
                if acao == 'vincular':
                    return responder(req, {'success': True, 'cliente': base.vincular(
                        dados.get('id'), dados.get('conexao_id'), str(dados.get('recurso_id', '')))})
                if acao == 'desvincular':
                    return responder(req, {'success': True, 'cliente': base.desvincular(dados.get('id'), dados.get('vinculo_id'))})
                raise ValueError('Ação inválida.')
            if url.path == API_REL:
                exige(quem, 'campanhas', 1, 'Seu perfil não tem acesso aos relatórios.')
                if acao == 'gerar':
                    if not trava.acquire(timeout=60):
                        raise ErroPlataforma('Muitos relatórios sendo montados agora. Tente em instantes.')
                    try:
                        niveis = {a: nivel(quem, a) for a in ('conversas', 'crm', 'financeiro')}
                        rel = montar_relatorio(base, g, dados.get('cliente_id'), dados.get('de'), dados.get('ate'),
                                               dados.get('modelo'), niveis, bool(dados.get('atualizar')))
                    finally:
                        trava.release()
                    if dados.get('ia'):
                        if nivel(quem, 'ia') < 1:
                            rel['avisos'].append('Seu perfil não usa a IA do painel; o relatório saiu sem a análise.')
                        else:
                            try:
                                rel['analise'] = analisar(g, rel)
                            except IAIndisponivel as e:
                                rel['avisos'].append(str(e))
                    base.guardar(rel, autor(quem))
                    return responder(req, {'success': True, 'relatorio': rel})
                if acao == 'excluir':
                    exige(quem, 'campanhas', 2, 'Seu perfil não pode apagar relatórios.')
                    base.excluir_relatorio(dados.get('id'))
                    return responder(req, {'success': True})
                raise ValueError('Ação inválida.')
            raise ValueError('Ação inválida.')
        except (OSError, ValueError, sqlite3.Error, IAIndisponivel) as causa:
            return erro(req, causa)

    Handler.do_GET, Handler.do_POST = get, post
