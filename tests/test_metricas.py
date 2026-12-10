import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))

import acessos  # noqa: E402
import metricas as M  # noqa: E402

AGORA = datetime(2026, 12, 10, 15, 0, 0)
@contextlib.contextmanager
def banco(caminho):
    c = sqlite3.connect(caminho)
    try:
        with c:
            yield c
    finally:
        c.close()


DONO = {'tipo': 'dono', 'gestor': True, 'nome': 'Dono'}


def pessoa(pid='p1', nome='Pessoa Teste', regras=None, crm_escopo='todos', gestor=False):
    return {'tipo': 'pessoa', 'gestor': gestor, 'nome': nome,
            'pessoa': {'id': pid, 'nome': nome, 'contas': ['*']},
            'funcao': {'regras': regras or {}, 'crm_escopo': crm_escopo}}


class Base(unittest.TestCase):
    def setUp(self):
        M._cache.d.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.msg = self.dir / 'messages.db'
        with banco(self.msg) as c:
            c.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT)')
            linhas = [
                ('a@s.whatsapp.net', '2026-12-10 09:10:00', 0, ''),
                ('a@s.whatsapp.net', '2026-12-10 09:20:00', 1, ''),
                ('a@s.whatsapp.net', '2026-12-09 11:00:00', 0, 'image'),
                ('b@s.whatsapp.net', '2026-12-10 10:00:00', 0, ''),
                ('b@s.whatsapp.net', '2026-12-08 10:00:00', 1, ''),
                ('g@g.us', '2026-12-10 08:00:00', 0, ''),
                ('x@broadcast', '2026-12-10 08:00:00', 0, ''),
                ('a@s.whatsapp.net', '2026-11-05 10:00:00', 0, ''),   # mês passado (comparação)
            ]
            c.executemany('INSERT INTO messages VALUES (?,?,?,?,?)', [(str(i), *x) for i, x in enumerate(linhas)])
        self.crm = self.dir / 'crm.db'
        with banco(self.crm) as c:
            c.execute('CREATE TABLE clientes (id INTEGER PRIMARY KEY, origem TEXT, responsavel TEXT, empresa TEXT, '
                      'criado TEXT, arquivado INTEGER DEFAULT 0)')
            c.execute('CREATE TABLE oportunidades (id INTEGER PRIMARY KEY, cliente_id INTEGER, etapa TEXT, funil_id TEXT, '
                      'valor_centavos INTEGER, responsavel TEXT, motivo_perda TEXT, criado TEXT, arquivado INTEGER DEFAULT 0)')
            c.execute('CREATE TABLE configuracao (id INTEGER PRIMARY KEY, dados TEXT)')
            c.execute('INSERT INTO configuracao VALUES (1, ?)', (json.dumps({'funis': [{'id': 'f1', 'nome': 'Vendas', 'etapas': [
                {'nome': 'Novo', 'tipo': 'aberta'}, {'nome': 'Proposta', 'tipo': 'aberta'},
                {'nome': 'Fechado', 'tipo': 'ganho'}, {'nome': 'Perdido', 'tipo': 'perdido'}]}]}),))
            c.executemany('INSERT INTO clientes (id, origem, responsavel, empresa, criado) VALUES (?,?,?,?,?)', [
                (1, 'Site', 'Pessoa Teste', 'Empresa Exemplo', '2026-12-01T12:00:00'),
                (2, 'Indicação', 'Outra Pessoa', 'Cliente Exemplo', '2026-12-02T12:00:00')])
            c.executemany('INSERT INTO oportunidades (cliente_id, etapa, funil_id, valor_centavos, responsavel, criado, arquivado) '
                          'VALUES (?,?,?,?,?,?,?)', [
                              (1, 'Novo', 'f1', 100000, 'Pessoa Teste', '2026-12-01T12:00:00', 0),
                              (1, 'Proposta', 'f1', 250000, 'Pessoa Teste', '2026-12-03T12:00:00', 0),
                              (2, 'Fechado', 'f1', 300000, 'Outra Pessoa', '2026-12-04T12:00:00', 0),
                              (2, 'Perdido', 'f1', 50000, 'Outra Pessoa', '2026-12-05T12:00:00', 0),
                              (2, 'Novo', 'f1', 999900, 'Outra Pessoa', '2026-12-05T12:00:00', 1)])   # arquivada
        self.gestao = self.dir / 'gestao.db'
        with banco(self.gestao) as c:
            c.execute('CREATE TABLE finance_entries (id INTEGER PRIMARY KEY, kind TEXT, status TEXT, amount_cents INTEGER, '
                      'settled_cents INTEGER, due_date TEXT, category TEXT)')
            c.execute('CREATE TABLE finance_settlements (id INTEGER PRIMARY KEY, entry_id INTEGER, amount_cents INTEGER, '
                      'paid_on TEXT, method TEXT)')
            c.executemany('INSERT INTO finance_entries VALUES (?,?,?,?,?,?,?)', [
                (1, 'receivable', 'received', 50000, 50000, '2026-12-05', 'Serviços'),
                (2, 'receivable', 'open', 80000, 30000, '2026-12-20', 'Serviços'),
                (3, 'payable', 'paid', 20000, 20000, '2026-12-03', 'Aluguel'),
                (4, 'receivable', 'cancelled', 70000, 70000, '2026-12-04', 'Serviços')])
            c.executemany('INSERT INTO finance_settlements (entry_id, amount_cents, paid_on, method) VALUES (?,?,?,?)', [
                (1, 50000, '2026-12-05', 'Pix'), (2, 30000, '2026-12-08', 'Boleto'),
                (3, 20000, '2026-12-03', 'Pix'), (4, 70000, '2026-12-04', 'Pix'),
                (1, 10000, '2026-11-20', 'Pix')])
        self.chats = [{'jid': 'a@s.whatsapp.net', 'nome': 'Cliente Exemplo', 'tipo': 'individual'},
                      {'jid': 'b@s.whatsapp.net', 'nome': 'Dr. Teste', 'tipo': 'individual'},
                      {'jid': 'g@g.us', 'nome': 'Grupo Exemplo', 'tipo': 'grupo'}]
        self.ctx = {'agora': AGORA, 'msg_db': str(self.msg), 'crm_db': str(self.crm), 'gestao_db': str(self.gestao),
                    'chats': lambda: self.chats, 'para': lambda: {}, 'estado': lambda: {},
                    'respostas': lambda ini, fim: [('a@s.whatsapp.net', '2026-12-10 09:20:00', 600),
                                                   ('b@s.whatsapp.net', '2026-12-09 10:00:00', 120),
                                                   ('a@s.whatsapp.net', '2026-12-08 10:00:00', 1800)]}

    def tearDown(self):
        self.tmp.cleanup()

    def calc(self, fonte, ctx=None, **cfg):
        return M.calcular(fonte, cfg, ctx or self.ctx, AGORA)


