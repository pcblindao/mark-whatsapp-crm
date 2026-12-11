"""Oportunidades da conversa com usuários e banco fictícios."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import acessos
from crm import instalar_crm


class OportunidadeConversaTest(unittest.TestCase):
    jid = '12345@lid'

    def setUp(self):
        class Pedido:
            do_GET = do_POST = None

            def portaria(self, post):
                return True

            def json(self, dados, codigo=200):
                return codigo, dados

        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        g = dict(AQUI=pasta.name, _acessos_mod=acessos,
                 usuarios_do_painel=lambda: ['Dono fictício', 'Pessoa fictícia'])
        instalar_crm(Pedido, g)
        self.crm = g['_crm_domain']
        self.req = Pedido()
        self.req._ac_quem = dict(tipo='pessoa', nome='Pessoa fictícia', pessoa=dict(email=''),
                                 funcao=dict(nome='Vendas', regras=dict(crm=2), crm_escopo='todos'))

    def contexto(self):
        self.req.path = '/api/crm?conversa=' + self.jid
        codigo, dados = self.req.do_GET()
        self.assertEqual(codigo, 200)
        return dados

    def criar(self, oportunidade=None, **campos):
        dados = dict(acao='criar_oportunidade_conversa', jid=self.jid,
                     cliente=dict(nome='Cliente fictício'),
                     oportunidade=dict(titulo='Projeto fictício', **(oportunidade or {})), **campos)
        corpo = json.dumps(dados).encode()
        self.req.path = '/api/crm'
        self.req.headers = {'Content-Length': str(len(corpo))}
        self.req.rfile = io.BytesIO(corpo)
        return self.req.do_POST()

    def test_primeira_oportunidade_e_responsavel_logado(self):
        antes = self.contexto()
        self.assertIsNone(antes['cliente'])
        self.assertEqual(antes['usuario_atual'], 'Pessoa fictícia')
        codigo, nova = self.criar(dict(valor_centavos=12000))
        self.assertEqual(codigo, 200)
        op, = self.contexto()['oportunidades']
        self.assertEqual(op, dict(id=nova['id'], titulo='Projeto fictício', responsavel='Pessoa fictícia',
                                  etapa='Novo', funil_id=antes['config']['funil_padrao'], valor_centavos=12000))

    def test_cliente_vinculado_e_conflito_se_ja_existe_oportunidade(self):
        self.crm.salvar(dict(entidade='clientes', nome='Cliente fictício', jid=self.jid))
        ctx = self.contexto()
        self.assertEqual(ctx['oportunidades'], [])
        alvo = dict(cliente_id=ctx['cliente']['id'], versao_cliente=ctx['cliente']['atualizado'])
        self.assertEqual(self.criar(dict(responsavel='Dono fictício'), **alvo)[0], 200)
        self.assertEqual(self.criar(**alvo)[0], 409)
        self.assertEqual(len(self.contexto()['oportunidades']), 1)

    def test_lista_inclui_as_oportunidades_ativas_da_conversa(self):
        cid = self.crm.salvar(dict(entidade='clientes', nome='Cliente fictício', jid=self.jid))['id']
        for titulo in ('Primeira proposta', 'Segunda proposta', 'Antiga'):
            op = self.crm.salvar(dict(entidade='oportunidades', cliente_id=cid, titulo=titulo, etapa='Novo'))
        self.crm.salvar(dict(entidade='oportunidades', id=op['id'], acao='arquivar'))
        self.assertEqual({o['titulo'] for o in self.contexto()['oportunidades']},
                         {'Primeira proposta', 'Segunda proposta'})

    def test_usuarios_e_permissao_de_leitura(self):
        self.assertEqual(self.criar(dict(responsavel='Não cadastrado'))[0], 400)
        self.assertIsNone(self.contexto()['cliente'])
        self.req._ac_quem['funcao']['crm_escopo'] = 'proprio'
        self.assertEqual(self.contexto()['usuarios'], ['Pessoa fictícia'])
        self.req._ac_quem['funcao']['regras']['crm'] = 1
        self.assertFalse(self.contexto()['pode_criar'])
        self.assertEqual(self.criar()[0], 403)
        self.req._ac_quem = acessos.DONO
        self.assertEqual(self.contexto()['usuario_atual'], 'Dono fictício')
