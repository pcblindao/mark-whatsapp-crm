import os
import tempfile
import unittest
from unittest import mock

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'painel'))
import marketing_relatorios as mk


class GraphMock:
    def __call__(self, url, **kwargs):
        if '/me/businesses' in url:
            return {'data': [{'id': '1001', 'name': 'BM Fictícia'}]}
        if '/owned_ad_accounts' in url or '/client_ad_accounts' in url:
            return {'data': [{'id': 'act_2001', 'name': 'Conta Fictícia', 'currency': 'BRL'}]}
        if '/adspixels' in url:
            return {'data': [{'id': '3001', 'name': 'Pixel Fictício'}]}
        raise AssertionError(url)


class MetaSaasTest(unittest.TestCase):
    def test_listas_graph_e_selecao_sem_token_no_navegador(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(mk, 'pedir', GraphMock()):
            base = mk.Marketing(pasta)
            cid = base.salvar_conexao({'plataforma': 'meta', 'nome': 'Meta fictícia', 'credenciais': {'token': 'token-falso'}})
            self.assertEqual(mk.meta_bms({'token': 'token-falso'})[0]['id'], '1001')
            self.assertEqual(mk.meta_contas_bm({'token': 'token-falso'}, '1001')[0]['id'], 'act_2001')
            self.assertEqual(mk.meta_pixels({'token': 'token-falso'}, 'act_2001')[0]['id'], '3001')
            s = base.salvar_meta_selecao({'conexao_id': cid, 'business_id': '1001', 'business_nome': 'BM Fictícia',
                                          'conta_id': 'act_2001', 'conta_nome': 'Conta Fictícia',
                                          'pixel_id': '3001', 'pixel_nome': 'Pixel Fictício'})
            self.assertEqual(s['pixel_id'], '3001')
            self.assertNotIn('token-falso', str(s))


if __name__ == '__main__':
    unittest.main()