class TestValidacao(Base):
    def test_rejeita_o_que_nao_esta_no_catalogo(self):
        ruins = [
            {'fonte': 'nao_existe'},
            {'fonte': 'mensagens', 'sql': 'SELECT 1'},
            {'fonte': 'mensagens', 'medida': 'DROP TABLE'},
            {'fonte': 'mensagens', 'medida': 'soma', 'campo': 'direcao'},            # soma de texto
            {'fonte': 'mensagens', 'medida': 'distintos', 'campo': 'timestamp'},     # campo fora do catálogo
            {'fonte': 'crm_oportunidades', 'medida': 'distintos', 'campo': 'valor'},  # distintos de número
            {'fonte': 'mensagens', 'periodo': '10anos'},
            {'fonte': 'mensagens', 'agrupar_por': 'chat_jid'},
            {'fonte': 'crm_oportunidades', 'agrupar_por': 'valor'},                   # agrupar por número
            {'fonte': 'conversas', 'agrupar_por': 'dia'},                             # fonte "agora" sem data
            {'fonte': 'mensagens', 'filtros': [{'campo': 'chat_jid', 'op': 'igual', 'valor': 'x'}]},
            {'fonte': 'mensagens', 'filtros': [{'campo': 'direcao', 'op': 'LIKE', 'valor': 'x'}]},
            {'fonte': 'mensagens', 'filtros': [{'campo': 'direcao', 'op': 'maior', 'valor': 'x'}]},
            {'fonte': 'crm_oportunidades', 'filtros': [{'campo': 'valor', 'op': 'maior', 'valor': 'abc'}]},
            {'fonte': 'mensagens', 'filtros': [{'campo': 'direcao', 'valor': 'x', 'extra': 1}]},
            {'fonte': 'mensagens', 'filtros': [{'campo': 'direcao', 'valor': 'Recebida'}] * 6},
            {'fonte': 'crm_oportunidades', 'medida': 'percentual'},                   # percentual sem a parte
            {'fonte': 'mensagens', 'periodo': 'personalizado', 'de': '2026-12-10', 'ate': '2026-12-01'},
            {'fonte': 'mensagens', 'periodo': 'personalizado', 'de': '2024-01-01', 'ate': '2026-12-01'},
            {'fonte': 'mensagens', 'periodo': 'personalizado', 'de': 'ontem'},
            {'fonte': 'mensagens', 'limite': 500},
            'texto',
        ]
        for cfg in ruins:
            with self.subTest(cfg=cfg), self.assertRaises(M.ErroMetrica):
                M.validar(cfg)

    def test_fonte_do_caminho_tem_que_conferir(self):
        with self.assertRaises(M.ErroMetrica):
            M.validar({'fonte': 'crm_clientes'}, 'mensagens')
        self.assertEqual(M.validar({}, 'mensagens')['fonte'], 'mensagens')

    def test_configuracao_limpa_e_padroes(self):
        c = M.validar({'fonte': 'mensagens', 'medida': 'contar', 'período': 'mês', 'agrupar_por': 'dia', 'acumulado': True})
        self.assertEqual((c['medida'], c['periodo'], c['agrupar_por'], c['acumulado']), ('contagem', 'mes', 'dia', True))
        c = M.validar({'fonte': 'conversas', 'periodo': '7d', 'comparar': True})
        self.assertEqual((c['periodo'], c['comparar']), ('tudo', False))       # fonte sem data: sempre "agora"
        c = M.validar({'fonte': 'mensagens', 'agrupar_por': 'direcao', 'acumulado': True})
        self.assertFalse(c['acumulado'])

    def test_modelos_prontos_sao_validos(self):
        ids = {m['id'] for m in M.MODELOS}
        self.assertEqual(ids, {'conversas_dia', 'tempo_resposta', 'atendimento_resolvido', 'funil_vendas',
                               'conversao_funil', 'receita_mes'})
        for m in M.MODELOS:
            for card in m['cards']:
                M.validar(card['config'])
        receita = next(m for m in M.MODELOS if m['id'] == 'receita_mes')['cards'][0]['config']
        self.assertEqual(receita['fonte'], 'financeiro_baixas')   # dinheiro recebido, nunca valor do funil


