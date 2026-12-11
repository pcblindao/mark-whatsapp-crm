import hashlib
import hmac
import io
import json
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import whatsapp_oficial as wo
import acessos

TOKEN = 'EAAG' + 'x' * 60
SEGREDO = 'a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6'
TELEFONE = '5511911112222'
AGORA = 1796994000
ORIGEM = 'https://crm.example.invalid'


class MetaFalsa:
    def __init__(self, falhar=None):
        self.pedidos = []
        self.corpos = []
        self.falhar = falhar

    def __call__(self, url, token, metodo='GET', corpo=None, timeout=20):
        self.pedidos.append((metodo, url, token))
        self.corpos.append(corpo)
        if self.falhar:
            raise wo.ErroMeta(self.falhar)
        if '/message_templates' in url:
            consulta = parse_qs(urlsplit(url).query)
            if consulta.get('fields') == ['name,status']:
                return {'data': [{'name': 'a', 'status': 'APPROVED'}, {'name': 'b', 'status': 'PENDING'}]}
            if consulta.get('after'):
                return {'data': [{'name': 'aviso', 'language': 'en_US', 'status': 'APPROVED',
                                  'components': [{'type': 'BODY', 'text': 'Hello'}]}]}
            return {'data': [
                {'name': 'aviso', 'language': 'pt_BR', 'status': 'APPROVED', 'components': [
                    {'type': 'HEADER', 'format': 'TEXT', 'text': 'Pedido {{1}}'},
                    {'type': 'BODY', 'text': 'Olá, {{cliente}}!'},
                    {'type': 'BUTTONS', 'buttons': [{'type': 'URL', 'text': 'Ver pedido',
                                                    'url': 'https://example.invalid/pedido/{{1}}'}]}]},
                {'name': 'com_anexo', 'language': 'pt_BR', 'status': 'APPROVED', 'components': [
                    {'type': 'HEADER', 'format': 'IMAGE'}]},
                {'name': 'rascunho', 'language': 'pt_BR', 'status': 'PENDING'}],
                'paging': {'cursors': {'after': 'segunda'}, 'next': 'https://example.invalid/ignorado'}}
        if '/subscribed_apps' in url:
            return {'success': True} if metodo == 'POST' else {'data': []}
        if url.endswith('/messages'):
            return {'messages': [{'id': 'wamid.envio.' + str(len(self.corpos))}]}
        if metodo == 'POST':
            return {'success': True}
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

    def aviso(self, mensagem=None, status=None, phone='1234567890', destino=None, quando=AGORA):
        evento = {'metadata': {'phone_number_id': phone},
                  'contacts': [{'wa_id': TELEFONE, 'profile': {'name': 'Contato de teste'}}]}
        if mensagem:
            evento['messages'] = [{'from': TELEFONE, 'timestamp': str(quando), 'id': 'wamid.entrada', **mensagem}]
        if status:
            evento['statuses'] = status
        corpo = json.dumps({'entry': [{'id': '9876543210', 'changes': [{'field': 'messages', 'value': evento}]}]}).encode()
        return self.o.receber(destino or self.id, corpo, assinar(corpo), agora=AGORA)

    def entrada(self, quando=AGORA):
        self.assertEqual(self.aviso({'type': 'text', 'text': {'body': 'Olá, preciso de ajuda.'}}, quando=quando), (200, 'ok'))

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
        endereco = self.o.assinar(self.id, ORIGEM)
        self.assertEqual(self.o.lista()[0]['gancho_conta'], endereco)
        self.assertEqual(self.meta.corpos[-1]['override_callback_uri'], endereco)
        self.assertTrue(self.meta.corpos[-1]['verify_token'])
        self.assertEqual(self.meta.pedidos[-1][0], 'POST')
        self.assertTrue(all(p[2] == TOKEN for p in self.meta.pedidos))
        self.o.pedir = MetaFalsa(falhar='A Meta recusou o token.')
        self.assertEqual(self.o.testar(self.id), ('erro', 'A Meta recusou o token.'))

    def test_gancho_da_conta_e_do_numero_sem_alterar_endereco_padrao(self):
        outro = self.o.salvar({'nome': 'Segundo oficial', 'phone_id': '1234567891', 'waba_id': '9876543210',
                              'token': TOKEN, 'app_secret': SEGREDO})
        conta = self.o.assinar(self.id, ORIGEM, 'conta')
        cod_conta = self.meta.corpos[-1]['verify_token']
        gancho_conta = conta.rsplit('/', 1)[-1]
        self.assertEqual(self.o.verificar(gancho_conta, {'hub.mode': ['subscribe'],
                         'hub.verify_token': [cod_conta], 'hub.challenge': ['12345']}), (200, '12345'))
        self.assertEqual(self.o.assinar(outro, ORIGEM, 'conta'), conta)
        self.assertEqual(self.aviso({'type': 'text', 'text': {'body': 'Recebida no segundo'}},
                                    phone='1234567891', destino=gancho_conta), (200, 'ok'))
        self.assertEqual([x['numero_id'] for x in self.o.conversas(None)], [outro])
        numero = self.o.assinar(self.id, ORIGEM, 'numero')
        self.assertTrue(self.meta.pedidos[-1][1].endswith('/1234567890'))
        self.assertEqual(self.meta.corpos[-1], {'webhook_configuration': {
            'override_callback_uri': numero, 'verify_token': self.o.lista()[0]['verificacao']}})
        self.assertEqual(self.o.lista()[0]['gancho_conta'], conta)
        self.assertEqual(self.o.lista()[0]['gancho_numero'], numero)
        self.assertTrue(all(c and 'override_callback_uri' in (c.get('webhook_configuration') or c) for c in self.meta.corpos))

    def test_conversas_filtram_numero_e_reaproveitam_historico_antigo(self):
        with self.o.db() as db:
            for campo in ('phone_id', 'midia', 'midia_id', 'arquivo'):
                if campo == 'phone_id':
                    db.execute('DROP INDEX ev_conversa')
                db.execute('ALTER TABLE eventos DROP COLUMN ' + campo)
            db.execute("INSERT INTO eventos(numero_id,tipo,de,nome,texto,wamid,quando,recebido) "
                       "VALUES (?,'mensagem',?,'Contato antigo','Oi antigo','wamid.antigo',?,?)",
                       (self.id, TELEFONE, AGORA - 60, AGORA - 55))
        self.o = wo.Oficial(self.pasta.name, pedir=self.meta)
        self.assertEqual(self.o.conversas(['principal']), [])
        chat, = self.o.conversas([self.id])
        self.assertEqual((chat['numero_id'], chat['telefone'], chat['nome'], chat['previa']),
                         (self.id, TELEFONE, 'Contato antigo', 'Oi antigo'))
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['prazo'], AGORA - 60 + wo.JANELA)
        self.o.salvar({'id': self.id, 'nome': 'Novo número', 'phone_id': '1234567891', 'waba_id': '9876543210'})
        self.assertEqual(self.o.conversas(None), [])

    def test_envio_texto_e_atualizacoes_de_status(self):
        self.entrada()
        with patch.object(wo.time, 'time', return_value=AGORA + 10):
            self.o.enviar(self.id, TELEFONE, {'tipo': 'text', 'texto': 'Olá!\nAqui vai a resposta.'})
        self.assertEqual(self.meta.pedidos[-1][0], 'POST')
        self.assertTrue(self.meta.pedidos[-1][1].endswith('/1234567890/messages'))
        corpo = dict(self.meta.corpos[-1])
        self.assertRegex(corpo.pop('biz_opaque_callback_data'), '^mark:[a-f0-9]{32}$')
        self.assertEqual(corpo, {'messaging_product': 'whatsapp', 'recipient_type': 'individual',
                         'to': TELEFONE, 'type': 'text', 'text': {'body': 'Olá!\nAqui vai a resposta.'}})
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]['status'], 'enviada')
        for status in ('read', 'delivered', 'sent'):
            self.aviso(status=[{'id': 'wamid.envio.1', 'status': status, 'recipient_id': TELEFONE}])
        msgs = self.o.mensagens(self.id, TELEFONE)['mensagens']
        self.assertEqual([x['status'] for x in msgs], ['', 'lida'])
        self.assertEqual(self.o.mensagens(self.id, TELEFONE, limite=1, antes=msgs[-1]['id'])['mensagens'], msgs[:1])
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['prazo'], AGORA + wo.JANELA)

    def test_timeout_guarda_envio_e_aviso_reconcilia_apos_reiniciar(self):
        self.entrada()
        dados = {'tipo': 'text', 'texto': 'Pedido de exemplo', 'solicitacao': 'abc1' * 8}
        self.o.pedir = wo.pedir_meta
        with patch.object(wo.time, 'time', return_value=AGORA + 10), patch.object(wo, 'urlopen', side_effect=TimeoutError) as abrir:
            self.assertEqual(self.o.enviar(self.id, TELEFONE, dados), {'status': 'a confirmar'})
        ref = json.loads(abrir.call_args.args[0].data)['biz_opaque_callback_data']
        pendente = self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]
        self.assertEqual(pendente['status'], 'a confirmar')
        self.o = wo.Oficial(self.pasta.name, pedir=self.meta)
        self.assertEqual(self.o.enviar(self.id, TELEFONE, dados), {'status': 'a confirmar'})
        self.assertEqual(self.meta.pedidos, [])
        aviso = {'id': 'wamid.retomado', 'status': 'delivered', 'recipient_id': TELEFONE, 'biz_opaque_callback_data': ref}
        self.aviso(status=[{**aviso, 'recipient_id': '5511999990000'}])
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]['status'], 'a confirmar')
        self.aviso(status=[aviso], phone='1234567891')
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]['status'], 'a confirmar')
        for status in ('delivered', 'read', 'sent'):
            self.aviso(status=[{**aviso, 'status': status}])
        self.aviso(status=[aviso])
        msgs = self.o.mensagens(self.id, TELEFONE)['mensagens']
        self.assertEqual(len(msgs), 2)
        self.assertEqual((msgs[-1]['id'], msgs[-1]['status']), (pendente['id'], 'lida'))

    def test_aviso_antes_da_resposta_do_post_preserva_estado(self):
        self.entrada()

        def meta(*_, corpo, **__):
            self.aviso(status=[{'id': 'wamid.rapido', 'recipient_id': TELEFONE, 'status': 'failed',
                                'biz_opaque_callback_data': corpo['biz_opaque_callback_data']}])
            return {'messages': [{'id': 'wamid.rapido'}]}

        self.o.pedir = meta
        with patch.object(wo.time, 'time', return_value=AGORA + 10):
            self.assertEqual(self.o.enviar(self.id, TELEFONE, {'tipo': 'text', 'texto': 'Teste'}), {'status': 'falhou'})
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]['status'], 'falhou')

    def test_texto_bloqueado_no_fim_da_janela(self):
        self.entrada(AGORA - wo.JANELA)
        with patch.object(wo.time, 'time', return_value=AGORA):
            with self.assertRaisesRegex(wo.JanelaEncerrada, '24 horas.*modelo'):
                self.o.enviar(self.id, TELEFONE, {'tipo': 'text', 'texto': 'Não enviar'})
        self.assertEqual(self.meta.pedidos, [])

    def test_envia_modelo_aprovado_fora_da_janela(self):
        self.entrada(AGORA - wo.JANELA - 1)
        modelos = self.o.modelos(self.id)
        self.assertEqual([(m['idioma'], m['disponivel']) for m in modelos],
                         [('en_US', True), ('pt_BR', True), ('pt_BR', False)])
        modelo = {'tipo': 'template', 'nome': 'aviso', 'idioma': 'pt_BR', 'valores': ['123', 'Pessoa fictícia', 'r123']}
        with self.assertRaisesRegex(ValueError, 'campos'):
            self.o.enviar(self.id, TELEFONE, {**modelo, 'valores': ['123']})
        self.o.enviar(self.id, TELEFONE, modelo)
        self.assertEqual(self.meta.corpos[-1]['template'], {
            'name': 'aviso', 'language': {'code': 'pt_BR'}, 'components': [
                {'type': 'header', 'parameters': [{'type': 'text', 'text': '123'}]},
                {'type': 'body', 'parameters': [{'type': 'text', 'text': 'Pessoa fictícia', 'parameter_name': 'cliente'}]},
                {'type': 'button', 'sub_type': 'url', 'index': '0', 'parameters': [{'type': 'text', 'text': 'r123'}]}]})
        self.assertEqual(self.o.mensagens(self.id, TELEFONE)['mensagens'][-1]['texto'], 'Pedido 123\nOlá, Pessoa fictícia!')

    def test_erro_meta_em_portugues_sem_ecoar_segredos(self):
        self.entrada()
        corpo = json.dumps({'error': {'code': 131026, 'message': TOKEN + SEGREDO}}).encode()
        falha = HTTPError('https://graph.facebook.com/', 400, 'Bad Request', None, io.BytesIO(corpo))
        self.o.pedir = wo.pedir_meta
        with patch.object(wo.time, 'time', return_value=AGORA + 10), patch.object(wo, 'urlopen', side_effect=falha):
            with self.assertRaisesRegex(wo.ErroMeta, '^A Meta não conseguiu entregar a mensagem[.]') as erro:
                self.o.enviar(self.id, TELEFONE, {'tipo': 'text', 'texto': 'Olá'})
        self.assertNotIn(TOKEN, str(erro.exception))
        self.assertNotIn(SEGREDO, str(erro.exception))
        self.assertEqual(len(self.o.mensagens(self.id, TELEFONE)['mensagens']), 1)

    def test_midia_usa_token_so_no_servidor_e_filtra_destinatario(self):
        self.aviso({'type': 'image', 'image': {'id': '123456', 'caption': 'Uma foto'}})
        msg, = self.o.mensagens(self.id, TELEFONE)['mensagens']
        self.assertEqual((msg['midia'], msg['texto']), ('image', 'Uma foto'))
        self.assertNotIn('123456', json.dumps(msg))
        url = 'https://lookaside.fbsbx.com/arquivo-ficticio'
        self.o.pedir = lambda *args: {'url': url}
        dados = io.BytesIO(b'foto ficticia')
        dados.headers = Message()
        dados.headers['Content-Type'] = 'image/png'
        with patch.object(wo, 'urlopen', return_value=dados) as abrir:
            with self.assertRaises(FileNotFoundError):
                with self.o.midia(self.id, '5511955554444', msg['id']):
                    pass
            with self.o.midia(self.id, TELEFONE, msg['id']) as (arquivo, midia, _, mime):
                self.assertEqual((arquivo.read_bytes(), midia, mime), (b'foto ficticia', 'image', 'image/png'))
            req = abrir.call_args.args[0]
            self.assertEqual((req.full_url, req.get_header('Authorization')), (url, 'Bearer ' + TOKEN))
            self.o.pedir = lambda *args: {'url': 'https://lookaside.fbsbx.com.example.invalid/arquivo'}
            with self.assertRaisesRegex(wo.ErroMeta, 'endereço'):
                with self.o.midia(self.id, TELEFONE, msg['id']):
                    pass
            self.assertEqual(abrir.call_count, 1)

    def test_rotas_oficiais_conferem_nivel_e_numero_independente_da_conta_qr(self):
        class Requisicao:
            def __init__(self, caminho, nivel, contas, dados=None):
                self.path = caminho
                self._ac_quem = {"tipo": "pessoa", "funcao": {"regras": {"conversas": nivel}}, "contas": contas}
                bruto = json.dumps(dados).encode() if dados is not None else b""
                self.headers = {"Content-Length": str(len(bruto)), "X-WhatsApp-Account-ID": "principal"}
                self.rfile = io.BytesIO(bruto)

            def portaria(self, post):
                area, nivel = acessos.classificar("POST" if post else "GET", urlsplit(self.path).path)
                if acessos.nivel(self._ac_quem, area) >= nivel:
                    return True
                self.json({"success": False}, 403)
                return False

            def json(self, dados, status=200, **_):
                self.resultado = status, dados

            def do_GET(self):
                self.json({}, 404)

            do_POST = do_GET

        g = {"AQUI": self.pasta.name, "_pa_autorizado": lambda _: True,
             "_cn_permitidas": lambda q: q["contas"],
             "_acessos_mod": SimpleNamespace(nivel=acessos.nivel)}
        wo.instalar(Requisicao, g).pedir = self.meta
        self.entrada()
        rota = wo.CONVERSAS
        q = f"?numero={self.id}&telefone={TELEFONE}"
        for caminho in ("/mensagens", "/modelos", "/midia"):
            req = Requisicao(rota + caminho + q, 2, ["principal"])
            req.do_GET()
            self.assertEqual(req.resultado[0], 403)
        req = Requisicao(rota, 1, [self.id])
        req.do_GET()
        self.assertEqual(req.resultado[1]["conversas"][0]["numero_id"], self.id)
        req = Requisicao(rota + "/mensagens" + q, 1, [self.id])
        req.do_GET()
        self.assertFalse(req.resultado[1]["pode_enviar"])
        texto = {"tipo": "text", "texto": "Resposta"}
        for nivel, contas in ((1, [self.id]), (2, ["principal"])):
            req = Requisicao(rota + "/enviar" + q, nivel, contas, texto)
            req.do_POST()
            self.assertEqual(req.resultado[0], 403)
        self.assertFalse(self.meta.pedidos)
        req = Requisicao(rota + "/enviar" + q, 2, [self.id], texto)
        with patch.object(wo.time, 'time', return_value=AGORA + 60):
            req.do_POST()
        self.assertEqual(req.resultado[0], 200)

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
