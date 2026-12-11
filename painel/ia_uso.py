"""Contadores agregados da IA do painel. Nenhum conteúdo ou identificador de conversa."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import date, timedelta
from functools import wraps
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit


RECURSOS = {
    'sugerir': 'Sugestão de resposta', 'resumir': 'Resumo de conversa',
    'corrigir': 'Correção de texto', 'briefing': 'Entendimento da conversa',
    'resumo_geral': 'Resumo geral', 'resumo_audios': 'Resumo de áudios',
    'transcrever': 'Transcrição de áudio', 'transcrever_anexo': 'Transcrição de anexos',
    'corrigir_audio': 'Correção de transcrição',
    'ligacao': 'Resumo de ligação', 'fluxos': 'Construção de automações',
    'assistente': 'Pergunte à IA', 'assistente_imagem': 'Pergunte à IA com imagens',
    'mapas': 'Criação de mapa mental', 'teste': 'Teste de conexão', 'outros': 'Outros recursos',
    'marketing': 'Produção de conteúdo', 'escopo_cliente': 'Escopo do cliente', 'perguntar_conversa': 'Perguntas sobre a conversa',
    'agentes_atendimento': 'Agentes de atendimento',
    'prospeccao': 'Prospecção de empresas',
    'mapas_pesquisa': 'Pesquisa web no mapa mental', 'briefing_pesquisa': 'Pesquisa web em conversas',
}
PROVEDORES = {
    'chatgpt': 'Conta OpenAI', 'claude_conta': 'Conta Claude', 'openai': 'OpenAI (API)',
    'claude': 'Claude (API)', 'qwen': 'Qwen (Alibaba)', 'kimi': 'Kimi (Moonshot AI)', 'whisper': 'Whisper local',
}
_recurso = ContextVar('recurso_ia', default='outros')
_medicao = ContextVar('medicao_ia', default=None)


@contextmanager
def recurso(nome):
    anterior = _recurso.set(nome)
    try:
        yield
    finally:
        _recurso.reset(anterior)


def tokens(resposta):
    """Registra somente números retornados diretamente pela API."""
    m = _medicao.get()
    u = getattr(resposta, 'usage', None)
    if m is None or u is None:
        return
    entrada = getattr(u, 'input_tokens', getattr(u, 'prompt_tokens', None))
    saida = getattr(u, 'output_tokens', getattr(u, 'completion_tokens', None))
    if all(type(n) is int and 0 <= n <= 1_000_000_000 for n in (entrada, saida)):
        m.update(entrada=entrada, saida=saida, com_tokens=1)


class UsoIA:
    def __init__(self, arquivo):
        self.arquivo = arquivo

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=2)) as c, c:
            c.row_factory = sqlite3.Row
            c.execute('''CREATE TABLE IF NOT EXISTS uso_ia (
                dia TEXT NOT NULL, recurso TEXT NOT NULL, provedor TEXT NOT NULL,
                chamadas INTEGER NOT NULL, sucessos INTEGER NOT NULL,
                entrada INTEGER NOT NULL, saida INTEGER NOT NULL, com_tokens INTEGER NOT NULL,
                PRIMARY KEY(dia, recurso, provedor))''')
            yield c

    @contextmanager
    def tentativa(self, provedor):
        m = {'entrada': 0, 'saida': 0, 'com_tokens': 0}
        anterior = _medicao.set(m)
        sucesso = 0
        try:
            yield
            sucesso = 1
        finally:
            _medicao.reset(anterior)
            try:
                with self.db() as c:
                    c.execute('''INSERT INTO uso_ia VALUES(?,?,?,1,?,?,?,?)
                        ON CONFLICT(dia,recurso,provedor) DO UPDATE SET chamadas=chamadas+1,
                        sucessos=sucessos+excluded.sucessos, entrada=entrada+excluded.entrada,
                        saida=saida+excluded.saida, com_tokens=com_tokens+excluded.com_tokens''',
                        (date.today().isoformat(), _recurso.get(), provedor, sucesso, m['entrada'], m['saida'], m['com_tokens']))
            except sqlite3.Error as e:
                print(f'[uso-ia] Falha ao registrar contador ({type(e).__name__}).', flush=True)

    def resumo(self, dias):
        if dias not in (7, 30, 90):
            raise ValueError('Escolha 7, 30 ou 90 dias.')
        inicio = (date.today() - timedelta(days=dias-1)).isoformat()
        with self.db() as c:
            linhas = [dict(r) for r in c.execute('''SELECT recurso,provedor,SUM(chamadas) chamadas,
                SUM(sucessos) sucessos,SUM(entrada) entrada,SUM(saida) saida,SUM(com_tokens) com_tokens
                FROM uso_ia WHERE dia>=? GROUP BY recurso,provedor ORDER BY chamadas DESC, recurso,provedor''', (inicio,))]
            desde = c.execute('SELECT min(dia) FROM uso_ia').fetchone()[0]
        return dict(linhas=linhas, desde=desde, recursos=RECURSOS, provedores=PROVEDORES)


def instalar(Handler, g):
    uso = UsoIA(Path(g['AQUI']) / 'ia_uso.db')
    g['_ia_uso_recurso'] = recurso
    g['_ia_uso_tokens'] = tokens
    g['_ia_uso_tentativa'] = uso.tentativa

    tentar0 = g['_ia_tentar']

    def tentar(ordem, chamar):
        if not ordem:
            return tentar0(ordem, chamar)
        chamadas = 0

        def medir():
            nonlocal chamadas
            provedor = ordem[chamadas]
            chamadas += 1
            with uso.tentativa(provedor):
                texto = chamar()
                # O mecanismo de reserva trata a resposta vazia como falha intermediária.
                if not texto and chamadas < len(ordem):
                    raise g['ErroEnvio']('a IA não devolveu texto', 502)
                return texto
        return tentar0(ordem, medir)

    g['_ia_tentar'] = tentar

    def etiquetar(original, nome):
        @wraps(original)
        def executar(*args, **kwargs):
            etiqueta = nome(*args, **kwargs) if callable(nome) else nome
            with recurso(etiqueta):
                return original(*args, **kwargs)
        return executar

    recursos = {'ia_acao': lambda _, acao: 'sugerir' if acao == 'sugerir' else 'resumir',
                'ia_corrigir': 'corrigir', '_briefing_gerar': 'briefing', '_resumo_geral_lote': 'resumo_geral',
                'ia_resumir_audios': 'resumo_audios', 'ia_corrigir_transcricao': 'corrigir_audio',
                '_lc_resumo': 'ligacao', '_fx_rascunho_ia': 'fluxos'}
    for funcao, nome in recursos.items():
        if funcao in g:
            g[funcao] = etiquetar(g[funcao], nome)

    def medir_transcricao(original, nome):
        @wraps(original)
        def executar(*args, **kwargs):
            with recurso(nome), uso.tentativa('whisper'):
                return original(*args, **kwargs)
        return executar

    transcrever = '_executar_transcricao_audio'
    if transcrever in g:
        g[transcrever] = medir_transcricao(g[transcrever], 'transcrever')
    anexos = g.get('_assist_anexos')
    if anexos and hasattr(anexos, '_executar_transcricao_anexo'):
        anexos._executar_transcricao_anexo = medir_transcricao(anexos._executar_transcricao_anexo, 'transcrever_anexo')

    testar0 = g['ia_testar']

    def testar(prov=''):
        p = str(prov or g['_ia_cfg']().get('provedor') or '')
        if p not in PROVEDORES:
            return testar0(prov)
        with recurso('teste'), uso.tentativa(p):
            return testar0(prov)

    g['ia_testar'] = testar
    get0 = Handler.do_GET

    def get(req):
        url = urlsplit(req.path)
        if url.path != '/api/ia/uso':
            return get0(req)
        if not req.portaria(False):
            return
        try:
            dias = int(parse_qs(url.query).get('dias', ['30'])[0])
            return req.json(dict(success=True, **uso.resumo(dias)), extra={'Cache-Control': 'no-store'})
        except ValueError as e:
            return req.json({'success': False, 'erro': str(e)}, 400)
        except sqlite3.Error:
            return req.json({'success': False, 'erro': 'Relatório de IA indisponível.'}, 503)

    Handler.do_GET = get
