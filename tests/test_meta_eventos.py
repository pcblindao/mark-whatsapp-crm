import hashlib
import hmac
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import meta_eventos as me
import whatsapp_oficial as wo

TOKEN = 'EAAT' + 'y' * 60
CLID = 'ARAkLkA8rmlFeiCktEJQ-QTwRiyYHAFDLMNDBH0CD3qpjd0HR4irJ6LEkR7JwFF4XvnO2E4Nx0-eM-GABDLOPaOdRMv-_zfUQ2a'


# ---------------------------------------------------------------- protobuf feito à mão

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


def mensagem_de_anuncio(clid, campo_tipo=6, campo_ctx=17):
    """Message{extendedTextMessage(6){text(1), contextInfo(17){externalAdReply(28){title(1), ctwaClid(13)}}}}."""
    anuncio = ld(1, 'Promo') + ld(13, clid) + _varint(7 << 3) + _varint(1)
    return ld(campo_tipo, ld(1, 'Olá, vi o anúncio') + ld(campo_ctx, ld(28, anuncio)))


# ---------------------------------------------------------------- Meta falsa (nada sai da máquina)

class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class MetaFalsa:
    def __init__(self, erro=None, recebidos=1):
        self.pedidos, self.erro, self.recebidos = [], erro, recebidos

    def __call__(self, req, timeout=None):
        corpo = json.loads(req.data) if req.data else None
        self.pedidos.append({'url': req.full_url, 'metodo': req.get_method(), 'corpo': corpo,
                             'auth': req.get_header('Authorization'), 'timeout': timeout})
        if self.erro:
            codigo, dados = self.erro
            raise HTTPError(req.full_url, codigo, 'erro', {}, io.BytesIO(json.dumps(dados).encode()))
        u = req.full_url
        if u.endswith('/events'):
            return Resposta(json.dumps({'events_received': self.recebidos, 'fbtrace_id': 'x'}).encode())
        if '/me/adaccounts' in u:
            return Resposta(json.dumps({'data': [{'id': 'act_123456', 'name': 'Conta Exemplo'}]}).encode())
        if '/act_123456/adspixels' in u:
            return Resposta(json.dumps({'data': [{'id': '555666777', 'name': 'Pixel Exemplo'}]}).encode())
        return Resposta(b'{"data": []}')


class MarketingFalso:
    def __init__(self, token=TOKEN):
        self.token = token

    def conexoes(self):
        return [{'id': 'c1', 'plataforma': 'meta', 'status': 'ok', 'nome': 'Meta Exemplo', 'testado': 1}] if self.token else []

    def credenciais(self, id_):
        return 'meta', {'token': self.token}


# ---------------------------------------------------------------- funções puras

class TestTelefoneEHash(unittest.TestCase):
    def test_normaliza(self):
        self.assertEqual(me.normalizar_telefone('+55 (11) 98765-4321'), '5511987654321')
        self.assertEqual(me.normalizar_telefone('11 98765-4321'), '5511987654321')     # sem código do país: Brasil
        self.assertEqual(me.normalizar_telefone('0044 20 7946 0000'), '442079460000')
        self.assertEqual(me.normalizar_telefone('123'), '')
        self.assertEqual(me.normalizar_telefone(None), '')

    def test_variantes_do_nono_digito(self):
        self.assertEqual(me.variantes_telefone('551187654321'), ['551187654321', '5511987654321'])
        self.assertEqual(me.variantes_telefone('5511987654321'), ['5511987654321', '551187654321'])
        self.assertEqual(me.variantes_telefone('551132654321'), ['551132654321'])      # fixo: sem variante
        self.assertEqual(me.variantes_telefone('14155550100'), ['14155550100'])

    def test_sha256(self):
        self.assertEqual(me.sha256('5511987654321'), hashlib.sha256(b'5511987654321').hexdigest())
        self.assertEqual(len(me.sha256('x')), 64)


