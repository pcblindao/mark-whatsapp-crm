import base64
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import agentes_importar as imp


def b64(texto):
    return base64.b64encode(texto.encode('utf-8')).decode('ascii')


class ImportarTest(unittest.TestCase):
    def test_texto_simples_e_limite(self):
        r = imp.de_arquivo('C:/pasta/precos.txt', b64('Plano A\r\n\r\n\r\n\r\nR$ 10'))
        self.assertEqual((r['nome'], r['texto'], r['cortado']), ('precos.txt', 'Plano A\n\nR$ 10', False))
        longo = imp.de_arquivo('a.md', b64('x' * 50_000))
        self.assertEqual((len(longo['texto']), longo['cortado']), (imp.MAX_TEXTO, True))

    def test_recusa_formato_vazio_e_dados_invalidos(self):
        for nome, dados in (('foto.png', b64('x')), ('antigo.doc', b64('x')), ('a.txt', ''), ('a.txt', '%%%')):
            with self.subTest(nome=nome, dados=dados), self.assertRaises(ValueError):
                imp.de_arquivo(nome, dados)

    def test_link_tira_codigo_e_aceita_endereco_sem_protocolo(self):
        pedidos = []

        def baixar(url, limite, tipos):
            pedidos.append(url)
            html = '<title>Loja</title><script>var segredo=1</script><style>a{}</style><p>' + 'Atendemos de segunda a sexta. ' * 4
            return html.encode(), 'text/html; charset=utf-8', url

        r = imp.de_link(baixar, 'loja.com.br/preços')
        self.assertEqual(pedidos, ['https://loja.com.br/pre%C3%A7os'])
        self.assertTrue(r['texto'].startswith('Loja\nAtendemos'))
        self.assertNotIn('segredo', r['texto'])

    def test_link_invalido_recusado_ou_sem_texto(self):
        def recusar(*_):
            raise ValueError('endereço não permitido')

        for endereco in ('file:///etc/passwd', 'http://localhost', 'https://user:senha@site.com', 'dois sites.com'):
            with self.subTest(endereco=endereco), self.assertRaisesRegex(ValueError, 'endereço completo'):
                imp.de_link(recusar, endereco)
        with self.assertRaisesRegex(ValueError, 'não permitido'):
            imp.de_link(recusar, 'http://10.0.0.1/')
        with self.assertRaisesRegex(ValueError, 'quase não tem texto'):
            imp.de_link(lambda u, *_: (b'<div id="app"></div>', 'text/html', u), 'https://site.com')
        with self.assertRaisesRegex(ValueError, 'não é uma página'):
            imp.de_link(lambda u, *_: (b'\x89PNG', 'image/png', u), 'https://site.com/a.png')


if __name__ == '__main__':
    unittest.main()
