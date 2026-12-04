import io
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

PAINEL = Path(__file__).resolve().parents[1] / 'painel'
sys.path.insert(0, str(PAINEL))
from marketing_conteudo import API, MAX_CORPO, CalendarioEditorial, Conflito, instalar


CONTEUDO = {
    'titulo': 'Campanha de verão', 'canal': 'instagram', 'formato': 'carrossel',
    'status': 'planejado', 'data': '2028-02-29', 'hora': '09:15',
    'briefing': 'Explicar como funciona a oferta.', 'texto': 'Abra a primeira tela.\nDepois, veja as opções.',
}


class TestCalendarioEditorial(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.caminho = Path(pasta.name) / 'editorial.db'
        self.calendario = CalendarioEditorial(self.caminho)

    def test_salvamento_repeticao_e_consulta_por_filtros(self):
        id_ = 'a' * 32
        primeiro = self.calendario.alterar('p:1', 'salvar', id_, 0, CONTEUDO)
        reaberto = CalendarioEditorial(self.caminho)
        self.assertEqual(reaberto.alterar('p:1', 'salvar', id_, 0, CONTEUDO), primeiro)
        self.assertEqual(reaberto.obter('p:1', id_)['briefing'], CONTEUDO['briefing'])
        self.assertEqual(reaberto.obter('p:1', id_)['texto'], CONTEUDO['texto'])
        resumos = reaberto.listar('p:1', '2028-02', 'instagram', 'planejado')
        self.assertEqual([c['id'] for c in resumos], [id_])
        self.assertNotIn('texto', resumos[0])
        self.assertEqual(reaberto.listar('p:1', '2028-02', 'linkedin'), [])
        self.assertEqual(reaberto.listar('p:1', '2028-02', status='rascunho'), [])
        self.assertEqual(reaberto.listar('p:1', '2028-03'), [])
        with self.assertRaises(Conflito):
            reaberto.alterar('p:1', 'salvar', id_, 0, dict(CONTEUDO, titulo='Outro título'))

    def test_privacidade_conflito_e_arquivamento_reversivel(self):
        item = self.calendario.alterar('p:1', 'salvar', None, 0, CONTEUDO)
        id_ = item['id']
        self.assertEqual(self.calendario.listar('p:2', '2028-02'), [])
        with self.assertRaises(FileNotFoundError):
            self.calendario.obter('p:2', id_)
        with self.assertRaises(FileNotFoundError):
            self.calendario.alterar('p:2', 'arquivar', id_, 1, {})
        self.calendario.alterar('p:1', 'salvar', id_, 1, dict(CONTEUDO, status='rascunho', data='', hora=''))
        with self.assertRaises(Conflito):
            self.calendario.alterar('p:1', 'salvar', id_, 1, CONTEUDO)
        self.assertEqual(self.calendario.listar('p:1', '2028-02', sem_data=True)[0]['id'], id_)
        arquivado = self.calendario.alterar('p:1', 'arquivar', id_, 2, {})
        self.assertEqual(self.calendario.listar('p:1', '2028-02', sem_data=True), [])
        self.assertEqual(self.calendario.listar('p:1', '2028-02', status='arquivado', sem_data=True)[0]['id'], id_)
        self.calendario.alterar('p:1', 'restaurar', id_, arquivado['revisao'], {})
        self.assertEqual(self.calendario.obter('p:1', id_)['status'], 'rascunho')
        self.assertEqual(self.calendario.obter('p:1', id_)['texto'], CONTEUDO['texto'])

    def test_recusa_data_hora_e_status_invalidos(self):
        for alteracao in ({'data': '2027-02-29'}, {'hora': '24:00'}, {'data': ''},
                          {'data': '', 'hora': '', 'status': 'planejado'}, {'status': 'enviar'},
                          {'texto': '\ud800'}, {'canal': 'provedor-nao-previsto'}):
            with self.subTest(alteracao=alteracao), self.assertRaises(ValueError):
                self.calendario.alterar('dono', 'salvar', None, 0, dict(CONTEUDO, **alteracao))
        self.assertEqual(self.calendario.listar('dono', '2028-02'), [])


class TestRotasMarketing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        (pasta / 'marketing_conteudo.html').write_text((PAINEL / 'marketing_conteudo.html').read_text(encoding='utf-8'), encoding='utf-8')
        self.chamadas = []

        class Handler:
            def __init__(self, path, quem, pedido, passa):
                self.path = path
                self._ac_quem = quem
                self.passa = passa
                raw = json.dumps(pedido).encode() if pedido is not None else b''
                self.rfile = io.BytesIO(raw)
                self.headers = {'Content-Length': str(len(raw))}
                self.close_connection = False
                self.portaria_chamadas = []

            def portaria(self, post):
                self.portaria_chamadas.append(post)
                return self.passa

            def json(self, dados, codigo, extra):
                return codigo, dados, extra

            def enviar(self, codigo, html, tipo, extra):
                return codigo, html, extra

            def do_GET(self):
                return 'get original'

            def do_POST(self):
                return 'post original'

        @contextmanager
        def recurso(nome):
            self.chamadas.append(nome)
            yield

        def ia(instrucao, dados, limite):
            self.chamadas.append(json.loads(dados))
            return 'Um rascunho de exemplo.'

        g = {'AQUI': pasta, 'CONTA_ID': 'principal-teste', 'csp_com_scripts': lambda html: 'csp-de-teste',
             '_acessos_mod': SimpleNamespace(nivel=lambda quem, area: quem['regras'].get(area, 0)),
             'ia_chamar': ia, '_ia_uso_recurso': recurso}
        instalar(Handler, g)
        self.Handler = Handler

    @staticmethod
    def pessoa(id_, campanhas, ia=0):
        return {'tipo': 'pessoa', 'pessoa': {'id': id_}, 'regras': {'campanhas': campanhas, 'ia': ia}}

    def test_portaria_permissoes_csp_e_limite_de_corpo(self):
        leitor = self.pessoa(1, 1)
        pagina = self.Handler('/marketing', leitor, None, True)
        codigo, html, cab = pagina.do_GET()
        self.assertEqual(codigo, 200)
        self.assertIn('Produção de conteúdo', html)
        self.assertIn('principal-teste', html)
        self.assertEqual(cab['Content-Security-Policy'], 'csp-de-teste')
        self.assertEqual(pagina.portaria_chamadas, [False])
        self.assertEqual(self.Handler(API, leitor, None, True).do_GET()[1]['permissoes'], {'editar': False, 'ia': False})
        self.assertEqual(self.Handler(API, self.pessoa(2, 0), None, True).do_GET()[0], 403)
        self.assertIsNone(self.Handler(API, leitor, None, False).do_GET())
        self.assertEqual(self.Handler('/api/outra-rota', leitor, None, True).do_GET(), 'get original')
        pedido = {'acao': 'salvar', **CONTEUDO}
        bloqueado = self.Handler(API, leitor, pedido, True)
        self.assertEqual(bloqueado.do_POST()[0], 403)
        self.assertTrue(bloqueado.close_connection)
        grande = self.Handler(API, self.pessoa(3, 2), pedido, True)
        grande.headers['Content-Length'] = str(MAX_CORPO + 1)
        self.assertEqual(grande.do_POST()[0], 400)
        self.assertTrue(grande.close_connection)

    def test_ia_usa_apenas_briefing_e_permissoes_sem_salvar(self):
        pedido = {'acao': 'gerar_ia', **CONTEUDO}
        self.assertEqual(self.Handler(API, self.pessoa(1, 2), pedido, True).do_POST()[0], 403)
        self.assertEqual(self.Handler(API, self.pessoa(1, 1, 1), pedido, True).do_POST()[0], 403)
        self.assertEqual(self.chamadas, [])
        autora = self.pessoa(1, 2, 1)
        codigo, resposta, cab = self.Handler(API, autora, pedido, True).do_POST()
        self.assertEqual(codigo, 200)
        self.assertEqual(resposta['texto'], 'Um rascunho de exemplo.')
        self.assertIn('no-store', cab['Cache-Control'])
        self.assertEqual(self.chamadas, ['marketing', {'titulo': CONTEUDO['titulo'], 'canal': 'Instagram',
                                                        'formato': 'Carrossel', 'briefing': CONTEUDO['briefing']}])
        self.assertEqual(self.Handler(API + '?mes=2028-02', autora, None, True).do_GET()[1]['conteudos'], [])


if __name__ == '__main__':
    unittest.main()
