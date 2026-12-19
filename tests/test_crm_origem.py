"""[meta-integracao] Origem do contato no CRM: UTM/fbclid do webhook, banco antigo, edição parcial e anúncio da Meta (QR e API oficial).
Tudo com bancos temporários e dados fictícios."""
import ast
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime as _dt, timedelta as _td
from pathlib import Path

from tests.test_responsavel import carregar

PAINEL = Path(__file__).resolve().parents[1] / 'painel'
sys.path.insert(0, str(PAINEL))
import meta_eventos as me
import whatsapp_oficial as wo
from crm import CAMPOS, CRM, ORIGEM_ANUNCIO, ORIGEM_CAMPOS

FONTE = (PAINEL / 'server.py').read_text(encoding='utf-8-sig')
CLID = 'ARAkLkA8rmlFeiCktEJQ-QTwRiyYHAFDLMNDBH0CD3qpjd0HR4irJ6LEkR7JwFF4XvnO2E4Nx0-eM-GABDLOPaOdRMv-_zfUQ2a'
JID = '5511987654321@s.whatsapp.net'
TELEFONE = '5511987654321'
TOKEN = 'EAAT' + 'z' * 60
SEGREDO = 'f6e5d4c3b2a1f6e5d4c3b2a1f6e5d4c3'
CHAVES_ORIGEM = ('origem', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term', 'fbclid', 'ctwa_clid', 'campanha')


# ---------------------------------------------------------------- protobuf feito à mão (Message > extendedTextMessage(6) > contextInfo(17) > externalAdReply(28))
def _varint(n):
    out = b''
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def ld(num, payload):
    if isinstance(payload, str):
        payload = payload.encode()
    return _varint(num << 3 | 2) + _varint(len(payload)) + payload


def mensagem_de_anuncio(clid, titulo=''):
    """Mensagem recebida de um anúncio de clique para o WhatsApp (título = campo 1, ctwaClid = campo 13)."""
    return ld(6, ld(1, 'oi') + ld(17, ld(28, (ld(1, titulo) if titulo else b'') + ld(13, clid))))


def mensagem_comum():
    return ld(1, 'oi')


def banco_mensagens(pasta):
    """messages.db da ponte só com o que a leitura do anúncio usa."""
    caminho = str(Path(pasta) / 'messages.db')
    with sqlite3.connect(caminho) as c:
        c.execute('CREATE TABLE messages(id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, is_from_me INTEGER, raw BLOB)')
    return caminho


def inserir_mensagem(caminho, mid, chat, quando, raw, de_mim=0):
    with sqlite3.connect(caminho) as c:
        c.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?)', (mid, chat, 'x', 'oi', quando, de_mim, raw))


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.crm = CRM(os.path.join(self.pasta.name, 'crm.db'))
        with self.crm.db() as c:   # a Agenda cria esta tabela na instalação do painel; contexto_conversa lê dela
            c.execute('create table if not exists agenda_contatos(id text primary key, jid text not null, telefone text not null, '
                      'nome text not null, email text not null, empresa text not null, notas text not null, crm_id text not null)')

    def cliente(self, jid=JID, **campos):
        return self.crm.salvar(dict(entidade='clientes', nome='Cliente fictício', jid=jid, **campos))['id']

    def lido(self, cid):
        with self.crm.db() as c:
            return dict(c.execute('SELECT * FROM clientes WHERE id=?', (cid,)).fetchone())