class TestEvento(unittest.TestCase):
    def test_mapeamento(self):
        self.assertEqual(len(me.EVENTOS), 14)
        self.assertEqual(me.NOMES['Purchase'], 'Compra realizada')
        self.assertEqual(me.NOMES['QualifiedLead'], 'Lead qualificado')
        self.assertEqual(me.NOMES['ReviewProvided'], 'Comentário de avaliação recebido')
        self.assertEqual(me.EVENTO_PADRAO, 'QualifiedLead')
        self.assertEqual(me.COM_VALOR, {'Purchase', 'InitiateCheckout', 'AddToCart', 'OrderCreated'})
        with self.assertRaises(ValueError):
            me.validar_evento('Lead')

    def test_payload_com_ctwa(self):
        e = me.montar_evento('QualifiedLead', '5511987654321', CLID, waba_id='9876543210', agora=1700000000, event_id='e1')
        self.assertEqual(e['event_name'], 'QualifiedLead')
        self.assertEqual(e['event_time'], 1700000000)
        self.assertEqual(e['action_source'], 'business_messaging')
        self.assertEqual(e['messaging_channel'], 'whatsapp')
        self.assertEqual(e['user_data']['ctwa_clid'], CLID)
        self.assertEqual(e['user_data']['whatsapp_business_account_id'], '9876543210')
        self.assertEqual(e['user_data']['ph'][0], hashlib.sha256(b'5511987654321').hexdigest())
        self.assertNotIn('custom_data', e)
        self.assertNotIn('5511987654321', json.dumps(e))       # telefone só em hash

    def test_payload_sem_ctwa(self):
        e = me.montar_evento('LeadSubmitted', '551187654321')
        self.assertNotIn('ctwa_clid', e['user_data'])
        self.assertNotIn('whatsapp_business_account_id', e['user_data'])
        self.assertEqual(e['user_data']['ph'], [me.sha256('551187654321'), me.sha256('5511987654321')])
        with self.assertRaises(ValueError):
            me.montar_evento('LeadSubmitted', '', '')

    def test_valor_so_nos_eventos_permitidos(self):
        e = me.montar_evento('Purchase', '5511987654321', valor='1.234,56', moeda='brl')
        self.assertEqual(e['custom_data'], {'value': 1234.56, 'currency': 'BRL'})
        self.assertEqual(me.montar_evento('AddToCart', '5511987654321', valor=10)['custom_data']['value'], 10.0)
        self.assertNotIn('custom_data', me.montar_evento('AddToCart', '5511987654321'))       # opcional
        self.assertNotIn('custom_data', me.montar_evento('QualifiedLead', '5511987654321', valor=99))
        self.assertNotIn('custom_data', me.montar_evento('OrderShipped', '5511987654321', valor=99))
        for ruim in ('', None, '0', 'abc', -5):
            with self.assertRaises(ValueError):
                me.montar_evento('Purchase', '5511987654321', valor=ruim)
        with self.assertRaises(ValueError):
            me.montar_evento('OrderCreated', '5511987654321', valor=5, moeda='REAIS')

    def test_dataset(self):
        self.assertEqual(me.validar_dataset(' 555 666 777 '), '555666777')
        for ruim in ('', 'abc', '12', 'act_123456'):
            with self.assertRaises(ValueError):
                me.validar_dataset(ruim)


class TestCtwaDaPonte(unittest.TestCase):
    def test_le_ctwa_do_protobuf(self):
        self.assertEqual(me.ctwa_da_mensagem(mensagem_de_anuncio(CLID)), CLID)
        self.assertEqual(me.ctwa_da_mensagem(mensagem_de_anuncio(CLID, campo_tipo=3, campo_ctx=17)), CLID)   # imagem
        self.assertEqual(me.ctwa_da_mensagem(ld(1, 'só texto')), '')
        self.assertEqual(me.ctwa_da_mensagem(b''), '')
        self.assertEqual(me.ctwa_da_mensagem(b'\xe2\x01\xff\xff\xff'), '')          # lixo não quebra
        self.assertEqual(me.ctwa_da_mensagem(mensagem_de_anuncio('a b<c>')), '')   # valor estranho é ignorado

    def test_procura_no_banco_de_mensagens(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE messages(id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp INTEGER, '
                   'is_from_me INTEGER, raw BLOB)')
        db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?,?)', [
            ('1', '5511987654321@s.whatsapp.net', 'x', 'oi', 100, 0, mensagem_de_anuncio('A' * 20)),
            ('2', '5511987654321@s.whatsapp.net', 'x', 'oi', 200, 0, mensagem_de_anuncio(CLID)),
            ('3', '5511987654321@s.whatsapp.net', 'eu', 'oi', 300, 1, mensagem_de_anuncio('B' * 20)),  # enviada por nós
            ('4', '5511987654321@s.whatsapp.net', 'x', 'oi', 400, 0, None)])
        self.assertEqual(me.ctwa_das_mensagens(db, ['5511987654321@s.whatsapp.net']), (CLID, 200))
        self.assertEqual(me.ctwa_das_mensagens(db, ['5500000000000@s.whatsapp.net']), ('', 0))


