"""Calendário editorial privado do painel, com rascunhos e arquivamento reversível."""

import json
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4


PAGINA = '/marketing'
API = '/api/marketing/conteudo'
MAX_CORPO = 160_000
MAX_TEXTO = 12_000
CANAIS = {
    'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok',
    'youtube': 'YouTube', 'linkedin': 'LinkedIn', 'whatsapp': 'WhatsApp',
    'email': 'E-mail', 'blog': 'Blog', 'outro': 'Outro',
}
FORMATOS = {
    'post': 'Post', 'carrossel': 'Carrossel', 'video_curto': 'Vídeo curto',
    'stories': 'Stories', 'video': 'Vídeo', 'artigo': 'Artigo',
    'email': 'E-mail', 'mensagem': 'Mensagem', 'outro': 'Outro',
}
STATUS = {
    'ideia': 'Ideia', 'rascunho': 'Rascunho', 'revisao': 'Em revisão',
    'planejado': 'Planejado', 'publicado': 'Publicado',
}
CAMPOS = ('titulo', 'canal', 'formato', 'status', 'data', 'hora', 'briefing', 'texto')
RESUMO = 'id, revisao, titulo, canal, formato, status, data, hora, arquivado'


class Conflito(ValueError):
    pass


class IAIndisponivel(RuntimeError):
    pass


def texto(valor, limite, nome, obrigatorio=False):
    if not isinstance(valor, str) or len(valor) > limite or '\x00' in valor:
        raise ValueError(f'{nome} deve ter até {limite:,} caracteres.'.replace(',', '.'))
    try:
        valor.encode('utf-8')
    except UnicodeEncodeError:
        raise ValueError(f'{nome} contém caracteres inválidos.') from None
    valor = valor.strip()
    if obrigatorio and not valor:
        raise ValueError(f'Preencha o campo {nome.lower()}.')
    return valor


def opcao(valor, opcoes, nome):
    if not isinstance(valor, str) or valor not in opcoes:
        raise ValueError(f'{nome} inválido.')
    return valor


def identificador(valor):
    if not isinstance(valor, str) or not re.fullmatch(r'[0-9a-f]{32}', valor):
        raise ValueError('Identificador de conteúdo inválido.')
    return valor


