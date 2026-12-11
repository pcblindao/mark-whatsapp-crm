"""Anexos privados das oportunidades, separados por conta do CRM."""
import re
import shutil
import sqlite3
import uuid
import disco_conta
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit


ROTA = '/api/crm/arquivos'
MB = 1024 * 1024
MAX_ARQUIVO = 25 * MB
MAX_OPORTUNIDADE = 100 * MB
MAX_INSTALACAO = 200 * MB
MAX_QUANTIDADE = 20
ESPACO_RESERVA = 128 * MB
PRIVADO = {'Cache-Control': 'no-store, private'}


class LimiteArquivo(ValueError):
    pass


class ArmazenamentoCheio(OSError):
    pass


class ArquivosCRM:
    def __init__(self, caminho):
        self.caminho = Path(caminho)
        with self.db() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('''CREATE TABLE IF NOT EXISTS anexos (
                conta TEXT NOT NULL, oportunidade TEXT NOT NULL,
                id TEXT PRIMARY KEY, nome TEXT NOT NULL, tamanho INTEGER NOT NULL,
                criado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, binario BLOB NOT NULL
            )''')
            c.execute('CREATE INDEX IF NOT EXISTS anexos_oportunidade ON anexos(conta,oportunidade)')
        self.caminho.chmod(0o600)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.caminho, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def listar(self, conta, oportunidade):
        with self.db() as c:
            return [dict(r) for r in c.execute('''SELECT id,nome,tamanho,criado FROM anexos
                WHERE conta=? AND oportunidade=? ORDER BY rowid DESC''', (conta, oportunidade))]

    def guardar(self, conta, oportunidade, nome, corpo):
        nome = re.sub(r'[\x00-\x1f\x7f]', '', nome.replace('\\', '/').rsplit('/', 1)[-1]).strip()
        if not nome or nome in ('.', '..') or len(nome) > 180:
            raise ValueError('Use um nome de arquivo de até 180 caracteres.')
        tamanho = len(corpo)
        if not 0 < tamanho <= MAX_ARQUIVO:
            raise LimiteArquivo('Escolha um arquivo de até 25 MB.')
        with disco_conta.reservar(tamanho), self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            quantidade, total = c.execute('''SELECT count(*),coalesce(sum(tamanho),0) FROM anexos
                WHERE conta=? AND oportunidade=?''', (conta, oportunidade)).fetchone()
            if quantidade >= MAX_QUANTIDADE or total + tamanho > MAX_OPORTUNIDADE:
                raise LimiteArquivo('Cada oportunidade pode guardar até 20 arquivos e 100 MB.')
            total_instalacao = c.execute('SELECT coalesce(sum(tamanho),0) FROM anexos').fetchone()[0]
            if total_instalacao + tamanho > MAX_INSTALACAO or (
                shutil.disk_usage(self.caminho.parent).free < ESPACO_RESERVA + 2 * tamanho
            ):
                raise ArmazenamentoCheio('O armazenamento de anexos está cheio.')
            id_ = uuid.uuid4().hex
            c.execute('INSERT INTO anexos(conta,oportunidade,id,nome,tamanho,binario) VALUES(?,?,?,?,?,?)',
                      (conta, oportunidade, id_, nome, tamanho, corpo))

    def baixar(self, conta, oportunidade, id_):
        with self.db() as c:
            row = c.execute('SELECT nome,binario FROM anexos WHERE conta=? AND oportunidade=? AND id=?',
                            (conta, oportunidade, id_)).fetchone()
        if not row:
            raise FileNotFoundError('Arquivo não encontrado.')
        return row['nome'], row['binario']

    def excluir(self, conta, oportunidade, id_):
        with self.db() as c:
            if not c.execute('DELETE FROM anexos WHERE conta=? AND oportunidade=? AND id=?',
                             (conta, oportunidade, id_)).rowcount:
                raise FileNotFoundError('Arquivo não encontrado.')