class TestEnvioMeta(unittest.TestCase):
    def test_envio_com_http_falso(self):
        falsa = MetaFalsa()
        item = me.montar_evento('Purchase', '5511987654321', CLID, valor=150)
        with mock.patch.object(me, 'urlopen', falsa):
            self.assertEqual(me.enviar_evento('555666777', TOKEN, item), 1)
        p = falsa.pedidos[0]
        self.assertEqual(p['metodo'], 'POST')
        self.assertRegex(p['url'], r'^https://graph\.facebook\.com/v[0-9.]+/555666777/events$')
        self.assertEqual(p['auth'], 'Bearer ' + TOKEN)
        self.assertNotIn(TOKEN, p['url'])
        self.assertEqual(p['corpo'], {'data': [item]})
        self.assertEqual(p['timeout'], me.TIMEOUT)

    def test_erros_da_meta_explicados(self):
        casos = [((400, {'error': {'code': 190, 'message': 'Session expired'}}), 'Marketing > Conexões'),
                 ((403, {'error': {'code': 200, 'message': 'Permissions error'}}), 'ads_management'),
                 ((400, {'error': {'code': 100, 'error_subcode': 33, 'message': 'Object does not exist'}}), 'ID do conjunto'),
                 ((400, {'error': {'code': 100, 'message': 'Invalid parameter', 'error_user_msg': 'ctwa_clid inválido'}}),
                  'ctwa_clid inválido')]
        for erro, trecho in casos:
            with mock.patch.object(me, 'urlopen', MetaFalsa(erro=erro)):
                with self.assertRaises(me.ErroMeta) as cm:
                    me.enviar_evento('555666777', TOKEN, me.montar_evento('QualifiedLead', '5511987654321'))
            self.assertIn(trecho, str(cm.exception))
            self.assertNotIn(TOKEN, str(cm.exception))

    def test_sem_confirmacao(self):
        with mock.patch.object(me, 'urlopen', MetaFalsa(recebidos=0)):
            with self.assertRaises(me.ErroMeta):
                me.enviar_evento('555666777', TOKEN, me.montar_evento('QualifiedLead', '5511987654321'))

    def test_lista_datasets(self):
        with mock.patch.object(me, 'urlopen', MetaFalsa()):
            self.assertEqual(me.listar_datasets(TOKEN), [{'id': '555666777', 'nome': 'Pixel Exemplo'}])


# ---------------------------------------------------------------- rotas do painel (sem rede)

class Cabecalhos(dict):
    def get(self, k, padrao=None):
        for kk, v in self.items():
            if kk.lower() == k.lower():
                return v
        return padrao


class Base:
    def do_GET(self):
        self.resposta = ('base', 404, None)

    def do_POST(self):
        self.resposta = ('base', 404, None)

    def portaria(self, post):
        self.remoto = True
        self._ac_quem = {'tipo': 'dono'}
        return True

    def json(self, obj, code=200, extra=None):
        self.resposta = ('json', code, obj)


