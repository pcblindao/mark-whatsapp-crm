"""Calendário editorial privado do painel, com rascunhos e arquivamento reversível."""

import json
import re
import sqlite3
from contextlib import closing, nullcontext
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4
from disco_conta import reservar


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
RESUMO = 'id, revisao, titulo, canal, formato, status, data, hora, arquivado, coluna, plataformas, tarefa_id'
MAX_COLUNAS = 12
MAX_MIDIAS = 6
MAX_IMAGEM = 6 * 1024 * 1024
MAX_VIDEO = 24 * 1024 * 1024
MAX_TOTAL_MIDIAS = 55 * 1024 * 1024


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


def plataformas(dados):
    canais = dados.get('plataformas')
    if canais is None:
        canais = [dados.get('canal')]
    if not isinstance(canais, list) or not 1 <= len(canais) <= len(CANAIS):
        raise ValueError('Selecione uma ou mais plataformas válidas.')
    canais = [opcao(canal, CANAIS, 'Plataforma') for canal in canais]
    if len(set(canais)) != len(canais):
        raise ValueError('Selecione cada plataforma apenas uma vez.')
    return canais


def validar_conteudo(dados):
    dia, horario = data_hora(dados.get('data', ''), dados.get('hora', ''))
    status = opcao(dados.get('status', 'ideia'), STATUS, 'Status')
    if status == 'planejado' and not dia:
        raise ValueError('Escolha uma data para o conteúdo planejado.')
    canais = plataformas(dados)
    return {
        'titulo': texto(dados.get('titulo', ''), 160, 'Título', obrigatorio=True),
        'canal': canais[0], 'plataformas': canais,
        'formato': opcao(dados.get('formato'), FORMATOS, 'Formato'),
        'status': status, 'data': dia, 'hora': horario,
        'briefing': texto(dados.get('briefing', ''), 3000, 'Briefing'),
        'texto': texto(dados.get('texto', ''), MAX_TEXTO, 'Rascunho'),
    }


def tipo_midia(corpo):
    if corpo.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if corpo.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if corpo.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if corpo[:4] == b'RIFF' and corpo[8:12] == b'WEBP':
        return 'image/webp'
    if corpo[4:8] == b'ftyp':
        return 'video/mp4'
    if corpo.startswith(b'\x1a\x45\xdf\xa3') and b'webm' in corpo[:1024]:
        return 'video/webm'
    raise ValueError('Anexe uma imagem JPEG, PNG, GIF ou WebP, ou um vídeo MP4 ou WebM.')


