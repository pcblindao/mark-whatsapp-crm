"""Texto para a base de conhecimento de um agente, vindo de um arquivo ou de uma página da internet.

Nada é guardado: o arquivo fica numa pasta temporária só durante a leitura e o texto volta para a tela,
onde a pessoa revisa antes de salvar o agente.
"""
import base64
import importlib.util
import os
import re
import tempfile
import threading
import zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit
from disco_conta import reservar

MAX_ARQUIVO = 12 * 1024 * 1024
MAX_PAGINA = 3 * 1024 * 1024
MAX_TEXTO = 40_000
DOCUMENTOS = {'pdf': 'pdf', 'docx': 'docx', 'xlsx': 'xlsx', 'xlsm': 'xlsx', 'pptx': 'pptx'}
TEXTOS = {'txt', 'md', 'csv', 'tsv', 'json', 'xml', 'html', 'htm', 'yaml', 'yml', 'log'}

_vez = threading.BoundedSemaphore(2)


def _anexos():
    spec = importlib.util.spec_from_file_location('mark_importar_anexos', Path(__file__).with_name('assistente_anexos.py'))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class _Visivel(HTMLParser):
    """Só o texto que uma pessoa leria na página."""
    IGNORAR = {'script', 'style', 'noscript', 'svg', 'template', 'iframe', 'select', 'button'}
    BLOCOS = {'p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article',
              'header', 'footer', 'nav', 'ul', 'ol', 'table', 'dt', 'dd', 'title'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes, self.fora = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORAR:
            self.fora += 1
        elif tag in self.BLOCOS:
            self.partes.append('\n')
        elif tag in ('td', 'th'):
            self.partes.append(' ')

    def handle_endtag(self, tag):
        if tag in self.IGNORAR:
            self.fora = max(0, self.fora - 1)
        elif tag in self.BLOCOS:
            self.partes.append('\n')

    def handle_data(self, data):
        if not self.fora:
            self.partes.append(data)


def texto_de_html(html):
    leitor = _Visivel()
    leitor.feed(html[:1_500_000])
    leitor.close()
    linhas = []
    for linha in ''.join(leitor.partes).split('\n'):
        linha = ' '.join(linha.split())
        if linha and (not linhas or linha != linhas[-1]):
            linhas.append(linha)
    return '\n'.join(linhas)


def _decodificar(dados, declarado=''):
    for codificacao in (declarado, 'utf-8-sig', 'cp1252', 'latin-1'):
        if codificacao:
            try:
                return dados.decode(codificacao)
            except (UnicodeDecodeError, LookupError):
                continue
    return ''


def _pronto(nome, texto):
    texto = re.sub(r'[\x00-\x08\x0b-\x1f]', '', texto.replace('\r\n', '\n').replace('\r', '\n'))
    texto = re.sub(r'\n{3,}', '\n\n', texto).strip()
    if not texto:
        raise ValueError('Não encontrei texto para importar.')
    return dict(nome=nome, texto=texto[:MAX_TEXTO], cortado=len(texto) >= MAX_TEXTO)


def _documento(tipo, dados):
    with tempfile.TemporaryDirectory(prefix='painel-base-') as pasta:
        caminho = os.path.join(pasta, 'documento.' + tipo)
        with open(caminho, 'wb') as f:
            f.write(dados)
        try:
            return _anexos()._extrair(tipo, caminho)
        except RuntimeError as exc:
            motivo = str(exc).replace('; envie como foto', '')
            raise ValueError('Não foi possível ler: ' + motivo + '.') from exc


def de_arquivo(nome, base64_dados):
    nome = re.sub(r'[\x00-\x1f]', '', Path(str(nome or '')).name).strip()[:120] or 'arquivo'
    extensao = Path(nome).suffix.lower().lstrip('.')
    if extensao not in DOCUMENTOS and extensao not in TEXTOS:
        raise ValueError('Formato não aceito. Use PDF, Word (.docx), Excel, PowerPoint ou texto.')
    try:
        dados = base64.b64decode(base64_dados, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError('O arquivo chegou incompleto. Tente de novo.') from exc
    if not dados:
        raise ValueError('O arquivo está vazio.')
    if len(dados) > MAX_ARQUIVO:
        raise ValueError('O arquivo passa de 12 MB.')
    with reservar(len(dados)):
        if extensao in DOCUMENTOS:
            return _pronto(nome, _documento(DOCUMENTOS[extensao], dados))
        texto = _decodificar(dados)
        return _pronto(nome, texto_de_html(texto) if extensao in ('html', 'htm') else texto)


def de_link(baixar, endereco):
    """`baixar` é o GET seguro do painel: recusa endereços da rede interna, inclusive após redirecionar."""
    endereco = str(endereco or '').strip()
    if '://' not in endereco:
        endereco = 'https://' + endereco
    partes = urlsplit(endereco)
    if (len(endereco) > 1500 or re.search(r'\s', endereco) or partes.scheme not in ('http', 'https')
            or '.' not in (partes.hostname or '') or partes.username or partes.password):
        raise ValueError('Informe o endereço completo de uma página, como https://seusite.com.br/precos.')
    seguro = urlunsplit((partes.scheme, partes.netloc, quote(partes.path, safe="/%:@!$&'()*+,;=-._~"),
                         quote(partes.query, safe="=&%:@!$'()*+,;/?-._~"), ''))
    try:
        dados, tipo, final = baixar(seguro, MAX_PAGINA, 'text/html,application/xhtml+xml,application/pdf,text/plain')
        if dados[:2] == b'\x1f\x8b':
            dados = zlib.decompressobj(31).decompress(dados, MAX_PAGINA)
    except ValueError as exc:
        raise ValueError(f'Não consegui abrir o link: {exc}.') from exc
    except Exception as exc:
        raise ValueError('Não consegui abrir o link. Confira o endereço e tente de novo.') from exc
    if dados[:5] == b'%PDF-':
        return _pronto(final, _documento('pdf', dados))
    mime = tipo.split(';')[0].strip().lower()
    if mime and not mime.startswith('text/') and mime != 'application/xhtml+xml':
        raise ValueError('Esse link não é uma página de texto nem um PDF.')
    declarado = re.search(r'charset=["\']?([\w-]+)', tipo + ' ' + dados[:4000].decode('latin-1'), re.I)
    texto = _decodificar(dados, declarado.group(1) if declarado else '')
    if mime != 'text/plain':
        texto = texto_de_html(texto)
        if len(texto) < 80:
            raise ValueError('A página quase não tem texto legível (pode montar o conteúdo só no navegador). '
                             'Copie o texto e cole na base.')
    return _pronto(final, texto)


def importar(g, dados):
    if not _vez.acquire(timeout=30):
        raise ValueError('Já há importações em andamento. Tente de novo em instantes.')
    try:
        if dados.get('url'):
            return de_link(g['_lp_baixar'], dados['url'])
        return de_arquivo(dados.get('nome'), dados.get('dados'))
    finally:
        _vez.release()