def data_hora(dia, horario):
    if dia:
        if not isinstance(dia, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', dia):
            raise ValueError('Informe uma data válida.')
        try:
            date.fromisoformat(dia)
        except ValueError:
            raise ValueError('Informe uma data válida.') from None
    elif dia != '':
        raise ValueError('Informe uma data válida.')
    if horario:
        if not dia:
            raise ValueError('Escolha a data antes de definir a hora.')
        if not isinstance(horario, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', horario):
            raise ValueError('Informe uma hora válida.')
    elif horario != '':
        raise ValueError('Informe uma hora válida.')
    return dia, horario


def validar_conteudo(dados):
    dia, horario = data_hora(dados.get('data', ''), dados.get('hora', ''))
    status = opcao(dados.get('status', 'ideia'), STATUS, 'Status')
    if status == 'planejado' and not dia:
        raise ValueError('Escolha uma data para o conteúdo planejado.')
    return {
        'titulo': texto(dados.get('titulo', ''), 160, 'Título', obrigatorio=True),
        'canal': opcao(dados.get('canal'), CANAIS, 'Canal'),
        'formato': opcao(dados.get('formato'), FORMATOS, 'Formato'),
        'status': status, 'data': dia, 'hora': horario,
        'briefing': texto(dados.get('briefing', ''), 3000, 'Briefing'),
        'texto': texto(dados.get('texto', ''), MAX_TEXTO, 'Rascunho'),
    }


class CalendarioEditorial:
    def __init__(self, caminho):
        self.caminho = caminho
        with closing(self.conectar()) as banco, banco:
            banco.executescript('''
                CREATE TABLE IF NOT EXISTS conteudo_editorial (
                    dono TEXT NOT NULL,
                    id TEXT NOT NULL,
                    revisao INTEGER NOT NULL DEFAULT 1,
                    titulo TEXT NOT NULL,
                    canal TEXT NOT NULL,
                    formato TEXT NOT NULL,
                    status TEXT NOT NULL,
                    data TEXT NOT NULL,
                    hora TEXT NOT NULL,
                    briefing TEXT NOT NULL,
                    texto TEXT NOT NULL,
                    arquivado INTEGER NOT NULL DEFAULT 0,
                    criado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    atualizado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (dono, id)
                );
                CREATE INDEX IF NOT EXISTS editorial_dono_data
                    ON conteudo_editorial (dono, arquivado, data, hora);
            ''')

    def conectar(self):
        banco = sqlite3.connect(self.caminho, timeout=5)
        banco.row_factory = sqlite3.Row
        return banco

    @staticmethod
    def registro(banco, dono, id_):
        item = banco.execute('''SELECT id, revisao, titulo, canal, formato, status,
                                        data, hora, briefing, texto, arquivado, criado, atualizado
                                 FROM conteudo_editorial WHERE dono = ? AND id = ?''', (dono, id_)).fetchone()
        if item is None:
            raise FileNotFoundError('Conteúdo não encontrado.')
        return dict(item)

    def obter(self, dono, id_):
        with closing(self.conectar()) as banco:
            return self.registro(banco, dono, identificador(id_))

    def listar(self, dono, mes, canal='', status='', sem_data=False):
        arquivado = status == 'arquivado'
        filtro = ['dono = ?', 'arquivado = ?']
        valores = [dono, arquivado]
        if sem_data:
            filtro.append("data = ''")
        else:
            if not isinstance(mes, str) or not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', mes) or mes.startswith('0000'):
                raise ValueError('Mês inválido.')
            filtro.append('data BETWEEN ? AND ?')
            valores.extend((mes + '-01', mes + '-31'))
        if canal:
            filtro.append('canal = ?')
            valores.append(opcao(canal, CANAIS, 'Canal'))
        if status and not arquivado:
            filtro.append('status = ?')
            valores.append(opcao(status, STATUS, 'Status'))
        where = ' AND '.join(filtro)
        with closing(self.conectar()) as banco:
            linhas = banco.execute(f'''SELECT {RESUMO} FROM conteudo_editorial WHERE {where}
                                        ORDER BY data, hora, rowid DESC''', valores)
            return [dict(item) for item in linhas]

    def alterar(self, dono, acao, id_, revisao, dados):
        if type(revisao) is not int or not 0 <= revisao < 2**63 - 1:
            raise ValueError('Revisão de conteúdo inválida.')
        if id_ is None and acao == 'salvar' and revisao == 0:
            id_ = uuid4().hex
        id_ = identificador(id_)
        with closing(self.conectar()) as banco, banco:
            if acao == 'salvar':
                novo = validar_conteudo(dados)
                valores = tuple(novo[campo] for campo in CAMPOS)
                if revisao == 0:
                    banco.execute('''INSERT INTO conteudo_editorial
                                     (dono, id, titulo, canal, formato, status, data, hora, briefing, texto)
                                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                     ON CONFLICT (dono, id) DO NOTHING''', (dono, id_, *valores))
                    item = self.registro(banco, dono, id_)
                    if item['revisao'] == 1 and all(item[campo] == novo[campo] for campo in CAMPOS):
                        return item
                    raise Conflito('Este conteúdo já existe. Abra a versão salva antes de continuar.')
                cursor = banco.execute('''UPDATE conteudo_editorial SET titulo = ?, canal = ?, formato = ?,
                                          status = ?, data = ?, hora = ?, briefing = ?, texto = ?,
                                          revisao = revisao + 1, atualizado = CURRENT_TIMESTAMP
                                          WHERE dono = ? AND id = ? AND revisao = ? AND arquivado = 0''',
                                       (*valores, dono, id_, revisao))
            elif acao in ('arquivar', 'restaurar') and revisao:
                arquivar = acao == 'arquivar'
                cursor = banco.execute('''UPDATE conteudo_editorial SET arquivado = ?,
                                          revisao = revisao + 1, atualizado = CURRENT_TIMESTAMP
                                          WHERE dono = ? AND id = ? AND revisao = ? AND arquivado = ?''',
                                       (arquivar, dono, id_, revisao, not arquivar))
            else:
                raise ValueError('Ação de conteúdo inválida.')
            item = self.registro(banco, dono, id_)
            if cursor.rowcount != 1:
                raise Conflito('O conteúdo mudou em outra aba. Abra a versão salva antes de continuar.')
            return item


def gerar_rascunho(g, dados):
    pedido = {
        'titulo': texto(dados.get('titulo', ''), 160, 'Título', obrigatorio=True),
        'canal': CANAIS[opcao(dados.get('canal'), CANAIS, 'Canal')],
        'formato': FORMATOS[opcao(dados.get('formato'), FORMATOS, 'Formato')],
        'briefing': texto(dados.get('briefing', ''), 3000, 'Briefing', obrigatorio=True),
    }
    instrucao = (
        'Escreva um rascunho em português brasileiro para o canal e formato informados. '
        'Use o briefing como referência de tema, público, objetivo e tom. Use uma estrutura '
        'adequada ao formato, com texto por quadro no carrossel ou roteiro no vídeo. '
        'Entregue somente o rascunho em texto, com parágrafos e quebras de linha quando ajudarem. '
        'Não invente números, preços, depoimentos, nomes ou links. Use um marcador entre colchetes '
        'quando faltar um dado essencial. Não faça ações externas.'
    )
    try:
        with g.get('_ia_uso_recurso', nullcontext)('marketing'):
            resposta = g['ia_chamar'](instrucao, json.dumps(pedido, ensure_ascii=False), 2200)
        return texto(resposta, MAX_TEXTO, 'Rascunho', obrigatorio=True)
    except Exception:
        raise IAIndisponivel('A IA não retornou um rascunho. Confira a integração e tente novamente.') from None


def instalar(Handler, g):
    pasta = Path(g['AQUI'])
    calendario = CalendarioEditorial(pasta / 'marketing_conteudo.db')
    get0, post0 = Handler.do_GET, Handler.do_POST

    def nivel(quem, area):
        if not quem:
            return 0
        if quem['tipo'] == 'dono':
            return 3
        return g['_acessos_mod'].nivel(quem, area)

    def escopo(quem, minimo):
        if nivel(quem, 'campanhas') < minimo:
            raise PermissionError('Seu perfil não tem permissão para esta ação em Marketing.')
        return 'dono' if quem['tipo'] == 'dono' else 'p:' + str(quem['pessoa']['id'])

    def responder(req, dados, codigo=200):
        return req.json(dados, codigo, extra={'Cache-Control': 'no-store, private'})

    def erro(req, causa):
        if isinstance(causa, PermissionError):
            codigo = 403
        elif isinstance(causa, FileNotFoundError):
            codigo = 404
        elif isinstance(causa, Conflito):
            codigo = 409
        elif isinstance(causa, IAIndisponivel):
            codigo = 502
        elif isinstance(causa, ValueError):
            codigo = 400
        else:
            return responder(req, {'success': False, 'erro': 'O calendário está indisponível. Tente novamente.'}, 503)
        return responder(req, {'success': False, 'erro': str(causa)}, codigo)

    def get(req):
        url = urlsplit(req.path)
        if url.path not in (PAGINA, API):
            return get0(req)
        if not req.portaria(False):
            return
        quem = getattr(req, '_ac_quem', None)
        try:
            dono = escopo(quem, 1)
            if url.path == PAGINA:
                html = (pasta / 'marketing_conteudo.html').read_text(encoding='utf-8')
                html = html.replace('__WA_ACCOUNT_ID__', g['CONTA_ID'])
                cabecalhos = {'Content-Security-Policy': g['csp_com_scripts'](html),
                              'Cache-Control': 'no-store, private'}
                return req.enviar(200, html, 'text/html; charset=utf-8', cabecalhos)
            filtros = parse_qs(url.query, max_num_fields=12, keep_blank_values=True)
            if 'id' in filtros:
                return responder(req, {'success': True, 'conteudo': calendario.obter(dono, filtros['id'][0])})
            itens = calendario.listar(dono, filtros.get('mes', [date.today().isoformat()[:7]])[0],
                                      filtros.get('canal', [''])[0], filtros.get('status', [''])[0],
                                      filtros.get('sem_data') == ['1'])
            edita = nivel(quem, 'campanhas') >= 2
            return responder(req, {'success': True, 'conteudos': itens,
                                   'permissoes': {'editar': edita, 'ia': edita and nivel(quem, 'ia') >= 1},
                                   'catalogos': {'canais': CANAIS, 'formatos': FORMATOS, 'status': STATUS}})
        except (OSError, ValueError, sqlite3.Error) as causa:
            return erro(req, causa)

    def post(req):
        if urlsplit(req.path).path != API:
            return post0(req)
        if not req.portaria(True):
            return
        quem = getattr(req, '_ac_quem', None)
        try:
            dono = escopo(quem, 2)
        except PermissionError as causa:
            req.close_connection = True
            return erro(req, causa)
        try:
            tamanho = int(req.headers.get('Content-Length', '0'))
        except ValueError:
            tamanho = 0
        if not 0 < tamanho <= MAX_CORPO:
            req.close_connection = True
            return erro(req, ValueError('Pedido de conteúdo inválido ou muito grande.'))
        try:
            corpo = req.rfile.read(tamanho)
            if len(corpo) != tamanho:
                req.close_connection = True
                raise ValueError('Pedido de conteúdo incompleto.')
            try:
                dados = json.loads(corpo)
            except (ValueError, RecursionError):
                raise ValueError('Pedido de conteúdo inválido.') from None
            if not isinstance(dados, dict):
                raise ValueError('Pedido de conteúdo inválido.')
            acao = dados.get('acao')
            if acao == 'gerar_ia':
                if nivel(quem, 'ia') < 1:
                    raise PermissionError('Seu perfil não tem acesso à IA do painel.')
                return responder(req, {'success': True, 'texto': gerar_rascunho(g, dados)})
            item = calendario.alterar(dono, acao, dados.get('id'), dados.get('revisao', 0), dados)
            return responder(req, {'success': True, 'conteudo': item})
        except (OSError, ValueError, sqlite3.Error, IAIndisponivel) as causa:
            return erro(req, causa)

    Handler.do_GET, Handler.do_POST = get, post
