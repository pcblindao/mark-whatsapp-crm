import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
from agendamento import Agendamento, TZ_BR


class TestAgendamento(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enviar = Mock()
        with patch.object(Agendamento, "_start_reminder_loop"):
            self.agenda = Agendamento({"AQUI": tmp.name, "enviar_mensagem": self.enviar})
        self.agora = datetime(2030, 5, 10, 9, tzinfo=TZ_BR)
        self.reuniao = {"titulo": "Teste", "inicio_iso": (self.agora + timedelta(minutes=10)).isoformat()}

    def test_lembrete_so_e_marcado_apos_envio(self):
        reuniao = self.agenda.agir(dict(self.reuniao, jid="550000000000@s.whatsapp.net"))["reuniao"]
        self.enviar.side_effect = [OSError("Indisponível"), None]
        self.agenda._enviar_lembretes_pendentes(self.agora)
        self.assertEqual(self.agenda._reuniao_editavel(None, reuniao["id"])["lembrete_enviado"], 0)
        self.agenda._enviar_lembretes_pendentes(self.agora + timedelta(minutes=1))
        self.assertEqual(self.agenda._reuniao_editavel(None, reuniao["id"])["lembrete_enviado"], 1)
        self.agenda._enviar_lembretes_pendentes(self.agora + timedelta(minutes=2))
        self.assertEqual(self.enviar.call_count, 2)

    def test_lembretes_configuraveis_em_automacoes(self):
        jid = "550000000000@s.whatsapp.net"
        self.agenda.agir({"action": "lembrete_config", "ativo": False, "padrao_min": 60,
                          "texto": "Oi {nome}: {titulo} às {hora}\nLink: {link}"})
        reuniao = self.agenda.agir(dict(self.reuniao, jid=jid, contato_nome="Cliente Exemplo"))["reuniao"]
        self.assertEqual(reuniao["lembrete_min"], 60)
        self.agenda._enviar_lembretes_pendentes(self.agora)
        self.enviar.assert_not_called()  # desligado
        self.agenda.agir({"action": "lembrete_config", "ativo": True, "padrao_min": 60,
                          "texto": "Oi {nome}: {titulo} às {hora}\nLink: {link}"})
        self.agenda._enviar_lembretes_pendentes(self.agora)
        self.assertEqual(self.enviar.call_args[0][0]["texto"], "Oi Cliente Exemplo: Teste às 09:10")
        with self.assertRaises(ValueError):  # já enviado: não reprograma
            self.agenda.agir({"action": "lembrete_reuniao", "id": reuniao["id"], "lembrete_min": 15})
        with self.assertRaises(ValueError):
            self.agenda.agir({"action": "lembrete_config", "ativo": True, "padrao_min": 7})
        with self.assertRaises(ValueError):
            self.agenda.agir({"action": "lembrete_config", "ativo": True, "padrao_min": 30},
                             quem={"tipo": "pessoa", "pessoa": {"id": 2}})

    def test_reuniao_sem_contato_nao_promete_lembrete_no_whatsapp(self):
        reuniao = self.agenda.agir(self.reuniao)["reuniao"]
        self.assertEqual(reuniao["lembrete_min"], 0)

    def test_rejeita_data_e_link_invalidos(self):
        for alteracao in ({"inicio_iso": "2030-02-31T09:00"}, {"link_reuniao": "ftp://example.com/reuniao"}):
            with self.assertRaises(ValueError):
                self.agenda.agir(dict(self.reuniao, **alteracao))
        self.assertEqual(self.agenda.listar(None)["reunioes"], [])
