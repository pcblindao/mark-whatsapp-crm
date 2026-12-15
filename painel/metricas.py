"""[metricas] Métricas personalizáveis da tela Início.

O navegador só escolhe nomes de um catálogo fechado (fonte, medida, campo, filtro, período e agrupamento).
Nenhum SQL vem de fora: cada fonte tem um carregador próprio, só de leitura, e a conta é feita aqui em Python.

Rotas:
- GET  /api/metricas/catalogo            fontes que a pessoa pode usar (painel central)
- POST /api/metricas/calcular/<fonte>    calcula uma métrica (a portaria confere a área da fonte)
- GET  /api/metricas/painel              arrumação do Início desta pessoa (configurado=False: ainda não escolheu)
- POST /api/metricas/painel              {"acao": "salvar", "cards": [...]} ou {"acao": "restaurar"}

Fontes de conta (mensagens, CRM...) rodam no processo do número pedido (multiconta encaminha);
fontes da empresa (financeiro, estoque, notas, calendário de conteúdo) e a arrumação ficam no painel central.
"""
from contextlib import closing
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
try:
    import modulos
except ModuleNotFoundError:
    from painel import modulos
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlsplit


LIVRE, GESTOR = 'livre', 'gestor'
MAX_LINHAS = 200_000          # linhas lidas por cálculo; acima disso o resultado sai marcado como parcial
MAX_BALDES = 400              # pontos de um gráfico por tempo
MAX_FILTROS = 5
MAX_CARDS = 40
MAX_QUADROS = 12
ALTURAS = {'c': 'Compacto', 'n': 'Normal', 'a': 'Alto'}
MAX_CORPO = 64 * 1024
CACHE_SEG = 60
MAX_DIAS_PERSONALIZADO = 366

MEDIDAS = {'contagem': 'Contagem', 'distintos': 'Quantos diferentes', 'soma': 'Soma',
           'media': 'Média', 'mediana': 'Mediana', 'minimo': 'Mínimo', 'maximo': 'Máximo',
           'percentual': 'Percentual (parte ÷ total × 100)'}
ALIAS_MEDIDA = {'média': 'media', 'mínimo': 'minimo', 'máximo': 'maximo', 'contar': 'contagem'}
PERIODOS = {'hoje': 'Hoje', 'ontem': 'Ontem', '7d': 'Últimos 7 dias', '30d': 'Últimos 30 dias',
            '90d': 'Últimos 90 dias', 'mes': 'Este mês', 'mes_passado': 'Mês passado', 'ano': 'Este ano',
            'tudo': 'Desde o começo', 'personalizado': 'Escolher datas'}
ALIAS_PERIODO = {'mês': 'mes', 'mês_passado': 'mes_passado'}
AGRUP_TEMPO = {'dia': 'Por dia', 'semana': 'Por semana', 'mes': 'Por mês', 'hora': 'Por hora do dia',
               'dia_semana': 'Por dia da semana'}
ALIAS_AGRUP = {'mês': 'mes'}
OPERADORES = {'igual': 'é igual a', 'diferente': 'é diferente de', 'contem': 'contém',
              'maior': 'é maior que', 'menor': 'é menor que'}
VISUAIS = {'numero': 'Número grande', 'linha': 'Linha', 'barras': 'Barras', 'pizza': 'Pizza', 'lista': 'Lista (top 5)'}
TAMANHOS = {'p': 'Pequeno', 'm': 'Médio', 'g': 'Largura toda'}
NUMERICOS = ('numero', 'dinheiro', 'duracao')
DIAS_SEMANA = ('Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo')
MESES = ('jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez')
SIM, NAO = 'Sim', 'Não'

# Itens que já existem no Início (calculados pelo próprio Início). A arrumação só escolhe quais aparecem e a ordem.
# chave, título, área de acesso, tema da galeria, forma ('card' = número no topo, 'bloco' = lista ou painel), descrição
TEMAS = ('Atendimento', 'Tarefas do dia', 'Vendas e CRM', 'Financeiro', 'Automações e campanhas', 'Outros')
PADRAO = (
    ('esperando', 'Esperando resposta', 'conversas', 'Atendimento', 'card',
     'Quantos clientes esperam a sua resposta há mais de 1 hora.'),
    ('naolidas', 'Conversas não lidas', 'conversas', 'Atendimento', 'card',
     'Conversas com mensagens que ninguém abriu ainda.'),
    ('recebidas', 'Mensagens recebidas hoje', 'conversas', 'Atendimento', 'card',
     'Mensagens que chegaram hoje e em quantas conversas.'),
    ('enviadas', 'Mensagens enviadas hoje', 'conversas', 'Atendimento', 'card',
     'Mensagens que você mandou hoje.'),
    ('fila', 'Lista de quem espera resposta', 'conversas', 'Atendimento', 'bloco',
     'Quem está esperando, na ordem de atendimento, com o botão "Atender em ordem".'),
    ('tempos', 'Tempo de resposta', 'conversas', 'Atendimento', 'bloco',
     'Quanto tempo você leva para responder, em gráfico de 7, 15 ou 30 dias.'),
    ('ranking', 'Quem mais esperou', 'conversas', 'Atendimento', 'bloco',
     'Os contatos que mais esperaram pela sua resposta no período escolhido.'),
    ('relatorio', 'Relatório do dia', 'conversas', 'Atendimento', 'bloco',
     'Resumo do dia (respondidas, contatos novos, maior espera). Fica pronto às 18h e pode ser copiado.'),
    ('rascunhos', 'Rascunhos para aprovar', 'conversas', 'Tarefas do dia', 'bloco',
     'Respostas que a IA deixou prontas esperando você aprovar, editar ou descartar.'),
    ('comprovantes', 'Possíveis comprovantes (Pago?)', 'conversas', 'Tarefas do dia', 'bloco',
     'Imagens e PDFs que parecem comprovante de pagamento, para você conferir.'),
    ('pagos', 'Comprovantes (Pago?)', 'conversas', 'Tarefas do dia', 'card',
     'Quantos possíveis comprovantes estão esperando conferência.'),
    ('semresposta', 'Sem resposta (lembretes)', 'conversas', 'Tarefas do dia', 'bloco',
     'Mensagens suas que passaram do prazo do lembrete sem resposta do cliente.'),
    ('lembretes', 'Sem resposta (número)', 'conversas', 'Tarefas do dia', 'card',
     'Quantas mensagens suas passaram do prazo do lembrete sem resposta.'),
    ('agendadas', 'Agendadas para hoje', 'conversas', 'Tarefas do dia', 'bloco',
     'Mensagens programadas para sair hoje.'),
    ('campanhas', 'Próximos envios programados', 'campanhas', 'Automações e campanhas', 'bloco',
     'Os próximos anúncios programados para sair nos grupos hoje.'),
    ('cadencias', 'Cadências ativas', 'automacoes', 'Automações e campanhas', 'card',
     'Quantas cadências de mensagens estão em andamento.'),
    ('paradas', 'Cadências paradas por resposta', 'automacoes', 'Automações e campanhas', 'card',
     'Cadências que pararam sozinhas porque a pessoa respondeu.'),
    ('cadencias_avisos', 'Avisos das cadências', 'automacoes', 'Automações e campanhas', 'bloco',
     'Avisos das cadências (por exemplo, quem respondeu e parou a sequência).'),
    ('atalhos', 'Atalhos de teclado', 'conversas', 'Outros', 'bloco',
     'Lista das teclas que agilizam o atendimento.'),
)
_PADRAO = {k: (t, a) for k, t, a, _, _, _ in PADRAO}
_BLOCOS = tuple(k for k, _, _, _, forma, _ in PADRAO if forma == 'bloco')
# "Usar sugestão padrão": um Início enxuto para o dia a dia do atendimento
SUGESTAO = ('esperando', 'naolidas', 'recebidas', 'enviadas', 'fila', 'rascunhos', 'comprovantes', 'semresposta',
            'agendadas', 'tempos')
VERSAO_LAYOUT = 2              # 2 = o Início começa vazio e cada pessoa escolhe os blocos


class ErroMetrica(ValueError):
    pass


# ---------------------------------------------------------------- catálogo
def C(rotulo, tipo='categoria', **extra):
    return dict(rotulo=rotulo, tipo=tipo, **extra)


class Fonte:
    def __init__(self, id, rotulo, descricao, area, carregar, campos, data=None, nivel=1, escopo='conta',
                 usuario=False, max_dias=None, grupo='Conversas', peso=None, existe=None):
        self.id, self.rotulo, self.descricao, self.area = id, rotulo, descricao, area
        self.carregar, self.campos, self.data, self.nivel = carregar, campos, data, nivel
        self.escopo, self.usuario, self.max_dias, self.grupo, self.peso = escopo, usuario, max_dias, grupo, peso
        self.existe = existe        # (chave do ctx, tabela): para fontes que já filtram o período no SQL

    def publica(self):
        return {'id': self.id, 'rotulo': self.rotulo, 'descricao': self.descricao, 'grupo': self.grupo,
                'escopo': self.escopo, 'data': self.data, 'peso': self.peso,
                'campos': [dict(id=k, **v) for k, v in self.campos.items()]}


FONTES = {}


def fonte(*args, **kw):
    def registrar(funcao):
        f = Fonte(args[0], args[1], args[2], args[3], funcao, **kw)
        FONTES[f.id] = f
        return funcao
    return registrar


# ---------------------------------------------------------------- utilidades
def _dt(v):
    """Data/hora local sem fuso (o que o Início mostra). Aceita ISO com fuso, 'AAAA-MM-DD' e época."""
    if v is None or v == '':
        return None
    if isinstance(v, datetime):
        return v.astimezone().replace(tzinfo=None) if v.tzinfo else v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if v <= 0:
            return None
        try:
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(v).strip()
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return d.astimezone().replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        pass
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2})(?::(\d{2}))?(?::(\d{2}))?)?', s)
    if not m:
        return None
    try:
        return datetime(*(int(x or 0) for x in m.groups()))
    except ValueError:
        return None


