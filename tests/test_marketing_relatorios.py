import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PAINEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'painel')
sys.path.insert(0, PAINEL)

import marketing_relatorios as mk  # noqa: E402


def falso_meta(url, **kw):
    """Responde como a Graph API: lista de contas e insights."""
    assert kw['cab']['Authorization'] == 'Bearer tok-meta-123456'
    if '/me/adaccounts' in url:
        return {'data': [{'id': 'act_111', 'name': 'Conta Exemplo', 'currency': 'BRL', 'account_status': 1}]}
    if '/insights' in url:
        linha = {'spend': '100.00', 'impressions': '5000', 'reach': '3000', 'frequency': '1.66', 'clicks': '200',
                 'inline_link_clicks': '150', 'ctr': '4', 'cpc': '0.5', 'cpm': '20', 'account_currency': 'BRL',
                 'actions': [{'action_type': 'lead', 'value': '8'},
                             {'action_type': 'onsite_conversion.messaging_conversation_started_7d', 'value': '12'}],
                 'action_values': [{'action_type': 'purchase', 'value': '400'}],
                 'campaign_name': 'Campanha A', 'age': '25-34', 'gender': 'female'}
        return {'data': [linha]}
    raise AssertionError(url)


class FakeCRM:
    @staticmethod
    def tipo_etapa(cfg, funil, etapa):
        return {'Ganho': 'ganho', 'Perdido': 'perdido'}.get(etapa, 'aberta')

    def listar(self):
        return {'config': {}, 'clientes': [{'id': 'c1', 'nome': 'Pessoa Teste', 'jid': '5511999990000@s.whatsapp.net',
                                            'criado': '2026-11-03T10:00:00Z', 'origem': 'Instagram'}],
                'oportunidades': [
                    {'etapa': 'Ganho', 'valor_centavos': 50000, 'criado': '2026-11-02T10:00:00Z', 'atualizado': '2026-11-10T10:00:00Z'},
                    {'etapa': 'Perdido', 'valor_centavos': 20000, 'criado': '2026-11-02T10:00:00Z', 'atualizado': '2026-11-11T10:00:00Z',
                     'motivo_perda': 'Preço'},
                    {'etapa': 'Proposta', 'valor_centavos': 10000, 'criado': '2026-10-01T10:00:00Z', 'atualizado': '2026-10-01T10:00:00Z'}]}


class MarketingRelatoriosTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = mk.Marketing(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def nova_conexao_meta(self):
        with mock.patch.object(mk, 'pedir', side_effect=falso_meta):
            id_ = self.base.salvar_conexao({'plataforma': 'meta', 'nome': 'Meta da agência',
                                            'credenciais': {'token': 'tok-meta-123456'}})
            return self.base.testar(id_)

    def test_credenciais_ficam_criptografadas_e_mascaradas(self):
        con = self.nova_conexao_meta()
        self.assertEqual(con['status'], 'ok')
        self.assertEqual(con['recursos'][0]['id'], 'act_111')
        self.assertEqual(con['publico']['token'], '••••3456')
        bruto = Path(self.tmp.name, 'marketing_relatorios.db').read_bytes()
        self.assertNotIn(b'tok-meta-123456', bruto)
        # editar sem preencher o segredo mantém o anterior
        self.base.salvar_conexao({'id': con['id'], 'plataforma': 'meta', 'nome': 'Novo nome', 'credenciais': {'token': ''}})
        self.assertEqual(self.base.credenciais(con['id'])[1]['token'], 'tok-meta-123456')

    def test_erro_da_plataforma_marca_conexao(self):
        def recusa(url, **kw):
            raise mk.ErroPlataforma('A Meta recusou o acesso (401).')
        with mock.patch.object(mk, 'pedir', side_effect=recusa):
            id_ = self.base.salvar_conexao({'plataforma': 'meta', 'nome': 'X', 'credenciais': {'token': 'abcdefghij'}})
            con = self.base.testar(id_)
        self.assertEqual(con['status'], 'erro')
        self.assertIn('401', con['erro'])

    def test_campo_obrigatorio(self):
        with self.assertRaises(ValueError):
            self.base.salvar_conexao({'plataforma': 'ghl', 'nome': 'GHL', 'credenciais': {'token': 'x' * 20}})

    def test_vincular_so_conta_da_conexao(self):
        con = self.nova_conexao_meta()
        cli = self.base.salvar_cliente({'nome': 'Cliente Exemplo'})
        with self.assertRaises(ValueError):
            self.base.vincular(cli['id'], con['id'], 'act_999')
        cli = self.base.vincular(cli['id'], con['id'], 'act_111')
        self.assertEqual(len(cli['vinculos']), 1)
        cli = self.base.desvincular(cli['id'], cli['vinculos'][0]['id'])
        self.assertEqual(cli['vinculos'], [])

    def test_relatorio_marketing_com_metricas_e_cache(self):
        con = self.nova_conexao_meta()
        cli = self.base.salvar_cliente({'nome': 'Cliente Exemplo'})
        self.base.vincular(cli['id'], con['id'], 'act_111')
        with mock.patch.object(mk, 'pedir', side_effect=falso_meta) as p:
            rel = mk.montar_relatorio(self.base, {}, cli['id'], '2026-11-01', '2026-11-30', 'marketing', {})
            chamadas = p.call_count
            mk.montar_relatorio(self.base, {}, cli['id'], '2026-11-01', '2026-11-30', 'marketing', {})
            self.assertEqual(p.call_count, chamadas, 'segunda vez deve vir do cache')
        t = rel['fontes'][0]['dados']['total']
        self.assertEqual((t['leads'], t['conversas'], t['resultados']), (8, 12, 20))
        self.assertEqual(t['custo_resultado'], 5.0)
        self.assertEqual(t['roas'], 4.0)
        self.assertEqual(rel['anuncios']['gasto'], 100.0)
        self.assertEqual(rel['fontes'][0]['dados']['genero'][0]['nome'], 'Feminino')
        self.assertNotIn('interno', rel)

    def test_relatorio_da_empresa_cruza_crm_interno(self):
        con = self.nova_conexao_meta()
        self.base.vincular(mk.EMPRESA, con['id'], 'act_111')
        g = {'_crm_domain': FakeCRM()}
        with mock.patch.object(mk, 'pedir', side_effect=falso_meta):
            rel = mk.montar_relatorio(self.base, g, mk.EMPRESA, '2026-11-01', '2026-11-30', 'completo', {'crm': 1})
        crm = rel['interno']['crm']
        self.assertEqual((crm['vendas'], crm['valor_vendas'], crm['perdidas']), (1, 500.0, 1))
        self.assertEqual(crm['origem'], [{'nome': 'Instagram', 'qtd': 1}])
        self.assertEqual(rel['cruzado']['custo_venda'], 100.0)
        self.assertNotIn('financeiro', rel['interno'], 'sem nível de financeiro não entra')

    def test_ghl_conta_oportunidades(self):
        def falso_ghl(url, **kw):
            if url.endswith('/contacts/search'):
                return {'total': 7}
            if '/opportunities/pipelines' in url:
                return {'pipelines': [{'name': 'Vendas', 'stages': [{'id': 's1', 'name': 'Novo'}]}]}
            if '/opportunities/search' in url:
                return {'opportunities': [
                    {'status': 'won', 'monetaryValue': 300, 'createdAt': '2026-11-05T00:00:00Z', 'lastStatusChangeAt': '2026-11-06T00:00:00Z'},
                    {'status': 'open', 'pipelineStageId': 's1', 'monetaryValue': 100, 'createdAt': '2026-11-07T00:00:00Z'}]}
            raise mk.ErroPlataforma('sem permissão')
        with mock.patch.object(mk, 'pedir', side_effect=falso_ghl):
            d = mk.ghl_metricas({'token': 't'}, 'loc1', '2026-11-01', '2026-11-30', True)
        self.assertEqual(d['contatos_novos'], 7)
        self.assertEqual((d['oportunidades']['ganhas'], d['oportunidades']['valor_ganho']), (1, 300.0))
        self.assertEqual(d['oportunidades']['abertas_por_etapa'][0]['nome'], 'Vendas › Novo')
        self.assertTrue(any(a.startswith('agendamentos') for a in d['avisos']))

    def test_periodo(self):
        with self.assertRaises(ValueError):
            mk.periodo('2026-11-30', '2026-11-01')
        with self.assertRaises(ValueError):
            mk.periodo('2024-01-01', '2026-11-01')
        self.assertEqual(mk.linkedin_versao_padrao(mk.date(2026, 1, 15)), '202512')

    def test_visao_geral(self):
        con = self.nova_conexao_meta()
        cli = self.base.salvar_cliente({'nome': 'Cliente Exemplo'})
        self.base.salvar_cliente({'nome': 'Cliente Sem Conta'})
        self.base.vincular(cli['id'], con['id'], 'act_111')
        with mock.patch.object(mk, 'pedir', side_effect=falso_meta):
            v = mk.visao_geral(self.base, '2026-11-01', '2026-11-30')
        self.assertEqual(len(v['clientes']), 1)
        self.assertEqual(v['total']['gasto'], 100.0)
        self.assertEqual(v['sem_contas'], 1)

    def test_historico_de_relatorios(self):
        rel = {'id': 'a' * 32, 'cliente': {'id': mk.EMPRESA}, 'de': '2026-11-01', 'ate': '2026-11-30',
               'modelo': 'vendas', 'titulo': 'T'}
        self.base.guardar(rel, 'dono')
        self.assertEqual(self.base.historico()[0]['id'], 'a' * 32)
        self.assertEqual(self.base.relatorio('a' * 32)['modelo'], 'vendas')
        self.base.excluir_relatorio('a' * 32)
        self.assertEqual(self.base.historico(), [])

    def test_pagina_tem_as_quatro_vistas_sem_handlers_inline(self):
        html = Path(PAINEL, 'marketing_relatorios.html').read_text(encoding='utf-8')
        for v in ('v-visao', 'v-clientes', 'v-relatorios', 'v-conexoes'):
            self.assertIn(f'id="{v}"', html)
        self.assertNotRegex(html, r'\son(click|change|submit|input)=')


if __name__ == '__main__':
    unittest.main()
