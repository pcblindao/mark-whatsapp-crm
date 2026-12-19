import hmac
import io
import json
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote, urlparse

PAINEL = Path(__file__).resolve().parents[1] / 'painel'
sys.path.insert(0, str(PAINEL))

import acessos  # noqa: E402
import marketing_relatorios as mk  # noqa: E402
import meta_integracao as mi  # noqa: E402
import modulos  # noqa: E402
import webhooks_fila as fila  # noqa: E402
from tests.test_responsavel import carregar  # noqa: E402

TOKEN = 'EAAtok-teste-secreto-1234567890'
CLID = 'IwAR2F4-dbP0l7Mn1IawQQGCINEz7PYXQvwjNwB_qa2ofrHyiLjcbCRxTDMgk'
CORPO = {'meta_evento': 'Lead', 'event_id': 'lead-1', 'telefone': '+55 (11) 99999-9999', 'email': ' John_Smith@gmail.com ',
         'fbclid': CLID, 'url': 'https://www.empresa.com.br/obrigado', 'ip': '203.0.113.9', 'user_agent': 'Mozilla/5.0 (teste)'}


def meta_falsa(pedidos, resposta=None):
    def pedir(url, *, cab=None, corpo=None, nome='', timeout=0, **_):
        pedidos.append({'url': url, 'cab': cab, 'corpo': corpo, 'nome': nome, 'timeout': timeout})
        if isinstance(resposta, Exception):
            raise resposta
        return resposta if resposta is not None else {'events_received': 1, 'messages': [], 'fbtrace_id': 't'}
    return pedir


class Base:
    def do_GET(self):
        self.resposta = ('base', 404, None)

    def do_POST(self):
        self.resposta = ('base', 404, None)

    def portaria(self, post):
        self._ac_quem = QUEM
        return True

    def json(self, obj, code=200, extra=None):
        self.resposta = ('json', code, obj)


QUEM = {'tipo': 'dono'}


