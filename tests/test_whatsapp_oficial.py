import hashlib
import hmac
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import whatsapp_oficial as wo

TOKEN = 'EAAG' + 'x' * 60
SEGREDO = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'


class MetaFalsa:
    def __init__(self, falhar=None):
        self.pedidos = []
        self.falhar = falhar

    def __call__(self, url, token, metodo='GET', corpo=None, timeout=20):
        self.pedidos.append((metodo, url, token))
        if self.falhar:
            raise wo.ErroMeta(self.falhar)
        if '/message_templates' in url:
            return {'data': [{'name': 'a', 'status': 'APPROVED'}, {'name': 'b', 'status': 'PENDING'}]}
        if '/subscribed_apps' in url:
            return {'success': True} if metodo == 'POST' else {'data': []}
        return {'display_phone_number': '+55 11 90000-0000', 'verified_name': 'Empresa Teste', 'quality_rating': 'GREEN'}


def assinar(corpo):
    return 'sha256=' + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()


class TestWhatsappOficial(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.meta = MetaFalsa()
        self.o = wo.Oficial(self.pasta.name, pedir=self.meta)
        self.id = self.o.salvar({'nome': 'Oficial', 'phone_id': '1234567890', 'waba_id': '9876543210',
                                 'token': TOKEN, 'app_secret': SEGREDO})

    def tearDown(self):
        self.pasta.cleanup()

    def test_salva_criptografado_e_mostra_so_o_final(self):
        bruto = (Path(self.pasta.name) / 'whatsapp_oficial.db').read_bytes()
        self.assertNotIn(TOKEN.encode(), bruto)
        self.assertNotIn(SEGREDO.encode(), bruto)
        n = self.o.lista()[0]
        self.assertEqual(n['publico'], {'token': '••••' + TOKEN[-4:], 'app_secret': '••••' + SEGREDO[-4:]})
        self.assertNotIn(TOKEN, json.dumps(n))
        # editar com token em branco mantém o atual
        self.o.salvar({'id': self.id, 'nome': 'Novo nome', 'phone_id': '1234567890', 'waba_id': '9876543210'})
        self.assertEqual(self.o.credenciais(self.id)[1]['token'], TOKEN)
        self.assertEqual(self.o.lista()[0]['nome'], 'Novo nome')

    def test_validacao(self):
        casos = [{'nome': '', 'phone_id': '123456'}, {'nome': 'x', 'phone_id': 'abc'},
                 {'nome': 'x', 'phone_id': '1234567', 'token': TOKEN},                       # sem chave secreta
                 {'nome': 'x', 'phone_id': '1234567890', 'token': TOKEN, 'app_secret': SEGREDO}]  # repetido
        for c in casos:
            with self.assertRaises(ValueError):
                self.o.salvar(c)

    def test_testar_e_assinar(self):
        self.assertEqual(self.o.testar(self.id), ('ok', ''))
        i = self.o.lista()[0]['info']
        self.assertEqual((i['numero'], i['modelos'], i['modelos_aprovados'], i['recebimento']), ('+55 11 90000-0000', 2, 1, False))
        self.o.assinar(self.id)
        self.assertTrue(self.o.lista()[0]['info']['recebimento'])
        self.assertEqual(self.meta.pedidos[-1][0], 'POST')
        self.assertTrue(all(p[2] == TOKEN for p in self.meta.pedidos))
        self.o.pedir = MetaFalsa(falhar='A Meta recusou o token.')
        self.assertEqual(self.o.testar(self.id), ('erro', 'A Meta recusou o token.'))

    def test_verificacao_do_webhook(self):
        cod = self.o.lista()[0]['verificacao']
        ok = {'hub.mode': ['subscribe'], 'hub.verify_token': [cod], 'hub.challenge': ['12345']}
        self.assertEqual(self.o.verificar(self.id, ok), (200, '12345'))
        self.assertTrue(self.o.lista()[0]['verificado'])
        self.assertEqual(self.o.verificar(self.id, dict(ok, **{'hub.verify_token': ['errado']}))[0], 403)
        self.assertEqual(self.o.verificar('f' * 32, ok)[0], 404)

    def test_recebe_so_com_assinatura_e_guarda_mensagens(self):
        aviso = {'entry': [{'changes': [{'field': 'messages', 'value': {
            'metadata': {'phone_number_id': '1234567890'},
            'contacts': [{'wa_id': '5511911112222', 'profile': {'name': 'Cliente'}}],
            'messages': [{'from': '5511911112222', 'id': 'wamid.1', 'timestamp': '1765000000', 'type': 'text', 'text': {'body': 'Oi'}}],
            'statuses': [{'id': 'wamid.2', 'status': 'delivered', 'recipient_id': '5511933334444', 'timestamp': '1765000100'}]}},
            {'field': 'messages', 'value': {'metadata': {'phone_number_id': '999999'},
                                            'messages': [{'from': '1', 'id': 'x', 'type': 'text', 'text': {'body': 'outro'}}]}}]}]}
        corpo = json.dumps(aviso).encode()
        self.assertEqual(self.o.receber(self.id, corpo, None)[0], 401)
        self.assertEqual(self.o.receber(self.id, corpo, 'sha256=' + '0' * 64)[0], 401)
        self.assertEqual(self.o.receber(self.id, corpo, assinar(corpo)), (200, 'ok'))
        self.assertEqual(self.o.receber(self.id, corpo, assinar(corpo))[0], 200)   # repetido não duplica
        n = self.o.lista()[0]
        self.assertEqual(n['mensagens'], 1)
        self.assertEqual(len(n['eventos']), 2)
        msg = next(e for e in n['eventos'] if e['tipo'] == 'mensagem')
        self.assertEqual((msg['de'], msg['nome'], msg['texto']), ('5511911112222', 'Cliente', 'Oi'))
        st = next(e for e in n['eventos'] if e['tipo'] == 'status')
        self.assertEqual(st['situacao'], 'entregue')

    def test_excluir_apaga_tudo(self):
        corpo = b'{"entry": []}'
        self.o.receber(self.id, corpo, assinar(corpo))
        self.o.excluir(self.id)
        self.assertEqual(self.o.lista(), [])
        self.assertEqual(self.o.receber(self.id, corpo, assinar(corpo))[0], 404)


if __name__ == '__main__':
    unittest.main()
