import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

from painel.crm import CRM
from painel.tarefas import Problema, Tarefas
from painel.tarefas_ia import enviar_notas_pendentes


TITULAR = dict(id="dono", nome="Titular Teste", titular=True, nivel=3, gestor=True,
               conversas=True, proprio=False, atribuido=None)
EQUIPE = dict(TITULAR, id="pessoa-teste", nome="Equipe Teste", titular=False)
JID = "15550000001@s.whatsapp.net"
OUTRO = "15550000002@s.whatsapp.net"
AGORA = datetime.fromisoformat("2030-01-07T12:00:00+00:00")
PRAZO = AGORA + timedelta(minutes=30)
CAMPOS = dict(titulo="Gravar vídeo de teste", notas="Roteiro fictício.\nSegunda linha.",
              prazo="2030-01-07", prazo_hora="09:30")


class TestEnvioNotas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.crm = CRM(self.pasta / "crm-teste.db")
        self.canal = Mock(return_value=(JID, True))
        self.tarefas = self.instancia()
        self.ativo = Mock(return_value=True)
        self.enviar = Mock(return_value={"success": True, "id": "fake-id"})

    def instancia(self, conta="conta-teste"):
        return Tarefas(self.crm, conta, self.pasta / "mensagens-teste.db", canal_proprio=self.canal)

    def listar(self, ator=TITULAR):
        return self.tarefas.listar(ator, agora=AGORA)

    def item(self, ident):
        return next(t for t in self.listar()["tarefas"] if t["id"] == ident)

    def salvar(self, campos=None, ident=None, ator=TITULAR):
        pedido = {"acao": "salvar", "campos": campos if campos is not None else dict(CAMPOS, enviar_notas=True)}
        if ident:
            pedido.update(id=ident, versao=self.item(ident)["atualizado"])
        return self.tarefas.alterar(pedido, ator, agora=AGORA)["id"]

    def rodar(self, quando=PRAZO, modulo=None):
        return enviar_notas_pendentes(modulo or self.tarefas, self.ativo, self.enviar, quando)

    def estado(self, ident):
        return self.item(ident)["envio_notas_status"]

    def test_destino_mascarado_fixo_e_cancelamento_sem_conexao(self):
        ident = self.salvar()
        self.canal.return_value = (OUTRO, True)
        self.assertEqual(self.item(ident)["envio_notas_final"], "0001")
        self.assertNotIn("envio_notas_final", self.listar(EQUIPE)["tarefas"][0])
        self.canal.return_value = ("", False)
        self.assertEqual(self.item(ident)["envio_notas_final"], "0001")
        self.salvar({"enviar_notas": False}, ident)
        self.assertEqual(self.estado(ident), "cancelado")
        self.assertFalse(self.rodar())
        self.enviar.assert_not_called()

    def test_opt_in_com_prazo_fuso_notas_atuais_e_sem_resumo_ou_ia(self):
        ident = self.salvar()
        self.assertTrue(self.item(ident)["enviar_notas"])
        self.assertEqual(self.estado(ident), "agendado")
        self.assertEqual(self.listar()["numero_proprio_final"], "0001")
        self.assertEqual(self.listar()["fuso"], "America/Sao_Paulo")
        self.assertFalse(self.rodar(PRAZO - timedelta(seconds=1)))
        self.salvar({"notas": "Roteiro atualizado", "prazo_hora": "09:35"}, ident)
        self.assertFalse(self.rodar())
        self.assertTrue(self.rodar(PRAZO + timedelta(minutes=5)))
        self.enviar.assert_called_once_with(JID, "Roteiro atualizado")
        self.assertEqual(self.estado(ident), "enviado")
        self.assertTrue(self.item(ident)["envio_notas_em"].endswith("+00:00"))
        with self.crm.db() as con:
            self.assertEqual(con.execute("SELECT mensagem_id FROM tarefas_envio_notas WHERE tarefa_id=?",
                                         (ident,)).fetchone()[0], "fake-id")
        self.salvar({"enviar_notas": False}, ident)
        with self.assertRaises(Problema):
            self.salvar({"enviar_notas": True}, ident)
        self.assertEqual(self.estado(ident), "enviado")

    def preparar_legada(self):
        ident = self.salvar(CAMPOS)
        with self.crm.db() as con:
            con.execute("DELETE FROM tarefas_envio_notas WHERE tarefa_id=?", (ident,))
        return ident

    def test_legada_manual_pode_optar_sem_adesao_automatica(self):
        ident = self.preparar_legada()
        self.assertFalse(self.item(ident)["enviar_notas"])
        self.salvar({"enviar_notas": False, "titulo": "Roteiro legado"}, ident)
        self.assertFalse(self.rodar())
        self.salvar({"enviar_notas": True}, ident)
        self.assertEqual(self.estado(ident), "agendado")
        self.assertTrue(self.rodar())

    def test_legada_com_sugestao_vinculada_ou_de_outro_canal(self):
        for com_sugestao in (True, False):
            ident = self.preparar_legada()
            with self.crm.db() as con:
                if com_sugestao:
                    con.execute("""INSERT INTO tarefas_sugestoes(id,conversa_jid,chave,acao,tarefa_id,dados,estado,atualizado)
                                   VALUES('teste',?,'chave','novo',?,'{}','aprovada','2030-01-07')""", (JID, ident))
                else:
                    con.execute("UPDATE tarefas SET conta_origem='outra' WHERE id=?", (ident,))
            with self.subTest(com_sugestao=com_sugestao), self.assertRaises(Problema):
                self.salvar({"enviar_notas": True}, ident)

    def test_equipe_nao_opta_nem_desvia_e_criacao_de_equipe_nao_herda_autoria(self):
        for valor in (True, False):
            with self.assertRaises(Problema) as erro:
                self.salvar(dict(CAMPOS, enviar_notas=valor), ator=EQUIPE)
            self.assertEqual(erro.exception.status, 403)
        self.assertFalse(self.listar(EQUIPE)["pode_enviar_notas"])
        self.assertEqual(self.listar(EQUIPE)["numero_proprio_final"], "")
        humano = self.salvar(CAMPOS, ator=dict(EQUIPE, atribuido=TITULAR))
        with self.assertRaises(Problema):
            self.salvar({"enviar_notas": True}, humano)
        ident = self.salvar()
        self.salvar({"notas": "Alterada pela equipe"}, ident, EQUIPE)
        self.assertEqual(self.estado(ident), "cancelado")
        self.assertFalse(self.rodar())
        self.enviar.assert_not_called()

    def test_prazo_notas_cliente_e_booleano(self):
        for invalido in ({"prazo_hora": ""}, {"notas": " "}, {"cliente_nome": "Cliente fictício"},
                         {"prazo": "2030-01-06"}, {"enviar_notas": "true"}, {"enviar_notas": None}):
            with self.subTest(invalido=invalido), self.assertRaises(Problema):
                self.salvar({**CAMPOS, "enviar_notas": True, **invalido})
        self.assertEqual(self.listar()["tarefas"], [])

    def test_cancelamentos_quando_desmarcada_concluida_ou_arquivada(self):
        desmarcada, concluida, arquivo = (self.salvar() for _ in range(3))
        self.salvar({"enviar_notas": False}, desmarcada)
        self.crm.salvar({"entidade": "tarefas", "id": concluida, "concluida": 1})
        self.crm.salvar({"entidade": "tarefas", "id": arquivo, "acao": "arquivar"})
        self.crm.salvar({"entidade": "tarefas", "id": arquivo, "acao": "restaurar"})
        self.assertEqual({self.estado(i) for i in (desmarcada, concluida, arquivo)}, {"cancelado"})
        self.assertFalse(self.rodar())
        self.enviar.assert_not_called()

    def test_outro_numero_dia_passado_conta_diferente_e_modulo_desligado(self):
        trocada = self.salvar()
        self.assertFalse(self.rodar(modulo=self.instancia("outra-conta")))
        self.ativo.return_value = False
        self.assertFalse(self.rodar())
        self.ativo.return_value = True
        self.canal.return_value = OUTRO, True
        self.assertFalse(self.rodar())
        self.assertEqual(self.estado(trocada), "cancelado")
        self.canal.return_value = JID, True
        atrasada = self.salvar()
        self.assertFalse(self.rodar(PRAZO + timedelta(days=1)))
        self.assertEqual(self.estado(atrasada), "cancelado")
        self.enviar.assert_not_called()

    def test_disponibilidade_e_dia_local(self):
        ident = self.salvar(dict(CAMPOS, prazo_hora="22:00", enviar_notas=True, destinatario=OUTRO))
        quando = datetime.fromisoformat("2030-01-08T01:00:00+00:00")
        self.canal.return_value = JID, False
        self.assertFalse(self.listar()["pode_enviar_notas"])
        self.assertFalse(self.rodar(quando))
        self.assertEqual(self.estado(ident), "agendado")
        self.canal.return_value = JID, True
        self.assertTrue(self.rodar(quando))
        self.enviar.assert_called_once_with(JID, CAMPOS["notas"])

    def test_falha_confirmada_ausencia_de_id_e_queda_nao_repetem(self):
        casos = [(None, {"success": False}, "falhou"), (None, {"success": True}, "incerto"),
                 (TimeoutError("simulado"), None, "incerto"), (None, {"cancelado": True}, "cancelado")]
        for erro, resposta, esperado in casos:
            ident = self.salvar()
            self.enviar.reset_mock()
            self.enviar.side_effect, self.enviar.return_value = erro, resposta
            with self.subTest(esperado=esperado):
                self.assertFalse(self.rodar())
                self.assertEqual(self.estado(ident), esperado)
                self.assertFalse(self.rodar(PRAZO + timedelta(minutes=9)))
                self.enviar.assert_called_once()

    def test_reserva_persistida_e_concorrencia(self):
        ident = self.salvar()
        entrou = threading.Event()
        autorizar = threading.Event()

        def envio(*args):
            entrou.set()
            if not autorizar.wait(5):
                raise TimeoutError("simulado")
            return {"success": True, "id": "fake-concorrente"}

        self.enviar.side_effect = envio
        with ThreadPoolExecutor(max_workers=2) as pool:
            envio = pool.submit(self.rodar)
            try:
                self.assertTrue(entrou.wait(5))
                self.assertEqual(self.estado(ident), "enviando")
                self.assertFalse(self.rodar(modulo=self.instancia()))
            finally:
                autorizar.set()
            self.assertTrue(envio.result(timeout=5))
        self.enviar.assert_called_once()
        self.assertEqual(self.estado(ident), "enviado")

    def test_reinicio_apos_reserva_abandonada_marca_incerto(self):
        ident = self.salvar()
        with self.crm.db() as con:
            con.execute("UPDATE tarefas_envio_notas SET status='enviando',em=? WHERE tarefa_id=?",
                        (PRAZO.isoformat(), ident))
        self.tarefas = self.instancia()
        self.assertFalse(self.rodar(PRAZO + timedelta(minutes=6)))
        self.assertEqual(self.estado(ident), "incerto")
        self.assertFalse(self.rodar(PRAZO + timedelta(minutes=7)))
        self.enviar.assert_not_called()

    def test_edicao_entre_reserva_e_envio_cancela_mensagem(self):
        ident = self.salvar()

        def ativo():
            if self.estado(ident) == "enviando":
                self.crm.salvar({"entidade": "tarefas", "id": ident, "concluida": 1})
            return True

        self.ativo.side_effect = ativo
        self.assertFalse(self.rodar())
        self.assertEqual(self.estado(ident), "cancelado")
        self.enviar.assert_not_called()