class Caso(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.base = mk.Marketing(self.pasta.name)
        self.logs = []
        self.px = mi.Pixel(self.base, registrar=lambda *a, **k: self.logs.append((a, k)))
        self.px.sincrono = True
        self.cid = self.base.salvar_conexao({'plataforma': 'meta', 'nome': 'Meta Teste', 'credenciais': {'token': TOKEN}})
        self.base.salvar_meta_selecao({'conexao_id': self.cid, 'business_id': '1001', 'conta_id': '2001', 'pixel_id': '3001',
                                       'pixel_nome': 'Pixel Exemplo'})
        self.pedidos = []

    def ligar(self, **extra):
        return self.px.salvar(dict({'ligado': True, 'conexao_id': self.cid}, **extra))

    def test_telefone_nacional_ganha_o_55(self):
        self.assertEqual(mi.normalizar_telefone('(11) 98765-4321'), '5511987654321')
        self.assertEqual(mi.normalizar_telefone('+1 (202) 555-0123'), '12025550123')
        self.assertEqual(mi.normalizar_telefone('5511987654321'), '5511987654321')

    def test_hash_segue_o_formato_da_meta(self):
        # valores de exemplo da documentação da Meta (Customer Information Parameters)
        self.assertEqual(mi.sha256('john_smith@gmail.com'), '62a14e44f765419d10fea99367361a727c12365e2520f32218d505ed9aa0f62f')
        self.assertEqual(mi.sha256('16505551212'), 'e323ec626319ca94ee8bff2e4c87cf613be6ea19919ed1364124e16807ab3176')
        self.assertEqual(mi.normalizar_telefone('+55 (11) 99999-9999'), '5511999999999')
        self.assertEqual(mi.normalizar_telefone('011 9999-9999'), '551199999999')
        self.assertEqual(mi.normalizar_email(' John_Smith@Gmail.com '), 'john_smith@gmail.com')
        self.assertEqual((mi.nome_evento('lead'), mi.nome_evento('CompleteRegistration'), mi.nome_evento('complete_registration'),
                          mi.nome_evento('Purchase'), mi.nome_evento('')), ('Lead', 'CompleteRegistration', 'CompleteRegistration', '', ''))
        self.assertEqual(mi.url_valida('javascript:alert(1)'), '')
        self.assertEqual(mi.url_valida('https://www.empresa.com.br/obrigado?x=1'), 'https://www.empresa.com.br/obrigado?x=1')
        self.assertEqual(mi.ip_valido('203.0.113.9'), '203.0.113.9')
        self.assertEqual(mi.ip_valido('203.0.113.999'), '')

    def test_desligado_nao_envia_nem_guarda(self):
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)) as pedir:
            self.assertEqual(self.px.receber_webhook(CORPO), 'desligado')
            self.assertEqual(self.px.processar(CORPO, '', '', int(time.time())), 'desligado')
            self.assertEqual(self.pedidos, [])
        self.assertEqual(self.px.ultimos(), [])
        self.assertFalse(self.px.status()['ligado'])   # vem desligado por padrão
        self.assertEqual(self.logs, [])

    def test_ligado_envia_o_formato_certo_com_hash(self):
        self.ligar(test_event_code='TEST12345', site='https://www.empresa.com.br/')
        agora = int(time.time())
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)):
            self.assertEqual(self.px.receber_webhook(CORPO, '200.1.2.3', 'UA do servidor'), 'ok')
        p, = self.pedidos
        self.assertEqual(p['url'], mi.events_url('3001'))
        self.assertEqual(urlparse(p['url']).path, '/v27.0/3001/events')
        self.assertNotIn('access_token', p['url'])
        self.assertEqual(p['cab']['Authorization'], 'Bearer ' + TOKEN)
        self.assertEqual(p['nome'], 'A Meta')
        envio = p['corpo']['data'][0]
        self.assertEqual(p['corpo']['test_event_code'], 'TEST12345')
        self.assertEqual(sorted(p['corpo']), ['data', 'test_event_code'])
        self.assertEqual({k: envio[k] for k in ('event_name', 'event_id', 'event_time', 'action_source', 'event_source_url')},
                         {'event_name': 'Lead', 'event_id': 'lead-1', 'event_time': agora, 'action_source': 'website',
                          'event_source_url': 'https://www.empresa.com.br/obrigado'})
        ud = envio['user_data']
        self.assertEqual(sorted(ud), ['client_ip_address', 'client_user_agent', 'em', 'fbc', 'ph'])
        self.assertEqual(ud['em'], ['62a14e44f765419d10fea99367361a727c12365e2520f32218d505ed9aa0f62f'])
        self.assertEqual(ud['ph'], [mi.sha256('5511999999999')])
        self.assertTrue(ud['fbc'].startswith('fb.1.') and ud['fbc'].endswith('.' + CLID))
        self.assertEqual((ud['client_ip_address'], ud['client_user_agent']), ('203.0.113.9', 'Mozilla/5.0 (teste)'))
        texto = json.dumps(p['corpo'])
        for dado in ('John_Smith', 'john_smith@gmail.com', '99999-9999', '5511999999999'):
            self.assertNotIn(dado, texto)
        self.assertEqual(self.px.ultimos()[0]['status'], 'ok')
        # CompleteRegistration, sem ip/user_agent no corpo: valem os de quem chamou; sem url: vale o site
        corpo = {'meta_evento': 'complete_registration', 'email': 'bia@example.com', 'fbp': 'fb.1.1700000000000.123456'}
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)):
            self.px.receber_webhook(corpo, '200.1.2.3', 'Mozilla/5.0 (servidor)')
        ud = self.pedidos[-1]['corpo']['data'][0]['user_data']
        self.assertEqual(self.pedidos[-1]['corpo']['data'][0]['event_name'], 'CompleteRegistration')
        self.assertEqual(ud, {'em': [mi.sha256('bia@example.com')], 'fbp': 'fb.1.1700000000000.123456',
                              'client_ip_address': '200.1.2.3', 'client_user_agent': 'Mozilla/5.0 (servidor)'})
        self.assertEqual(self.pedidos[-1]['corpo']['data'][0]['event_source_url'], 'https://www.empresa.com.br/')
        self.assertEqual(len(self.pedidos[-1]['corpo']['data'][0]['event_id']), 32)   # sem event_id: gera um

    def test_event_id_repetido_nao_reenvia(self):
        self.ligar()
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)) as pedir:
            self.assertEqual(self.px.receber_webhook(CORPO), 'ok')
            self.assertEqual(self.px.receber_webhook(CORPO), 'repetido')
            self.assertEqual(self.px.receber_webhook(dict(CORPO, meta_evento='CompleteRegistration')), 'repetido')
            self.assertEqual(self.px.receber_webhook(dict(CORPO, event_id='lead-2')), 'ok')
            self.assertEqual(len(self.pedidos), 2)
        self.assertEqual([u['evento'] for u in self.px.ultimos()], ['Lead', 'Lead'])
        self.assertEqual(self.px.status()['ultimos'][0]['event_id'], 'lead-2')

    def test_evento_fora_da_lista_ou_sem_dados_viram_erro(self):
        self.ligar()
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)) as pedir:
            self.assertEqual(self.px.receber_webhook(dict(CORPO, meta_evento='Purchase')), 'evento_invalido')
            self.assertEqual(self.px.receber_webhook(dict(CORPO, meta_evento='Purchase', event_id='x-1')), 'evento_invalido')
            self.assertEqual(self.px.receber_webhook({'meta_evento': 'Lead', 'event_id': 'vazio', 'url': 'https://x.com/'}), 'sem_dados')
            self.assertEqual(self.px.receber_webhook(dict(CORPO, event_id='sem-url', url='')), 'sem_dados')
            self.assertEqual(self.pedidos, [])
        self.assertEqual([(u['evento'], u['status']) for u in self.px.ultimos()],
                         [('Lead', 'erro'), ('Lead', 'erro'), ('Purchase', 'erro'), ('Purchase', 'erro')])
        self.assertEqual(self.px.ultimos()[-1]['event_id'], 'lead-1')
        self.assertIn('fora da lista', self.px.ultimos()[-1]['erro'])
        self.assertIn('identificar', self.px.ultimos()[1]['erro'])
        self.assertIn('endereço', self.px.ultimos()[0]['erro'])

    def test_erro_da_meta_nao_quebra_e_filtra_token(self):
        self.ligar()
        erro = mk.ErroPlataforma('A Meta recusou o pedido (400). Detalhe: token ' + TOKEN + ' e ' + quote(TOKEN, safe='') + ' invalido')
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos, erro)):
            self.assertEqual(self.px.receber_webhook(CORPO), 'erro')
            with mock.patch.object(mk, 'pedir', side_effect=RuntimeError('qualquer ' + TOKEN)):
                self.assertEqual(self.px.receber_webhook(dict(CORPO, event_id='lead-9')), 'erro')
        u = self.px.envio('lead-1')
        self.assertEqual((u['evento'], u['status']), ('Lead', 'erro'))
        self.assertIn('recusou o pedido (400)', u['erro'])
        self.assertNotIn(TOKEN, u['erro'])
        self.assertIn('••••', u['erro'])
        for a, k in self.logs:
            self.assertEqual(a[0], 'meta_pixel_erro')
            self.assertNotIn(TOKEN, json.dumps([a, k], default=str))
        self.assertEqual(self.logs[0][1]['evento'], 'Lead')
        self.assertEqual(self.logs[1][1]['classe'], 'RuntimeError')
        self.assertIn('Falha inesperada', self.px.envio('lead-9')['erro'])

    def test_envio_em_segundo_plano_nao_segura_o_webhook(self):
        self.ligar()
        self.px.sincrono = False
        fim = []

        def devagar(url, **kw):
            time.sleep(0.3)
            fim.append(time.time())
            return {'events_received': 1, 'messages': []}

        with mock.patch.object(mk, 'pedir', devagar):
            t0 = time.time()
            self.assertEqual(self.px.receber_webhook(CORPO), 'enfileirado')
            self.assertLess(time.time() - t0, 0.25)
            self.px.fila.join()
        self.assertTrue(fim and fim[0] >= t0 + 0.3)
        self.assertEqual(self.px.ultimos()[0]['status'], 'ok')
        self.assertEqual(self.px.receber_webhook({'mensagem': 'sem evento'}), 'sem_evento')
        self.assertEqual(self.px.receber_webhook('não é dicionário'), 'sem_evento')

    def test_testar_exige_codigo_e_conexao_e_usa_dados_ficticios(self):
        with self.assertRaisesRegex(ValueError, 'conexão Meta'):
            self.px.testar('TEST12345')
        self.px.salvar({'ligado': False, 'conexao_id': self.cid})
        with self.assertRaisesRegex(ValueError, 'código de teste'):
            self.px.testar()
        with self.assertRaisesRegex(ValueError, 'inválido'):
            self.px.testar('TEST 123!')
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)):
            envio = self.px.testar('TEST12345')
        self.assertEqual((envio['evento'], envio['status']), ('Lead', 'ok'))
        self.assertTrue(envio['event_id'].startswith('teste-'))
        corpo = self.pedidos[0]['corpo']
        self.assertEqual(corpo['test_event_code'], 'TEST12345')
        self.assertEqual(corpo['data'][0]['user_data'], {'em': [mi.sha256('pessoa.teste@example.com')],
                                                         'ph': [mi.sha256('5511999999999')]})
        self.assertEqual(corpo['data'][0]['event_source_url'], 'https://example.com/')
        self.assertEqual(self.px.config()['test_event_code'], 'TEST12345')   # código digitado já fica salvo

    def test_salvar_confere_conexao_e_pixel(self):
        with self.assertRaisesRegex(ValueError, 'antes de ligar'):
            self.px.salvar({'ligado': True})
        with self.assertRaisesRegex(ValueError, 'inválido'):
            self.px.salvar({'ligado': True, 'conexao_id': 'abc'})
        with self.assertRaises(FileNotFoundError):
            self.px.salvar({'ligado': True, 'conexao_id': 'f' * 32})
        with self.assertRaisesRegex(ValueError, 'site inválido'):
            self.px.salvar({'ligado': False, 'conexao_id': self.cid, 'site': 'www.empresa.com.br'})
        st = self.ligar(test_event_code='TEST12345')
        self.assertTrue(st['ligado'] and st['conectado'] and st['pode_enviar'])
        self.assertEqual((st['conexao']['pixel_id'], st['conexao']['pixel_nome']), ('3001', 'Pixel Exemplo'))
        self.assertEqual(st['opcoes'][0]['conexao_id'], self.cid)
        self.assertNotIn(TOKEN, json.dumps(st))
        st = self.px.desconectar()
        self.assertFalse(st['ligado'] or st['pode_enviar'] or st['removida'])
        self.assertEqual(self.px.config()['conexao_id'], '')   # esquece a escolha, mas continua mostrando o pixel disponível
        self.assertEqual(st['conexao']['conexao_id'], self.cid)
        self.assertEqual(self.base.meta_selecao(self.cid)['pixel_id'], '3001')   # a seleção da conexão continua
        # com o pixel removido da conexão depois de ligar, o status mostra que não pode enviar e o envio vira erro
        st = self.ligar()
        self.assertTrue(st['pode_enviar'] and not st['removida'])
        with self.base.db() as c:
            c.execute("UPDATE meta_selecoes SET pixel_id='' WHERE conexao_id=?", (self.cid,))
        st = self.px.status()
        self.assertTrue(st['ligado'] and not st['conectado'] and not st['pode_enviar'] and st['removida'])
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)):
            self.assertEqual(self.px.receber_webhook(CORPO), 'erro')
        self.assertEqual(self.pedidos, [])
        self.assertIn('sem pixel', self.px.ultimos()[0]['erro'])
        # conexão Meta apagada: mesmo assim só registra o erro, com a orientação
        self.base.excluir_conexao(self.cid)
        with mock.patch.object(mk, 'pedir', meta_falsa(self.pedidos)):
            self.assertEqual(self.px.receber_webhook(dict(CORPO, event_id='lead-3')), 'erro')
        self.assertIn('foi removida', self.px.ultimos()[0]['erro'])