def _num(v):
    """Número de um valor salvo (aceita '1.234,56' e 'R$ 10')."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r'[^0-9,.\-]', '', str(v))
    if not s or s in ('-', ',', '.'):
        return None
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return float(s)
    except ValueError:
        return None


def _sn(v):
    return SIM if v else NAO


def _txt(v, limite=80):
    s = str(v if v is not None else '').strip()
    return s[:limite]


def _cols(c, tabela):
    try:
        return {r[1] for r in c.execute('PRAGMA table_info(' + tabela + ')')}
    except sqlite3.Error:
        return set()


def _ro(caminho):
    if not caminho or not os.path.exists(caminho):
        return None
    c = sqlite3.connect('file:' + Path(caminho).resolve().as_posix() + '?mode=ro', uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def _iso(d):
    return d.strftime('%Y-%m-%d %H:%M:%S') if d else None


def _quem_chave(quem):
    if not quem or quem.get('tipo') == 'dono':
        return 'dono'
    if quem.get('tipo') == 'pessoa':
        return 'p:' + str(quem['pessoa']['id'])
    return ''


def _proprio(quem):
    """Nome (casefold) de quem só pode ver o que é dele no CRM; '' para os demais."""
    if quem and quem.get('tipo') == 'pessoa' and not quem.get('gestor') and \
            (quem.get('funcao') or {}).get('crm_escopo') == 'proprio':
        return str(quem['pessoa'].get('nome') or '').strip().casefold() or '\0'
    return ''


def _admin(quem):
    return (not quem) or quem.get('tipo') == 'dono' or bool(quem.get('gestor'))


def nivel(quem, area, ctx=None):
    if ctx and area in ctx.get('modulos', {}) and not ctx['modulos'][area]:
        return 0
    if not quem or quem.get('tipo') == 'dono' or quem.get('gestor'):
        return 3
    if quem.get('tipo') != 'pessoa':
        return 0
    f = (ctx or {}).get('nivel')
    if f:
        return int(f(quem, area))
    return int(((quem.get('funcao') or {}).get('regras') or {}).get(area) or 0)


def pode(quem, f, ctx=None):
    modulo = {"reunioes": "agenda", "agentes": "agentes", "notas_fiscais": "financeiro"}.get(f.id)
    if modulo and (ctx or {}).get("modulos", {}).get(modulo) is False:
        return False
    if f.area == LIVRE:
        return bool(quem is None or quem.get('tipo') in ('dono', 'pessoa'))
    if f.area == GESTOR:
        return _admin(quem)
    areas = (f.area,) if isinstance(f.area, str) else f.area
    return any(nivel(quem, a, ctx) >= f.nivel for a in areas)


def _tem_registros(ctx, f):
    """A fonte tem algum registro (fora do período)? Só para fontes que filtram o período no SQL."""
    if not f.existe:
        return False
    db = _ro(ctx.get(f.existe[0]))
    if db is None:
        return False
    with closing(db):
        try:
            return db.execute('SELECT 1 FROM ' + f.existe[1] + ' LIMIT 1').fetchone() is not None
        except sqlite3.Error:
            return False


def _nomes(ctx):
    try:
        return {c['jid']: c.get('nome') or c['jid'].split('@')[0] for c in (ctx['chats']() or [])}
    except Exception:
        return {}


def _para(ctx):
    try:
        return ctx['para']() or {}
    except Exception:
        return {}


def _tipo_jid(j):
    return 'Grupo' if str(j).endswith('@g.us') else 'Contato'


# ---------------------------------------------------------------- fontes: conversas (por número)
MIDIAS = {'': 'Texto', 'image': 'Foto', 'video': 'Vídeo', 'audio': 'Áudio', 'ptt': 'Áudio',
          'document': 'Documento', 'sticker': 'Figurinha', 'call': 'Ligação'}
_CAMPO_CONVERSA = C('Conversa', 'categoria', detalhe='nome do contato ou grupo')
_CAMPO_TIPO_CONV = C('Tipo de conversa', 'categoria', opcoes=['Contato', 'Grupo'])


@fonte('mensagens', 'Mensagens', 'Mensagens recebidas e enviadas no WhatsApp deste número.', 'conversas',
       data='Data da mensagem', grupo='Conversas', existe=('msg_db', 'messages'),
       campos={'direcao': C('Direção', opcoes=['Recebida', 'Enviada']), 'tipo_conversa': _CAMPO_TIPO_CONV,
               'midia': C('Tipo de mensagem', opcoes=sorted(set(MIDIAS.values())) + ['Outro']),
               'conversa': _CAMPO_CONVERSA})
def _f_mensagens(ctx, ini, fim):
    db = _ro(ctx.get('msg_db'))
    if db is None:
        return []
    sql = ["""SELECT substr(timestamp,1,13) h, is_from_me, chat_jid, coalesce(media_type,'') mt, count(*) n
              FROM messages WHERE chat_jid NOT LIKE '%@broadcast' AND chat_jid NOT LIKE '%@newsletter'"""]
    args = []
    if ini:
        sql.append('AND timestamp >= ?')
        args.append(_iso(ini))
    if fim:
        sql.append('AND timestamp < ?')
        args.append(_iso(fim))
    sql.append('GROUP BY 1,2,3,4 LIMIT ?')
    args.append(MAX_LINHAS + 1)
    with closing(db):
        try:
            linhas = db.execute(' '.join(sql), args).fetchall()
        except sqlite3.Error:
            return []
    nomes, para = _nomes(ctx), _para(ctx)
    out = []
    for h, me, cj, mt, n in linhas:
        canon = para.get(cj, cj)
        out.append({'_data': _dt(str(h or '') + ':00'), '_n': n, 'direcao': 'Enviada' if me else 'Recebida',
                    'tipo_conversa': _tipo_jid(canon), 'midia': MIDIAS.get(mt, 'Outro'),
                    'conversa': nomes.get(canon) or canon.split('@')[0]})
    return out


@fonte('respostas', 'Tempo de resposta', 'Cada vez que uma conversa de trabalho esperando foi respondida. '
       'Conta só das 8h às 20h, como o relatório do dia.', 'conversas', data='Hora da resposta', max_dias=90,
       campos={'tempo': C('Tempo até a 1ª resposta', 'duracao'), 'conversa': _CAMPO_CONVERSA,
               'tipo_conversa': _CAMPO_TIPO_CONV})
def _f_respostas(ctx, ini, fim):
    f = ctx.get('respostas')
    if not f:
        return []
    nomes = _nomes(ctx)
    out = []
    for canon, quando, seg in f(ini, fim) or []:
        out.append({'_data': _dt(quando), 'tempo': float(seg or 0), 'tipo_conversa': _tipo_jid(canon),
                    'conversa': nomes.get(canon) or str(canon).split('@')[0]})
    return out


@fonte('contatos_novos', 'Contatos novos', 'Contatos cuja primeira mensagem (somando número e @lid) caiu no período.',
       'conversas', data='Primeira mensagem', campos={'conversa': _CAMPO_CONVERSA})
def _f_contatos_novos(ctx, ini, fim):
    f = ctx.get('primeiras')
    if not f:
        return []
    nomes = _nomes(ctx)
    individuais = None
    try:
        individuais = {c['jid'] for c in ctx['chats']() if c.get('tipo') == 'individual' and not c.get('oculto')}
    except Exception:
        pass
    out = []
    for canon, ts in (f() or {}).items():
        if individuais is not None and canon not in individuais:
            continue
        if individuais is None and _tipo_jid(canon) == 'Grupo':
            continue
        out.append({'_data': _dt(ts), 'conversa': nomes.get(canon) or str(canon).split('@')[0]})
    return out


@fonte('conversas', 'Conversas (agora)', 'Situação atual das conversas da lista: esperando, não lidas, etiquetas.',
       'conversas',
       campos={'tipo_conversa': _CAMPO_TIPO_CONV, 'esperando': C('Esperando resposta', opcoes=[SIM, NAO]),
               'espera': C('Tempo esperando', 'duracao'), 'nao_lidas': C('Mensagens não lidas', 'numero'),
               'com_nao_lidas': C('Tem não lidas', opcoes=[SIM, NAO]), 'etiqueta': C('Etiqueta', 'lista'),
               'arquivada': C('Arquivada', opcoes=[SIM, NAO]), 'silenciada': C('Silenciada', opcoes=[SIM, NAO]),
               'fixada': C('Fixada', opcoes=[SIM, NAO]), 'ficha_status': C('Situação da ficha'),
               'conversa': _CAMPO_CONVERSA})
def _f_conversas(ctx, ini, fim):
    out = []
    for c in (ctx['chats']() if ctx.get('chats') else []) or []:
        if c.get('oculto'):
            continue
        esp = int(c.get('espera') or 0)
        nl = int(c.get('naolidas') or 0)
        out.append({'_data': None, 'tipo_conversa': 'Grupo' if c.get('tipo') == 'grupo' else 'Contato',
                    'esperando': _sn(esp > 0 and not c.get('arquivado') and not c.get('mudo')),
                    'espera': float(esp * 60), 'nao_lidas': float(nl), 'com_nao_lidas': _sn(nl > 0),
                    'etiqueta': [str(e) for e in (c.get('etiquetas') or [])],
                    'arquivada': _sn(c.get('arquivado')), 'silenciada': _sn(c.get('mudo')),
                    'fixada': _sn(c.get('fixado')), 'ficha_status': ((c.get('ficha') or {}).get('status') or ''),
                    'conversa': c.get('nome') or str(c.get('jid', '')).split('@')[0]})
    return out


def _estado(ctx):
    try:
        return ctx['estado']() or {}
    except Exception:
        return {}


@fonte('comprovantes', 'Comprovantes (Pago?)', 'Possíveis comprovantes de pagamento achados nas conversas.',
       'conversas', data='Hora do comprovante',
       campos={'conferido': C('Conferido', opcoes=[SIM, NAO]), 'tipo': C('Veio como', opcoes=['Arquivo/foto', 'Texto']),
               'conversa': _CAMPO_CONVERSA})
def _f_comprovantes(ctx, ini, fim):
    nomes = _nomes(ctx)
    return [{'_data': _dt(p.get('hora')), 'conferido': _sn(p.get('conferido')),
             'tipo': 'Arquivo/foto' if p.get('doc') else 'Texto',
             'conversa': nomes.get(p.get('jid')) or str(p.get('jid') or '').split('@')[0]}
            for p in _estado(ctx).get('pagos') or [] if isinstance(p, dict)]


@fonte('fichas', 'Fichas de clientes', 'Fichas preenchidas nas conversas (status, plano, valor, vencimento).',
       'contatos', grupo='Clientes',
       campos={'status': C('Status', opcoes=['Ativo', 'Em negociação', 'Inadimplente', 'Cancelado']),
               'plano': C('Plano'), 'valor': C('Valor', 'dinheiro'), 'vencimento': C('Dia do vencimento', 'numero'),
               'empresa': C('Empresa')})
def _f_fichas(ctx, ini, fim):
    out = []
    for j, f in (_estado(ctx).get('fichas') or {}).items():
        if not isinstance(f, dict):
            continue
        out.append({'_data': None, 'status': _txt(f.get('status')), 'plano': _txt(f.get('plano')),
                    'valor': _num(f.get('valor')), 'vencimento': _num(f.get('vencimento')),
                    'empresa': _txt(f.get('empresa'))})
    return out


@fonte('agendadas', 'Mensagens agendadas', 'Mensagens programadas para sair depois.', 'conversas',
       data='Horário programado',
       campos={'status': C('Situação'), 'conversa': _CAMPO_CONVERSA})
def _f_agendadas(ctx, ini, fim):
    nomes = _nomes(ctx)
    rot = {'agendada': 'Agendada', 'enviada': 'Enviada', 'erro': 'Com erro', 'cancelada': 'Cancelada'}
    return [{'_data': _dt(a.get('quando')), 'status': rot.get(a.get('status'), _txt(a.get('status')).capitalize()),
             'conversa': nomes.get(a.get('jid')) or str(a.get('jid') or '').split('@')[0]}
            for a in _estado(ctx).get('agendadas') or [] if isinstance(a, dict)]


@fonte('lembretes', 'Lembretes "sem resposta"', 'Lembretes ativos para cobrar quem não respondeu.', 'conversas',
       campos={'vencido': C('Já venceu', opcoes=[SIM, NAO]), 'conversa': _CAMPO_CONVERSA})
def _f_lembretes(ctx, ini, fim):
    f = ctx.get('lembretes')
    nomes = _nomes(ctx)
    try:
        lista = f() if f else []
    except Exception:
        lista = []
    return [{'_data': None, 'vencido': _sn(x.get('vencido')),
             'conversa': nomes.get(x.get('jid')) or str(x.get('jid') or '').split('@')[0]}
            for x in lista or [] if isinstance(x, dict)]


CAD_STATUS = {'ativa': 'Ativa', 'pausada': 'Pausada', 'parada_resposta': 'Parada por resposta',
              'concluida': 'Concluída', 'cancelada': 'Cancelada', 'numero_invalido': 'Número inválido'}


@fonte('cadencias', 'Cadências', 'Sequências de mensagens de acompanhamento.', 'automacoes', data='Criada em',
       grupo='Automações',
       campos={'status': C('Situação', opcoes=list(CAD_STATUS.values())),
               'passos_enviados': C('Passos enviados', 'numero'), 'passos': C('Passos no total', 'numero')})
def _f_cadencias(ctx, ini, fim):
    lista = ((_estado(ctx).get('cadencias') or {}).get('lista')) or []
    out = []
    for c in lista:
        if not isinstance(c, dict):
            continue
        passos = [p for p in c.get('passos') or [] if isinstance(p, dict)]
        out.append({'_data': _dt(c.get('criada_em')),
                    'status': CAD_STATUS.get(c.get('status'), _txt(c.get('status')).capitalize()),
                    'passos_enviados': float(sum(1 for p in passos if p.get('status') == 'enviado')),
                    'passos': float(len(passos))})
    return out


@fonte('automacoes', 'Execuções de automações', 'Cada vez que uma automação rodou (últimas execuções guardadas).',
       'automacoes', data='Quando rodou', grupo='Automações',
       campos={'automacao': C('Automação'), 'gatilho': C('Gatilho'), 'resultado': C('Resultado'),
               'passos': C('Passos executados', 'numero')})
def _f_automacoes(ctx, ini, fim):
    f = ctx.get('automacoes')
    try:
        lista = f() if f else []
    except Exception:
        lista = []
    out = []
    for x in lista or []:
        if not isinstance(x, dict):
            continue
        p = x.get('passos')
        out.append({'_data': _dt(x.get('quando')), 'automacao': _txt(x.get('nome')), 'gatilho': _txt(x.get('gatilho')),
                    'resultado': _txt(x.get('resultado')),
                    'passos': float(len(p)) if isinstance(p, list) else _num(p)})
    return out


CAMP_STATUS = {'enviado': 'Enviado', 'pulado': 'Pulado', 'erro': 'Com erro', 'fila': 'Na fila', 'enviando': 'Enviando',
               'cancelado': 'Cancelado'}


@fonte('campanhas', 'Envios de campanhas', 'Cada envio de campanha para um contato.', 'campanhas',
       data='Data do envio', grupo='Marketing',
       campos={'campanha': C('Campanha'), 'status': C('Situação', opcoes=list(CAMP_STATUS.values()))})
def _f_campanhas(ctx, ini, fim):
    ce = _estado(ctx).get('campanhas') or {}
    nomes = {c.get('id'): c.get('nome') or 'Campanha' for c in ce.get('lista') or [] if isinstance(c, dict)}
    out = []
    for x in (ce.get('execucoes') or {}).values():
        if not isinstance(x, dict):
            continue
        quando = x.get('em') or x.get('quando') or ((x.get('dia') or '') + ' ' + (x.get('hora') or '')).strip()
        out.append({'_data': _dt(quando), 'campanha': _txt(nomes.get(x.get('cid'), 'Campanha apagada')),
                    'status': CAMP_STATUS.get(x.get('status'), _txt(x.get('status')).capitalize())})
    return out


@fonte('atendimentos', 'Atendimentos', 'Conversas que receberam mensagem no período (uma linha por conversa, na data da '
       'última mensagem recebida). Resolvida = respondida depois ou marcada como resolvida.', 'conversas',
       data='Última mensagem recebida', existe=('msg_db', 'messages'),
       campos={'resolvida': C('Resolvida', opcoes=[SIM, NAO]),
               'situacao': C('Situação', opcoes=['Respondida', 'Marcada como resolvida', 'Esperando']),
               'tipo_conversa': _CAMPO_TIPO_CONV, 'conversa': _CAMPO_CONVERSA})
def _f_atendimentos(ctx, ini, fim):
    db = _ro(ctx.get('msg_db'))
    if db is None:
        return []
    sql = ["""SELECT chat_jid, max(CASE WHEN is_from_me=0 THEN timestamp END) rec,
                     max(CASE WHEN is_from_me=1 THEN timestamp END) env
              FROM messages WHERE chat_jid NOT LIKE '%@broadcast' AND chat_jid NOT LIKE '%@newsletter'
                AND coalesce(media_type,'') <> 'call'"""]
    args = []
    if ini:
        sql.append('AND timestamp >= ?')
        args.append(_iso(ini))
    sql.append('GROUP BY chat_jid LIMIT ?')
    args.append(MAX_LINHAS + 1)
    with closing(db):
        try:
            linhas = db.execute(' '.join(sql), args).fetchall()
        except sqlite3.Error:
            return []
    para, nomes = _para(ctx), _nomes(ctx)
    resolvidas = _estado(ctx).get('resolvidas') or {}
    por = {}
    for cj, rec, env in linhas:
        canon = para.get(cj, cj)
        x = por.setdefault(canon, ['', '', ''])
        x[0] = max(x[0], str(rec or ''))
        x[1] = max(x[1], str(env or ''))
        x[2] = max(x[2], str(resolvidas.get(cj) or ''))
    out = []
    for canon, (rec, env, res) in por.items():
        if not rec:
            continue
        situacao = 'Respondida' if env > rec else 'Marcada como resolvida' if res and res >= rec else 'Esperando'
        out.append({'_data': _dt(rec), 'resolvida': _sn(situacao != 'Esperando'), 'situacao': situacao,
                    'tipo_conversa': _tipo_jid(canon), 'conversa': nomes.get(canon) or canon.split('@')[0]})
    return out


# ---------------------------------------------------------------- fontes: CRM (por número)
def _crm_linhas(ctx, tabela, colunas):
    db = _ro(ctx.get('crm_db'))
    if db is None:
        return [], {}
    with closing(db):
        try:
            tem = _cols(db, tabela)
            pedidas = [c for c in colunas if c in tem]
            linhas = [dict(r) for r in db.execute(
                'SELECT ' + ', '.join(pedidas) + ' FROM ' + tabela + ' WHERE coalesce(arquivado,0)=0 LIMIT ?',
                (MAX_LINHAS + 1,))]
            cfg = db.execute('SELECT dados FROM configuracao WHERE id=1').fetchone() if 'configuracao' in \
                {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")} else None
            meus = set()
            eu = ctx.get('_proprio') or ''
            if eu:
                meus = {r[0] for r in db.execute("SELECT id FROM clientes WHERE coalesce(arquivado,0)=0 AND "
                                                 "lower(trim(responsavel))=?", (eu,))} if 'responsavel' in \
                    _cols(db, 'clientes') else set()
        except sqlite3.Error:
            return [], {}
    try:
        cfg = json.loads(cfg[0]) if cfg else {}
    except (TypeError, ValueError):
        cfg = {}
    if ctx.get('_proprio'):
        eu = ctx['_proprio']
        if tabela in ('propostas', 'atividades'):
            linhas = [x for x in linhas if x.get('cliente_id') in meus]
        else:
            linhas = [x for x in linhas if str(x.get('responsavel') or '').strip().casefold() == eu
                      or x.get('id') in meus or x.get('cliente_id') in meus]
    return linhas, cfg


@fonte('crm_oportunidades', 'Oportunidades (CRM)', 'Negócios do funil de vendas do CRM.', 'crm',
       data='Criada em', grupo='CRM', usuario=True,
       campos={'etapa': C('Etapa'), 'funil': C('Funil'), 'situacao': C('Situação', opcoes=['Aberta', 'Ganha', 'Perdida']),
               'responsavel': C('Responsável'), 'motivo_perda': C('Motivo da perda'), 'valor': C('Valor', 'dinheiro')})
def _f_crm_oportunidades(ctx, ini, fim):
    linhas, cfg = _crm_linhas(ctx, 'oportunidades',
                              ('id', 'cliente_id', 'etapa', 'funil_id', 'valor_centavos', 'responsavel', 'motivo_perda', 'criado'))
    funis = {f.get('id'): f for f in cfg.get('funis') or [] if isinstance(f, dict)}
    out = []
    for o in linhas:
        f = funis.get(o.get('funil_id')) or {}
        tipo = next((e.get('tipo') for e in f.get('etapas') or [] if isinstance(e, dict) and e.get('nome') == o.get('etapa')), None)
        if tipo is None:
            tipo = 'ganho' if o.get('etapa') == 'Ganho' else 'perdido' if o.get('etapa') == 'Perdido' else 'aberta'
        out.append({'_data': _dt(o.get('criado')), 'etapa': _txt(o.get('etapa')), 'funil': _txt(f.get('nome') or 'Funil'),
                    'situacao': {'ganho': 'Ganha', 'perdido': 'Perdida'}.get(tipo, 'Aberta'),
                    'responsavel': _txt(o.get('responsavel')), 'motivo_perda': _txt(o.get('motivo_perda')),
                    'valor': (o.get('valor_centavos') or 0) / 100})
    return out


@fonte('crm_clientes', 'Clientes (CRM)', 'Clientes cadastrados no CRM.', 'crm', data='Cadastrado em', grupo='CRM',
       usuario=True, campos={'origem': C('Origem'), 'responsavel': C('Responsável'), 'empresa': C('Empresa')})
def _f_crm_clientes(ctx, ini, fim):
    linhas, _ = _crm_linhas(ctx, 'clientes', ('id', 'origem', 'responsavel', 'empresa', 'criado'))
    return [{'_data': _dt(c.get('criado')), 'origem': _txt(c.get('origem')), 'responsavel': _txt(c.get('responsavel')),
             'empresa': _txt(c.get('empresa'))} for c in linhas]


@fonte('crm_tarefas', 'Tarefas (CRM)', 'Tarefas do CRM, feitas ou pendentes.', 'crm', data='Criada em', grupo='CRM',
       usuario=True, campos={'concluida': C('Concluída', opcoes=[SIM, NAO]), 'atrasada': C('Atrasada', opcoes=[SIM, NAO]),
                             'prioridade': C('Prioridade'), 'responsavel': C('Responsável')})
def _f_crm_tarefas(ctx, ini, fim):
    linhas, _ = _crm_linhas(ctx, 'tarefas', ('id', 'cliente_id', 'concluida', 'prioridade', 'responsavel', 'prazo', 'criado'))
    hoje = (ctx.get('agora') or datetime.now()).strftime('%Y-%m-%d')
    return [{'_data': _dt(t.get('criado')), 'concluida': _sn(t.get('concluida')),
             'atrasada': _sn(not t.get('concluida') and str(t.get('prazo') or '')[:10] and str(t.get('prazo'))[:10] < hoje),
             'prioridade': _txt(t.get('prioridade')), 'responsavel': _txt(t.get('responsavel'))} for t in linhas]


@fonte('crm_propostas', 'Propostas (CRM)', 'Propostas comerciais montadas no CRM.', 'crm', data='Criada em', grupo='CRM',
       usuario=True, campos={'status': C('Situação'), 'valor': C('Valor total', 'dinheiro')})
def _f_crm_propostas(ctx, ini, fim):
    linhas, _ = _crm_linhas(ctx, 'propostas', ('id', 'cliente_id', 'status', 'itens', 'desconto_centavos', 'criado'))
    out = []
    for p in linhas:
        try:
            itens = json.loads(p.get('itens') or '[]')
            total = sum(int(i.get('quantidade') or 0) * int(i.get('valor_centavos') or 0) for i in itens if isinstance(i, dict))
        except (TypeError, ValueError):
            total = 0
        out.append({'_data': _dt(p.get('criado')), 'status': _txt(p.get('status')),
                    'valor': (total - int(p.get('desconto_centavos') or 0)) / 100})
    return out


@fonte('reunioes', 'Reuniões', 'Reuniões marcadas na agenda (cada pessoa vê as agendas que pode ver).', LIVRE,
       data='Início da reunião', grupo='CRM', usuario=True,
       campos={'status': C('Situação', opcoes=['Agendada', 'Concluída', 'Cancelada']), 'agenda': C('Agenda de'),
               'duracao': C('Duração', 'duracao')})
def _f_reunioes(ctx, ini, fim):
    db = _ro(ctx.get('agenda_db'))
    if db is None:
        return []
    with closing(db):
        try:
            tem = _cols(db, 'reunioes')
            sel = 'inicio_iso, status, duracao_min' + (', agenda' if 'agenda' in tem else ", 'dono' agenda")
            linhas = [dict(r) for r in db.execute('SELECT ' + sel + ' FROM reunioes LIMIT ?', (MAX_LINHAS + 1,))]
        except sqlite3.Error:
            return []
    ver = ctx.get('_agendas')          # None = todas
    nomes = {}
    try:
        nomes = ctx['agenda_nomes']() if ctx.get('agenda_nomes') else {}
    except Exception:
        pass
    rot = {'agendada': 'Agendada', 'concluida': 'Concluída', 'cancelada': 'Cancelada'}
    return [{'_data': _dt(r.get('inicio_iso')), 'status': rot.get(r.get('status'), _txt(r.get('status')).capitalize()),
             'agenda': _txt(nomes.get(r.get('agenda') or 'dono') or 'Agenda'), 'duracao': float((r.get('duracao_min') or 0) * 60)}
            for r in linhas if ver is None or (r.get('agenda') or 'dono') in ver]


@fonte('agentes', 'Agentes de atendimento', 'O que os agentes automáticos fizeram com cada mensagem.', GESTOR,
       data='Hora', grupo='Automações', existe=('agentes_db', 'atividade'),
       campos={'agente': C('Agente'), 'status': C('Situação'), 'respondeu': C('Respondeu', opcoes=[SIM, NAO])})
def _f_agentes(ctx, ini, fim):
    db = _ro(ctx.get('agentes_db'))
    if db is None:
        return []
    with closing(db):
        try:
            nomes = {}
            for r in db.execute('SELECT id, configuracao FROM agentes'):
                try:
                    nomes[r['id']] = (json.loads(r['configuracao']) or {}).get('nome') or 'Agente'
                except (TypeError, ValueError):
                    nomes[r['id']] = 'Agente'
            sql, args = 'SELECT agente, hora, status, enviado FROM atividade WHERE 1=1', []
            if ini:
                sql += ' AND hora >= ?'
                args.append(ini.timestamp())
            if fim:
                sql += ' AND hora < ?'
                args.append(fim.timestamp())
            linhas = db.execute(sql + ' LIMIT ?', args + [MAX_LINHAS + 1]).fetchall()
        except sqlite3.Error:
            return []
    return [{'_data': _dt(r['hora']), 'agente': _txt(nomes.get(r['agente'], 'Agente apagado')),
             'status': _txt(r['status']).capitalize(), 'respondeu': _sn(r['enviado'])} for r in linhas]


@fonte('ia_uso', 'Uso da IA', 'Chamadas feitas à IA por recurso e provedor (sem conteúdo das conversas). '
       'A contagem soma as chamadas.', 'ia', nivel=3, data='Dia', grupo='Sistema', peso='chamadas',
       existe=('ia_db', 'uso_ia'),
       campos={'recurso': C('Recurso'), 'provedor': C('Provedor'), 'chamadas': C('Chamadas', 'numero'),
               'sucessos': C('Chamadas com sucesso', 'numero'), 'entrada': C('Tokens de entrada', 'numero'),
               'saida': C('Tokens de saída', 'numero')})
def _f_ia_uso(ctx, ini, fim):
    db = _ro(ctx.get('ia_db'))
    if db is None:
        return []
    with closing(db):
        try:
            sql, args = 'SELECT dia, recurso, provedor, chamadas, sucessos, entrada, saida FROM uso_ia WHERE 1=1', []
            if ini:
                sql += ' AND dia >= ?'
                args.append(ini.strftime('%Y-%m-%d'))
            if fim:
                sql += ' AND dia < ?'
                args.append(fim.strftime('%Y-%m-%d'))
            linhas = db.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []
    rec, prov = ctx.get('ia_recursos') or {}, ctx.get('ia_provedores') or {}
    return [{'_data': _dt(r['dia']), '_n': r['chamadas'], 'recurso': rec.get(r['recurso'], r['recurso']),
             'provedor': prov.get(r['provedor'], r['provedor']), 'chamadas': float(r['chamadas']),
             'sucessos': float(r['sucessos']), 'entrada': float(r['entrada']), 'saida': float(r['saida'])} for r in linhas]


# ---------------------------------------------------------------- fontes: empresa (painel central)
def _gestao(ctx):
    caminho = ctx.get('gestao_db')
    return _ro(caminho() if callable(caminho) else caminho)


FIN_STATUS = {'open': 'Em aberto', 'paid': 'Pago', 'received': 'Recebido', 'cancelled': 'Cancelado'}


@fonte('financeiro', 'Contas a pagar e receber', 'Lançamentos do Financeiro (Gestão).', 'financeiro',
       data='Vencimento', escopo='empresa', grupo='Gestão',
       campos={'tipo': C('Tipo', opcoes=['A pagar', 'A receber']), 'situacao': C('Situação', opcoes=list(FIN_STATUS.values())),
               'atrasado': C('Vencido sem baixa', opcoes=[SIM, NAO]), 'categoria': C('Categoria'),
               'valor': C('Valor', 'dinheiro'), 'baixado': C('Valor já pago/recebido', 'dinheiro')})
def _f_financeiro(ctx, ini, fim):
    db = _gestao(ctx)
    if db is None:
        return []
    with closing(db):
        try:
            tem = _cols(db, 'finance_entries')
            linhas = db.execute('SELECT kind, status, amount_cents, settled_cents, due_date' +
                                (', category' if 'category' in tem else ", '' category") +
                                ' FROM finance_entries LIMIT ?', (MAX_LINHAS + 1,)).fetchall()
        except sqlite3.Error:
            return []
    hoje = (ctx.get('agora') or datetime.now()).strftime('%Y-%m-%d')
    return [{'_data': _dt(r['due_date']), 'tipo': 'A pagar' if r['kind'] == 'payable' else 'A receber',
             'situacao': FIN_STATUS.get(r['status'], r['status']),
             'atrasado': _sn(r['status'] == 'open' and str(r['due_date'] or '')[:10] < hoje),
             'categoria': _txt(r['category']), 'valor': (r['amount_cents'] or 0) / 100,
             'baixado': (r['settled_cents'] or 0) / 100} for r in linhas]


@fonte('estoque_produtos', 'Produtos em estoque (agora)', 'Situação atual dos produtos do Estoque (Gestão).', 'estoque',
       escopo='empresa', grupo='Gestão',
       campos={'categoria': C('Categoria'), 'deposito': C('Depósito'), 'ativo': C('Ativo', opcoes=[SIM, NAO]),
               'abaixo_minimo': C('Abaixo do mínimo', opcoes=[SIM, NAO]), 'saldo': C('Saldo', 'numero'),
               'preco': C('Preço de venda', 'dinheiro'), 'valor_estoque': C('Valor em estoque (custo)', 'dinheiro')})
def _f_estoque_produtos(ctx, ini, fim):
    db = _gestao(ctx)
    if db is None:
        return []
    with closing(db):
        try:
            tem = _cols(db, 'products')
            extra = [c if c in tem else 'NULL ' + c for c in ('category', 'price_cents', 'cost_cents')]
            linhas = db.execute('SELECT warehouse, balance, minimum, enabled, ' + ', '.join(extra) +
                                ' FROM products LIMIT ?', (MAX_LINHAS + 1,)).fetchall()
        except sqlite3.Error:
            return []
    return [{'_data': None, 'categoria': _txt(r['category']), 'deposito': _txt(r['warehouse']), 'ativo': _sn(r['enabled']),
             'abaixo_minimo': _sn(r['enabled'] and (r['balance'] or 0) < (r['minimum'] or 0)),
             'saldo': float(r['balance'] or 0), 'preco': (r['price_cents'] / 100) if r['price_cents'] is not None else None,
             'valor_estoque': ((r['cost_cents'] or 0) * max(r['balance'] or 0, 0)) / 100} for r in linhas]


@fonte('estoque_movimentos', 'Movimentos de estoque', 'Entradas e saídas registradas no Estoque (Gestão).', 'estoque',
       data='Data do movimento', escopo='empresa', grupo='Gestão',
       campos={'direcao': C('Direção', opcoes=['Entrada', 'Saída']), 'tipo': C('Tipo'), 'motivo': C('Motivo'),
               'produto': C('Produto'), 'quantidade': C('Quantidade', 'numero')})
def _f_estoque_movimentos(ctx, ini, fim):
    db = _gestao(ctx)
    if db is None:
        return []
    with closing(db):
        try:
            tem = _cols(db, 'stock_moves')
            linhas = db.execute('SELECT m.delta, m.reason, m.created, p.name' +
                                (', m.kind' if 'kind' in tem else ", '' kind") +
                                (', m.occurred_on' if 'occurred_on' in tem else ", '' occurred_on") +
                                ' FROM stock_moves m LEFT JOIN products p ON p.id=m.product_id LIMIT ?',
                                (MAX_LINHAS + 1,)).fetchall()
        except sqlite3.Error:
            return []
    return [{'_data': _dt(r['occurred_on']) or _dt(r['created']), 'direcao': 'Entrada' if (r['delta'] or 0) > 0 else 'Saída',
             'tipo': _txt(r['kind']), 'motivo': _txt(r['reason']), 'produto': _txt(r['name'] or 'Produto apagado'),
             'quantidade': float(abs(r['delta'] or 0))} for r in linhas]


@fonte('notas_fiscais', 'Notas fiscais', 'Notas registradas na Gestão (NF-e, NFC-e e NFS-e).', 'nota_fiscal',
       data='Data de emissão', escopo='empresa', grupo='Gestão',
       campos={'tipo': C('Tipo', opcoes=['NF-e', 'NFC-e', 'NFS-e']),
               'situacao': C('Situação', opcoes=['Rascunho', 'Registrada', 'Cancelada']), 'total': C('Total', 'dinheiro')})
def _f_notas_fiscais(ctx, ini, fim):
    db = _gestao(ctx)
    if db is None:
        return []
    with closing(db):
        try:
            linhas = db.execute('SELECT type, status, total_cents, issued_on, created FROM fiscal_documents LIMIT ?',
                                (MAX_LINHAS + 1,)).fetchall()
        except sqlite3.Error:
            return []
    return [{'_data': _dt(r['issued_on']) or _dt(r['created']),
             'tipo': {'nfe': 'NF-e', 'nfce': 'NFC-e', 'nfse': 'NFS-e'}.get(r['type'], r['type']),
             'situacao': {'draft': 'Rascunho', 'registered': 'Registrada', 'cancelled': 'Cancelada'}.get(r['status'], r['status']),
             'total': (r['total_cents'] or 0) / 100} for r in linhas]


@fonte('conteudo', 'Calendário de conteúdo', 'Posts e conteúdos planejados no Marketing (cada pessoa vê o seu).',
       'campanhas', data='Data planejada', escopo='empresa', grupo='Marketing',
       campos={'canal': C('Canal'), 'formato': C('Formato'), 'status': C('Situação')})
def _f_conteudo(ctx, ini, fim):
    db = _ro(ctx.get('conteudo_db'))
    if db is None:
        return []
    with closing(db):
        try:
            linhas = db.execute('SELECT canal, formato, status, data FROM conteudo_editorial WHERE dono=? AND arquivado=0',
                                (ctx.get('_dono') or 'dono',)).fetchall()
        except sqlite3.Error:
            return []
    can, fmt, stt = ctx.get('mk_canais') or {}, ctx.get('mk_formatos') or {}, ctx.get('mk_status') or {}
    return [{'_data': _dt(r['data']), 'canal': can.get(r['canal'], r['canal']), 'formato': fmt.get(r['formato'], r['formato']),
             'status': stt.get(r['status'], r['status'])} for r in linhas]


@fonte('financeiro_baixas', 'Pagamentos e recebimentos', 'Dinheiro que entrou ou saiu de verdade: cada baixa '
       'registrada no Financeiro (Gestão), na data do pagamento.', 'financeiro', data='Data do pagamento',
       escopo='empresa', grupo='Gestão',
       campos={'tipo': C('Tipo', opcoes=['Recebimento', 'Pagamento']), 'forma': C('Forma de pagamento'),
               'categoria': C('Categoria'), 'valor': C('Valor', 'dinheiro')})
def _f_financeiro_baixas(ctx, ini, fim):
    db = _gestao(ctx)
    if db is None:
        return []
    with closing(db):
        try:
            tem = _cols(db, 'finance_entries')
            linhas = db.execute('SELECT s.amount_cents, s.paid_on, s.method, f.kind, f.status' +
                                (', f.category' if 'category' in tem else ", '' category") +
                                ' FROM finance_settlements s JOIN finance_entries f ON f.id=s.entry_id LIMIT ?',
                                (MAX_LINHAS + 1,)).fetchall()
        except sqlite3.Error:
            return []
    return [{'_data': _dt(r['paid_on']), 'tipo': 'Pagamento' if r['kind'] == 'payable' else 'Recebimento',
             'forma': _txt(r['method']), 'categoria': _txt(r['category']), 'valor': (r['amount_cents'] or 0) / 100}
            for r in linhas if r['status'] != 'cancelled']


CENTRAIS = tuple(f.id for f in FONTES.values() if f.escopo == 'empresa')


# ---------------------------------------------------------------- validação
def _limpo(v, nome, limite=40):
    if not isinstance(v, str) or not re.fullmatch(r'[a-zA-Z0-9_çãáéíóúâêôõ]{1,%d}' % limite, v):
        raise ErroMetrica(nome + ' inválido.')
    return v


def validar(cfg, fonte_id=None):
    """Confere a configuração contra o catálogo. Devolve uma cópia limpa ou lança ErroMetrica."""
    if not isinstance(cfg, dict):
        raise ErroMetrica('Configuração inválida.')
    permitidas = {'fonte', 'medida', 'campo', 'filtros', 'parte', 'periodo', 'período', 'de', 'ate', 'agrupar_por', 'limite',
                  'comparar', 'acumulado'}
    sobra = set(cfg) - permitidas
    if sobra:
        raise ErroMetrica('Opção desconhecida: ' + sorted(sobra)[0][:30] + '.')
    fid = fonte_id or cfg.get('fonte')
    if cfg.get('fonte') and fonte_id and cfg.get('fonte') != fonte_id:
        raise ErroMetrica('A fonte do pedido não confere.')
    f = FONTES.get(fid) if isinstance(fid, str) else None
    if not f:
        raise ErroMetrica('Fonte de dados desconhecida.')
    medida = cfg.get('medida') or 'contagem'
    medida = ALIAS_MEDIDA.get(medida, medida) if isinstance(medida, str) else medida
    if medida not in MEDIDAS:
        raise ErroMetrica('Forma de contar desconhecida.')
    campo = cfg.get('campo') or ''
    if medida in ('contagem', 'percentual'):
        campo = ''
    else:
        if campo not in f.campos:
            raise ErroMetrica('Campo desconhecido para esta fonte.')
        tipo = f.campos[campo]['tipo']
        if medida == 'distintos' and tipo in NUMERICOS:
            raise ErroMetrica('"Quantos diferentes" só vale para campos de texto.')
        if medida != 'distintos' and tipo not in NUMERICOS:
            raise ErroMetrica('Soma, média, mediana, mínimo e máximo só valem para campos de número.')
    limpos = _filtros(f, cfg.get('filtros') or [])
    parte = _filtros(f, cfg.get('parte') or []) if medida == 'percentual' else []
    if medida == 'percentual' and not parte:
        raise ErroMetrica('No percentual, diga qual parte do total conta (ex.: Situação é igual a Ganha).')
    periodo = cfg.get('periodo', cfg.get('período')) or ('30d' if f.data else 'tudo')
    return _validar_resto(f, cfg, medida, campo, limpos, parte, periodo)


def _filtros(f, filtros):
    if not isinstance(filtros, list) or len(filtros) > MAX_FILTROS:
        raise ErroMetrica('No máximo %d filtros.' % MAX_FILTROS)
    limpos = []
    for x in filtros:
        if not isinstance(x, dict) or set(x) - {'campo', 'op', 'valor'}:
            raise ErroMetrica('Filtro inválido.')
        c, op, v = x.get('campo'), x.get('op') or 'igual', x.get('valor')
        if c not in f.campos:
            raise ErroMetrica('Campo de filtro desconhecido.')
        if op not in OPERADORES:
            raise ErroMetrica('Comparação de filtro desconhecida.')
        tipo = f.campos[c]['tipo']
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = str(v)
        if not isinstance(v, str) or len(v) > 100:
            raise ErroMetrica('Valor de filtro inválido.')
        if tipo in NUMERICOS:
            if op == 'contem':
                raise ErroMetrica('"Contém" não vale para campos de número.')
            if _num(v) is None:
                raise ErroMetrica('O filtro de "' + f.campos[c]['rotulo'] + '" precisa de um número.')
        elif op in ('maior', 'menor'):
            raise ErroMetrica('"Maior" e "menor" só valem para campos de número.')
        limpos.append({'campo': c, 'op': op, 'valor': v.strip()})
    return limpos


def _validar_resto(f, cfg, medida, campo, limpos, parte, periodo):
    periodo = ALIAS_PERIODO.get(periodo, periodo) if isinstance(periodo, str) else periodo
    if periodo not in PERIODOS:
        raise ErroMetrica('Período desconhecido.')
    de = ate = ''
    if periodo == 'personalizado':
        try:
            d0 = date.fromisoformat(str(cfg.get('de') or ''))
            d1 = date.fromisoformat(str(cfg.get('ate') or ''))
        except ValueError:
            raise ErroMetrica('Escolha as datas do período (de e até).') from None
        if d1 < d0:
            raise ErroMetrica('A data final vem antes da inicial.')
        if (d1 - d0).days >= MAX_DIAS_PERSONALIZADO:
            raise ErroMetrica('Escolha no máximo %d dias.' % MAX_DIAS_PERSONALIZADO)
        de, ate = d0.isoformat(), d1.isoformat()
    agrupar = cfg.get('agrupar_por') or 'nenhum'
    agrupar = ALIAS_AGRUP.get(agrupar, agrupar) if isinstance(agrupar, str) else agrupar
    if agrupar != 'nenhum':
        if agrupar in AGRUP_TEMPO:
            if not f.data:
                raise ErroMetrica('Esta fonte mostra a situação de agora: não dá para separar por tempo.')
        elif agrupar not in f.campos or f.campos[agrupar]['tipo'] in NUMERICOS:
            raise ErroMetrica('Forma de separar desconhecida.')
    try:
        limite = int(cfg.get('limite') or 10)
    except (TypeError, ValueError):
        raise ErroMetrica('Limite inválido.') from None
    if not 1 <= limite <= 50:
        raise ErroMetrica('O limite vai de 1 a 50.')
    r = {'fonte': f.id, 'medida': medida, 'campo': campo, 'filtros': limpos, 'periodo': periodo if f.data else 'tudo',
         'agrupar_por': agrupar, 'limite': limite, 'comparar': bool(cfg.get('comparar')) and bool(f.data),
         'acumulado': bool(cfg.get('acumulado')) and agrupar in ('dia', 'semana', 'mes')}
    if parte:
        r['parte'] = parte
    if de:
        r.update(de=de, ate=ate)
    return r


def intervalo(cfg, agora=None):
    """(início, fim exclusivo, rótulo). Datas locais sem fuso; (None, None) = sem limite."""
    agora = agora or datetime.now()
    hoje = datetime(agora.year, agora.month, agora.day)
    p = cfg['periodo']
    if p == 'hoje':
        return hoje, hoje + timedelta(days=1), 'Hoje'
    if p == 'ontem':
        return hoje - timedelta(days=1), hoje, 'Ontem'
    if p in ('7d', '30d', '90d'):
        n = int(p[:-1])
        return hoje - timedelta(days=n - 1), hoje + timedelta(days=1), PERIODOS[p]
    if p == 'mes':
        prox = datetime(hoje.year + (hoje.month == 12), hoje.month % 12 + 1, 1)
        return datetime(hoje.year, hoje.month, 1), prox, 'Este mês'
    if p == 'mes_passado':
        ini = datetime(hoje.year - (hoje.month == 1), (hoje.month - 2) % 12 + 1, 1)
        return ini, datetime(hoje.year, hoje.month, 1), 'Mês passado'
    if p == 'ano':
        return datetime(hoje.year, 1, 1), datetime(hoje.year + 1, 1, 1), 'Este ano'
    if p == 'personalizado':
        d0, d1 = date.fromisoformat(cfg['de']), date.fromisoformat(cfg['ate'])
        return datetime(d0.year, d0.month, d0.day), datetime(d1.year, d1.month, d1.day) + timedelta(days=1), \
            d0.strftime('%d/%m/%Y') + ' a ' + d1.strftime('%d/%m/%Y')
    return None, None, 'Desde o começo'


# ---------------------------------------------------------------- cálculo
def _passa(row, filtros, campos):
    for x in filtros:
        v, alvo, op = row.get(x['campo']), x['valor'], x['op']
        tipo = campos[x['campo']]['tipo']
        if tipo in NUMERICOS:
            n, a = (v if isinstance(v, (int, float)) else _num(v)), _num(alvo)
            if n is None:
                return False
            if tipo == 'duracao':
                a = a * 60          # filtros de duração são digitados em minutos
            ok = {'igual': n == a, 'diferente': n != a, 'maior': n > a, 'menor': n < a}[op]
        else:
            vals = [str(i).casefold() for i in v] if isinstance(v, list) else [str(v if v is not None else '').casefold()]
            a = alvo.casefold()
            if op == 'igual':
                ok = a in vals
            elif op == 'diferente':
                ok = a not in vals
            else:
                ok = any(a in i for i in vals)
        if not ok:
            return False
    return True


def _chave_tempo(d, agrupar):
    if agrupar == 'dia':
        return d.strftime('%Y-%m-%d')
    if agrupar == 'semana':
        return (d - timedelta(days=d.weekday())).strftime('%Y-%m-%d')
    if agrupar == 'mes':
        return d.strftime('%Y-%m')
    if agrupar == 'hora':
        return '%02d' % d.hour
    return str(d.weekday())


def _rotulo_tempo(k, agrupar):
    if agrupar == 'dia':
        return k[8:10] + '/' + k[5:7]
    if agrupar == 'semana':
        return 'sem. ' + k[8:10] + '/' + k[5:7]
    if agrupar == 'mes':
        return MESES[int(k[5:7]) - 1] + '/' + k[2:4]
    if agrupar == 'hora':
        return k + 'h'
    return DIAS_SEMANA[int(k)]


def _baldes(ini, fim, agrupar, chaves):
    if agrupar == 'hora':
        return ['%02d' % h for h in range(24)]
    if agrupar == 'dia_semana':
        return [str(i) for i in range(7)]
    if ini is None or fim is None:
        if not chaves:
            return []
        ini, fim = _dt(min(chaves) + ('-01' if agrupar == 'mes' else '')), \
            _dt(max(chaves) + ('-01' if agrupar == 'mes' else '')) + timedelta(days=1)
    out, d = [], ini
    if agrupar == 'semana':
        d = ini - timedelta(days=ini.weekday())
    if agrupar == 'mes':
        d = datetime(ini.year, ini.month, 1)
    while d < fim and len(out) < 5000:
        out.append(_chave_tempo(d, agrupar))
        if agrupar == 'dia':
            d += timedelta(days=1)
        elif agrupar == 'semana':
            d += timedelta(days=7)
        else:
            d = datetime(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out[-MAX_BALDES:]


class _Acc:
    __slots__ = ('n', 'soma', 'qtd', 'min', 'max', 'set', 'vals', 'parte')

    def __init__(self):
        self.n, self.soma, self.qtd, self.min, self.max, self.set = 0, 0.0, 0, None, None, set()
        self.vals, self.parte = [], 0

    def add(self, peso, valor, medida, na_parte=False):
        self.n += peso
        if medida == 'percentual':
            self.parte += peso if na_parte else 0
        elif medida == 'distintos':
            for v in (valor if isinstance(valor, list) else [valor]):
                if v not in (None, ''):
                    self.set.add(str(v))
        elif medida != 'contagem' and isinstance(valor, (int, float)):
            self.soma += valor
            self.qtd += 1
            self.min = valor if self.min is None else min(self.min, valor)
            self.max = valor if self.max is None else max(self.max, valor)
            if medida == 'mediana':
                self.vals.append(valor)

    def valor(self, medida):
        if medida == 'contagem':
            return self.n
        if medida == 'percentual':
            return (100.0 * self.parte / self.n) if self.n else None
        if medida == 'mediana':
            if not self.vals:
                return None
            v, m = sorted(self.vals), len(self.vals) // 2
            return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2
        if medida == 'distintos':
            return len(self.set)
        if medida == 'soma':
            return self.soma
        if medida == 'media':
            return (self.soma / self.qtd) if self.qtd else None
        return self.min if medida == 'minimo' else self.max


def _arred(v, tipo):
    if v is None:
        return None
    if tipo in ('dinheiro', 'percentual'):
        return round(v, 2)
    if tipo == 'duracao':
        return int(round(v))
    return round(v, 2) if isinstance(v, float) and v != int(v) else int(v)


def _agregar(f, c, linhas, ini, fim):
    medida, campo, agrupar = c['medida'], c['campo'], c['agrupar_por']
    total, grupos, lidas, parcial = _Acc(), {}, 0, False
    tempo = agrupar in AGRUP_TEMPO
    lista = (not tempo) and agrupar != 'nenhum' and f.campos[agrupar]['tipo'] == 'lista'
    for row in linhas:
        lidas += 1
        if lidas > MAX_LINHAS:
            parcial = True
            break
        d = row.get('_data')
        if f.data and (ini or fim):
            if d is None or (ini and d < ini) or (fim and d >= fim):
                continue
        if c['filtros'] and not _passa(row, c['filtros'], f.campos):
            continue
        peso = row.get('_n', 1) or 0
        valor = row.get(campo) if campo else None
        na_parte = medida == 'percentual' and _passa(row, c['parte'], f.campos)
        total.add(peso, valor, medida, na_parte)
        if agrupar == 'nenhum':
            continue
        if tempo:
            if d is None:
                continue
            chaves = [_chave_tempo(d, agrupar)]
        else:
            v = row.get(agrupar)
            chaves = ([str(i) for i in v] or ['(sem)']) if lista else [str(v) if v not in (None, '') else '(vazio)']
        for k in chaves:
            g = grupos.get(k)
            if g is None:
                g = grupos[k] = _Acc()
            g.add(peso, valor, medida, na_parte)
    return total, grupos, parcial, lidas


def calcular(fonte_id, cfg, ctx, agora=None):
    """Calcula a métrica. ctx traz caminhos e funções de leitura (e '_proprio', '_agendas', '_dono' já resolvidos)."""
    c = validar(cfg, fonte_id)
    f = FONTES[c['fonte']]
    agora = agora or ctx.get('agora') or datetime.now()
    ini, fim, rotulo = intervalo(c, agora) if f.data else (None, None, 'Agora')
    aviso = ''
    if f.max_dias and f.data:
        limite = (fim or agora) - timedelta(days=f.max_dias)
        if ini is None or ini < limite:
            ini = datetime(limite.year, limite.month, limite.day)
            aviso = 'Esta fonte olha no máximo os últimos %d dias.' % f.max_dias
    total, grupos, parcial, lidas = _agregar(f, c, f.carregar(ctx, ini, fim) or [], ini, fim)
    medida = c['medida']
    tipo = 'percentual' if medida == 'percentual' else \
        f.campos[c['campo']]['tipo'] if c['campo'] and medida != 'distintos' else 'numero'
    sem_dados = lidas == 0 and not _tem_registros(ctx, f)   # fonte vazia: "sem dados", não zero
    serie = []
    if c['agrupar_por'] in AGRUP_TEMPO:
        chaves = _baldes(ini, fim, c['agrupar_por'], list(grupos))
        vazio = 0 if medida in ('contagem', 'soma', 'distintos') and not sem_dados else None
        soma = 0
        for k in chaves:
            g = grupos.get(k)
            v = _arred(g.valor(medida), tipo) if g else vazio
            if c.get('acumulado') and medida in ('contagem', 'soma') and v is not None:
                soma += v
                v = _arred(soma, tipo) if tipo == 'dinheiro' else soma
            serie.append({'chave': k, 'rotulo': _rotulo_tempo(k, c['agrupar_por']), 'valor': v})
    elif c['agrupar_por'] != 'nenhum':
        itens = [(k, g.valor(medida)) for k, g in grupos.items()]
        itens.sort(key=lambda x: (x[1] is None, -(x[1] or 0), x[0].casefold()))
        cabem, resto = itens[:c['limite']], itens[c['limite']:]
        serie = [{'chave': k, 'rotulo': k, 'valor': _arred(v, tipo)} for k, v in cabem]
        if resto and medida in ('contagem', 'soma'):
            serie.append({'chave': '__outros', 'rotulo': 'Outros (%d)' % len(resto),
                          'valor': _arred(sum(v or 0 for _, v in resto), tipo)})
    r = {'success': True, 'fonte': f.id, 'medida': medida, 'tipo_valor': tipo,
         'valor': None if sem_dados else _arred(total.valor(medida), tipo), 'sem_dados': sem_dados,
         'serie': serie, 'periodo': {'id': c['periodo'], 'rotulo': rotulo,
                                    'de': ini.strftime('%Y-%m-%d') if ini else None,
                                    'ate': (fim - timedelta(seconds=1)).strftime('%Y-%m-%d') if fim else None},
         'parcial': parcial, 'aviso': aviso, 'calculado': agora.strftime('%H:%M')}
    if medida == 'percentual':
        r.update(base=total.n, parte=total.parte)
    if c['comparar'] and ini and fim and c['periodo'] != 'tudo':
        dur = fim - ini
        corte = min(agora, fim) - ini if agora > ini else dur
        p_ini = ini - dur
        if c['periodo'] in ('mes', 'mes_passado'):          # mês anterior de calendário
            p_ini = datetime(ini.year - (ini.month == 1), (ini.month - 2) % 12 + 1, 1)
        elif c['periodo'] == 'ano':
            p_ini = datetime(ini.year - 1, 1, 1)
        p_fim = min(p_ini + corte, ini)
        t2, _, _, _ = _agregar(f, dict(c, agrupar_por='nenhum'), f.carregar(ctx, p_ini, p_fim) or [], p_ini, p_fim)
        r['anterior'] = None if sem_dados else _arred(t2.valor(medida), tipo)
    return r


# ---------------------------------------------------------------- arrumação (layout) do Início
def layout_padrao():
    """Todos os itens do Início, na ordem de sempre (era o que aparecia antes de cada um escolher)."""
    return [{'id': k, 'tipo': 'padrao', 'chave': k, 'titulo': t, 'oculto': False} for k, t, *_ in PADRAO]


def layout_sugerido(quem=None, ctx=None):
    """Sugestão de 1 clique: só os itens que a pessoa pode ver."""
    return [{'id': k, 'tipo': 'padrao', 'chave': k, 'titulo': _PADRAO[k][0], 'oculto': False} for k in SUGESTAO
            if nivel(quem, _PADRAO[k][1], ctx) >= 1]


def _card_ok(card, quem, ctx):
    if card['tipo'] == 'padrao':
        return nivel(quem, _PADRAO[card['chave']][1], ctx) >= 1
    f = FONTES.get(card['config']['fonte'])
    return bool(f) and pode(quem, f, ctx)


def _medidas(x):
    """Largura em colunas (1 a 4) e altura (c/n/a) escolhidas ao redimensionar; ausentes = tamanho automático."""
    r = {}
    larg = x.get('largura')
    if larg is not None:
        if isinstance(larg, bool) or not isinstance(larg, int) or not 1 <= larg <= 4:
            raise ErroMetrica('Largura do card inválida.')
        r['largura'] = larg
    alt = x.get('altura')
    if alt is not None:
        if alt not in ALTURAS:
            raise ErroMetrica('Altura do card inválida.')
        r['altura'] = alt
    return r


def nome_quadro(nome):
    nome = re.sub(r'[\x00-\x1f\x7f<>]', '', nome if isinstance(nome, str) else '')
    return re.sub(r'\s+', ' ', nome).strip()[:30]


def validar_quadros(quadros):
    """Lista de quadros {id, nome, cards}: no máximo MAX_QUADROS, cada um com no máximo MAX_CARDS cards."""
    if not isinstance(quadros, list) or not 1 <= len(quadros) <= MAX_QUADROS:
        raise ErroMetrica('Use de 1 a %d quadros.' % MAX_QUADROS)
    out, ids = [], set()
    for q in quadros:
        if not isinstance(q, dict):
            raise ErroMetrica('Quadro inválido.')
        qid = q.get('id')
        if not isinstance(qid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', qid) or qid in ids:
            raise ErroMetrica('Identificador de quadro inválido ou repetido.')
        ids.add(qid)
        nome = nome_quadro(q.get('nome'))
        if not nome:
            raise ErroMetrica('Dê um nome para o quadro.')
        out.append({'id': qid, 'nome': nome, 'cards': validar_cards(q.get('cards'))})
    return out


def validar_cards(cards):
    if not isinstance(cards, list) or len(cards) > MAX_CARDS:
        raise ErroMetrica('No máximo %d cards no Início.' % MAX_CARDS)
    out, ids = [], set()
    for x in cards:
        if not isinstance(x, dict):
            raise ErroMetrica('Card inválido.')
        cid = x.get('id')
        if not isinstance(cid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', cid) or cid in ids:
            raise ErroMetrica('Identificador de card inválido ou repetido.')
        ids.add(cid)
        titulo = x.get('titulo') or ''
        if not isinstance(titulo, str) or len(titulo) > 60:
            raise ErroMetrica('O nome do card tem no máximo 60 letras.')
        titulo = re.sub(r'[\x00-\x1f]', '', titulo).strip()
        if x.get('tipo') == 'padrao':
            if x.get('chave') not in _PADRAO:
                raise ErroMetrica('Card padrão desconhecido.')
            card = {'id': cid, 'tipo': 'padrao', 'chave': x['chave'], 'titulo': titulo or _PADRAO[x['chave']][0],
                    'oculto': bool(x.get('oculto'))}
            card.update(_medidas(x))
            out.append(card)
            continue
        if x.get('tipo') != 'metrica':
            raise ErroMetrica('Tipo de card desconhecido.')
        visual = x.get('visual') or 'numero'
        if visual not in VISUAIS:
            raise ErroMetrica('Visual desconhecido.')
        tamanho = x.get('tamanho') or 'p'
        if tamanho not in TAMANHOS:
            raise ErroMetrica('Tamanho desconhecido.')
        if not titulo:
            raise ErroMetrica('Dê um nome para a métrica.')
        card = {'id': cid, 'tipo': 'metrica', 'titulo': titulo, 'config': validar(x.get('config')),
                'visual': visual, 'tamanho': tamanho, 'oculto': bool(x.get('oculto'))}
        card.update(_medidas(x))
        out.append(card)
    for i, card in enumerate(out):
        card['ordem'] = i
    return out


class Arrumacao:
    """Cards do Início por pessoa ('dono' ou 'p:<id>') em um arquivo JSON do painel central."""

    def __init__(self, arquivo):
        self.arquivo = Path(arquivo)
        self._lock = threading.Lock()

    def _ler(self):
        try:
            if self.arquivo.stat().st_size > 4 * 1024 * 1024:
                return {}
            d = json.loads(self.arquivo.read_text(encoding='utf-8'))
            return d if isinstance(d, dict) and isinstance(d.get('paineis'), dict) else {}
        except (OSError, ValueError):
            return {}

    def _gravar(self, d):
        tmp = self.arquivo.with_suffix('.tmp')
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, self.arquivo)

    @staticmethod
    def _quadros_salvos(salvo):
        """Quadros guardados. Arrumação antiga (só "cards", sem "quadros") vira o quadro "Principal".
        Arrumações da versão 1 ganham no fim os blocos que a pessoa já via."""
        if isinstance(salvo.get('quadros'), list):
            qs = [{'id': str(q.get('id')), 'nome': nome_quadro(q.get('nome')) or 'Quadro',
                   'cards': [dict(c) for c in (q.get('cards') or []) if isinstance(c, dict)]}
                  for q in salvo['quadros'] if isinstance(q, dict)]
            if qs:
                return qs
        cards = [dict(c) for c in (salvo.get('cards') or []) if isinstance(c, dict)]
        if salvo.get('versao', 1) < VERSAO_LAYOUT:
            tem = {c.get('chave') for c in cards if c.get('tipo') == 'padrao'} | {c.get('id') for c in cards}
            cards += [{'id': k, 'tipo': 'padrao', 'chave': k, 'titulo': _PADRAO[k][0], 'oculto': False}
                      for k in _BLOCOS if k not in tem]
        return [{'id': 'principal', 'nome': 'Principal', 'cards': cards}]

    def obter(self, quem, ctx=None):
        """Quem nunca montou o Início recebe configurado=False e um quadro "Principal" vazio (a tela mostra a galeria).
        "cards" continua sendo os cards do quadro aberto (compatível com a tela antiga)."""
        chave = _quem_chave(quem)
        with self._lock:
            salvo = (self._ler().get('paineis') or {}).get(chave) if chave else None
        configurado = isinstance(salvo, dict) and isinstance(salvo.get('cards', salvo.get('quadros')), list)
        quadros = self._quadros_salvos(salvo) if configurado else [{'id': 'principal', 'nome': 'Principal', 'cards': []}]
        for q in quadros:
            visiveis = []
            for card in q['cards']:
                try:
                    if _card_ok(card, quem, ctx):
                        visiveis.append(card)
                except (KeyError, TypeError):
                    continue
            for i, card in enumerate(visiveis):
                card['ordem'] = i
            q['cards'] = visiveis
        ativo = salvo.get('ativo') if configurado else None
        if ativo not in {q['id'] for q in quadros}:
            ativo = quadros[0]['id']
        cards = next(q['cards'] for q in quadros if q['id'] == ativo)
        return {'cards': cards, 'quadros': quadros, 'ativo': ativo, 'configurado': configurado, 'padrao': not configurado,
                'sugestao': layout_sugerido(quem, ctx), 'atualizado': salvo.get('atualizado') if configurado else None}

    def salvar(self, quem, cards=None, ctx=None, quadros=None, ativo=None):
        """Com "quadros": grava todos. Só com "cards": troca os cards do quadro aberto. Só com "ativo": lembra o quadro aberto."""
        chave = _quem_chave(quem)
        if not chave:
            raise ErroMetrica('Faça login para salvar o seu Início.')
        if quadros is None and cards is None and ativo is not None:
            with self._lock:
                d = self._ler()
                salvo = (d.get('paineis') or {}).get(chave)
                if isinstance(salvo, dict) and ativo in {q['id'] for q in self._quadros_salvos(salvo)}:
                    salvo['ativo'] = ativo
                    self._gravar(d)
            return self.obter(quem, ctx)
        if quadros is None:
            atual = self.obter(quem, ctx)
            qs = [dict(q) for q in atual['quadros']]
            for q in qs:
                if q['id'] == atual['ativo']:
                    q['cards'] = cards
            quadros, ativo = qs, ativo or atual['ativo']
        novos = validar_quadros(quadros)
        for q in novos:
            for card in q['cards']:
                if not _card_ok(card, quem, ctx):
                    raise ErroMetrica('Você não tem acesso a "' + card['titulo'] + '".')
        if ativo not in {q['id'] for q in novos}:
            ativo = novos[0]['id']
        with self._lock:
            d = self._ler() or {'versao': 1, 'paineis': {}}
            antigo = self._quadros_salvos(d['paineis'][chave]) if isinstance(d['paineis'].get(chave), dict) else []
            guardados_de = {q['id']: q['cards'] for q in antigo}
            for q in novos:
                ids = {c['id'] for c in q['cards']}
                # cards que a pessoa não enxerga mais (permissão mudou) ficam guardados para quando voltar
                guardados = [c for c in guardados_de.get(q['id'], []) if c.get('id') not in ids and not _seguro(_card_ok, c, quem, ctx)]
                q['cards'] = (q['cards'] + guardados)[:MAX_CARDS + 10]
            if len(d['paineis']) >= 500 and chave not in d['paineis']:
                raise ErroMetrica('Limite de painéis salvos atingido.')
            d['paineis'][chave] = {'quadros': novos, 'ativo': ativo, 'versao': VERSAO_LAYOUT,
                                   'atualizado': time.strftime('%Y-%m-%dT%H:%M:%S')}
            self._gravar(d)
        return self.obter(quem, ctx)

    def restaurar(self, quem, ctx=None):
        chave = _quem_chave(quem)
        with self._lock:
            d = self._ler()
            if d and chave in d.get('paineis', {}):
                del d['paineis'][chave]
                self._gravar(d)
        return self.obter(quem, ctx)


def _seguro(funcao, *args):
    try:
        return funcao(*args)
    except (KeyError, TypeError):
        return False


def _m(titulo, visual, tamanho, **config):
    return {'titulo': titulo, 'visual': visual, 'tamanho': tamanho, 'config': config}


# Modelos prontos ("+ Nova métrica" > Modelos prontos). O Início esconde o modelo quando a fonte não tem dados.
MODELOS = (
    {'id': 'conversas_dia', 'tema': 'Atendimento', 'titulo': 'Conversas por dia',
     'descricao': 'Quantas conversas diferentes mandaram mensagem em cada dia, comparando com os 30 dias anteriores.',
     'cards': [_m('Conversas por dia', 'linha', 'm', fonte='mensagens', medida='distintos', campo='conversa',
                  filtros=[{'campo': 'direcao', 'op': 'igual', 'valor': 'Recebida'}], periodo='30d',
                  agrupar_por='dia', comparar=True)]},
    {'id': 'tempo_resposta', 'tema': 'Atendimento', 'titulo': 'Tempo de primeira resposta',
     'descricao': 'Mediana do tempo até a 1ª resposta (das 8h às 20h). A mediana não deixa poucos casos extremos distorcerem.',
     'cards': [_m('Tempo de 1ª resposta (mediana)', 'linha', 'm', fonte='respostas', medida='mediana', campo='tempo',
                  periodo='30d', agrupar_por='dia', comparar=True)]},
    {'id': 'atendimento_resolvido', 'tema': 'Atendimento', 'titulo': 'Atendimento resolvido',
     'descricao': 'Das conversas que receberam mensagem, quantas % já foram respondidas ou marcadas como resolvidas.',
     'cards': [_m('Atendimento resolvido', 'linha', 'm', fonte='atendimentos', medida='percentual',
                  parte=[{'campo': 'resolvida', 'op': 'igual', 'valor': SIM}], periodo='30d', agrupar_por='dia')]},
    {'id': 'funil_vendas', 'tema': 'Vendas e CRM', 'titulo': 'Funil de vendas',
     'descricao': 'Negócios abertos do CRM por etapa: quantidade e valor somado (dois cards).',
     'cards': [_m('Negócios abertos por etapa', 'barras', 'm', fonte='crm_oportunidades', medida='contagem',
                  filtros=[{'campo': 'situacao', 'op': 'igual', 'valor': 'Aberta'}], periodo='tudo', agrupar_por='etapa'),
               _m('Valor em aberto por etapa', 'barras', 'm', fonte='crm_oportunidades', medida='soma', campo='valor',
                  filtros=[{'campo': 'situacao', 'op': 'igual', 'valor': 'Aberta'}], periodo='tudo', agrupar_por='etapa')]},
    {'id': 'conversao_funil', 'tema': 'Vendas e CRM', 'titulo': 'Conversão do funil',
     'descricao': 'Negócios ganhos ÷ negócios criados nos últimos 90 dias, com a quantidade-base.',
     'cards': [_m('Conversão do funil (90 dias)', 'numero', 'p', fonte='crm_oportunidades', medida='percentual',
                  parte=[{'campo': 'situacao', 'op': 'igual', 'valor': 'Ganha'}], periodo='90d')]},
    {'id': 'receita_mes', 'tema': 'Financeiro', 'titulo': 'Receita recebida no mês',
     'descricao': 'Só o que foi pago de verdade (baixas de contas a receber), acumulado no mês. Nunca usa o valor do funil.',
     'cards': [_m('Receita recebida no mês', 'linha', 'm', fonte='financeiro_baixas', medida='soma', campo='valor',
                  filtros=[{'campo': 'tipo', 'op': 'igual', 'valor': 'Recebimento'}], periodo='mes',
                  agrupar_por='dia', acumulado=True)]},
)


def modelos(quem, ctx=None):
    out = []
    for m in MODELOS:
        if all(pode(quem, FONTES[c['config']['fonte']], ctx) for c in m['cards']):
            out.append(m)
    return out


def catalogo(quem, ctx=None):
    fontes = [f.publica() for f in FONTES.values() if pode(quem, f, ctx)]
    return {'success': True, 'fontes': fontes, 'medidas': MEDIDAS, 'periodos': PERIODOS, 'agrupar_tempo': AGRUP_TEMPO,
            'operadores': OPERADORES, 'visuais': VISUAIS, 'tamanhos': TAMANHOS,
            'padrao': [{'chave': k, 'titulo': t, 'tema': tema, 'forma': forma, 'descricao': desc}
                       for k, t, a, tema, forma, desc in PADRAO if nivel(quem, a, ctx) >= 1],
            'temas': TEMAS,
            'modelos': modelos(quem, ctx),
            'limites': {'filtros': MAX_FILTROS, 'cards': MAX_CARDS, 'quadros': MAX_QUADROS, 'dias': MAX_DIAS_PERSONALIZADO}}


# ---------------------------------------------------------------- cache e limite de cálculos pesados
class Cache:
    def __init__(self, segundos=CACHE_SEG, maximo=300):
        self.seg, self.max, self.d, self.lock = segundos, maximo, {}, threading.Lock()

    def pegar(self, chave):
        with self.lock:
            x = self.d.get(chave)
            if x and time.time() - x[0] < self.seg:
                return x[1]
            return None

    def por(self, chave, valor):
        with self.lock:
            if len(self.d) >= self.max:
                for k in sorted(self.d, key=lambda k: self.d[k][0])[:self.max // 3]:
                    del self.d[k]
            self.d[chave] = (time.time(), valor)


_cache = Cache()
_vagas = threading.BoundedSemaphore(3)


def calcular_com_cache(fonte_id, cfg, ctx, escopo_chave=''):
    c = validar(cfg, fonte_id)
    chave = (fonte_id, json.dumps(c, sort_keys=True), escopo_chave, time.strftime('%Y-%m-%d'))
    r = _cache.pegar(chave)
    if r is not None:
        return r
    if not _vagas.acquire(timeout=20):
        raise ErroMetrica('O painel está calculando muitas métricas agora. Tente de novo em instantes.')
    try:
        r = calcular(fonte_id, c, ctx)
    finally:
        _vagas.release()
    _cache.por(chave, r)
    return r


# ---------------------------------------------------------------- ligação com o servidor
def contexto(g):
    """Funções de leitura do servidor, resolvidas na hora do pedido (os módulos carregam em ordem)."""
    def chats():
        return g['api_chats_cache']()

    def para():
        return g['aliases']()[1]

    def estado():
        return g['estado_ler_cache']()

    def respostas(ini, fim):
        agora = datetime.now().astimezone()
        desde = (ini or (agora.replace(tzinfo=None) - timedelta(days=90))) - timedelta(days=8)
        trab = g['_fu_trabalho']()
        blocos, _, _ = g['_fu_blocos'](g['_fu_linhas'](desde.strftime('%Y-%m-%d')), g['aliases']()[1], agora)
        return [(j, t, s) for j, bl in blocos.items() if j in trab for t, s in bl]

    _prim = {'t': 0, 'marca': None, 'v': {}}

    def primeiras():
        marca = None
        try:
            marca = os.path.getmtime(g['MSG_DB'])
        except OSError:
            pass
        if _prim['marca'] == marca and time.time() - _prim['t'] < 300:
            return _prim['v']
        db = _ro(g['MSG_DB'])
        if db is None:
            return {}
        with closing(db):
            try:
                linhas = db.execute('SELECT chat_jid, min(timestamp) FROM messages GROUP BY chat_jid').fetchall()
            except sqlite3.Error:
                linhas = []
        mapa, pri = g['aliases']()[1], {}
        for cj, ts in linhas:
            cn, ts = mapa.get(cj, cj), str(ts or '')
            if ts and (cn not in pri or ts < pri[cn]):
                pri[cn] = ts
        _prim.update(t=time.time(), marca=marca, v=pri)
        return pri

    def lembretes():
        return g['fu_lista']()

    def automacoes():
        return g['fx_historico']('', 200).get('execucoes') or []

    def gestao_db():
        mod = g.get('gestao_mod')
        return getattr(mod, 'DB', None) or os.environ.get('GESTAO_DB') or os.path.join(g['AQUI'], 'gestao.db')

    def agenda_nomes():
        ag = g.get('_agendamento_domain')
        return {p['id']: p['nome'] for p in ag._pessoas()} if ag else {}

    uso = g.get('_uso_mod')
    mk = g.get('_marketing_mod')
    aqui = Path(g['AQUI'])
    return {'msg_db': g['MSG_DB'], 'chats': chats, 'para': para, 'estado': estado, 'respostas': respostas,
            'primeiras': primeiras, 'lembretes': lembretes, 'automacoes': automacoes,
            'crm_db': str(aqui / 'crm.db'), 'agenda_db': str(aqui / 'agendamento.db'), 'agenda_nomes': agenda_nomes,
            'agentes_db': str(aqui / 'agentes.db'), 'ia_db': str(aqui / 'ia_uso.db'), 'gestao_db': gestao_db,
            'conteudo_db': str(aqui / 'marketing_conteudo.db'),
            'ia_recursos': getattr(uso, 'RECURSOS', {}), 'ia_provedores': getattr(uso, 'PROVEDORES', {}),
            'mk_canais': getattr(mk, 'CANAIS', {}), 'mk_formatos': getattr(mk, 'FORMATOS', {}),
            'mk_status': getattr(mk, 'STATUS', {}),
            'modulos': modulos.ler(aqui),
            'nivel': lambda q, a: g['_acessos_mod'].nivel(q, a) if g.get('_acessos_mod') else nivel(q, a)}


def escopo_pessoa(f, quem, ctx):
    """Completa o ctx com o recorte da pessoa e devolve a chave do cache (vazia quando todos veem o mesmo)."""
    ctx = dict(ctx)
    chave = ''
    if f.id.startswith('crm_'):
        ctx['_proprio'] = _proprio(quem)
        chave = ctx['_proprio']
    elif f.id == 'reunioes':
        ag = ctx.get('agendamento')
        if _admin(quem):
            ctx['_agendas'] = None
        else:
            try:
                ctx['_agendas'] = set(ag._permissoes(quem)) if ag else {_quem_chave(quem)}
            except Exception:
                ctx['_agendas'] = {_quem_chave(quem)}
            chave = ','.join(sorted(ctx['_agendas']))
    elif f.id == 'conteudo':
        ctx['_dono'] = _quem_chave(quem) or 'dono'
        chave = ctx['_dono']
    return ctx, chave


def restrito_fora_do_principal(f, quem):
    """Fontes recortadas por pessoa só funcionam no número que roda neste processo."""
    if not f.usuario or not quem or quem.get('tipo') != 'pessoa':
        return False
    if f.id.startswith('crm_'):
        return bool(_proprio(quem))
    return f.id == 'reunioes' and not _admin(quem)


def central(caminho):
    """Rotas que o multiconta não encaminha para o worker do número."""
    if caminho in ('/api/metricas/catalogo', '/api/metricas/painel'):
        return True
    return caminho.startswith('/api/metricas/calcular/') and caminho.rsplit('/', 1)[-1] in CENTRAIS


def rotas():
    """(prefixo, área, nível GET, nível POST) para a portaria do acessos.py."""
    return [('/api/metricas/calcular/' + f.id, f.area, f.nivel, f.nivel) for f in FONTES.values()]


def _ler_corpo(req):
    try:
        n = int(req.headers.get('Content-Length') or '0')
    except ValueError:
        n = -1
    if not 0 < n <= MAX_CORPO:
        req.close_connection = True
        raise ErroMetrica('Pedido vazio ou grande demais.')
    corpo = req.rfile.read(n)
    try:
        d = json.loads(corpo)
    except (ValueError, RecursionError):
        raise ErroMetrica('Pedido inválido.') from None
    if not isinstance(d, dict):
        raise ErroMetrica('Pedido inválido.')
    return d


def instalar(Handler, g):
    arrumacao = Arrumacao(Path(g['AQUI']) / 'metricas_painel.json')
    base = contexto(g)
    g['_metricas_central'] = central
    g['_metricas_rotas'] = rotas()
    get0, post0 = Handler.do_GET, Handler.do_POST
    sem_cache = {'Cache-Control': 'no-store, private'}

    def ctx_pedido():
        ctx = dict(base)
        ctx['agendamento'] = g.get('_agendamento_domain')
        return ctx

    def quem_de(req):
        return getattr(req, '_ac_quem', None)

    def falha(req, e, post):
        if isinstance(e, ErroMetrica):
            return req.json({'success': False, 'erro': str(e)}, 400, extra=sem_cache)
        print('[metricas] falha ao calcular (%s).' % type(e).__name__, flush=True)
        return req.json({'success': False, 'erro': 'Não foi possível calcular agora. Tente de novo.'}, 503, extra=sem_cache)

    def get(req):
        caminho = urlsplit(req.path).path
        if caminho not in ('/api/metricas/catalogo', '/api/metricas/painel'):
            return get0(req)
        if not req.portaria(False):
            return
        quem, ctx = quem_de(req), ctx_pedido()
        try:
            if caminho == '/api/metricas/catalogo':
                return req.json(catalogo(quem, ctx), extra=sem_cache)
            return req.json(dict(success=True, **arrumacao.obter(quem, ctx)), extra=sem_cache)
        except Exception as e:      # noqa: BLE001 - devolve erro amigável, sem detalhes internos
            return falha(req, e, False)

    def post(req):
        caminho = urlsplit(req.path).path
        if caminho != '/api/metricas/painel' and caminho != '/api/metricas/calcular' and \
                not caminho.startswith('/api/metricas/calcular/'):
            return post0(req)
        if not req.portaria(True):
            return
        quem, ctx = quem_de(req), ctx_pedido()
        try:
            dados = _ler_corpo(req)
            if caminho == '/api/metricas/painel':
                acao = dados.get('acao') or 'salvar'
                if acao == 'restaurar':
                    r = arrumacao.restaurar(quem, ctx)
                elif acao == 'salvar':
                    r = arrumacao.salvar(quem, dados.get('cards'), ctx, quadros=dados.get('quadros'), ativo=dados.get('ativo'))
                else:
                    raise ErroMetrica('Ação desconhecida.')
                return req.json(dict(success=True, **r), extra=sem_cache)
            fid = caminho.rsplit('/', 1)[-1] if caminho != '/api/metricas/calcular' else dados.get('fonte')
            f = FONTES.get(fid) if isinstance(fid, str) else None
            if not f:
                raise ErroMetrica('Fonte de dados desconhecida.')
            if not pode(quem, f, ctx):
                req.close_connection = True
                return req.json({'success': False, 'erro': 'Você não tem permissão para estes dados. Fale com o gestor.',
                                 'sem_permissao': True}, 403, extra=sem_cache)
            cfg = dados.get('config') if isinstance(dados.get('config'), dict) else dados
            ctx2, chave = escopo_pessoa(f, quem, ctx)
            return req.json(calcular_com_cache(f.id, cfg, ctx2, chave), extra=sem_cache)
        except Exception as e:      # noqa: BLE001
            return falha(req, e, True)

    Handler.do_GET, Handler.do_POST = get, post
    return arrumacao


def instalar_portaria(Handler, g):
    """Depois do acessos.py: fontes recortadas por pessoa (CRM "só o dele", agendas) só no número deste processo,
    porque o worker de outro número não sabe quem está pedindo."""
    portaria0 = Handler.portaria
    local = str(g.get('CONTA_ID') or '')

    def portaria(self, post):
        if not portaria0(self, post):
            return False
        caminho = urlsplit(self.path).path
        if not caminho.startswith('/api/metricas/calcular/'):
            return True
        f = FONTES.get(caminho.rsplit('/', 1)[-1])
        if not f or f.escopo != 'conta':
            return True
        conta = (self.headers.get('X-WhatsApp-Account-ID') or '').strip() or \
            (parse_qs(urlsplit(self.path).query).get('account_id', [''])[0]).strip() or local
        if conta != local and restrito_fora_do_principal(f, getattr(self, '_ac_quem', None)):
            if post:
                self.close_connection = True
            self.json({'success': False, 'sem_permissao': True,
                       'erro': 'Esta métrica mostra só os seus dados e, por enquanto, funciona só no número principal.'}, 403)
            return False
        return True

    Handler.portaria = portaria