class CamposTest(Base):
    def test_banco_antigo_ganha_as_colunas_vazias(self):
        antigo = os.path.join(self.pasta.name, 'antigo.db')
        with sqlite3.connect(antigo) as c:
            c.execute('CREATE TABLE clientes(id TEXT PRIMARY KEY, nome TEXT, telefone TEXT, email TEXT, empresa TEXT, jid TEXT, notas TEXT, '
                      'origem TEXT, responsavel TEXT, atualizado TEXT, arquivado INTEGER DEFAULT 0, criado TEXT, extras TEXT)')
            c.execute("INSERT INTO clientes(id, nome, origem, telefone) VALUES('c1','Cliente antigo','Indicação','11987654321')")
        crm = CRM(antigo)
        with crm.db() as c:
            colunas = {r[1] for r in c.execute('PRAGMA table_info(clientes)')}
            linha = dict(c.execute('SELECT * FROM clientes').fetchone())
        self.assertTrue(set(ORIGEM_CAMPOS) <= colunas)
        self.assertEqual({k: linha[k] for k in ORIGEM_CAMPOS}, {k: '' for k in ORIGEM_CAMPOS})
        self.assertEqual((linha['nome'], linha['origem']), ('Cliente antigo', 'Indicação'))
        self.assertEqual(crm.listar()['clientes'][0]['ctwa_clid'], '')

    def test_edicao_sem_os_campos_nao_apaga(self):
        cid = self.cliente(utm_source='meta', utm_medium='cpc', utm_campaign='black-friday', utm_content='video', utm_term='tenis',
                           fbclid='IwAR1fake', ctwa_clid=CLID, campanha='Promoção fictícia')
        self.crm.salvar(dict(entidade='clientes', id=cid, nome='Outro nome', telefone='11987654321'))
        self.crm.salvar(dict(entidade='clientes', id=cid, nome='Outro nome', utm_source='', fbclid=None, campanha='   '))
        linha = self.lido(cid)
        self.assertEqual({k: linha[k] for k in ORIGEM_CAMPOS},
                         dict(utm_source='meta', utm_medium='cpc', utm_campaign='black-friday', utm_content='video', utm_term='tenis',
                              fbclid='IwAR1fake', ctwa_clid=CLID, campanha='Promoção fictícia'))
        self.crm.salvar(dict(entidade='clientes', id=cid, nome='Outro nome', utm_campaign='natal', origem='Indicação'))
        linha = self.lido(cid)
        self.assertEqual((linha['utm_campaign'], linha['origem'], linha['utm_source']), ('natal', 'Indicação', 'meta'))

    def test_valores_sao_cortados_no_limite(self):
        cid = self.cliente(utm_source='a' * 500, fbclid='f' * 600, campanha='c' * 300)
        linha = self.lido(cid)
        self.assertEqual((len(linha['utm_source']), len(linha['fbclid']), len(linha['campanha'])), (200, 512, 200))

    def test_campos_vao_na_lista_e_no_contexto_da_conversa(self):
        cid = self.cliente(origem='Landing', utm_source='meta')
        self.assertTrue(set(ORIGEM_CAMPOS) <= set(CAMPOS['clientes']))
        self.assertEqual(self.crm.listar()['clientes'][0]['utm_source'], 'meta')
        self.assertEqual(self.crm.contexto_conversa([JID])['cliente']['origem'], 'Landing')