class Rotas(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.base = mk.Marketing(self.pasta.name)
        self.logs = []
        self.cid = self.base.salvar_conexao({'plataforma': 'meta', 'nome': 'Meta Teste', 'credenciais': {'token': TOKEN}})
        self.base.salvar_meta_selecao({'conexao_id': self.cid, 'business_id': '1001', 'conta_id': '2001', 'pixel_id': '3001'})

        class H(Base):
            pass
        self.H = H
        self.px = mi.instalar(H, {'AQUI': self.pasta.name, '_marketing_relatorios': self.base,
                                  'registrar': lambda *a, **k: self.logs.append((a, k)), '_acessos_mod': acessos})
        self.px.sincrono = True

    def pedir(self, metodo, caminho, corpo=None, quem=None):
        QUEM.update(quem or {'tipo': 'dono'})
        h = self.H()
        h.path = caminho
        dados = json.dumps(corpo).encode() if corpo is not None else b''
        h.headers = {'Content-Length': str(len(dados))}
        h.rfile = io.BytesIO(dados)
        getattr(h, 'do_' + metodo)()
        return h.resposta

    def test_regra_de_acesso_no_servidor(self):
        self.assertEqual(acessos.classificar('POST', '/api/marketing/pixel'), (('campanhas', 'configuracoes'), 1))
        self.assertEqual(acessos.classificar('GET', '/api/marketing/pixel'), (('campanhas', 'configuracoes'), 1))

    def test_status_sem_token(self):
        _, cod, d = self.pedir('GET', '/api/marketing/pixel')
        self.assertEqual(cod, 200)
        self.assertTrue(d['success'] and d['permissoes']['editar'])
        self.assertEqual((d['ligado'], d['conectado']), (False, True))
        self.assertEqual(d['conexao']['pixel_id'], '3001')
        self.assertNotIn(TOKEN, json.dumps(d))
        self.assertNotIn('credenciais', json.dumps(d))

    def test_so_quem_administra_configuracoes_altera(self):
        ver = {'tipo': 'pessoa', 'funcao': {'regras': {'campanhas': 2, 'configuracoes': 1}}, 'gestor': False}
        _, cod, d = self.pedir('GET', '/api/marketing/pixel', quem=ver)
        self.assertEqual(cod, 200)
        self.assertFalse(d['permissoes']['editar'])
        for acao in ({'acao': 'salvar', 'ligado': True, 'conexao_id': self.cid}, {'acao': 'testar', 'test_event_code': 'TEST1'},
                     {'acao': 'desconectar'}):
            _, cod, d = self.pedir('POST', '/api/marketing/pixel', acao, quem=ver)
            self.assertEqual((cod, d['success']), (403, False))
            self.assertIn('administra Configurações', d['erro'])
        self.assertFalse(self.px.status()['ligado'])
        _, cod, _ = self.pedir('GET', '/api/marketing/pixel', quem={'tipo': 'pessoa', 'funcao': {'regras': {}}, 'gestor': False})
        self.assertEqual(cod, 403)
        # quem administra Configurações, mesmo sem ser gestor, altera
        adm = {'tipo': 'pessoa', 'funcao': {'regras': {'configuracoes': 3}}, 'gestor': False}
        _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'salvar', 'ligado': True, 'conexao_id': self.cid,
                                                                'test_event_code': 'TEST12345'}, quem=adm)
        self.assertEqual(cod, 200, d)
        self.assertTrue(d['config']['pode_enviar'])
        with mock.patch.object(mk, 'pedir', meta_falsa([])):
            _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'testar'}, quem=adm)
        self.assertEqual((cod, d['envio']['status']), (200, 'ok'))

    def test_erros_e_token_fora_das_respostas(self):
        _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'salvar', 'ligado': True})
        self.assertEqual(cod, 400)
        self.assertIn('antes de ligar', d['erro'])
        _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'testar'})
        self.assertEqual(cod, 400)
        self.assertIn('conexão', d['erro'])
        _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'outra'})
        self.assertEqual(cod, 400)
        _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'salvar', 'ligado': True, 'conexao_id': self.cid})
        self.assertEqual(cod, 200)
        erro = mk.ErroPlataforma('A Meta recusou o acesso (403). Confira o token e as permissões. Detalhe: ' + TOKEN)
        with mock.patch.object(mk, 'pedir', meta_falsa([], erro)):
            _, cod, d = self.pedir('POST', '/api/marketing/pixel', {'acao': 'testar', 'test_event_code': 'TEST12345'})
        self.assertEqual((cod, d['envio']['status']), (200, 'erro'))
        self.assertNotIn(TOKEN, json.dumps(d))
        self.assertIn('••••', d['envio']['erro'])
        self.assertNotIn(TOKEN.encode(), (Path(self.pasta.name) / 'marketing_relatorios.db').read_bytes())
        for a, k in self.logs:
            self.assertNotIn(TOKEN, json.dumps([a, k], default=str))
        _, cod, d = self.pedir('GET', '/api/marketing/pixel')
        self.assertNotIn(TOKEN, json.dumps(d))
        self.assertEqual(self.pedir('GET', '/api/outra')[0], 'base')
        self.assertEqual(self.pedir('POST', '/api/outra', {})[0], 'base')
        self.assertEqual(self.pedir('POST', '/api/marketing/pixel', [1, 2])[1], 400)


