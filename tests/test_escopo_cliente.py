import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import Mock, patch

from painel import escopo_cliente as escopo


class EscopoClienteTest(unittest.TestCase):
    def test_usa_apenas_a_conversa_e_relata_midias_analisadas(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = Path(pasta) / 'mensagens.db'
            with sqlite3.connect(banco) as db:
                db.execute('''CREATE TABLE messages (
                    id TEXT, chat_jid TEXT, timestamp TEXT, media_type TEXT,
                    filename TEXT, is_from_me INT, revoked INT)''')
                db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?,?)', [
                    ('voz', 'titular', '2026-12-04 14:01', 'audio', '', 0, 0),
                    ('gravacao', 'alias', '2026-12-04 14:02', 'document', 'demo.MP4', 0, 0),
                    ('revogado', 'titular', '2026-12-04 14:03', 'video', '', 0, 1),
                    ('enviado', 'titular', '2026-12-04 14:04', 'video', '', 1, 0),
                    ('fora', 'outro', '2026-12-04 14:05', 'video', '', 0, 0),
                    ('documento', 'titular', '2026-12-04 14:06', 'document', 'escopo.pdf', 0, 0),
                ])
            db.close()
            transcritos, fases, contexto = {}, [], []

            def solicitar(chat, mid, hora, *, recusar):
                trabalho = Future()
                transcritos[chat, mid] = 'Pedido falado'
                trabalho.set_result(None)
                return 'trabalho', trabalho

            enfileirar = Mock(side_effect=solicitar)
            g = {
                'MSG_DB': banco, 'ro': sqlite3.connect, 'colunas_novas': lambda _: True,
                'jids_da_conversa': lambda _: ['titular', 'alias'],
                '_ler_transcricao_audio': lambda chat, mid: transcritos.get((chat, mid)),
                '_solicitar_transcricao_audio': enfileirar,
                '_briefing_contexto': lambda _: ('Texto da conversa e pedido falado', 2, 2),
                '_briefing_json': json.loads,
            }

            def ia(_instrucao, dados, _limite):
                contexto.append(json.loads(dados))
                return json.dumps({'objetivo': 'Revisar a integração', 'pendencias': ['Validar escopo']})

            g['ia_chamar'] = ia
            leitura = {'nome': 'demo.MP4', 'quadros_analisados': 5, 'fala': [], 'partes_de_audio': 1}
            with patch.object(escopo, 'analisar_video', return_value=leitura) as analisar:
                resultado = escopo.montar_escopo(g, 'titular', fases.append, None, None)

            enfileirar.assert_called_once_with('titular', 'voz', '2026-12-04 14:01', recusar=False)
            analisar.assert_called_once_with(g, ('gravacao', 'alias', '2026-12-04 14:02', 'demo.MP4'), None, None)
            self.assertEqual(resultado['objetivo'], 'Revisar a integração')
            self.assertEqual(resultado['pendencias'], ['Validar escopo'])
            self.assertEqual(resultado['cobertura'], {
                'mensagens': 2, 'mensagens_total': 2, 'audios': 1, 'audios_total': 1,
                'videos': 1, 'videos_total': 1, 'quadros': 5, 'videos_com_fala': 0,
                'partes_de_audio_ausentes': 1,
            })
            self.assertIn('pedido falado', contexto[0]['mensagens'])
            self.assertEqual(contexto[0]['videos'], [leitura])
            self.assertEqual(len(fases), 3)

    def test_pergunta_busca_trechos_antigos_e_responde_so_com_a_conversa(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = Path(pasta) / 'mensagens.db'
            with sqlite3.connect(banco) as db:
                db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, timestamp TEXT, content TEXT, is_from_me INT, revoked INT)')
                db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?)', [
                    ('a', 'titular', '2026-01-02 10:00', 'Meu email do sócio é socio@exemplo.com', 0, 0),
                    ('b', 'titular', '2026-01-03 10:00', 'email apagado socio@velho.com', 0, 1),
                    ('c', 'outro', '2026-01-04 10:00', 'email de outra conversa', 0, 0),
                ])
            db.close()
            enviados = []
            g = {'MSG_DB': banco, 'ro': sqlite3.connect, 'colunas_novas': lambda _: True,
                 'jids_da_conversa': lambda _: ['titular'],
                 '_briefing_contexto': lambda _: ('[z | 2026-12-01 09:00 | Cliente] bom dia', 1, 1),
                 'ia_chamar': lambda i, d, n: enviados.append(json.loads(d)) or ' Em 02/01 10:00 o Cliente passou socio@exemplo.com '}
            resposta, cobertura, acao = escopo.responder_pergunta(g, 'titular', 'Qual o email do sócio?', [])
            self.assertIsNone(acao)
            self.assertIn('socio@exemplo.com', resposta)
            trechos = enviados[0]['trechos_que_citam_a_pergunta']
            self.assertIn('socio@exemplo.com', trechos)
            self.assertNotIn('velho', trechos)
            self.assertNotIn('outra conversa', trechos)
            self.assertEqual(cobertura, {'mensagens': 1, 'mensagens_total': 1})
            g['_briefing_contexto'] = lambda _: ('', 0, 0)
            with self.assertRaises(ValueError):
                escopo.responder_pergunta(g, 'titular', 'xyz?', [])

    def test_valida_resposta_estruturada(self):
        with self.assertRaises(ValueError):
            escopo.normalizar_resultado({'objetivo': '  '})
        resultado = escopo.normalizar_resultado({'objetivo': ' Projeto ', 'pendencias': [' A ', {}, ''], 'requisitos': 'texto'})
        self.assertEqual(resultado['pendencias'], ['A'])
        self.assertEqual(resultado['requisitos'], [])


