import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
from mapas_mentais import Conflito, MapasMentais, conversar_com_ia, gerar_com_ia, instalar, validar_acoes_chat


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

    def test_preserva_a_lateral_da_caixa_filha_e_a_caixa_solta(self):
        self.mapa['nos'][1]['lado_pai'] = 'baixo'
        self.mapa['nos'].append(dict(id='caixa-solta', pai='centro', x=400, y=350,
                                     titulo='Outra caixa', livre=True, topico_solto=True))
        r = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        nos = self.mapas.obter('dono', r['id'])['nos']
        self.assertEqual(nos[1]['lado_pai'], 'baixo')
        self.assertTrue(nos[2]['livre'])
        self.assertTrue(nos[2]['topico_solto'])
        self.assertEqual(nos[2]['titulo'], 'Outra caixa')

    def test_anotacao_formatada_preserva_estilo_e_restringe_atributos(self):
        n = self.mapa['nos'][0]
        n.update(nota='Linha 1', cor_texto='#aaf039', cor_icone='#0092fc', nota_formatada=[
            ['b', {}, ['Linha 1']],
            ['br', {}, []],
            ['font', {'face': 'Georgia', 'color': '#FF00DD', 'size': '5', 'style': 'x'}, ['Texto']],
            ['a', {'href': 'javascript:alert(1)', 'onclick': 'x'}, ['Inválido']],
            ['a', {'href': 'https://example.com/nota', 'target': 'x'}, ['Válido']],
        ])
        r = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        salvo = self.mapas.obter('dono', r['id'])['nos'][0]
        self.assertEqual(salvo['cor_texto'], '#aaf039')
        self.assertEqual(salvo['cor_icone'], '#0092fc')
        self.assertEqual(salvo['nota_formatada'][2][1], {'face': 'Georgia', 'color': '#ff00dd', 'size': '5'})
        self.assertEqual(salvo['nota_formatada'][3][1], {})
        self.assertEqual(salvo['nota_formatada'][4][1], {'href': 'https://example.com/nota'})
        n['nota_formatada'] = [['iframe', {}, []]]
        with self.assertRaises(ValueError):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))

    def test_pesquisa_web_recebe_apenas_consulta_publica_e_valida_as_fontes(self):
        consultas, entradas = [], []
        def busca(consulta, tipo):
            consultas.append((consulta, tipo))
            return {'status': 'ok', 'texto': 'Pesquisa sintética', 'fontes': [
                {'url': 'javascript:alert(1)', 'titulo': 'Inválida'},
                {'url': 'https://example.com/guia', 'titulo': 'Guia público'},
            ]}

        def ia(_instrucao, payload, _limite):
            entradas.append(json.loads(payload))
            return '{"resposta":"Resposta do teste","acoes":[],"mapa_novo":null}'

        self.mapa['nos'][0]['nota'] = 'Nota privada para contextualização'
        g = {'_briefing_busca_publica': busca, 'ia_chamar': ia, '_briefing_json': json.loads}
        r = conversar_com_ia(g, self.mapa, {'mensagem': 'Pesquise como definir etapas de vendas', 'pesquisar': True})
        self.assertEqual(consultas, [('Pesquise como definir etapas de vendas', 'mapa')])
        self.assertEqual(r['fontes'], [{'url': 'https://example.com/guia', 'titulo': 'Guia público'}])
        self.assertIn('Nota privada', entradas[0]['mapa']['topicos'][0]['nota'])
        self.assertEqual(entradas[0]['pesquisa']['fontes'], r['fontes'])
        with self.assertRaises(ValueError):
            conversar_com_ia(g, self.mapa, {'mensagem': 'Pesquise pessoa@example.com', 'pesquisar': True})
        self.assertEqual(len(consultas), 1)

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

    def test_chat_usa_apenas_contexto_textual_do_mapa_e_selecao(self):
        self.mapa['nos'][1].update(nota='Registrar objeções.', link='https://exemplo.com/dado-externo',
                                   alt='Texto de mídia fora do contexto')
        self.mapa['tracos'] = [{'cor': '#765bc3', 'largura': 5, 'pontos': [[1, 2], [3, 4]]}]
        novo = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        atual = self.mapas.obter('dono', novo['id'])
        chamadas = []

        @contextmanager
        def recurso(nome):
            chamadas.append(nome)
            yield

        def ia(_, contexto, limite):
            chamadas.append(json.loads(contexto))
            return json.dumps({'resposta': 'A próxima etapa é registrar objeções.', 'acoes': [], 'mapa_novo': None})

        g = {'ia_chamar': ia, '_briefing_json': json.loads, '_ia_uso_recurso': recurso}
        resposta = conversar_com_ia(g, atual, {'mensagem': 'Qual é o próximo passo?', 'selecionados': ['proposta', 'de-outro-mapa'],
                                              'historico': [{'autor': 'usuario', 'texto': 'Projeto de vendas'}]})
        self.assertIn('objeções', resposta['resposta'])
        self.assertEqual(chamadas[0], 'mapas')
        entrada = chamadas[1]
        self.assertEqual(entrada['historico'][0]['texto'], 'Projeto de vendas')
        self.assertEqual(entrada['mapa']['selecionados'], ['proposta'])
        topico = entrada['mapa']['topicos'][1]
        self.assertEqual(topico, {'id': 'proposta', 'pai': 'centro', 'titulo': 'Proposta', 'nota': 'Registrar objeções.'})
        self.assertEqual(entrada['mapa']['conexoes'], [{'a': 'centro', 'b': 'proposta', 'rotulo': 'Próximo passo'}])
        serializado = json.dumps(entrada)
        for valor in ('imagem', 'data:image', 'tracos', 'partilha', 'https://exemplo.com', 'de-outro-mapa'):
            self.assertNotIn(valor, serializado)

    def test_chat_valida_alteracoes_referencias_e_estrutura_do_mapa(self):
        proposta = [
            {'tipo': 'criar_topico', 'id': 'novo-1', 'pai': 'centro', 'titulo': 'Qualificação'},
            {'tipo': 'editar_topico', 'id': 'proposta', 'titulo': 'Preparar proposta', 'nota': 'Validar orçamento.'},
            {'tipo': 'mover_topico', 'id': 'proposta', 'pai': 'novo-1'},
            {'tipo': 'conectar', 'a': 'novo-1', 'b': 'proposta', 'rotulo': 'Apoia'},
            {'tipo': 'conectar', 'a': 'centro', 'b': 'proposta', 'rotulo': 'Depende de'},
            {'tipo': 'renomear_mapa', 'titulo': 'Vendas consultivas'},
            {'tipo': 'organizar', 'disposicao': 'vertical'},
        ]
        mudancas = validar_acoes_chat(self.mapa, proposta)
        id_ = mudancas[0]['id']
        self.assertNotEqual(id_, 'novo-1')
        self.assertEqual(mudancas[2]['pai'], id_)
        self.assertEqual(mudancas[3]['a'], id_)
        self.assertTrue(mudancas[4]['atualizar'])
        self.assertEqual(mudancas[1]['nota'], 'Validar orçamento.')
        self.assertEqual(self.mapa['nos'][1]['titulo'], 'Proposta')
        ciclo = [
            {'tipo': 'criar_topico', 'id': 'filho', 'pai': 'proposta', 'titulo': 'Diagnóstico'},
            {'tipo': 'mover_topico', 'id': 'proposta', 'pai': 'filho'},
        ]
        with self.assertRaisesRegex(ValueError, 'sem ciclos'):
            validar_acoes_chat(self.mapa, ciclo)
        with self.assertRaisesRegex(ValueError, 'não oferece'):
            validar_acoes_chat(self.mapa, [{'tipo': 'excluir_topico', 'id': 'proposta'}])
        with self.assertRaisesRegex(ValueError, 'inexistente'):
            validar_acoes_chat(self.mapa, [{'tipo': 'editar_topico', 'id': 'privado', 'titulo': 'Novo'}])

    def test_chat_pode_propor_um_mapa_novo_sem_grava_lo(self):
        arvore = {'titulo': 'Produto', 'filhos': [{'titulo': 'Público', 'nota': 'Definir o segmento'}]}
        resposta = {'resposta': 'Segue uma estrutura inicial.', 'acoes': [], 'mapa_novo': arvore}
        g = {'ia_chamar': lambda *_: json.dumps(resposta), '_briefing_json': json.loads}
        novo = conversar_com_ia(g, None, {'mensagem': 'Crie um mapa de Produto'})['mapa_novo']
        self.assertEqual(novo['nos'][1]['pai'], novo['nos'][0]['id'])
        self.assertEqual(novo['nos'][1]['nota'], 'Definir o segmento')
        self.assertEqual(self.mapas.listar('dono'), [])

    def test_preenchimento_persiste_sem_cor_e_hex_validado(self):
        self.mapa['nos'][0].update(preenchimento='transparente', cor_personalizada='#000000')
        self.mapa['nos'][1].update(preenchimento='personalizado', cor_personalizada='#D06F5C')
        novo = self.mapas.alterar('dono', dict(acao='salvar', mapa=self.mapa))
        raiz, filho = self.mapas.obter('dono', novo['id'])['nos']
        self.assertEqual((raiz['preenchimento'], raiz['cor_personalizada']), ('transparente', ''))
        self.assertEqual((filho['preenchimento'], filho['cor_personalizada']), ('personalizado', '#d06f5c'))
        filho['cor_personalizada'] = '#D06'
        with self.assertRaisesRegex(ValueError, 'hexadecimal'):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=dict(self.mapa, nos=[raiz, filho]), **novo))
        self.assertEqual(self.mapas.obter('dono', novo['id'])['nos'][1]['cor_personalizada'], '#d06f5c')

    def test_rotas_chat_detectam_conflito_e_respeitam_dono_e_permissao(self):
        pasta = Path(self.mapas.arquivo).parent
        mapas = MapasMentais(pasta / 'mapas_mentais.db')
        atual = mapas.alterar('p:1', dict(acao='salvar', mapa=self.mapa))
        chamadas = []

        class Handler:
            def __init__(self, id_, ia, pedido=None, query=''):
                self.path = '/api/mapas-mentais' + query
                self._ac_quem = {'tipo': 'pessoa', 'pessoa': {'id': id_}, 'ia': ia}
                self.corpo = json.dumps(pedido).encode()
                self.headers = {'Content-Length': str(len(self.corpo))}
                self.rfile = io.BytesIO(self.corpo)

            def do_GET(self):
                raise AssertionError('A rota do mapa não foi reconhecida.')

            do_POST = do_GET

            def portaria(self, post):
                return True

            def json(self, dados, codigo=200):
                return codigo, dados

        def ia(_, contexto, limite):
            chamadas.append(json.loads(contexto))
            mapas.alterar('p:1', dict(acao='salvar', mapa=dict(self.mapa, titulo='Alterado em outra aba'), **atual))
            return json.dumps({'resposta': 'Sugestão',
                               'acoes': [{'tipo': 'editar_topico', 'id': 'proposta', 'titulo': 'Título proposto'}]})

        instalar(Handler, {'AQUI': pasta, 'CONTA_ID': 'teste', '_briefing_json': json.loads, 'ia_chamar': ia,
                           '_acessos_mod': SimpleNamespace(nivel=lambda quem, area: quem['ia'])})
        pedido = dict(acao='chat_ia', mensagem='Edite a proposta', **atual)
        self.assertEqual(Handler(1, 0, pedido).do_POST()[0], 403)
        self.assertEqual(Handler(2, 1, pedido).do_POST()[0], 404)
        self.assertEqual(Handler(1, 1, dict(pedido, revisao=0)).do_POST()[0], 409)
        self.assertEqual(chamadas, [])
        self.assertEqual(Handler(1, 1, pedido).do_POST()[0], 409)
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(mapas.obter('p:1', atual['id'])['nos'][1]['titulo'], 'Proposta')
        self.assertFalse(Handler(1, 0).do_GET()[1]['ia'])
        self.assertTrue(Handler(1, 1).do_GET()[1]['ia'])
        self.assertEqual(Handler(1, 1, query=f'?id={atual["id"]}&revisao=1').do_GET()[0], 409)
        self.assertEqual(Handler(1, 1, query=f'?id={atual["id"]}&revisao=2').do_GET()[0], 200)

    def test_historico_do_chat_e_selecao_de_modelo(self):
        pasta = Path(self.mapas.arquivo).parent
        mapas = MapasMentais(pasta / 'mapas_mentais.db')
        atual = mapas.alterar('p:1', dict(acao='salvar', mapa=self.mapa))
        fontes = [{'url': 'https://example.org', 'titulo': 'Referência'}]
        for i in range(21):
            mapas.registrar_chat('p:1', atual['id'], f'Pergunta {i}',
                                 dict(resposta=f'Resposta {i}', fontes=fontes))
        chamadas = []

        class Handler:
            def __init__(self, pessoa=1, query='', pedido=None, nivel=1):
                self.path = '/api/mapas-mentais' + query
                self._ac_quem = {'tipo': 'pessoa', 'pessoa': {'id': pessoa}, 'ia': nivel}
                corpo = json.dumps(pedido).encode()
                self.headers = {'Content-Length': str(len(corpo))}
                self.rfile = io.BytesIO(corpo)

            def do_GET(self):
                raise AssertionError('A rota do mapa não foi reconhecida.')

            do_POST = do_GET

            def portaria(self, post):
                return True

            def json(self, dados, codigo=200):
                return codigo, dados

        def chamar_modelo(provedor, modelo, chamar):
            chamadas.append((provedor, modelo))
            return chamar()

        def responder(_, entrada, limite):
            historico = json.loads(entrada)['historico']
            self.assertEqual(historico[-1], dict(autor='ia', texto='Resposta 20'))
            self.assertEqual(len(historico), 8)
            return json.dumps(dict(resposta='Última resposta'))

        config = dict(opcoes=[dict(id='openai', nome='OpenAI', conectada=True),
                              dict(id='qwen', nome='Qwen', conectada=False)],
                      modelos={'openai': ['gpt-5', 'gpt-5-mini']}, openai={'modelo': 'gpt-5'})
        instalar(Handler, {'AQUI': pasta, 'CONTA_ID': 'teste', '_briefing_json': json.loads,
                           'ia_chamar': responder, 'ia_chamar_modelo': chamar_modelo,
                           'ia_config_publica': lambda: config,
                           '_acessos_mod': SimpleNamespace(nivel=lambda quem, area: quem['ia'])})
        consulta = f'?chat=1&id={atual["id"]}'
        codigo, conversa = Handler(query=consulta).do_GET()
        self.assertEqual(codigo, 200)
        self.assertEqual([o['modelo'] for o in conversa['opcoes']], ['gpt-5', 'gpt-5-mini'])
        self.assertEqual(len(conversa['turnos']), 20)
        self.assertEqual(conversa['turnos'][0]['fontes'], fontes)
        _, anteriores = Handler(query=consulta+f'&antes={conversa["anterior"]}').do_GET()
        self.assertEqual([t['pergunta'] for t in anteriores['turnos']], ['Pergunta 0'])
        self.assertEqual(Handler(2, consulta).do_GET()[0], 404)
        self.assertEqual(Handler(query=consulta, nivel=0).do_GET()[0], 403)
        link = mapas.alterar('p:1', dict(acao='compartilhar', **atual))['partilha']
        self.assertNotIn('Resposta 20', json.dumps(mapas.abrir_partilha(link)))
        pedido = dict(acao='chat_ia', mensagem='Nova pergunta', **atual)
        self.assertEqual(Handler(pedido=dict(pedido, provedor='qwen')).do_POST()[0], 400)
        self.assertEqual(Handler(pedido=dict(pedido, provedor='openai', modelo='gpt-5-mini')).do_POST()[0], 200)
        self.assertEqual(chamadas, [('openai', 'gpt-5-mini')])
        turnos, _ = mapas.chat('p:1', atual['id'])
        self.assertEqual(turnos[-1]['resposta'], 'Última resposta')
        self.assertEqual(mapas.obter('p:1', atual['id'])['revisao'], atual['revisao'])

    def test_proposta_longa_na_forma_preserva_texto_e_paragrafos(self):
        proposta = 'Proposta comercial\n\n' + ('Integração e implantação do CRM.\n' * 70) + '\nAceite e assinatura ✅'
        forma = dict(id='forma', pai='centro', titulo=proposta, x=400, y=20,
                     forma='texto', livre=True, largura=600, altura=500,
                     entrelinha=165, quebra_automatica=False)
        mapa = dict(self.mapa, nos=[*self.mapa['nos'], forma])
        novo = self.mapas.alterar('dono', dict(acao='salvar', mapa=mapa))
        reaberto = MapasMentais(self.mapas.arquivo).obter('dono', novo['id'])
        self.assertEqual(reaberto['nos'][-1]['titulo'], proposta)
        self.assertEqual(reaberto['nos'][-1]['entrelinha'], 165)
        self.assertIs(reaberto['nos'][-1]['quebra_automatica'], False)
        self.assertEqual(reaberto['nos'][0]['entrelinha'], 122)
        self.assertIs(reaberto['nos'][0]['quebra_automatica'], True)
        for campo, valor in [('entrelinha', 999), ('quebra_automatica', 'false')]:
            anterior = forma[campo]
            forma[campo] = valor
            with self.assertRaisesRegex(ValueError, 'Espaçamento ou quebra de linha inválidos'):
                self.mapas.alterar('dono', dict(acao='salvar', mapa=mapa, **novo))
            forma[campo] = anterior
        forma['titulo'] = 'a' * 12001
        with self.assertRaisesRegex(ValueError, '12000 caracteres'):
            self.mapas.alterar('dono', dict(acao='salvar', mapa=mapa, **novo))
        self.assertEqual(self.mapas.obter('dono', novo['id'])['nos'][-1]['titulo'], proposta)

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