class Gancho(unittest.TestCase):
    """server.py: o evento da Meta sai depois que a fila aceita o corpo e nunca muda a resposta do webhook."""

    def chamar(self, modulo, extra=None):
        codigo = 'a' * 32
        registrar = mock.Mock()
        g = carregar({'_fx_gancho', 'fx_gancho_receber'}, {
            'modulos_comerciais': modulos, 'AQUI': self.pasta.name, 'urlparse': urlparse, 'json': json, 're': re,
            'hmac': hmac, 'sqlite3': sqlite3, '_webhooks_fila': fila, 'FX_GANCHO_MIN': 20, 'FX_GANCHO_MIN_TOTAL': 120,
            '_fx_evento': threading.Event(), 'registrar': registrar, '_meta_integracao': modulo,
            '_fx_dados': lambda: {'fluxos': [{'id': 'f1', 'ativo': True, 'gatilhos': [{'tipo': 'webhook', 'token': codigo}]}]}})
        corpo = dict(CORPO, meta_evento='CompleteRegistration') if extra is None else extra
        dados = json.dumps(corpo).encode()
        req = SimpleNamespace(path='/gancho/' + codigo, headers={'Content-Length': str(len(dados)), 'Idempotency-Key': 'lead-1',
                                                                 'User-Agent': 'curl/8'}, rfile=io.BytesIO(dados),
                              client_address=('198.51.100.7', 4000), json=lambda resposta, estado: (estado, resposta))
        with mock.patch.object(modulos, 'ativo', return_value=True), mock.patch.object(fila, 'receber', return_value=True):
            return g['_fx_gancho'](req), registrar, corpo

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)

    def test_corpo_com_meta_evento_vai_para_o_pixel(self):
        recebeu = mock.Mock()
        (cod, resposta), registrar, corpo = self.chamar(recebeu)
        self.assertEqual((cod, resposta), (200, {'success': True, 'ok': 'recebido'}))
        recebeu.receber_webhook.assert_called_once_with(corpo)   # IP e navegador de quem chamou não são os da pessoa
        registrar.assert_not_called()
        # sem meta_evento no corpo (o webhook comum das automações): o pixel nem é chamado
        recebeu = mock.Mock()
        (cod, _), registrar, _ = self.chamar(recebeu, {'mensagem': 'olá', 'telefone': '11999999999'})
        self.assertEqual(cod, 200)
        recebeu.receber_webhook.assert_not_called()
        # sem o módulo instalado (instâncias sem Marketing / testes antigos): a resposta é a mesma
        (cod, resposta), registrar, _ = self.chamar(None)
        self.assertEqual((cod, resposta), (200, {'success': True, 'ok': 'recebido'}))
        registrar.assert_not_called()

    def test_falha_do_pixel_nao_muda_a_resposta_do_webhook(self):
        (cod, resposta), registrar, _ = self.chamar(mock.Mock(**{'receber_webhook.side_effect': RuntimeError(TOKEN)}))
        self.assertEqual((cod, resposta), (200, {'success': True, 'ok': 'recebido'}))
        self.assertEqual(registrar.call_args[0][0], 'meta_pixel_erro')
        self.assertNotIn(TOKEN, str(registrar.call_args))

if __name__ == '__main__':
    unittest.main()