def intervalo_bytes(cabecalho, total):
    if not cabecalho:
        return 0, total - 1
    trecho = re.fullmatch(r'bytes=([0-9]{0,10})-([0-9]{0,10})', cabecalho)
    if not trecho or not any(trecho.groups()):
        return None
    inicio, fim = trecho.groups()
    if not inicio:
        inicio, fim = max(0, total - int(fim)), total - 1
    else:
        inicio, fim = int(inicio), min(total - 1, int(fim)) if fim else total - 1
    return (inicio, fim) if inicio <= fim else None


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
                CREATE TABLE IF NOT EXISTS editorial_quadros (
                    dono TEXT PRIMARY KEY,
                    revisao INTEGER NOT NULL,
                    colunas TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS editorial_midias (
                    dono TEXT NOT NULL,
                    conteudo TEXT NOT NULL,
                    id TEXT NOT NULL,
                    nome TEXT NOT NULL,
                    mime TEXT NOT NULL,
                    binario BLOB NOT NULL,
                    PRIMARY KEY (dono, conteudo, id)
                );
            ''')
            banco.execute('BEGIN IMMEDIATE')
            campos = {linha[1] for linha in banco.execute('PRAGMA table_info(conteudo_editorial)')}
            if 'coluna' not in campos:
                banco.execute("ALTER TABLE conteudo_editorial ADD COLUMN coluna TEXT NOT NULL DEFAULT ''")
            if 'plataformas' not in campos:
                banco.execute("ALTER TABLE conteudo_editorial ADD COLUMN plataformas TEXT NOT NULL DEFAULT '[]'")
            if 'tarefa_id' not in campos:
                banco.execute("ALTER TABLE conteudo_editorial ADD COLUMN tarefa_id TEXT NOT NULL DEFAULT ''")
            banco.execute("""CREATE UNIQUE INDEX IF NOT EXISTS editorial_tarefa
                             ON conteudo_editorial (dono, tarefa_id) WHERE tarefa_id <> ''""")

    def conectar(self):
        banco = sqlite3.connect(self.caminho, timeout=5)
        banco.row_factory = sqlite3.Row
        return banco

    @staticmethod
    def decodificar(item):
        item = dict(item)
        item['coluna'] = item['coluna'] or item['status']
        item['plataformas'] = json.loads(item['plataformas']) or [item['canal']]
        return item

    @staticmethod
    def quadro_registro(banco, dono):
        linha = banco.execute('SELECT revisao, colunas FROM editorial_quadros WHERE dono = ?', (dono,)).fetchone()
        if linha:
            return {'revisao': linha['revisao'], 'colunas': json.loads(linha['colunas'])}
        return {'revisao': 0, 'colunas': [{'id': chave, 'nome': nome} for chave, nome in STATUS.items()]}

    def quadro(self, dono):
        with closing(self.conectar()) as banco:
            return self.quadro_registro(banco, dono)

    def salvar_quadro(self, dono, revisao, colunas, destinos):
        if type(revisao) is not int or not isinstance(colunas, list) or not 1 <= len(colunas) <= MAX_COLUNAS or not isinstance(destinos, dict):
            raise ValueError(f'Mantenha entre 1 e {MAX_COLUNAS} colunas no quadro.')
        with closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN IMMEDIATE')
            quadro = self.quadro_registro(banco, dono)
            if revisao != quadro['revisao']:
                raise Conflito('O quadro mudou em outra aba. Reabra as configurações de colunas.')
            anteriores = {coluna['id'] for coluna in quadro['colunas']}
            novas = {}
            nomes = set()
            for coluna in colunas:
                if not isinstance(coluna, dict):
                    raise ValueError('Coluna inválida.')
                id_ = coluna.get('id')
                if not isinstance(id_, str) or (id_ not in anteriores and not re.fullmatch(r'[0-9a-f]{32}', id_)) or id_ in novas:
                    raise ValueError('Coluna inválida ou repetida.')
                nome = texto(coluna.get('nome'), 48, 'Nome da coluna', obrigatorio=True)
                if nome.casefold() in nomes:
                    raise ValueError('Use um nome diferente para cada coluna.')
                nomes.add(nome.casefold())
                novas[id_] = nome
            removidas = anteriores - novas.keys()
            if set(destinos) != removidas or any(not isinstance(destino, str) or destino not in novas for destino in destinos.values()):
                raise ValueError('Escolha uma coluna de destino para cada coluna retirada.')
            for origem, destino in destinos.items():
                banco.execute('''UPDATE conteudo_editorial SET coluna = ?, revisao = revisao + 1,
                                   atualizado = CURRENT_TIMESTAMP
                                   WHERE dono = ? AND COALESCE(NULLIF(coluna, ''), status) = ?''',
                              (destino, dono, origem))
            lista = [{'id': id_, 'nome': nome} for id_, nome in novas.items()]
            banco.execute('''INSERT INTO editorial_quadros (dono, revisao, colunas) VALUES (?, ?, ?)
                             ON CONFLICT(dono) DO UPDATE SET revisao = excluded.revisao, colunas = excluded.colunas''',
                          (dono, revisao + 1, json.dumps(lista, ensure_ascii=False)))
            return {'revisao': revisao + 1, 'colunas': lista}

    def registro(self, banco, dono, id_):
        item = banco.execute(f'''SELECT {RESUMO}, briefing, texto, criado, atualizado
                                  FROM conteudo_editorial WHERE dono = ? AND id = ?''', (dono, id_)).fetchone()
        if item is None:
            raise FileNotFoundError('Conteúdo não encontrado.')
        dados = self.decodificar(item)
        dados['midias'] = [dict(midia) for midia in banco.execute('''SELECT id, nome, mime, length(binario) AS tamanho
                          FROM editorial_midias WHERE dono = ? AND conteudo = ? ORDER BY rowid''', (dono, id_))]
        return dados

    def obter(self, dono, id_):
        with closing(self.conectar()) as banco:
            return self.registro(banco, dono, identificador(id_))

    def midia(self, dono, conteudo, id_, trecho):
        chave = (dono, identificador(conteudo), identificador(id_))
        with closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN')
            dados = banco.execute('''SELECT mime, length(binario) AS tamanho FROM editorial_midias
                                     WHERE dono = ? AND conteudo = ? AND id = ?''', chave).fetchone()
            if dados is None:
                raise FileNotFoundError('Anexo não encontrado.')
            total, mime = dados['tamanho'], dados['mime']
            limites = intervalo_bytes(trecho, total)
            cab = {'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store, private'}
            if limites is None:
                cab['Content-Range'] = f'bytes */{total}'
                return 416, b'', mime, cab
            inicio, fim = limites
            if trecho:
                cab['Content-Range'] = f'bytes {inicio}-{fim}/{total}'
            binario = banco.execute('''SELECT substr(binario, ?, ?) FROM editorial_midias
                                      WHERE dono = ? AND conteudo = ? AND id = ?''',
                                   (inicio + 1, fim - inicio + 1, *chave)).fetchone()[0]
            return 206 if trecho else 200, binario, mime, cab

    def alterar_midia(self, dono, conteudo, id_, revisao, nome=None, corpo=None):
        conteudo, id_ = identificador(conteudo), identificador(id_)
        if type(revisao) is not int or not 0 < revisao < 2**63 - 1:
            raise ValueError('Revisão de conteúdo inválida.')
        mime = None
        if corpo is not None:
            nome = texto(nome, 180, 'Nome do anexo', obrigatorio=True)
            mime = tipo_midia(corpo)
            limite = MAX_IMAGEM if mime.startswith('image/') else MAX_VIDEO
            if len(corpo) > limite:
                raise ValueError(f'O anexo excede o limite de {limite // (1024 * 1024)} MB.')
        chave = (dono, conteudo, id_)
        reserva = reservar(len(corpo)) if corpo is not None else nullcontext()
        with reserva, closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN IMMEDIATE')
            item = self.registro(banco, dono, conteudo)
            if item['arquivado'] or item['revisao'] != revisao:
                raise Conflito('O conteúdo mudou em outra aba. Reabra antes de alterar os anexos.')
            if corpo is not None:
                total = sum(midia['tamanho'] for midia in item['midias'])
                if len(item['midias']) >= MAX_MIDIAS or total + len(corpo) > MAX_TOTAL_MIDIAS:
                    raise ValueError('Use até 6 anexos e 55 MB por conteúdo.')
                cursor = banco.execute('''INSERT INTO editorial_midias (dono, conteudo, id, nome, mime, binario)
                                          VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING''',
                                       (*chave, nome, mime, corpo))
                if cursor.rowcount != 1:
                    raise Conflito('Este anexo já existe. Reabra o conteúdo para conferir.')
            else:
                cursor = banco.execute('DELETE FROM editorial_midias WHERE dono = ? AND conteudo = ? AND id = ?', chave)
                if cursor.rowcount != 1:
                    raise FileNotFoundError('Anexo não encontrado.')
            banco.execute('''UPDATE conteudo_editorial SET revisao = revisao + 1, atualizado = CURRENT_TIMESTAMP
                              WHERE dono = ? AND id = ?''', (dono, conteudo))
            return self.registro(banco, dono, conteudo)

    def listar(self, dono, mes, canal='', status='', sem_data=False, kanban=False, com_quadro=False):
        arquivado = status == 'arquivado'
        filtro = ['dono = ?', 'arquivado = ?']
        valores = [dono, arquivado]
        if sem_data:
            filtro.append("data = ''")
        elif not kanban:
            if not isinstance(mes, str) or not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', mes) or mes.startswith('0000'):
                raise ValueError('Mês inválido.')
            filtro.append('data BETWEEN ? AND ?')
            valores.extend((mes + '-01', mes + '-31'))
        if canal:
            filtro.append('(canal = ? OR EXISTS (SELECT 1 FROM json_each(plataformas) WHERE value = ?))')
            valores.extend([opcao(canal, CANAIS, 'Plataforma')] * 2)
        if status and not arquivado:
            filtro.append('status = ?')
            valores.append(opcao(status, STATUS, 'Status'))
        where = ' AND '.join(filtro)
        extras = ''' , CASE WHEN tarefa_id = '' THEN substr(texto, 1, 165) ELSE '' END AS trecho,
                     (SELECT count(*) FROM editorial_midias AS m WHERE m.dono = c.dono AND m.conteudo = c.id
                       AND m.mime LIKE 'image/%') AS imagens,
                     (SELECT count(*) FROM editorial_midias AS m WHERE m.dono = c.dono AND m.conteudo = c.id
                       AND m.mime LIKE 'video/%') AS videos''' if kanban else ''
        with closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN')
            linhas = banco.execute(f'''SELECT {RESUMO}{extras} FROM conteudo_editorial AS c WHERE {where}
                                        ORDER BY data, hora, rowid DESC''', valores)
            itens = [self.decodificar(item) for item in linhas]
            return (itens, self.quadro_registro(banco, dono)) if com_quadro else itens

    def coluna(self, banco, dono, coluna, padrao):
        ids = [c['id'] for c in self.quadro_registro(banco, dono)['colunas']]
        if coluna is None:
            return padrao if padrao in ids else ids[0]
        if coluna not in ids:
            raise ValueError('Escolha uma coluna disponível no Kanban.')
        return coluna

    def vincular_gravacao(self, dono, id_, revisao, tarefa):
        id_ = identificador(id_)
        with closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN IMMEDIATE')
            item = self.registro(banco, dono, id_)
            if item['tarefa_id'] == tarefa['id']:
                return item
            if item['arquivado'] or item['revisao'] != revisao or item['tarefa_id']:
                raise Conflito('O conteúdo mudou. Reabra o cartão antes de vincular a gravação.')
            if item['texto'] != tarefa['notas']:
                raise Conflito('Confira a fala do conteúdo e da tarefa antes de vinculá-los.')
            if banco.execute('SELECT 1 FROM conteudo_editorial WHERE dono = ? AND tarefa_id = ?',
                              (dono, tarefa['id'])).fetchone():
                raise Conflito('Esta tarefa já está vinculada a outro conteúdo.')
            banco.execute('''UPDATE conteudo_editorial SET tarefa_id = ?, revisao = revisao + 1,
                             atualizado = CURRENT_TIMESTAMP WHERE dono = ? AND id = ?''',
                          (tarefa['id'], dono, id_))
            return self.registro(banco, dono, id_)

    def alterar(self, dono, acao, id_, revisao, dados):
        if type(revisao) is not int or not 0 <= revisao < 2**63 - 1:
            raise ValueError('Revisão de conteúdo inválida.')
        if id_ is None and acao == 'salvar' and revisao == 0:
            id_ = uuid4().hex
        id_ = identificador(id_)
        with closing(self.conectar()) as banco, banco:
            banco.execute('BEGIN IMMEDIATE')
            if acao == 'salvar':
                novo = validar_conteudo(dados)
                atual = self.registro(banco, dono, id_) if revisao else None
                if atual and atual['tarefa_id']:
                    novo['texto'] = atual['texto']
                if atual and 'plataformas' not in dados and atual['canal'] == novo['canal']:
                    novo['plataformas'] = atual['plataformas']
                padrao = atual['coluna'] if atual else novo['status']
                coluna = self.coluna(banco, dono, dados.get('coluna'), padrao)
                canais = json.dumps(novo['plataformas'])
                valores = tuple(novo[campo] for campo in CAMPOS)
                if revisao == 0:
                    banco.execute('''INSERT INTO conteudo_editorial
                                     (dono, id, titulo, canal, formato, status, data, hora, briefing, texto, coluna, plataformas)
                                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                     ON CONFLICT (dono, id) DO NOTHING''', (dono, id_, *valores, coluna, canais))
                    item = self.registro(banco, dono, id_)
                    if item['revisao'] == 1 and item['coluna'] == coluna and all(item[campo] == valor for campo, valor in novo.items()):
                        return item
                    raise Conflito('Este conteúdo já existe. Abra a versão salva antes de continuar.')
                cursor = banco.execute('''UPDATE conteudo_editorial SET titulo = ?, canal = ?, formato = ?,
                                          status = ?, data = ?, hora = ?, briefing = ?, texto = ?, coluna = ?, plataformas = ?,
                                          revisao = revisao + 1, atualizado = CURRENT_TIMESTAMP
                                          WHERE dono = ? AND id = ? AND revisao = ? AND arquivado = 0''',
                                       (*valores, coluna, canais, dono, id_, revisao))
            elif acao == 'mover' and revisao:
                coluna = self.coluna(banco, dono, dados.get('coluna', ''), '')
                cursor = banco.execute('''UPDATE conteudo_editorial SET coluna = ?, revisao = revisao + 1,
                                          atualizado = CURRENT_TIMESTAMP
                                          WHERE dono = ? AND id = ? AND revisao = ? AND arquivado = 0''',
                                       (coluna, dono, id_, revisao))
            elif acao in ('arquivar', 'restaurar') and revisao:
                arquivar = acao == 'arquivar'
                cursor = banco.execute('''UPDATE conteudo_editorial SET arquivado = ?,
                                          revisao = revisao + 1, atualizado = CURRENT_TIMESTAMP
                                          WHERE dono = ? AND id = ? AND revisao = ? AND arquivado = ?''',
                                       (arquivar, dono, id_, revisao, not arquivar))
            elif acao == 'excluir' and revisao:
                item = banco.execute('''SELECT revisao, tarefa_id FROM conteudo_editorial
                                        WHERE dono = ? AND id = ?''', (dono, id_)).fetchone()
                if item is None:
                    raise FileNotFoundError('Conteúdo não encontrado.')
                if item['revisao'] != revisao:
                    raise Conflito('O cartão mudou em outra aba. Confira antes de excluir.')
                if item['tarefa_id']:
                    raise Conflito('O cartão tem uma tarefa de gravação vinculada. Use Arquivar no editor.')
                banco.execute('DELETE FROM editorial_midias WHERE dono = ? AND conteudo = ?', (dono, id_))
                banco.execute('DELETE FROM conteudo_editorial WHERE dono = ? AND id = ?', (dono, id_))
                return {'id': id_}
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
            if 'midia' in filtros:
                codigo, corpo, mime, cab = calendario.midia(dono, filtros.get('id', [''])[0], filtros['midia'][0],
                                                             req.headers.get('Range'))
                return req.enviar(codigo, corpo, mime, cab)
            if 'id' in filtros:
                return responder(req, {'success': True, 'conteudo': calendario.obter(dono, filtros['id'][0])})
            itens, quadro = calendario.listar(dono, filtros.get('mes', [date.today().isoformat()[:7]])[0],
                                               filtros.get('canal', [''])[0], filtros.get('status', [''])[0],
                                               filtros.get('sem_data') == ['1'], filtros.get('vista') == ['kanban'], True)
            edita = nivel(quem, 'campanhas') >= 2
            return responder(req, {'success': True, 'conteudos': itens, 'quadro': quadro,
                                   'permissoes': {'editar': edita, 'ia': edita and nivel(quem, 'ia') >= 1},
                                   'catalogos': {'canais': CANAIS, 'formatos': FORMATOS, 'status': STATUS,
                                                'max_colunas': MAX_COLUNAS}})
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
            dono = escopo(quem, 2)
        except PermissionError as causa:
            req.close_connection = True
            return erro(req, causa)
        try:
            params = parse_qs(url.query, max_num_fields=12)
            tamanho = int(req.headers.get('Content-Length', '0'))
        except ValueError:
            req.close_connection = True
            return erro(req, ValueError('Pedido de conteúdo inválido.'))
        anexo = params.get('anexo') == ['1']
        if not 0 < tamanho <= (MAX_VIDEO if anexo else MAX_CORPO):
            req.close_connection = True
            return erro(req, ValueError('Pedido de conteúdo inválido ou muito grande.'))
        try:
            corpo = req.rfile.read(tamanho)
            if len(corpo) != tamanho:
                req.close_connection = True
                raise ValueError('Pedido de conteúdo incompleto.')
            if anexo:
                nome = unquote(req.headers.get('X-Mark-Arquivo', ''), errors='strict')
                item = calendario.alterar_midia(dono, params.get('id', [''])[0], params.get('midia', [''])[0],
                                                int(params.get('revisao', ['0'])[0]), nome, corpo)
                return responder(req, {'success': True, 'conteudo': item})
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
            if acao == 'salvar_quadro':
                quadro = calendario.salvar_quadro(dono, dados.get('revisao'), dados.get('colunas'), dados.get('destinos'))
                return responder(req, {'success': True, 'quadro': quadro})
            if acao == 'retirar_midia':
                item = calendario.alterar_midia(dono, dados.get('id'), dados.get('midia'), dados.get('revisao'))
                return responder(req, {'success': True, 'conteudo': item})
            if acao == 'vincular_gravacao':
                if dono != 'dono' or nivel(quem, 'tarefas') < 2:
                    raise PermissionError('Só o titular pode vincular uma tarefa de gravação.')
                tarefas, modulo = g['_tarefas'], g['_tarefas_mod']
                if not g['_modulos_mod'].ativo(g['AQUI'], 'tarefas'):
                    raise PermissionError('Ative o módulo Tarefas para vincular uma gravação.')
                with tarefas.crm.db() as banco:
                    tarefa = banco.execute('SELECT * FROM tarefas WHERE id = ?',
                                           (str(dados.get('tarefa_id', '')),)).fetchone()
                if tarefa is None or not modulo.tarefa_manual_propria(tarefa, tarefas.conta):
                    raise ValueError('Escolha uma tarefa manual sua, sem vínculo com cliente.')
                item = calendario.vincular_gravacao(dono, dados.get('id'), dados.get('revisao'), tarefa)
                return responder(req, {'success': True, 'conteudo': item})
            item = calendario.alterar(dono, acao, dados.get('id'), dados.get('revisao', 0), dados)
            return responder(req, {'success': True, 'conteudo': item})
        except (OSError, ValueError, sqlite3.Error, IAIndisponivel) as causa:
            return erro(req, causa)

    Handler.do_GET, Handler.do_POST = get, post
