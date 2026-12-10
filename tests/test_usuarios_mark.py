import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import usuarios_mark as um


class TestUsuariosMark(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.reg = um.Registro(os.path.join(self.pasta.name, 'u.db'))

    def tearDown(self):
        self.pasta.cleanup()

    def test_recebe_atualiza_e_resume(self):
        t = datetime(2026, 12, 10, 12, 0).timestamp()
        a, b = 'a' * 32, 'b' * 32
        self.assertEqual(self.reg.receber({'instalacao': a, 'nome': 'Loja <x>', 'versao': 'v1', 'pessoas': 3, 'numeros': 2}, t)[0], 200)
        self.assertEqual(self.reg.receber({'instalacao': b, 'pessoas': 1, 'numeros': 1}, t)[0], 200)
        # aviso repetido em menos de 30 min não muda nada; depois atualiza
        self.reg.receber({'instalacao': a, 'pessoas': 99, 'numeros': 1}, t + 60)
        self.reg.receber({'instalacao': a, 'nome': 'Loja', 'pessoas': 5, 'numeros': 2}, t + 3600)
        r = self.reg.resumo(esta=b, agora=datetime(2026, 12, 11))
        self.assertEqual((r['total'], r['ativas_30d'], r['ativas_7d'], r['pessoas'], r['numeros']), (2, 2, 2, 6, 3))
        loja = next(x for x in r['lista'] if x['codigo'] == 'aaaaaa')
        self.assertEqual(loja['nome'], 'Loja')
        self.assertTrue(next(x for x in r['lista'] if x['codigo'] == 'bbbbbb')['esta'])
        self.assertNotIn('instalacao', loja)  # o código completo não sai na lista

    def test_inativa_fora_dos_totais(self):
        velho = (datetime(2026, 12, 10) - timedelta(days=40)).timestamp()
        self.reg.receber({'instalacao': 'c' * 32, 'pessoas': 7, 'numeros': 1}, velho)
        r = self.reg.resumo(agora=datetime(2026, 12, 10))
        self.assertEqual((r['total'], r['ativas_30d'], r['pessoas']), (1, 0, 0))
        self.assertFalse(r['lista'][0]['ativa'])

    def test_recusa_invalidos_e_excesso(self):
        self.assertEqual(self.reg.receber({'instalacao': 'xyz'})[0], 400)
        self.assertEqual(self.reg.receber(['nao'])[0], 400)
        t = 1_000_000.0
        for i in range(um.MAX_POR_MINUTO):
            self.assertEqual(self.reg.receber({'instalacao': '%032x' % i}, t)[0], 200)
        self.assertEqual(self.reg.receber({'instalacao': 'f' * 32}, t + 1)[0], 429)
        self.assertEqual(self.reg.receber({'instalacao': 'f' * 32}, t + 61)[0], 200)

    def test_numeros_limitados(self):
        self.reg.receber({'instalacao': 'd' * 32, 'pessoas': 10 ** 9, 'numeros': -5})
        x = self.reg.resumo()['lista'][0]
        self.assertEqual((x['pessoas'], x['numeros']), (100000, 0))

    def test_codigo_da_instalacao_fica_guardado(self):
        c1 = um.codigo_instalacao(self.pasta.name)
        self.assertRegex(c1, r'^[0-9a-f]{32}$')
        self.assertEqual(um.codigo_instalacao(self.pasta.name), c1)

    def test_aviso_so_tem_contagens(self):
        class Ac:
            @staticmethod
            def _ler():
                return {'pessoas': [{'ativo': True, 'email': 'x@y.z', 'nome': 'Fulano'}, {'ativo': False}]}
        d = um.montar_aviso({'AQUI': self.pasta.name, '_acessos_mod': Ac, 'ACCOUNT_IDS': ('principal', 'conta2')})
        self.assertEqual(set(d), {'instalacao', 'versao', 'nome', 'pessoas', 'numeros'})
        self.assertEqual((d['pessoas'], d['numeros']), (2, 2))


if __name__ == '__main__':
    unittest.main()