class AgendarPorPerguntaTest(unittest.TestCase):
    def test_acao_de_agendar_so_vale_completa_e_usa_email_do_contato(self):
        bruto = json.dumps({'resposta': 'Vou agendar segunda 10h.', 'acao': {
            'tipo': 'agendar', 'titulo': 'Reunião com Cliente Exemplo', 'data': '2026-12-07', 'hora': '10:00',
            'duracao_min': 45, 'email': 'invalido'}})
        resposta, acao = escopo.interpretar_resposta(bruto)
        self.assertEqual(resposta, 'Vou agendar segunda 10h.')
        self.assertEqual((acao['data'], acao['hora'], acao['duracao_min'], acao['emails']), ('2026-12-07', '10:00', 45, []))
        varios = json.dumps({'resposta': 'ok', 'acao': {'tipo': 'agendar', 'titulo': 'X', 'data': '2026-12-07', 'hora': '10:00',
            'emails': ['a@ex.com', 'B@ex.com', 'a@ex.com', 'ruim'], 'email': 'b@ex.com'}})
        self.assertEqual(escopo.interpretar_resposta(varios)[1]['emails'], ['a@ex.com', 'B@ex.com'])
        incompleta = json.dumps({'resposta': 'Qual horário?', 'acao': {'tipo': 'agendar', 'titulo': 'X', 'data': '2026-12-07'}})
        self.assertEqual(escopo.interpretar_resposta(incompleta), ('Qual horário?', None))
        self.assertEqual(escopo.interpretar_resposta('Texto simples'), ('Texto simples', None))
        outra = json.dumps({'resposta': 'ok', 'acao': {'tipo': 'apagar'}})
        self.assertEqual(escopo.interpretar_resposta(outra), ('ok', None))


class ConvidadosTest(unittest.TestCase):
    def test_lista_de_convidados_aceita_varios_sem_repetir(self):
        from painel.agendamento import lista_emails
        self.assertEqual(lista_emails('a@ex.com, B@ex.com; a@ex.com  ruim c@ex.org'), ['a@ex.com', 'B@ex.com', 'c@ex.org'])
        self.assertEqual(lista_emails(''), [])
        self.assertEqual(len(lista_emails(' '.join(f'u{i}@ex.com' for i in range(30)))), 10)


class AcaoMensagemTest(unittest.TestCase):
    def test_mensagem_agendada_valida_e_invalida(self):
        from painel import escopo_cliente as e
        ok = e._acao_valida({'tipo': 'mensagem', 'texto': ' Oi! ', 'data': '2026-12-07', 'hora': '09:02', 'repetir': 'x'})
        self.assertEqual(ok, {'tipo': 'mensagem', 'texto': 'Oi!', 'data': '2026-12-07', 'hora': '09:02', 'repetir': ''})
        self.assertIsNone(e._acao_valida({'tipo': 'mensagem', 'texto': '', 'data': '2026-12-07', 'hora': '09:02'}))
        self.assertIsNone(e._acao_valida({'tipo': 'mensagem', 'texto': 'a', 'data': 'segunda', 'hora': '9h'}))
        r, a = e.interpretar_resposta('{"resposta":"ok","acao":{"tipo":"mensagem","texto":"Oi","data":"2026-12-07","hora":"09:02"}}')
        self.assertEqual(a['tipo'], 'mensagem')