class WebhookTest(Base):
    def setUp(self):
        super().setUp()
        self.g = dict(re=re, sqlite3=sqlite3, _crm_domain=self.crm, jids_da_conversa=lambda jid: [jid], _fx_jid_valido=lambda j: True,
                      jid_conhecido=lambda j: False, ficha_jid=lambda j: j,
                      _fx_ctx=lambda jid, texto='', evento='': dict(jid=jid, texto=texto, evento=evento))
        carregar({'_fx_crm', '_fx_cliente', '_fx_gancho_ctx'}, self.g)

    def test_gancho_ctx_le_origem_e_utm_limpos(self):
        corpo = {'jid': JID, 'mensagem': 'Quero saber mais', 'origem': '  Landing \x00 Black \n Friday ', 'utm_source': 'meta',
                 'utm_campaign': 'x' * 300, 'fbclid': 'IwAR2fake', 'ctwa_clid': CLID, 'campanha': 'Promoção fictícia',
                 'utm_medium': '   ', 'utm_term': 42}
        ctx = self.g['_fx_gancho_ctx'](corpo)
        self.assertEqual(ctx['jid'], JID)
        self.assertEqual(ctx['origem'], 'Landing Black Friday')   # caracteres de controle saem, espaços viram um só; corta em 120
        self.assertEqual((ctx['utm_source'], ctx['fbclid'], ctx['ctwa_clid'], ctx['campanha']), ('meta', 'IwAR2fake', CLID, 'Promoção fictícia'))
        self.assertEqual(len(ctx['utm_campaign']), 200)
        self.assertEqual(ctx['utm_term'], '42')
        self.assertNotIn('utm_medium', ctx)
        self.assertEqual(self.g['_fx_gancho_ctx']({'jid': JID, 'mensagem': 'oi'})['evento'], 'webhook: recebido')

    def test_chaves_de_origem_sobrevivem_ao_no_esperar(self):
        arvore = ast.parse(FONTE)
        guarda = next(ast.literal_eval(n.value) for n in arvore.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == '_FX_CTX_GUARDA' for t in n.targets))
        self.assertTrue(set(CHAVES_ORIGEM) <= set(guarda))

    def test_webhook_cria_o_contato_com_a_origem(self):
        cli = self.g['_fx_cliente'](JID, criar=True, nome_='Fulana fictícia', origem='Landing',
                                    campos={'utm_source': 'meta', 'utm_medium': 'cpc', 'fbclid': 'IwAR3fake'})
        self.assertEqual((cli['nome'], cli['jid'], cli['telefone']), ('Fulana fictícia', JID, TELEFONE))
        self.assertEqual((cli['origem'], cli['utm_source'], cli['utm_medium'], cli['fbclid']), ('Landing', 'meta', 'cpc', 'IwAR3fake'))
        self.assertEqual((cli['campanha'], cli['ctwa_clid']), ('', ''))
        self.assertEqual(self.g['_fx_cliente'](JID)['id'], cli['id'])

    def test_webhook_preenche_so_o_que_esta_vazio_no_contato_existente(self):
        cid = self.cliente(origem='Indicação', utm_source='google')
        cli = self.g['_fx_cliente'](JID, origem='Landing', campos={'utm_source': 'meta', 'utm_medium': 'cpc', 'campanha': 'Nova'})
        self.assertEqual(cli['id'], cid)
        self.assertEqual((cli['origem'], cli['utm_source'], cli['utm_medium'], cli['campanha']), ('Indicação', 'google', 'cpc', 'Nova'))

    def test_webhook_sem_origem_continua_automacao(self):
        self.assertEqual(self.g['_fx_cliente'](JID, criar=True)['origem'], 'Automação')


    def test_contato_novo_de_anuncio_nasce_com_a_origem_do_anuncio(self):
        self.crm.anuncio_da_conversa = lambda jids: {'ctwa_clid': CLID, 'campanha': 'Anúncio fictício', 'quando': 0}
        cli = self.g['_fx_cliente'](JID, criar=True)   # automação: o anúncio ganha do padrão "Automação"
        self.assertEqual((cli['origem'], cli['campanha'], cli['ctwa_clid']), ('Anúncio (Meta)', 'Anúncio fictício', CLID))
        outro = '5511988880000@s.whatsapp.net'   # cadastro manual, sem origem digitada
        cid = self.crm.salvar({'entidade': 'clientes', 'acao': 'salvar', 'nome': 'Manual fictício', 'jid': outro, 'origem': ''})['id']
        with self.crm.db() as c:
            r = c.execute('SELECT origem, ctwa_clid FROM clientes WHERE id=?', (cid,)).fetchone()
        self.assertEqual((r['origem'], r['ctwa_clid']), ('Anúncio (Meta)', CLID))