class TestCalculo(Base):
    def test_contagem_por_direcao_ignora_broadcast(self):
        r = self.calc('mensagens', periodo='hoje', agrupar_por='direcao')
        self.assertEqual(r['valor'], 4)
        self.assertEqual({x['rotulo']: x['valor'] for x in r['serie']}, {'Recebida': 3, 'Enviada': 1})
        self.assertFalse(r['sem_dados'])

    def test_distintos_com_filtro_e_baldes_por_dia(self):
        r = self.calc('mensagens', medida='distintos', campo='conversa', periodo='7d', agrupar_por='dia',
                      filtros=[{'campo': 'direcao', 'op': 'igual', 'valor': 'recebida'}])
        self.assertEqual(r['valor'], 3)
        self.assertEqual(len(r['serie']), 7)
        dias = {x['chave']: x['valor'] for x in r['serie']}
        self.assertEqual((dias['2026-12-10'], dias['2026-12-09'], dias['2026-12-04']), (3, 1, 0))
        self.assertEqual(r['serie'][-1]['rotulo'], '10/12')

    def test_comparar_com_periodo_anterior(self):
        r = self.calc('mensagens', periodo='mes', comparar=True)
        self.assertEqual(r['valor'], 6)
        self.assertEqual(r['anterior'], 1)     # 01/11 até 10/11 15h (mês de calendário)

    def test_mediana_media_minimo_maximo(self):
        base = dict(campo='tempo', periodo='7d')
        self.assertEqual(self.calc('respostas', medida='mediana', **base)['valor'], 600)
        self.assertEqual(self.calc('respostas', medida='media', **base)['valor'], 840)
        self.assertEqual(self.calc('respostas', medida='minimo', **base)['valor'], 120)
        self.assertEqual(self.calc('respostas', medida='maximo', **base)['tipo_valor'], 'duracao')
        filtrado = self.calc('respostas', medida='contagem', periodo='7d',
                             filtros=[{'campo': 'tempo', 'op': 'maior', 'valor': '5'}])   # minutos
        self.assertEqual(filtrado['valor'], 2)

    def test_soma_dinheiro_e_lista_com_outros(self):
        r = self.calc('crm_oportunidades', medida='soma', campo='valor', periodo='tudo')
        self.assertEqual(r['valor'], 7000.0)        # arquivada fica fora
        self.assertEqual(r['tipo_valor'], 'dinheiro')
        r = self.calc('crm_oportunidades', periodo='tudo', agrupar_por='etapa', limite=2)
        self.assertEqual([x['rotulo'] for x in r['serie']], ['Fechado', 'Novo', 'Outros (2)'])
        self.assertEqual(r['serie'][-1]['valor'], 2)

    def test_percentual_mostra_base_e_parte(self):
        r = self.calc('crm_oportunidades', medida='percentual', periodo='90d',
                      parte=[{'campo': 'situacao', 'op': 'igual', 'valor': 'Ganha'}])
        self.assertEqual((r['valor'], r['base'], r['parte'], r['tipo_valor']), (25.0, 4, 1, 'percentual'))

    def test_atendimento_resolvido(self):
        estado = {'resolvidas': {'g@g.us': '2026-12-10 08:00:00'}}
        ctx = dict(self.ctx, estado=lambda: estado)
        r = self.calc('atendimentos', ctx, medida='percentual', periodo='7d',
                      parte=[{'campo': 'resolvida', 'op': 'igual', 'valor': 'Sim'}])
        # a: respondida; b: recebeu depois da última enviada (esperando); grupo: marcado como resolvido
        self.assertEqual((r['base'], r['parte']), (3, 2))

    def test_receita_so_conta_o_que_foi_pago(self):
        r = self.calc('financeiro_baixas', medida='soma', campo='valor', periodo='mes', agrupar_por='dia', acumulado=True,
                      filtros=[{'campo': 'tipo', 'op': 'igual', 'valor': 'Recebimento'}])
        self.assertEqual(r['valor'], 800.0)          # 500 + 300; cancelada e mês passado fora
        dias = {x['chave']: x['valor'] for x in r['serie']}
        self.assertEqual((dias['2026-12-04'], dias['2026-12-05'], dias['2026-12-08'], dias['2026-12-31']),
                         (0, 500.0, 800.0, 800.0))

    def test_sem_dados_quando_a_fonte_esta_vazia(self):
        vazio = self.dir / 'vazio.db'
        with banco(vazio) as c:
            c.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, timestamp TEXT, is_from_me INTEGER, media_type TEXT)')
        r = self.calc('mensagens', dict(self.ctx, msg_db=str(vazio)), periodo='7d', agrupar_por='dia')
        self.assertTrue(r['sem_dados'])
        self.assertIsNone(r['valor'])
        self.assertTrue(all(x['valor'] is None for x in r['serie']))
        r = self.calc('crm_oportunidades', dict(self.ctx, crm_db=str(self.dir / 'nao_tem.db')), periodo='tudo')
        self.assertTrue(r['sem_dados'])
        # fonte com dados, mas nada no período: é zero, não "sem dados"
        r = self.calc('mensagens', periodo='personalizado', de='2025-01-01', ate='2025-01-31')
        self.assertEqual((r['valor'], r['sem_dados']), (0, False))

    def test_crm_so_o_dele(self):
        ctx = dict(self.ctx, _proprio=M._proprio(pessoa(crm_escopo='proprio', regras={'crm': 1})))
        r = self.calc('crm_oportunidades', ctx, periodo='tudo', medida='soma', campo='valor')
        self.assertEqual(r['valor'], 3500.0)
        self.assertEqual(self.calc('crm_clientes', ctx, periodo='tudo')['valor'], 1)

    def test_cache_reaproveita_resultado(self):
        cfg = {'fonte': 'mensagens', 'periodo': 'tudo'}
        chamadas = []
        ctx = dict(self.ctx, chats=lambda: chamadas.append(1) or self.chats)
        a = M.calcular_com_cache('mensagens', cfg, ctx, 'teste-cache')
        b = M.calcular_com_cache('mensagens', cfg, ctx, 'teste-cache')
        self.assertIs(a, b)
        self.assertEqual(len(chamadas), 1)


