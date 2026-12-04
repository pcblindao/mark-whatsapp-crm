import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
from mapas_mentais import Conflito, MapasMentais, gerar_com_ia


class TestMapasMentais(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.mapas = MapasMentais(Path(pasta.name) / 'mapas.db')
        gif = b'GIF89a' + b'\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x01L\x00;'
        self.mapa = dict(titulo='Funil', nos=[
            dict(id='centro', pai=None, titulo='Venda', x=0, y=0),
            dict(id='proposta', pai='centro', titulo='Proposta', x=200, y=20,
                 imagem='data:image/gif;base64,' + base64.b64encode(gif).decode()),
        ], ligacoes=[dict(a='centro', b='proposta', rotulo='Próximo passo')])

    def test_mapa_privado_preserva_gif_e_conexao(self):
        novo = self.mapas.alterar('p:1', dict(acao='salvar', mapa=self.mapa))
        mapa = self.mapas.obter('p:1', novo['id'])
        self.assertEqual(mapa['nos'][1]['imagem'], self.mapa['nos'][1]['imagem'])
        self.assertEqual(mapa['ligacoes'][0]['rotulo'], 'Próximo passo')
        self.assertEqual(self.mapas.listar('p:2'), [])
        with self.assertRaises(FileNotFoundError):
            self.mapas.obter('p:2', novo['id'])
        with self.assertRaises(FileNotFoundError):
            self.mapas.alterar('p:2', dict(acao='arquivar', **novo))

    def test_revisao_link_e_lixeira(self):
        atual = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        token = self.mapas.alterar('dono', dict(acao='compartilhar', **atual))['partilha']
        self.assertEqual(self.mapas.abrir_partilha(token)['titulo'], 'Funil')
        editado = self.mapas.alterar('dono', dict(acao='salvar', mapa=dict(self.mapa, titulo='Novo nome'), **atual))
        self.assertEqual(self.mapas.abrir_partilha(token)['titulo'], 'Novo nome')
        with self.assertRaises(Conflito):
            self.mapas.alterar('dono', dict(acao='arquivar', **atual))
        lixeira = self.mapas.alterar('dono', dict(acao='arquivar', **editado))
        with self.assertRaises(FileNotFoundError):
            self.mapas.abrir_partilha(token)
        self.assertEqual(len(self.mapas.listar('dono', True)), 1)
        restaurado = self.mapas.alterar('dono', dict(acao='restaurar', **lixeira))
        self.assertEqual(self.mapas.obter('dono', restaurado['id'])['titulo'], 'Novo nome')

    def test_recusa_imagem_incompativel_e_ciclo(self):
        self.mapa['nos'][1]['imagem'] = 'data:image/gif;base64,YWJj'
        with self.assertRaises(ValueError):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        self.mapa['nos'][1].update(imagem='', pai='proposta')
        with self.assertRaises(ValueError):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))

    def test_ia_monta_ramos_com_parentesco(self):
        arvore = {'titulo': 'Venda', 'filhos': [{'titulo': 'Prospecção', 'filhos': [{'titulo': 'Contato'}]},
                                               {'titulo': 'Fechamento', 'nota': 'Registrar o resultado'}]}
        r = gerar_com_ia({'ia_chamar': lambda *_: json.dumps(arvore), '_briefing_json': json.loads}, 'Monte um funil')
        self.assertEqual(r['nos'][2]['pai'], r['nos'][1]['id'])
        self.assertEqual(r['nos'][3]['nota'], 'Registrar o resultado')

    def test_texto_forma_e_link_sao_preservados(self):
        estilos = dict(forma='elipse', fonte='serifa', tamanho=26, alinhar='centro', negrito=False,
                       italico=True, situacao='andamento', link='https://example.com/referencia')
        self.mapa['nos'][0].update(estilos)
        novo = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        central = self.mapas.obter('dono', novo['id'])['nos'][0]
        self.assertEqual({k: central[k] for k in estilos}, estilos)
        self.mapa['nos'][0]['link'] = 'ftp://example.com'
        with self.assertRaises(ValueError):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa, **novo))

    def test_quadro_preserva_itens_livres_imagem_e_tracos(self):
        traco = dict(cor='#765bc3', largura=10, marca=True, pontos=[[10, 20], [110, -22.3]])
        estilos = dict(forma='imagem', livre=True, largura=480, alt='Imagem do funil',
                       travado=True, preencher=True)
        self.mapa['tracos'] = [traco]
        self.mapa['nos'][1].update(estilos)
        self.mapa['nos'].append(dict(id='decisao', pai='centro', titulo='Qualificar',
                                     x=400, y=100, forma='losango', livre=True))
        self.mapa['nos'].append(dict(id='retangulo', pai='centro', titulo='', x=500, y=100,
                                     forma='quadrado', livre=True, largura=80, altura=40))
        self.mapa['nos'][0]['rede'] = 'instagram'
        self.mapa['ligacoes'][0].update(ladoA='cima', ladoB='baixo')
        novo = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        salvo = self.mapas.obter('dono', novo['id'])
        self.assertEqual(salvo['tracos'], [traco])
        self.assertEqual({k: salvo['nos'][1][k] for k in estilos}, estilos)
        self.assertEqual(salvo['nos'][2]['forma'], 'losango')
        self.assertEqual(salvo['nos'][3]['titulo'], '')
        self.assertEqual(salvo['nos'][3]['altura'], 40)
        self.assertEqual(salvo['nos'][0]['rede'], 'instagram')
        self.assertEqual(salvo['ligacoes'][0]['ladoA'], 'cima')
        traco['pontos'][1][0] = float('nan')
        with self.assertRaisesRegex(ValueError, 'Posição de desenho'):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa, **novo))

    def test_vinculo_crm_respeita_conta_dono_e_lixeira(self):
        novo = self.mapas.alterar('p:1', dict(acao='salvar', mapa=self.mapa))
        id_ = novo['id']
        self.mapas.vincular('p:1', id_, 'principal', 'o1')
        self.assertEqual(self.mapas.mapas_da_oportunidade('p:1', 'principal', 'o1')[0]['id'], id_)
        self.assertEqual(self.mapas.mapas_da_oportunidade('p:2', 'principal', 'o1'), [])
        self.assertEqual(self.mapas.mapas_da_oportunidade('p:1', 'secundaria', 'o1'), [])
        with self.assertRaises(FileNotFoundError):
            self.mapas.vincular('p:2', id_, 'principal', 'o2')
        self.mapas.alterar('p:1', dict(acao='arquivar', **novo))
        self.assertEqual(self.mapas.mapas_da_oportunidade('p:1', 'principal', 'o1'), [])