class TestRotas(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        p = Path(self.pasta.name)
        self.msg_db = str(p / 'messages.db')
        with closing(sqlite3.connect(self.msg_db)) as c, c:
            c.execute('CREATE TABLE messages(id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp INTEGER, '
                      'is_from_me INTEGER, raw BLOB)')
            c.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,?)',
                      ('1', '123456789012345@lid', 'x', 'oi', 100, 0, mensagem_de_anuncio(CLID)))
        self.marketing = MarketingFalso()
        self.registros = []

        class H(Base):
            pass
        self.H = H
        self.g = {'AQUI': self.pasta.name, 'CONTA_ID': 'principal', 'PAINEL_ACCOUNT_BACKENDS': {},
                  '_marketing_relatorios': self.marketing, 'MSG_DB': self.msg_db,
                  'ro': lambda caminho: sqlite3.connect(caminho),
                  'carregar_nomes': lambda: ({}, {'123456789012345': '5511987654321'}),
                  '_pa_autorizado': lambda req: True, 'ip_local': lambda ip: ip == '127.0.0.1',
                  'registrar': lambda *a, **k: self.registros.append((a, k))}
        self.reg = me.instalar(H, self.g)

    def tearDown(self):
        self.pasta.cleanup()

    def pedir(self, metodo, caminho, corpo=None):
        h = self.H()
        h.path = caminho
        dados = json.dumps(corpo).encode() if corpo is not None else b''
        h.headers = Cabecalhos({'Content-Length': str(len(dados))})
        h.rfile = io.BytesIO(dados)
        h.client_address = ('203.0.113.9', 5000)
        (h.do_POST if metodo == 'POST' else h.do_GET)()
        return h.resposta

    def test_sem_conexao_meta(self):
        self.marketing.token = ''
        _, cod, d = self.pedir('GET', '/api/meta-eventos/status')
        self.assertEqual((cod, d['conectado']), (200, False))
        _, cod, d = self.pedir('POST', '/api/meta-eventos/enviar',
                               {'chat': '123456789012345@lid', 'evento': 'QualifiedLead', 'dataset': '555666777'})
        self.assertEqual(cod, 400)
        self.assertIn('Não há conexão com a Meta', d['erro'])

    def test_status_e_envio_completo(self):
        falsa = MetaFalsa()
        with mock.patch.object(me, 'urlopen', falsa):
            _, cod, d = self.pedir('GET', '/api/meta-eventos/status?chat=123456789012345%40lid')
            self.assertEqual(cod, 200)
            self.assertTrue(d['conectado'] and d['ctwa_clid_encontrado'] and d['telefone_ok'])
            self.assertEqual(d['datasets'], [{'id': '555666777', 'nome': 'Pixel Exemplo'}])
            self.assertNotIn(TOKEN, json.dumps(d))
            self.assertNotIn(CLID, json.dumps(d))
            _, cod, d = self.pedir('POST', '/api/meta-eventos/enviar', {'chat': '123456789012345@lid', 'evento': 'Purchase',
                                                                         'valor': '99,90', 'moeda': 'BRL', 'dataset': '555666777'})
        self.assertEqual(cod, 200, d)
        self.assertTrue(d['com_ctwa'])
        self.assertEqual(d['ultimo']['evento'], 'Purchase')
        enviado = falsa.pedidos[-1]['corpo']['data'][0]
        self.assertEqual(enviado['user_data']['ctwa_clid'], CLID)
        self.assertEqual(enviado['user_data']['ph'][0], me.sha256('5511987654321'))
        self.assertEqual(enviado['custom_data'], {'value': 99.9, 'currency': 'BRL'})
        self.assertEqual(self.reg.config('ultimo_dataset'), '555666777')
        self.assertNotIn(TOKEN.encode(), (Path(self.pasta.name) / 'meta_eventos.db').read_bytes())
        # clique duplo logo em seguida é barrado
        _, cod, d = self.pedir('POST', '/api/meta-eventos/enviar',
                               {'chat': '123456789012345@lid', 'evento': 'Purchase', 'valor': 1, 'dataset': '555666777'})
        self.assertEqual(cod, 400)

    def test_erro_da_meta_volta_claro(self):
        with mock.patch.object(me, 'urlopen', MetaFalsa(erro=(400, {'error': {'code': 190, 'message': 'expired'}}))):
            _, cod, d = self.pedir('POST', '/api/meta-eventos/enviar',
                                   {'chat': '5511987654321@s.whatsapp.net', 'evento': 'QualifiedLead', 'dataset': '555666777'})
        self.assertEqual(cod, 502)
        self.assertIn('Marketing > Conexões', d['erro'])
        self.assertIsNone(self.reg.ultimo('principal', '5511987654321@s.whatsapp.net'))

    def test_grupo_e_rota_interna(self):
        _, cod, d = self.pedir('POST', '/api/meta-eventos/enviar',
                               {'chat': '120363000000000000@g.us', 'evento': 'QualifiedLead', 'dataset': '555666777'})
        self.assertEqual(cod, 400)
        _, cod, _ = self.pedir('GET', '/api/meta-eventos/contato?chat=5511987654321%40s.whatsapp.net')
        self.assertEqual(cod, 404)                         # só a própria máquina pode ler
        self.assertEqual(self.pedir('GET', '/api/outra')[0], 'base')


class TestReferralApiOficial(unittest.TestCase):
    def test_guarda_ctwa_do_webhook(self):
        segredo = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'
        with tempfile.TemporaryDirectory() as pasta:
            o = wo.Oficial(pasta, pedir=lambda *a, **k: {})
            id_ = o.salvar({'nome': 'Oficial', 'phone_id': '1234567890', 'waba_id': '9876543210',
                            'token': TOKEN, 'app_secret': segredo})
            msg = {'from': '5511987654321', 'id': 'wamid.1', 'timestamp': '1700000000', 'type': 'text',
                   'text': {'body': 'Olá'}, 'referral': {'source_type': 'ad', 'source_id': '1', 'ctwa_clid': CLID}}
            corpo = json.dumps({'entry': [{'changes': [{'field': 'messages', 'value': {
                'metadata': {'phone_number_id': '1234567890'},
                'contacts': [{'wa_id': '5511987654321', 'profile': {'name': 'Cliente Exemplo'}}],
                'messages': [msg]}}]}]}).encode()
            assinatura = 'sha256=' + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
            self.assertEqual(o.receber(id_, corpo, assinatura, agora=1700000001), (200, 'ok'))
            a = o.anuncio_de('5511987654321')
            self.assertEqual((a['ctwa_clid'], a['waba_id']), (CLID, '9876543210'))
            self.assertIsNone(o.anuncio_de('5500000000000'))
            self.assertEqual(o.waba_unica(), '9876543210')
            o.excluir(id_)
            self.assertIsNone(o.anuncio_de('5511987654321'))
            self.assertEqual(o.waba_unica(), '')


if __name__ == '__main__':
    unittest.main()
