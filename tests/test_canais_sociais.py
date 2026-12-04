import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
from canais_sociais import CanaisSociais, Provedor, ProvedorIndisponivel


class TestCanaisSociais(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.canais = CanaisSociais(Path(pasta.name))
        cfg = patch.dict(os.environ, MARK_SOCIAL_PUBLIC_URL='https://crm.example.com',
                         MARK_INSTAGRAM_APP_ID='app-teste', MARK_INSTAGRAM_APP_SECRET='segredo-teste')
        cfg.start()
        self.addCleanup(cfg.stop)

    def test_oauth_escopo_privado_e_uso_unico(self):
        url = self.canais.iniciar('dono','instagram')
        q = parse_qs(urlsplit(url).query)
        self.assertEqual(q['redirect_uri'], ['https://crm.example.com/social/retorno'])
        state = q['state'][0]
        with patch.object(Provedor,'autorizar',return_value=[('123','Perfil','token-sintetico','',3600)]), \
                patch.object(Provedor,'conversas',return_value=[]):
            with self.assertRaises(PermissionError):
                self.canais.concluir('p:2',state,'codigo')
            self.assertEqual(self.canais.concluir('dono',state,'codigo'),'instagram')
            with self.assertRaises(PermissionError):
                self.canais.concluir('dono',state,'codigo')
        publico = self.canais.estado('dono')['contas'][0]
        self.assertNotIn('token',publico)
        self.assertEqual(self.canais.estado('p:2')['contas'],[])
        with self.assertRaises(FileNotFoundError): self.canais.conta('p:2',publico['id'])
        self.assertEqual(self.canais.conta('dono',publico['id'])[1]['token'],'token-sintetico')
        with closing(sqlite3.connect(self.canais.arquivo)) as c:
            self.assertNotEqual(c.execute('SELECT token FROM social_contas').fetchone()[0],b'token-sintetico')

    def test_nao_marca_conta_sem_acesso_como_conectada(self):
        state = parse_qs(urlsplit(self.canais.iniciar('dono','instagram')).query)['state'][0]
        with patch.object(Provedor,'autorizar',return_value=[('123','Perfil','token','',3600)]), \
                patch.object(Provedor,'conversas',side_effect=ProvedorIndisponivel):
            with self.assertRaises(ProvedorIndisponivel):self.canais.concluir('dono',state,'codigo')
        self.assertEqual(self.canais.estado('dono')['contas'],[])

    def test_tiktok_preserva_identificador_com_sinal_de_mais(self):
        p = Provedor('tiktok')
        with patch.object(p,'pedir',return_value={'messages':[]}) as pedir:
            self.assertEqual(p.mensagens({'externo':'123','token':'interno'},'AAA+BBB=='),[])
        url = pedir.call_args.args[0]
        self.assertIn('AAA%2BBBB%3D%3D',url)
