import json
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
import agentes


class AtendimentoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.loja = agentes.Agentes(Path(temp.name) / 'agentes.db')
        self.msg_db = Path(temp.name) / 'mensagens.db'
        with closing(sqlite3.connect(self.msg_db)) as db, db:
            db.execute('CREATE TABLE messages (id, chat_jid, content, media_type, timestamp, is_from_me, revoked)')
        self.zona = timezone(timedelta(hours=-3))
        self.jid = '5511000000001@s.whatsapp.net'
        self.now = int(time.time())
        self.respostas, self.rascunhos, self.prompts = [], [], []
        self.modelo = dict(provedor='openai', modelo='modelo-sintetico')
        self.config = dict(self.modelo, nome='Atendimento', objetivo='Responder dúvidas', base='Entrega em 3 dias.',
                           modo='revisao')
        self.numero = '5511000000081'
        self.conexao = dict(numero=self.numero, conectado=True, desde=self.now - 60)
        self.g = {
            'MSG_DB': self.msg_db, 'CAD_TZ': self.zona, 'ro': sqlite3.connect,
            'jids_da_conversa': lambda j: [j], 'tipo_chat': lambda j: 'grupo' if j.endswith('@g.us') else 'individual',
            'oculto': lambda *args: False, 'aliases': lambda: ({}, {}), 'config': dict,
            '_cad_ts': lambda s: datetime.fromisoformat(s).replace(tzinfo=self.zona).timestamp(),
            '_norm_auto': str.lower,
            '_tem_palavra': lambda text, terms: any(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', text) for t in terms),
            'ia_chamar': self.ia, 'ia_chamar_modelo': self.provedor,
            'rascunhos_salvar': self.rascunhos.append, 'enviar_mensagem': self.enviar,
            'CONTA_ID': 'conta2', '_cn_identidade': lambda _: self.conexao,
        }

    def provedor(self, prov, mod, chamada, *, sistema):
        self.assertEqual((prov, mod), (self.modelo['provedor'], self.modelo['modelo']))
        self.assertIn('Entrega em 3 dias.', sistema)
        return chamada()

    def ia(self, _, contexto, _limite):
        self.prompts.append(json.loads(contexto))
        return '{"acao":"responder","texto":"O prazo é de 3 dias."}'

    def enviar(self, dados):
        self.respostas.append(dados)
        id_ = f'enviado-{len(self.respostas)}'
        self.msg(id_, dados['texto'], self.now + 1, enviado=True)
        return {'success': True, 'id': id_}

    def msg(self, id_, texto, ts, *, jid=None, media='', enviado=False):
        quando = datetime.fromtimestamp(ts, self.zona).strftime('%Y-%m-%d %H:%M:%S')
        with closing(sqlite3.connect(self.msg_db)) as db, db:
            db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?,0)',
                       (id_, jid or self.jid, texto, media, quando, int(enviado)))

    def criar(self, **cfg):
        return self.loja.salvar(agentes.validar(dict(self.config, **cfg), [self.modelo]), '', 0,
                                conexao=self.numero_conectado)

    def numero_conectado(self):
        return agentes.numero_conectado(self.conexao)

    def ativar(self, item):
        with patch.object(agentes.time, 'time', return_value=self.now - 40):
            return self.loja.ativar(item['id'], item['revisao'], True, [self.modelo], conexao=self.numero_conectado)

    def tick(self):
        with patch.object(agentes.time, 'time', return_value=self.now):
            agentes.rodar(self.loja, self.g)

    def test_impede_dois_agentes_padrao_e_edicao_concorrente(self):
        primeiro = self.ativar(self.criar())
        segundo = self.criar(nome='Segundo agente')
        with self.assertRaises(agentes.Conflito):
            self.ativar(segundo)
        with self.assertRaises(agentes.Conflito):
            self.loja.salvar(self.config, primeiro['id'], primeiro['revisao'])
        self.loja.ativar(primeiro['id'], primeiro['revisao'], False, [])
        self.assertTrue(self.ativar(segundo)['ativo'])

    def test_rota_especifica_tem_prioridade_e_ausencia_de_numero_usa_padrao(self):
        padrao = self.ativar(self.criar(nome='Recepção'))
        especifico = self.ativar(self.criar(nome='Suporte', numeros='5511000000001'))
        self.ativar(self.criar(nome='Vendas', numeros='5511000000003'))
        with self.assertRaisesRegex(agentes.Conflito, 'Suporte'):
            self.ativar(self.criar(nome='Dupla cobertura', numeros='5511000000001'))
        self.msg('m1', 'Qual é o prazo?', self.now - 12)
        self.msg('m2', 'Qual é o prazo?', self.now - 10, jid='5511000000002@s.whatsapp.net')
        self.tick()
        historico = {item['jid']: item['agente'] for item in self.loja.atividade()['historico']}
        self.assertEqual(historico, {self.jid: especifico['id'], '5511000000002@s.whatsapp.net': padrao['id']})
        self.assertEqual(len(self.rascunhos), 2)

    def test_numero_do_agente_e_o_da_conexao_nao_o_do_contato(self):
        escolhido = self.ativar(self.criar(numero_whatsapp=self.numero, modo='automatico'))
        self.assertEqual(self.loja.listar()[0]['numero_whatsapp'], self.numero)
        self.msg('errado', 'Qual é o prazo?', self.now - 10)
        self.conexao['numero'] = '5511000000082'
        self.tick()
        self.assertFalse(self.prompts or self.respostas)
        self.conexao.update(numero=self.numero, desde=self.now - 9)
        self.tick()
        self.assertFalse(self.prompts or self.respostas)
        self.msg('certo', 'Qual é o prazo?', self.now - 6)
        self.tick()
        self.assertEqual([r['responder'] for r in self.respostas], ['certo'])
        self.assertEqual(self.loja.atividade()['historico'][0]['agente'], escolhido['id'])

    def test_numero_desconectado_ou_trocado_durante_geracao_nao_responde(self):
        for novo_estado in (dict(conectado=False), dict(numero='5511000000082')):
            with self.subTest(estado=novo_estado):
                self.conexao.update(numero=self.numero, conectado=True)
                if not self.loja.listar():
                    self.ativar(self.criar(numero_whatsapp=self.numero))
                self.conexao['conectado'] = False
                self.now += 10
                self.msg(str(self.now), 'Qual é o prazo?', self.now - 6)
                self.tick()
                self.assertFalse(self.rascunhos)
                self.conexao['conectado'] = True

                def mudou(*args):
                    self.conexao.update(novo_estado)
                    return self.ia(*args)

                self.g['ia_chamar'] = mudou
                self.tick()
                self.assertFalse(self.rascunhos or self.respostas)
        self.assertEqual(len(self.prompts), 2)

    def test_legado_sem_numero_continua_respondendo_no_painel_de_origem(self):
        legado = agentes.validar(self.config, [self.modelo])
        legado.pop('canais')
        item = self.loja.salvar(legado, '', 0)
        self.ativar(item)
        self.g.pop('_cn_identidade')
        self.msg('legado', 'Qual é o prazo?', self.now - 6)
        self.tick()
        self.assertNotIn('numero_whatsapp', self.loja.listar()[0])
        self.assertEqual([r['chave'] for r in self.rascunhos], ['agente:legado'])

    def test_valida_vinculo_no_salvamento_e_na_ativacao_preservando_edicao_offline(self):
        for invalido in ('conta2', '5511', '5511000000099'):
            with self.subTest(numero=invalido), self.assertRaises(ValueError):
                self.criar(numero_whatsapp=invalido)
        item = self.criar(numero_whatsapp=self.numero)
        self.conexao['conectado'] = False
        salvo = self.loja.salvar(agentes.validar(self.config, [self.modelo]), item['id'], item['revisao'])
        self.assertEqual(salvo['numero_whatsapp'], self.numero)
        with self.assertRaisesRegex(ValueError, 'Reconecte'):
            self.ativar(salvo)
        social = self.criar(canal='instagram', numero_whatsapp=self.numero)
        self.assertNotIn('numero_whatsapp', social)

    def test_muda_de_conta_em_uma_transacao_e_preserva_identidade(self):
        destino = agentes.Agentes(self.loja.caminho.with_name('destino.db'))
        item = self.ativar(self.criar(numero_whatsapp=self.numero))
        config = agentes.validar(dict(self.config, numero_whatsapp='5511000000082'), [self.modelo])
        with self.assertRaises(agentes.Conflito):
            self.loja.mover(destino.caminho, config, item['id'], item['revisao'])
        self.assertEqual(destino.listar(), [])
        pausado = self.loja.ativar(item['id'], item['revisao'], False, [])
        destino.salvar(self.config, '', 0)
        with closing(destino.db()) as db, db:
            db.execute('UPDATE agentes SET id=?', (item['id'],))
        with self.assertRaises(sqlite3.IntegrityError):
            self.loja.mover(destino.caminho, config, item['id'], pausado['revisao'])
        self.assertEqual(self.loja.listar(), [pausado])
        with closing(destino.db()) as db, db:
            db.execute('DELETE FROM agentes')
        movido = self.loja.mover(destino.caminho, config, item['id'], pausado['revisao'])
        self.assertEqual(self.loja.listar(), [])
        self.assertEqual(destino.listar(), [movido])
        self.assertEqual((movido['id'], movido['revisao'], movido['numero_whatsapp'], movido['ativo']),
                         (item['id'], pausado['revisao'] + 1, '5511000000082', False))

    def test_migracao_remove_indice_antigo_e_preserva_agentes(self):
        agente = self.ativar(self.criar())
        with closing(self.loja.db()) as db, db:
            db.execute('CREATE UNIQUE INDEX agente_ativo ON agentes((1)) WHERE ativo_desde > 0')
        self.loja = agentes.Agentes(self.loja.caminho)
        self.assertEqual(self.loja.listar(), [agente])
        self.assertTrue(self.ativar(self.criar(numeros='5511000000001'))['ativo'])

    def test_canal_social_salva_simula_e_aguarda_integracao_para_ativar(self):
        item = self.criar(canal='messenger', numeros='5511000000001')
        self.assertEqual(item['canal'], 'messenger')
        self.assertEqual(item['numeros'], '')
        self.assertEqual(agentes.responder(self.g, item, [{'origem': 'cliente', 'texto': 'Prazo?'}])[0], 'responder')
        with self.assertRaisesRegex(ValueError, 'integração'):
            self.ativar(item)

    def test_agente_multicanal_preserva_rota_whatsapp_e_leitura_legada(self):
        legado = self.loja.salvar(dict(self.config, canal='messenger'), '', 0)
        self.assertEqual(legado['canais'], ['messenger'])
        agente = self.ativar(self.criar(canais=['instagram', 'whatsapp', 'messenger'],
                                      numeros='5511000000001'))
        self.assertEqual(agente['canais'], ['whatsapp', 'instagram', 'messenger'])
        salvo = next(item for item in self.loja.listar() if item['id'] == agente['id'])
        self.assertEqual(salvo['canais'], agente['canais'])
        self.msg('m1', 'Qual é o prazo?', self.now - 8)
        self.tick()
        self.assertEqual(self.loja.atividade()['historico'][0]['agente'], agente['id'])
        with self.assertRaisesRegex(agentes.Conflito, 'contatos'):
            self.ativar(self.criar(canais=['whatsapp', 'tiktok'], numeros='5511000000001'))
        for canais in ([], 'whatsapp', ['whatsapp', 'invalido'], [{}]):
            with self.subTest(canais=canais), self.assertRaisesRegex(ValueError, 'canal válido'):
                self.criar(canais=canais)

    def test_disponibilidade_pode_usar_dias_horarios_ou_atender_sempre(self):
        seg_antes = datetime(2026, 12, 7, 7, 59)
        seg_dentro = seg_antes.replace(hour=8, minute=0)
        seg_depois = seg_antes.replace(hour=18, minute=0)
        dom_dentro = seg_dentro - timedelta(days=1)
        momentos = [seg_antes, seg_dentro, seg_depois, dom_dentro]
        intervalo = dict(inicio='08:00', fim='18:00')
        for dados, esperado in (
            ({}, [True, True, True, True]),
            (dict(dias=[0]), [True, True, True, False]),
            (intervalo, [False, True, False, True]),
            (dict(intervalo, dias=[0]), [False, True, False, False]),
        ):
            with self.subTest(dados=dados):
                cfg = agentes.validar(dict(self.config, **dados), [self.modelo])
                self.assertEqual([agentes.horario(cfg, d) for d in momentos], esperado)
        with self.assertRaisesRegex(ValueError, 'intervalo'):
            self.criar(inicio='08:00')

    def test_rascunho_para_a_ultima_mensagem_nova_sem_repetir(self):
        self.ativar(self.criar(numeros='5511000000001'))
        self.msg('antiga', 'Antes da ativação', self.now - 60)
        self.msg('grupo', 'Grupo', self.now - 12, jid='123@g.us')
        self.msg('outro', 'Número externo', self.now - 12, jid='5511000000002@s.whatsapp.net')
        self.msg('m1', 'Olá', self.now - 10)
        self.msg('m2', 'Qual é o prazo?', self.now - 7)
        self.tick()
        self.tick()
        self.assertEqual([r['chave'] for r in self.rascunhos], ['agente:m2'])
        self.assertEqual(self.prompts[0]['mensagens'][-1]['texto'], 'Qual é o prazo?')
        self.assertEqual(self.respostas, [])

    def test_envio_continua_apos_resposta_do_bot_e_pausa_no_pedido_humano(self):
        self.ativar(self.criar(modo='automatico', aviso='Vou chamar a equipe.'))
        self.msg('cliente1', 'Qual é o prazo?', self.now - 8)
        self.tick()
        self.now += 15
        self.msg('cliente2', 'Outra pergunta', self.now - 7)
        self.tick()
        self.now += 15
        self.msg('cliente3', 'quero falar com um atendente', self.now - 7)
        self.tick()
        self.now += 15
        self.msg('cliente4', 'Ainda estou aguardando', self.now - 7)
        self.tick()
        self.assertEqual([r['responder'] for r in self.respostas], ['cliente1', 'cliente2', 'cliente3'])
        self.assertTrue(all(r['sem_ler'] for r in self.respostas))
        self.assertEqual(self.loja.atividade()['fila'][0]['motivo'], 'Solicitação de atendimento humano')
        with patch.object(agentes.time, 'time', return_value=self.now):
            self.loja.retomar(self.jid)
        self.now += 20
        self.msg('cliente5', 'Qual é o prazo mesmo?', self.now - 8)
        self.tick()
        self.assertEqual(self.respostas[-1]['responder'], 'cliente5')

    def test_nao_envia_se_atendente_responder_durante_geracao(self):
        self.ativar(self.criar(modo='automatico'))
        self.msg('cliente', 'Qual é o prazo?', self.now - 8)

        def responde_humano(*args):
            self.msg('manual', 'Aqui é da equipe', self.now, enviado=True)
            return self.ia(*args)

        self.g['ia_chamar'] = responde_humano
        self.tick()
        self.assertEqual(self.respostas, [])

    def test_simula_conversa_sem_usar_respostas_posteriores_nem_enviar(self):
        self.g['api_chats'] = lambda: [
            dict(jid=self.jid, nome='José', tel='5511000000001', tipo='individual', oculto=False),
            dict(jid='2@lid', nome='José privado', tel='', tipo='individual', oculto=True),
            dict(jid='3@g.us', nome='Grupo José', tel='', tipo='grupo', oculto=False),
        ]
        for busca in ('jose', '+55 (11) 00000-0001'):
            self.assertEqual([c['jid'] for c in agentes.buscar_conversas(self.g, busca)], [self.jid])
        self.msg('m1', 'Olá', self.now - 20)
        self.msg('m2', 'Como posso ajudar?', self.now - 15, enviado=True)
        self.msg('m3', 'Qual é o prazo?', self.now - 10)
        self.msg('m4', 'Resposta posterior', self.now - 5, enviado=True)
        cfg = self.criar(modo='automatico')
        self.assertEqual(agentes.simular(self.g, cfg, 'whatsapp', '', self.jid),
                         dict(acao='responder', texto='O prazo é de 3 dias.',
                              entrada=dict(texto='Qual é o prazo?', midia='')))
        self.assertEqual(self.prompts[0]['mensagens'], [
            dict(origem='cliente', texto='Olá'),
            dict(origem='empresa', texto='Como posso ajudar?'),
            dict(origem='cliente', texto='Qual é o prazo?'),
        ])
        with self.assertRaisesRegex(ValueError, 'não está disponível'):
            agentes.simular(self.g, cfg, 'whatsapp', '', '2@lid')
        with self.assertRaisesRegex(ValueError, 'Escolha WhatsApp'):
            agentes.simular(self.g, cfg, 'instagram', '', self.jid)
        self.msg('m5', '', self.now, media='audio')
        self.assertEqual(agentes.simular(self.g, cfg, 'whatsapp', '', self.jid),
                         dict(acao='humano', texto='', entrada=dict(texto='', midia='audio')))
        self.assertEqual(len(self.prompts), 1)
        self.assertFalse(self.respostas or self.rascunhos)

    def test_simula_mensagem_digitada_e_retorna_o_par_para_a_previa(self):
        cfg = self.criar()
        self.assertEqual(agentes.simular(self.g, cfg, 'whatsapp', 'Qual é o prazo?', ''),
                         dict(acao='responder', texto='O prazo é de 3 dias.',
                              entrada=dict(texto='Qual é o prazo?', midia='')))


if __name__ == '__main__':
    unittest.main()