def instalar(Handler, g):
    arquivos = ArquivosCRM(Path(g['AQUI']) / 'crm_arquivos.db')
    get0, post0 = Handler.do_GET, Handler.do_POST

    def atender(req, post):
        url = urlsplit(req.path)
        if url.path != ROTA:
            return (post0 if post else get0)(req)
        if not req.portaria(post):
            return
        try:
            filtros = parse_qs(url.query, max_num_fields=6)
            conta = (req.headers.get('X-WhatsApp-Account-ID') or filtros.get('account_id', [''])[0]
                     or g['CONTA_ID'])
            conta_query = filtros.get('account_id', [conta])[0]
            if conta_query != conta or conta not in g['ACCOUNT_IDS']:
                raise FileNotFoundError('Conta não encontrada.')
            oportunidade = filtros.get('oportunidade', [''])[0]
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', oportunidade):
                raise ValueError('Selecione uma oportunidade válida.')
            quem = getattr(req, '_ac_quem', None)
            if quem is None:
                raise PermissionError('Entre no painel para acessar os arquivos.')
            edita = quem['tipo'] == 'dono' or bool(quem.get('gestor')) or g['_acessos_mod'].nivel(quem, 'crm') >= 2
            if post and not edita:
                raise PermissionError('Seu perfil só pode consultar os arquivos.')
            if not any(o['id'] == oportunidade for o in g['_crm_oportunidades'](req, conta)):
                raise FileNotFoundError('Oportunidade não encontrada.')
            id_ = filtros.get('arquivo', [''])[0]
            if id_ and not re.fullmatch(r'[a-f0-9]{32}', id_):
                raise ValueError('Arquivo inválido.')
            if not post and id_:
                nome, corpo = arquivos.baixar(conta, oportunidade, id_)
                return req.enviar(200, corpo, 'application/octet-stream',
                                  dict(PRIVADO, **{'Content-Disposition': "attachment; filename*=UTF-8''" + quote(nome, safe='')}))
            if post:
                if filtros.get('acao') == ['excluir'] and id_:
                    if int(req.headers.get('Content-Length', '0')) != 0:
                        raise ValueError('Pedido de exclusão inválido.')
                    arquivos.excluir(conta, oportunidade, id_)
                elif filtros.get('acao') == ['anexar'] and not id_:
                    tamanho = int(req.headers.get('Content-Length', '0'))
                    if not 0 < tamanho <= MAX_ARQUIVO:
                        raise LimiteArquivo('Escolha um arquivo de até 25 MB.')
                    nome = unquote(req.headers.get('X-Mark-Arquivo', ''), errors='strict')
                    corpo = req.rfile.read(tamanho)
                    if len(corpo) != tamanho:
                        raise ValueError('O envio do arquivo ficou incompleto.')
                    arquivos.guardar(conta, oportunidade, nome, corpo)
                else:
                    raise ValueError('Ação de arquivo inválida.')
            return req.json({'success': True, 'editar': edita, 'arquivos': arquivos.listar(conta, oportunidade)},
                            extra=PRIVADO)
        except (OSError, ValueError, sqlite3.Error) as erro:
            if post:
                req.close_connection = True
            if isinstance(erro, disco_conta.Recusa):
                return req.json({'success': False, 'erro': str(erro)}, erro.code, extra=PRIVADO)
            if isinstance(erro, (PermissionError, FileNotFoundError, LimiteArquivo, ArmazenamentoCheio, ValueError)):
                codigo = 403 if isinstance(erro, PermissionError) else 404 if isinstance(erro, FileNotFoundError) else (
                    413 if isinstance(erro, LimiteArquivo) else 507 if isinstance(erro, ArmazenamentoCheio) else 400)
                return req.json({'success': False, 'erro': str(erro)}, codigo, extra=PRIVADO)
            return req.json({'success': False, 'erro': 'Não foi possível acessar os arquivos. Tente novamente.'},
                            503, extra=PRIVADO)

    Handler.do_GET = lambda req: atender(req, False)
    Handler.do_POST = lambda req: atender(req, True)