class TestPermissoes(Base):
    def test_catalogo_filtra_por_area(self):
        def ids(q):
            return {f['id'] for f in M.catalogo(q)['fontes']}
        tudo = ids(DONO)
        self.assertEqual(tudo, set(M.FONTES))
        atendente = pessoa(regras={'conversas': 1})
        so_conversas = ids(atendente)
        self.assertIn('mensagens', so_conversas)
        self.assertIn('reunioes', so_conversas)                  # livre: cada um vê a sua agenda
        for fora in ('crm_oportunidades', 'financeiro', 'financeiro_baixas', 'agentes', 'ia_uso'):
            self.assertNotIn(fora, so_conversas)
        self.assertNotIn('ia_uso', ids(pessoa(regras={'ia': 1})))     # uso da IA: só nível 3
        self.assertIn('ia_uso', ids(pessoa(regras={'ia': 3})))
        self.assertIn('agentes', ids(pessoa(gestor=True)))
        modelos = {m['id'] for m in M.catalogo(atendente)['modelos']}
        self.assertEqual(modelos, {'conversas_dia', 'tempo_resposta', 'atendimento_resolvido'})
        padrao = {p['chave'] for p in M.catalogo(atendente)['padrao']}
        self.assertNotIn('cadencias', padrao)

    def test_nivel_vem_do_contexto(self):
        q = pessoa(regras={})
        self.assertFalse(M.pode(q, M.FONTES['mensagens']))
        self.assertTrue(M.pode(q, M.FONTES['mensagens'], {'nivel': lambda quem, area: 2}))

    def test_rotas_na_portaria(self):
        acessos.registrar_rotas(M.rotas())
        self.assertEqual(acessos.classificar('POST', '/api/metricas/calcular/crm_oportunidades'), ('crm', 1))
        self.assertEqual(acessos.classificar('POST', '/api/metricas/calcular/financeiro'), ('financeiro', 1))
        self.assertEqual(acessos.classificar('POST', '/api/metricas/calcular/agentes')[0], acessos.GESTOR)
        self.assertEqual(acessos.classificar('POST', '/api/metricas/calcular/ia_uso'), ('ia', 3))
        self.assertEqual(acessos.classificar('POST', '/api/metricas/calcular')[0], acessos.GESTOR)   # sem fonte: só gestor
        self.assertEqual(acessos.classificar('GET', '/api/metricas/painel')[0], acessos.LIVRE)
        acessos.registrar_rotas([('/api/metricas/catalogo', acessos.GESTOR, 3, 3)])   # não troca rota existente
        self.assertEqual(acessos.classificar('GET', '/api/metricas/catalogo')[0], acessos.LIVRE)

    def test_central_e_numero(self):
        self.assertTrue(M.central('/api/metricas/painel'))
        self.assertTrue(M.central('/api/metricas/calcular/financeiro_baixas'))
        self.assertFalse(M.central('/api/metricas/calcular/mensagens'))
        self.assertFalse(M.central('/api/metricas/calcular/crm_oportunidades'))

    def test_recorte_por_pessoa_fora_do_principal(self):
        proprio = pessoa(crm_escopo='proprio', regras={'crm': 1})
        self.assertTrue(M.restrito_fora_do_principal(M.FONTES['crm_oportunidades'], proprio))
        self.assertFalse(M.restrito_fora_do_principal(M.FONTES['crm_oportunidades'], pessoa(regras={'crm': 1})))
        self.assertFalse(M.restrito_fora_do_principal(M.FONTES['mensagens'], proprio))
        self.assertFalse(M.restrito_fora_do_principal(M.FONTES['crm_oportunidades'], DONO))
        ctx, chave = M.escopo_pessoa(M.FONTES['crm_clientes'], proprio, {})
        self.assertEqual((ctx['_proprio'], chave), ('pessoa teste', 'pessoa teste'))
        ctx, chave = M.escopo_pessoa(M.FONTES['conteudo'], pessoa(pid='7'), {})
        self.assertEqual(ctx['_dono'], 'p:7')