class AnuncioQRTest(Base):
    def setUp(self):
        super().setUp()
        self.msg_db = banco_mensagens(self.pasta.name)
        self.crm.anuncio_da_conversa = lambda jids: me.anuncio_das_mensagens(self.abrir(), jids)

    def abrir(self):
        c = sqlite3.connect(self.msg_db)
        self.addCleanup(c.close)
        return c

    def test_titulo_e_clid_no_protobuf(self):
        self.assertEqual(me.anuncio_da_mensagem(mensagem_de_anuncio(CLID, 'Promoção de verão fictícia')), (CLID, 'Promoção de verão fictícia'))
        self.assertEqual(me.anuncio_da_mensagem(mensagem_de_anuncio(CLID)), (CLID, ''))
        self.assertEqual(me.anuncio_da_mensagem(mensagem_comum()), ('', ''))
        self.assertEqual(me.ctwa_da_mensagem(mensagem_de_anuncio(CLID, 'x')), CLID)

    def test_anuncio_das_mensagens_pega_o_mais_recente(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-18 10:00:00', mensagem_de_anuncio(CLID, 'Anúncio antigo'))
        inserir_mensagem(self.msg_db, '2', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID[:-1] + 'A', 'Anúncio novo'))
        inserir_mensagem(self.msg_db, '3', JID, '2026-12-19 12:00:00', mensagem_comum())
        with sqlite3.connect(self.msg_db) as db:
            self.assertEqual(me.anuncio_das_mensagens(db, [JID]), dict(ctwa_clid=CLID[:-1] + 'A', campanha='Anúncio novo', quando='2026-12-19 11:00:00'))
            self.assertEqual(me.ctwa_das_mensagens(db, [JID]), (CLID[:-1] + 'A', '2026-12-19 11:00:00'))
            self.assertIsNone(me.anuncio_das_mensagens(db, ['5511000000000@s.whatsapp.net']))
            self.assertEqual(me.ctwa_das_mensagens(db, []), ('', 0))

    def test_contato_novo_da_conversa_recebe_o_anuncio(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID, 'Promoção fictícia'))
        r = self.crm.criar_oportunidade_conversa(dict(cliente=dict(nome='Cliente fictício'), oportunidade=dict(titulo='Projeto fictício')), [JID])
        cli = self.crm.contexto_conversa([JID])['cliente']
        self.assertEqual(cli['id'], r['cliente_id'])
        self.assertEqual((cli['origem'], cli['campanha'], cli['ctwa_clid']), (ORIGEM_ANUNCIO, 'Promoção fictícia', CLID))

    def test_contato_existente_recebe_o_anuncio_sem_sobrescrever_origem(self):
        cid = self.cliente(origem='Indicação')   # o contato já existia quando o anúncio chegou
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID, 'Promoção fictícia'))
        self.assertTrue(self.crm.registrar_anuncio([JID], telefone=TELEFONE))
        linha = self.lido(cid)
        self.assertEqual((linha['origem'], linha['campanha'], linha['ctwa_clid']), ('Indicação', 'Promoção fictícia', CLID))
        self.assertFalse(self.crm.registrar_anuncio([JID], telefone=TELEFONE))   # nada mais a preencher
        self.assertFalse(self.crm.registrar_anuncio(['5511000000000@s.whatsapp.net'], telefone='5511000000000'))   # sem anúncio nesta conversa

    def test_contato_cadastrado_so_com_telefone(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID, 'Promoção fictícia'))
        cid = self.cliente(jid='', telefone='11987654321')
        self.assertTrue(self.crm.registrar_anuncio([JID], telefone=TELEFONE))
        self.assertEqual(self.lido(cid)['origem'], ORIGEM_ANUNCIO)

    def test_formulario_com_origem_digitada_ganha_do_anuncio(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID, 'Promoção fictícia'))
        self.crm.criar_oportunidade_conversa(dict(cliente=dict(nome='Cliente fictício', origem='Feirinha'), oportunidade=dict(titulo='Projeto')), [JID])
        cli = self.crm.contexto_conversa([JID])['cliente']
        self.assertEqual((cli['origem'], cli['campanha'], cli['ctwa_clid']), ('Feirinha', 'Promoção fictícia', CLID))


