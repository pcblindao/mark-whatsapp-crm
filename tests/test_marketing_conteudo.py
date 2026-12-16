import base64
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

PAINEL = Path(__file__).resolve().parents[1] / 'painel'
sys.path.insert(0, str(PAINEL))
from marketing_conteudo import API, MAX_CORPO, MAX_VIDEO, CalendarioEditorial, Conflito, instalar


CONTEUDO = {
    'titulo': 'Campanha de verão', 'canal': 'instagram', 'formato': 'carrossel',
    'status': 'planejado', 'data': '2028-02-29', 'hora': '09:15',
    'briefing': 'Explicar como funciona a oferta.', 'texto': 'Abra a primeira tela.\nDepois, veja as opções.',
}
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jkioAAAAASUVORK5CYII=')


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

    def test_vinculo_de_gravacao_preserva_roteiro_e_impede_repeticao(self):
        c = self.calendario
        primeiro = c.alterar('dono', 'salvar', None, 0, CONTEUDO)
        segundo = c.alterar('dono', 'salvar', None, 0, CONTEUDO)
        tarefa = {'id': 'tarefa-a', 'notas': CONTEUDO['texto']}
        with self.assertRaises(Conflito):
            c.vincular_gravacao('dono', primeiro['id'], 1, dict(tarefa, notas='Outro roteiro'))
        vinculado = c.vincular_gravacao('dono', primeiro['id'], 1, tarefa)
        self.assertEqual(c.vincular_gravacao('dono', primeiro['id'], 1, tarefa), vinculado)
        with self.assertRaises(Conflito):
            c.vincular_gravacao('dono', segundo['id'], 1, tarefa)
        alterado = c.alterar('dono', 'salvar', primeiro['id'], vinculado['revisao'],
                             dict(CONTEUDO, texto='Edição pelo campo antigo'))
        self.assertEqual(alterado['tarefa_id'], tarefa['id'])
        self.assertEqual(alterado['texto'], CONTEUDO['texto'])

    def test_excluir_remove_apenas_o_cartao_confirmado_e_seus_anexos(self):
        c = self.calendario
        id_ = c.alterar('dono', 'salvar', None, 0, CONTEUDO)['id']
        midia = 'a' * 32
        anexado = c.alterar_midia('dono', id_, midia, 1, 'capa.png', PNG)
        outro = c.alterar('p:1', 'salvar', id_, 0, CONTEUDO)
        c.alterar_midia('p:1', id_, midia, outro['revisao'], 'capa.png', PNG)
        with self.assertRaises(Conflito):
            c.alterar('dono', 'excluir', id_, 1, {})
        self.assertEqual(c.midia('dono', id_, midia, '')[1], PNG)
        self.assertEqual(c.alterar('dono', 'excluir', id_, anexado['revisao'], {}), {'id': id_})
        with self.assertRaises(FileNotFoundError):
            c.obter('dono', id_)
        with self.assertRaises(FileNotFoundError):
            c.midia('dono', id_, midia, '')
        self.assertEqual(c.midia('p:1', id_, midia, '')[1], PNG)

    def test_excluir_protege_cartao_com_gravacao_vinculada(self):
        c = self.calendario
        id_ = c.alterar('dono', 'salvar', None, 0, CONTEUDO)['id']
        vinculado = c.vincular_gravacao('dono', id_, 1, {'id': 'tarefa-a', 'notas': CONTEUDO['texto']})
        with self.assertRaises(Conflito):
            c.alterar('dono', 'excluir', id_, vinculado['revisao'], {})
        arquivado = c.alterar('dono', 'arquivar', id_, vinculado['revisao'], {})
        with self.assertRaises(Conflito):
            c.alterar('dono', 'excluir', id_, arquivado['revisao'], {})

    def test_recusa_data_hora_e_status_invalidos(self):
        for alteracao in ({'data': '2027-02-29'}, {'hora': '24:00'}, {'data': ''},
                          {'data': '', 'hora': '', 'status': 'planejado'}, {'status': 'enviar'},
                          {'texto': '\ud800'}, {'canal': 'provedor-nao-previsto'}):
            with self.subTest(alteracao=alteracao), self.assertRaises(ValueError):
                self.calendario.alterar('dono', 'salvar', None, 0, dict(CONTEUDO, **alteracao))
        self.assertEqual(self.calendario.listar('dono', '2028-02'), [])

    def test_migra_quadro_preservando_status_data_roteiro_e_arquivo(self):
        antigo = self.caminho.with_name('antigo.db')
        id_ = 'a' * 32
        campos = ('titulo', 'canal', 'formato', 'status', 'data', 'hora', 'briefing', 'texto')
        with sqlite3.connect(antigo) as banco:
            banco.execute('''CREATE TABLE conteudo_editorial (
                dono TEXT, id TEXT, revisao INTEGER, titulo TEXT, canal TEXT, formato TEXT, status TEXT,
                data TEXT, hora TEXT, briefing TEXT, texto TEXT, arquivado INTEGER,
                criado TEXT, atualizado TEXT, PRIMARY KEY (dono, id))''')
            banco.execute('INSERT INTO conteudo_editorial VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                          ('p:1', id_, 4, *(CONTEUDO[c] for c in campos), 1, '2026-12-04', '2026-12-04'))
        banco.close()
        calendario = CalendarioEditorial(antigo)
        item = calendario.obter('p:1', id_)
        self.assertEqual((item['revisao'], item['coluna'], item['plataformas']), (4, 'planejado', ['instagram']))
        self.assertEqual((item['status'], item['data'], item['texto'], item['arquivado']),
                         ('planejado', CONTEUDO['data'], CONTEUDO['texto'], 1))
        novas = [{'id': 'd' * 32, 'nome': 'Produção'}, {'id': 'ideia', 'nome': 'Pautas'}]
        destinos = dict.fromkeys(['rascunho', 'revisao', 'planejado', 'publicado'], novas[0]['id'])
        with self.assertRaises(ValueError):
            calendario.salvar_quadro('p:1', 0, novas, {})
        atualizado = calendario.salvar_quadro('p:1', 0, novas, destinos)
        self.assertEqual(atualizado['colunas'], novas)
        item = CalendarioEditorial(antigo).obter('p:1', id_)
        self.assertEqual((item['coluna'], item['revisao'], item['status'], item['data'], item['arquivado']),
                         (novas[0]['id'], 5, 'planejado', CONTEUDO['data'], 1))
        self.assertEqual(calendario.quadro('p:2')['revisao'], 0)
        with self.assertRaises(Conflito):
            calendario.salvar_quadro('p:1', 0, novas, destinos)

    def test_mover_card_preserva_estados_e_filtra_todas_as_plataformas(self):
        item = self.calendario.alterar('p:1', 'salvar', None, 0,
                                      dict(CONTEUDO, plataformas=['instagram', 'youtube']))
        outro = self.calendario.alterar('p:1', 'salvar', None, 0, dict(CONTEUDO, status='ideia', data='', hora=''))
        movido = self.calendario.alterar('p:1', 'mover', item['id'], item['revisao'], {'coluna': 'revisao'})
        self.assertEqual((movido['coluna'], movido['status'], movido['data'], movido['texto']),
                         ('revisao', 'planejado', CONTEUDO['data'], CONTEUDO['texto']))
        with self.assertRaises(Conflito):
            self.calendario.alterar('p:1', 'mover', item['id'], item['revisao'], {'coluna': 'ideia'})
        with self.assertRaises(FileNotFoundError):
            self.calendario.alterar('p:2', 'mover', item['id'], movido['revisao'], {'coluna': 'ideia'})
        itens = self.calendario.listar('p:1', '2026-12', kanban=True)
        self.assertEqual([c['id'] for c in itens], [outro['id'], item['id']])
        filtrados = self.calendario.listar('p:1', '2026-12', canal='youtube', status='planejado', kanban=True)
        self.assertEqual([c['id'] for c in filtrados], [item['id']])
        self.assertEqual(filtrados[0]['plataformas'], ['instagram', 'youtube'])
        self.assertEqual(self.calendario.listar('p:1', '2026-12', canal='youtube'), [])
        self.assertEqual(self.calendario.listar('p:1', '2028-02', canal='youtube')[0]['id'], item['id'])

    def test_midia_privada_e_persistente_com_revisao_e_limites(self):
        id_ = self.calendario.alterar('p:1', 'salvar', None, 0, CONTEUDO)['id']
        self.calendario.alterar_midia('p:1', id_, 'a' * 32, 1, 'capa.png', PNG)
        video = b'\0\0\0 ftypisom' + b'\0' * 20
        anexado = self.calendario.alterar_midia('p:1', id_, 'b' * 32, 2, 'roteiro.mp4', video)
        quadro = self.calendario.listar('p:1', '2028-02', kanban=True)
        self.assertEqual((quadro[0]['imagens'], quadro[0]['videos']), (1, 1))
        self.assertEqual([m['mime'] for m in anexado['midias']], ['image/png', 'video/mp4'])
        reaberto = CalendarioEditorial(self.caminho)
        self.assertEqual(reaberto.midia('p:1', id_, 'a' * 32, 'bytes=0-7')[:3], (206, PNG[:8], 'image/png'))
        self.assertEqual(reaberto.midia('p:1', id_, 'a' * 32, 'bytes=900-')[0], 416)
        with self.assertRaises(FileNotFoundError):
            reaberto.midia('p:2', id_, 'a' * 32, '')
        with self.assertRaises(ValueError):
            reaberto.alterar_midia('p:1', id_, 'c' * 32, 3, 'script.html', b'<html>')
        with self.assertRaises(Conflito):
            reaberto.alterar_midia('p:1', id_, 'a' * 32, 2)
        removido = reaberto.alterar_midia('p:1', id_, 'a' * 32, 3)
        self.assertEqual([m['id'] for m in removido['midias']], ['b' * 32])
        with self.assertRaises(FileNotFoundError):
            reaberto.midia('p:1', id_, 'a' * 32, '')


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

    def test_api_anexos_com_privacidade_e_portaria(self):
        autora, leitor, terceiro = self.pessoa(1, 2), self.pessoa(1, 1), self.pessoa(2, 2)
        item = self.Handler(API, autora, {'acao':'salvar', **CONTEUDO}, True).do_POST()[1]['conteudo']
        id_, midia = item['id'], 'e' * 32
        url = API + f'?anexo=1&id={id_}&midia={midia}&revisao=1'

        def upload(quem, tamanho=len(PNG)):
            req = self.Handler(url, quem, None, True)
            req.headers.update({'Content-Length': str(tamanho), 'X-Mark-Arquivo': 'foto%20privada.png'})
            req.rfile = io.BytesIO(PNG)
            return req.do_POST()

        self.assertEqual(upload(leitor)[0], 403)
        self.assertEqual(upload(terceiro)[0], 404)
        self.assertEqual(upload(autora, MAX_VIDEO + 1)[0], 400)
        resp = upload(autora)
        self.assertEqual(resp[0], 200)
        self.assertEqual(resp[1]['conteudo']['midias'][0]['nome'], 'foto privada.png')
        download = API + f'?id={id_}&midia={midia}'
        self.assertEqual(self.Handler(download, terceiro, None, True).do_GET()[0], 404)
        req = self.Handler(download, leitor, None, True)
        req.headers['Range'] = 'bytes=-5'
        code, corpo, headers = req.do_GET()
        self.assertEqual((code, corpo), (206, PNG[-5:]))
        self.assertEqual(headers['Cache-Control'], 'no-store, private')
        removido = {'acao':'retirar_midia', 'id':id_, 'midia':midia, 'revisao':2}
        self.assertEqual(self.Handler(API, leitor, removido, True).do_POST()[0], 403)
        self.assertEqual(self.Handler(API, autora, removido, True).do_POST()[0], 200)


if __name__ == '__main__':
    unittest.main()