class TestArrumacao(Base):
    def setUp(self):
        super().setUp()
        self.arq = M.Arrumacao(self.dir / 'metricas_painel.json')

    def metrica(self, cid='m1', fonte='crm_oportunidades', **extra):
        card = {'id': cid, 'tipo': 'metrica', 'titulo': 'Negócios', 'visual': 'barras', 'tamanho': 'm',
                'config': {'fonte': fonte, 'agrupar_por': 'etapa'}}
        card.update(extra)
        return card

    def test_padrao_salvar_restaurar(self):
        r = self.arq.obter(DONO)
        self.assertTrue(r['padrao'])
        self.assertFalse(r['configurado'])                                     # começa vazio: a pessoa escolhe
        self.assertEqual(r['cards'], [])
        self.assertEqual([c['chave'] for c in r['sugestao']], list(M.SUGESTAO))
        cards = [dict(c) for c in M.layout_padrao()][::-1]
        cards[0]['oculto'] = True
        cards.append(self.metrica())
        r = self.arq.salvar(DONO, cards)
        self.assertFalse(r['padrao'])
        self.assertTrue(r['configurado'])
        self.assertEqual(r['cards'][0]['id'], 'atalhos')
        self.assertTrue(r['cards'][0]['oculto'])
        self.assertEqual(r['cards'][-1]['config']['fonte'], 'crm_oportunidades')
        self.assertEqual([c['ordem'] for c in r['cards']], list(range(len(cards))))
        self.assertEqual(self.arq.obter(DONO)['cards'][0]['id'], 'atalhos')
        self.assertFalse(self.arq.obter(pessoa(regras={'conversas': 1, 'automacoes': 1}))['configurado'])   # cada um tem o seu
        r = self.arq.restaurar(DONO)
        self.assertTrue(r['padrao'])
        self.assertEqual(r['cards'], [])

    def test_escolher_poucos_itens(self):
        r = self.arq.salvar(DONO, [{'id': 'fila', 'tipo': 'padrao', 'chave': 'fila'},
                                   {'id': 'esperando', 'tipo': 'padrao', 'chave': 'esperando'}])
        self.assertEqual([c['chave'] for c in r['cards']], ['fila', 'esperando'])   # o que não foi escolhido não volta
        self.assertEqual([c['chave'] for c in self.arq.obter(DONO)['cards']], ['fila', 'esperando'])
        self.assertEqual(self.arq.salvar(DONO, [])['cards'], [])
        self.assertTrue(self.arq.obter(DONO)['configurado'])                   # escolheu nada: continua configurado

    def test_layout_antigo_ganha_os_blocos(self):
        # arrumação salva antes dos blocos (sem "versao"): a pessoa continua vendo as listas que já via
        antigos = [{'id': k, 'tipo': 'padrao', 'chave': k, 'titulo': t, 'oculto': k == 'naolidas'}
                   for k, t in (('enviadas', 'Enviadas'), ('naolidas', 'Não lidas'))]
        (self.dir / 'metricas_painel.json').write_text(json.dumps({'versao': 1, 'paineis': {'dono': {'cards': antigos}}}),
                                                       encoding='utf-8')
        r = self.arq.obter(DONO)
        self.assertTrue(r['configurado'])
        chaves = [c['chave'] for c in r['cards']]
        self.assertEqual(chaves[:2], ['enviadas', 'naolidas'])
        self.assertTrue(r['cards'][1]['oculto'])
        self.assertEqual(chaves[2:], list(M._BLOCOS))
        r = self.arq.salvar(DONO, [c for c in r['cards'] if c['chave'] != 'atalhos'])
        self.assertNotIn('atalhos', [c['chave'] for c in self.arq.obter(DONO)['cards']])   # salvou na versão nova

    def test_layout_salvo_vira_quadro_principal(self):
        (self.dir / 'metricas_painel.json').write_text(json.dumps({'versao': 2, 'paineis': {'dono': {
            'cards': [{'id': 'fila', 'tipo': 'padrao', 'chave': 'fila', 'titulo': 'Fila', 'oculto': False}], 'versao': 2}}}),
            encoding='utf-8')
        r = self.arq.obter(DONO)
        self.assertEqual([(q['id'], q['nome']) for q in r['quadros']], [('principal', 'Principal')])
        self.assertEqual(r['ativo'], 'principal')
        self.assertEqual([c['id'] for c in r['cards']], ['fila'])
        r = self.arq.salvar(DONO, [{'id': 'esperando', 'tipo': 'padrao', 'chave': 'esperando'}])   # API antiga
        self.assertEqual([c['id'] for c in r['quadros'][0]['cards']], ['esperando'])

    def test_varios_quadros(self):
        pad = lambda k, **x: dict({'id': k, 'tipo': 'padrao', 'chave': k}, **x)
        qs = [{'id': 'a', 'nome': '  Atendimento  <b>', 'cards': [pad('fila', largura=3, altura='a')]},
              {'id': 'b', 'nome': 'Vendas', 'cards': [self.metrica(largura=2, altura='c')]}]
        r = self.arq.salvar(DONO, quadros=qs, ativo='b', ctx=None)
        self.assertEqual(r['ativo'], 'b')
        self.assertEqual(r['quadros'][0]['nome'], 'Atendimento b')
        self.assertEqual(r['cards'][0]['id'], 'm1')                            # "cards" = quadro aberto
        self.assertEqual(r['quadros'][0]['cards'][0]['largura'], 3)
        self.assertEqual(r['quadros'][1]['cards'][0]['altura'], 'c')
        self.assertEqual(self.arq.salvar(DONO, ativo='a')['ativo'], 'a')       # lembra o último aberto
        self.assertEqual(self.arq.obter(DONO)['ativo'], 'a')
        self.assertEqual(self.arq.salvar(DONO, ativo='nao-existe')['ativo'], 'a')
        self.assertEqual(self.arq.obter(pessoa(regras={'conversas': 1}))['ativo'], 'principal')   # cada um tem o seu

    def test_quadros_invalidos(self):
        ok = {'id': 'a', 'nome': 'A', 'cards': []}
        ruins = [[], 'x', [dict(ok, id='a!')], [ok, dict(ok)], [dict(ok, nome='   ')], [dict(ok, nome=5)],
                 [dict(ok, cards=[{'id': 'c%d' % i, 'tipo': 'padrao', 'chave': 'fila'} for i in range(M.MAX_CARDS + 1)])],
                 [dict(ok, id='q%d' % i) for i in range(M.MAX_QUADROS + 1)],
                 [dict(ok, cards=[{'id': 'f', 'tipo': 'padrao', 'chave': 'fila', 'largura': 9}])],
                 [dict(ok, cards=[{'id': 'f', 'tipo': 'padrao', 'chave': 'fila', 'altura': 'x'}])]]
        for qs in ruins:
            with self.subTest(qs=str(qs)[:80]), self.assertRaises(M.ErroMetrica):
                self.arq.salvar(DONO, quadros=qs)
        qs = [dict(ok, id='q%d' % i) for i in range(M.MAX_QUADROS)]
        self.assertEqual(len(self.arq.salvar(DONO, quadros=qs)['quadros']), M.MAX_QUADROS)
        self.assertEqual(len(M.nome_quadro('x' * 99)), 30)

    def test_catalogo_da_galeria(self):
        cat = M.catalogo(DONO)
        self.assertEqual(tuple(cat['temas']), M.TEMAS)
        for p in cat['padrao']:
            self.assertIn(p['tema'], M.TEMAS)
            self.assertIn(p['forma'], ('card', 'bloco'))
            self.assertTrue(p['descricao'])
        for m in cat['modelos']:
            self.assertIn(m['tema'], M.TEMAS)
        self.assertTrue(set(M.SUGESTAO) <= {p['chave'] for p in cat['padrao']})
        vendas = pessoa(regras={'crm': 1})
        self.assertEqual(self.arq.obter(vendas)['sugestao'], [])               # sem Conversas: nada sugerido
        self.assertNotIn('campanhas', {p['chave'] for p in M.catalogo(pessoa(regras={'conversas': 1}))['padrao']})

    def test_cards_invalidos(self):
        ruins = [
            [{'id': 'x', 'tipo': 'html', 'titulo': 'X'}],
            [{'id': 'a b', 'tipo': 'padrao', 'chave': 'esperando'}],
            [{'id': 'x', 'tipo': 'padrao', 'chave': 'nao_existe'}],
            [self.metrica(), self.metrica()],                                  # id repetido
            [self.metrica(visual='3d')],
            [self.metrica(tamanho='gigante')],
            [self.metrica(titulo='')],
            [self.metrica(titulo='x' * 61)],
            [self.metrica(config={'fonte': 'crm_oportunidades', 'sql': 'x'})],
            [self.metrica(cid='c%d' % i) for i in range(M.MAX_CARDS + 1)],
        ]
        for cards in ruins:
            with self.subTest(cards=str(cards)[:80]), self.assertRaises(M.ErroMetrica):
                self.arq.salvar(DONO, cards)

    def test_permissao_no_layout(self):
        atendente = pessoa(regras={'conversas': 1})
        padrao = [c['id'] for c in self.arq.obter(atendente)['sugestao']]
        self.assertNotIn('cadencias', padrao)
        with self.assertRaises(M.ErroMetrica):
            self.arq.salvar(atendente, [{'id': 'cadencias', 'tipo': 'padrao', 'chave': 'cadencias'}])
        with self.assertRaises(M.ErroMetrica):
            self.arq.salvar(atendente, [self.metrica()])                       # sem acesso ao CRM
        with self.assertRaises(M.ErroMetrica):
            self.arq.salvar({'tipo': 'invalida'}, [])
        vendedor = pessoa(pid='p2', regras={'conversas': 1, 'crm': 1})
        self.arq.salvar(vendedor, [self.metrica(), self.metrica('m2', fonte='mensagens', config={'fonte': 'mensagens'})])
        # perdeu o CRM: o card some da tela, mas fica guardado e volta quando a permissão voltar
        sem_crm = pessoa(pid='p2', regras={'conversas': 1})
        self.assertEqual([c['id'] for c in self.arq.obter(sem_crm)['cards']], ['m2'])
        self.arq.salvar(sem_crm, self.arq.obter(sem_crm)['cards'])
        self.assertEqual(sorted(c['id'] for c in self.arq.obter(vendedor)['cards']), ['m1', 'm2'])