class AnuncioOficialTest(Base):
    def setUp(self):
        super().setUp()
        self.o = wo.Oficial(self.pasta.name, pedir=lambda *a, **k: {})
        self.id = self.o.salvar(dict(nome='Oficial fictício', phone_id='1234567890', waba_id='9876543210', token=TOKEN, app_secret=SEGREDO))
        self.avisos = []
        self.o.ao_chegar_anuncio = self.avisar

    def avisar(self, telefone, anuncio):
        self.avisos.append((telefone, dict(anuncio)))
        return self.crm.registrar_anuncio([telefone + '@s.whatsapp.net'], telefone=telefone, anuncio=anuncio)

    def webhook(self, headline='Black Friday fictícia', clid=CLID, quando=1796994000):
        referral = {'source_type': 'ad', 'source_id': '1', 'ctwa_clid': clid}
        if headline is not None:
            referral['headline'] = headline
        msg = {'from': TELEFONE, 'id': 'wamid.anuncio', 'timestamp': str(quando), 'type': 'text', 'text': {'body': 'Olá'}, 'referral': referral}
        corpo = json.dumps({'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '1234567890'},
                                                                                               'messages': [msg]}}]}]}).encode()
        assinatura = 'sha256=' + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()
        return self.o.receber(self.id, corpo, assinatura, agora=quando + 1)

    def test_webhook_da_meta_guarda_o_titulo_e_avisa_o_crm(self):
        cid = self.cliente(jid='', telefone='11987654321')
        self.assertEqual(self.webhook(), (200, 'ok'))
        a = self.o.anuncio_de(TELEFONE)
        self.assertEqual((a['ctwa_clid'], a['campanha'], a['waba_id']), (CLID, 'Black Friday fictícia', '9876543210'))
        linha = self.lido(cid)
        self.assertEqual((linha['origem'], linha['campanha'], linha['ctwa_clid']), (ORIGEM_ANUNCIO, 'Black Friday fictícia', CLID))
        self.assertEqual(self.avisos, [(TELEFONE, dict(ctwa_clid=CLID, campanha='Black Friday fictícia', quando=1796994001))])

    def test_sem_headline_fica_so_a_origem_e_o_clid(self):
        cid = self.cliente()
        self.assertEqual(self.webhook(headline=None), (200, 'ok'))
        linha = self.lido(cid)
        self.assertEqual((linha['origem'], linha['campanha'], linha['ctwa_clid']), (ORIGEM_ANUNCIO, '', CLID))
        self.assertEqual(self.o.anuncio_de(TELEFONE)['campanha'], '')

    def test_origem_ja_preenchida_e_preservada(self):
        cid = self.cliente(origem='Indicação')
        self.webhook(headline='  Anúncio\x08 estranho  ')
        linha = self.lido(cid)
        self.assertEqual((linha['origem'], linha['campanha'], linha['ctwa_clid']), ('Indicação', 'Anúncio estranho', CLID))

    def test_banco_antigo_da_api_oficial_ganha_a_coluna_campanha(self):
        self.webhook(headline='Primeira')
        with sqlite3.connect(self.o.arquivo) as c:
            c.execute('ALTER TABLE anuncios DROP COLUMN campanha')
        o = wo.Oficial(self.pasta.name, pedir=lambda *a, **k: {})
        with o.db() as c:
            self.assertIn('campanha', {r['name'] for r in c.execute('PRAGMA table_info(anuncios)')})
        self.assertEqual(o.anuncio_de(TELEFONE)['campanha'], '')
        self.webhook(headline='Segunda')
        self.assertEqual(o.anuncio_de(TELEFONE)['campanha'], 'Segunda')


class OficialFalso:
    def __init__(self, anuncio=None, erro=False):
        self.anuncio, self.erro, self.pedidos = anuncio, erro, []

    def anuncio_de(self, telefone):
        self.pedidos.append(telefone)
        if self.erro:
            raise sqlite3.Error('banco indisponível')
        return self.anuncio


class ResolvedorTest(unittest.TestCase):
    """_crm_anuncio_da_conversa: o mais recente entre a ponte (QR) e a API oficial."""
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.msg_db = banco_mensagens(self.pasta.name)
        self.oficial = OficialFalso()
        self.g = dict(re=re, sqlite3=sqlite3, MSG_DB=self.msg_db, ro=lambda p: sqlite3.connect(p), _mev_mod=me, _whatsapp_oficial=self.oficial,
                      _auto_ts=lambda ts: _dt.fromisoformat(str(ts)))
        self.g['jids_da_conversa'] = lambda j: [j]
        carregar({'_crm_anuncio_da_conversa'}, self.g)

    def test_sem_anuncio_nem_na_ponte_nem_na_api(self):
        self.assertIsNone(self.g['_crm_anuncio_da_conversa']([JID]))
        self.assertEqual(self.oficial.pedidos, [TELEFONE])

    def test_qr_mais_recente_vence(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-19 11:00:00', mensagem_de_anuncio(CLID, 'Pelo QR'))
        self.oficial.anuncio = dict(ctwa_clid='outro-clid-falso', campanha='Pela API', quando=int(_dt(2026, 12, 18, 12, 0, 0).timestamp()))
        a = self.g['_crm_anuncio_da_conversa']([JID])
        self.assertEqual((a['ctwa_clid'], a['campanha']), (CLID, 'Pelo QR'))

    def test_api_oficial_mais_recente_vence(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-18 11:00:00', mensagem_de_anuncio(CLID, 'Pelo QR'))
        self.oficial.anuncio = dict(ctwa_clid='outro-clid-falso', campanha='Pela API', quando=int(_dt(2026, 12, 19, 12, 0, 0).timestamp()))
        a = self.g['_crm_anuncio_da_conversa']([JID])
        self.assertEqual((a['ctwa_clid'], a['campanha']), ('outro-clid-falso', 'Pela API'))

    def test_falha_na_api_oficial_nao_impede_a_ponte(self):
        inserir_mensagem(self.msg_db, '1', JID, '2026-12-18 11:00:00', mensagem_de_anuncio(CLID, 'Pelo QR'))
        self.oficial.erro = True
        self.assertEqual(self.g['_crm_anuncio_da_conversa']([JID])['campanha'], 'Pelo QR')
        self.assertIsNone(self.g['_crm_anuncio_da_conversa']([]))


class VarrerTest(unittest.TestCase):
    """_crm_anuncio_varrer: mensagem nova de anúncio (QR) -> contato já cadastrado recebe a origem."""
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.msg_db = banco_mensagens(self.pasta.name)
        self.crm = CRM(os.path.join(self.pasta.name, 'crm.db'))
        self.crm.anuncio_da_conversa = lambda jids: me.anuncio_das_mensagens(sqlite3.connect(self.msg_db), jids)
        self.jids = {JID: [JID], '120363000000000000@g.us': ['120363000000000000@g.us']}
        self.mem = dict(cursor=None, vistos=set())
        self.g = dict(re=re, sqlite3=sqlite3, MSG_DB=self.msg_db, _crm_domain=self.crm, ro=lambda p: sqlite3.connect(p),
                      jids_da_conversa=lambda jid: self.jids.get(jid, [jid]), _dt_auto=_dt, _td_auto=_td, _crm_anuncio_mem=self.mem)
        carregar({'tipo_chat', '_fx_crm', '_crm_anuncio_varrer'}, self.g)
        self.varrer = self.g['_crm_anuncio_varrer']

    def test_mensagem_nova_preenche_o_contato_existente(self):
        cid = self.crm.salvar(dict(entidade='clientes', nome='Cliente fictício', jid=JID))['id']
        agora = (_dt.now() - _td(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
        inserir_mensagem(self.msg_db, '1', JID, agora, mensagem_de_anuncio(CLID, 'Promoção fictícia'))
        inserir_mensagem(self.msg_db, '2', '120363000000000000@g.us', agora, mensagem_de_anuncio(CLID, 'Em grupo'))
        self.assertEqual(self.varrer(), 0)   # primeira passada só marca o cursor
        self.assertEqual(self.varrer(), 1)
        with self.crm.db() as c:
            linha = dict(c.execute('SELECT * FROM clientes WHERE id=?', (cid,)).fetchone())
        self.assertEqual((linha['origem'], linha['campanha'], linha['ctwa_clid']), (ORIGEM_ANUNCIO, 'Promoção fictícia', CLID))
        self.assertEqual(self.varrer(), 0)   # já visto: não repete
        inserir_mensagem(self.msg_db, '3', JID, (_dt.now()).strftime('%Y-%m-%d %H:%M:%S'), mensagem_de_anuncio(CLID[:-1] + 'B', 'Segundo anúncio'))
        self.assertEqual(self.varrer(), 0)   # contato já tem origem, campanha e clid: nada a preencher

    def test_mensagem_antiga_nao_e_reetiquetada(self):
        cid = self.crm.salvar(dict(entidade='clientes', nome='Cliente fictício', jid=JID))['id']
        inserir_mensagem(self.msg_db, '1', JID, '2020-01-01 00:00:00', mensagem_de_anuncio(CLID, 'Muito antigo'))
        self.varrer()
        self.varrer()
        with self.crm.db() as c:
            self.assertEqual(c.execute('SELECT origem FROM clientes WHERE id=?', (cid,)).fetchone()[0], '')

    def test_sem_crm_nao_faz_nada(self):
        self.g['_crm_domain'] = None
        self.assertEqual(self.varrer(), 0)


if __name__ == '__main__':
    unittest.main()