class FakeReq:
    """Handler mínimo para testar as rotas do módulo sem abrir porta."""

    def __init__(self, metodo, caminho, corpo=None, quem=None, conta=''):
        self.path = caminho
        raw = json.dumps(corpo).encode() if corpo is not None else b''
        self.headers = {'Content-Length': str(len(raw)), 'X-WhatsApp-Account-ID': conta}
        self.rfile = io.BytesIO(raw)
        self._ac_quem = quem
        self.resposta = None
        self.metodo = metodo

    def json(self, obj, code=200, extra=None):
        self.resposta = (code, obj)


class TestRotas(Base):
    def setUp(self):
        super().setUp()
        test = self

        class Handler:
            def do_GET(self):
                self.resposta = (404, 'original')

            def do_POST(self):
                self.resposta = (404, 'original')

            def portaria(self, post):
                area, n = acessos.classificar('POST' if post else 'GET', self.path.split('?')[0])
                q = self._ac_quem
                if area == acessos.LIVRE or not q or q.get('gestor'):
                    return True
                ok = area != acessos.GESTOR and any(
                    M.nivel(q, a) >= n for a in ((area,) if isinstance(area, str) else area))
                if not ok:
                    self.json({'success': False}, 403)
                return ok

        g = {'AQUI': str(self.dir), 'MSG_DB': str(self.msg), 'CONTA_ID': 'principal',
             'api_chats_cache': lambda: test.chats, 'aliases': lambda: ({}, {}), 'estado_ler_cache': lambda: {}}
        M.instalar(Handler, g)
        acessos.registrar_rotas(g['_metricas_rotas'])
        M.instalar_portaria(Handler, g)
        self.H = Handler

    def pedir(self, metodo, caminho, corpo=None, quem=None, conta=''):
        r = FakeReq(metodo, caminho, corpo, quem, conta)
        for nome in ('do_GET', 'do_POST', 'portaria'):
            setattr(r, nome, getattr(self.H, nome).__get__(r))
        (r.do_POST if metodo == 'POST' else r.do_GET)()
        return r.resposta

    def test_fluxo_http(self):
        code, j = self.pedir('GET', '/api/metricas/catalogo', quem=DONO)
        self.assertEqual(code, 200)
        self.assertIn('mensagens', {f['id'] for f in j['fontes']})
        code, j = self.pedir('POST', '/api/metricas/calcular/mensagens', {'periodo': 'tudo'}, quem=DONO)
        self.assertEqual((code, j['valor']), (200, 7))
        code, j = self.pedir('POST', '/api/metricas/calcular/mensagens', {'config': {'periodo': 'tudo', 'x': 1}}, quem=DONO)
        self.assertEqual(code, 400)
        self.assertEqual(self.pedir('GET', '/api/outra')[0], 404)
        code, j = self.pedir('POST', '/api/metricas/painel', {'acao': 'salvar', 'cards': []}, quem=DONO)
        self.assertEqual((code, j['cards']), (200, []))
        code, j = self.pedir('GET', '/api/metricas/painel', quem=DONO)
        self.assertFalse(j['padrao'])
        code, j = self.pedir('POST', '/api/metricas/painel', {'acao': 'restaurar'}, quem=DONO)
        self.assertTrue(j['padrao'])

    def test_permissao_http(self):
        atendente = pessoa(regras={'conversas': 1})
        self.assertEqual(self.pedir('POST', '/api/metricas/calcular/financeiro', {}, quem=atendente)[0], 403)
        self.assertEqual(self.pedir('POST', '/api/metricas/calcular', {'fonte': 'mensagens'}, quem=atendente)[0], 403)
        self.assertEqual(self.pedir('POST', '/api/metricas/calcular/mensagens', {}, quem=atendente)[0], 200)
        proprio = pessoa(crm_escopo='proprio', regras={'crm': 1})
        self.assertEqual(self.pedir('POST', '/api/metricas/calcular/crm_clientes', {'periodo': 'tudo'}, quem=proprio)[0], 200)
        code, j = self.pedir('POST', '/api/metricas/calcular/crm_clientes', {}, quem=proprio, conta='numero-2')
        self.assertEqual(code, 403)
        self.assertTrue(j['sem_permissao'])


if __name__ == '__main__':
    unittest.main()
