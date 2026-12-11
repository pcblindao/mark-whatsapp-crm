import base64
import tempfile
import unittest
from pathlib import Path

from painel import saas_suporte as suporte


class TestSuporteSaaS(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.agora = [1_800_000_000]
        self.envios = []
        self.api = suporte.Suporte(self.raiz / "tickets.db", self.raiz / "prints",
                                   lambda ticket, destino: self.envios.append((ticket["codigo"], destino)) or True,
                                   lambda: self.agora[0])

    def dados(self, **overrides):
        return {"request_id": "12345678-1234-1234-1234-123456789abc", "assunto": "Erro",
                "descricao": "Botão fictício não abriu.",
                "tecnico": {"conta": "cliente-ficticio", "numero_ativo": "principal",
                            "pagina": "/app/", "navegador": "Navegador de teste",
                            "versao": "v-teste", "erros": [{"tipo": "api", "rota": "/api/clientes?mensagem=privada",
                                                               "status": 503, "mensagem": "texto secreto"}]},
                "print": "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nprint-ficticio").decode(),
                **overrides}

    def test_grava_chamado_print_e_notifica_por_callback_simulado(self):
        self.api.configurar("+5511999990000")
        resposta = self.api.criar("cliente-ficticio", self.dados())
        self.assertTrue(resposta["success"])
        self.assertTrue(resposta["notificado"])
        self.assertEqual(len(self.envios), 1)
        chamados = self.api.listar()
        self.assertEqual(chamados[0]["codigo"], resposta["ticket"])
        self.assertTrue(chamados[0]["tem_print"])
        self.assertNotIn("print_path", chamados[0])
        self.assertEqual(self.api.imagem_tipo(resposta["ticket"]), "image/png")
        tecnico = chamados[0]["tecnico"]
        self.assertEqual(tecnico["erros"][0]["rota"], "/api/clientes")
        self.assertNotIn("mensagem", tecnico["erros"][0])

    def test_reenvio_idempotente_nao_duplica_ticket_nem_aviso(self):
        self.api.configurar("+5511999990000")
        primeiro = self.api.criar("cliente-ficticio", self.dados())
        segundo = self.api.criar("cliente-ficticio", self.dados())
        self.assertEqual(primeiro["ticket"], segundo["ticket"])
        self.assertEqual(len(self.api.listar()), 1)
        self.assertEqual(len(self.envios), 1)

    def test_tenta_aviso_pendente_novamente_sem_criar_outro_chamado(self):
        api = suporte.Suporte(self.raiz / "pendente.db", self.raiz / "pendente",
                              lambda ticket, destino: False, lambda: self.agora[0])
        api.configurar("+5511999990000")
        primeiro = api.criar("cliente-ficticio", self.dados())
        self.assertFalse(primeiro["notificado"])
        api.enviar_aviso = lambda ticket, destino: True
        segundo = api.criar("cliente-ficticio", self.dados())
        self.assertTrue(segundo["notificado"])
        self.assertEqual(len(api.listar()), 1)

    def test_limita_chamados_por_conta_a_tres_por_minuto(self):
        for i in range(3):
            dados = self.dados(request_id=f"0000000{i}-1234-1234-1234-123456789abc", **{"print": ""})
            self.api.criar("cliente-ficticio", dados)
        with self.assertRaises(suporte.Limite):
            self.api.criar("cliente-ficticio", self.dados(request_id="99999999-1234-1234-1234-123456789abc", **{"print": ""}))
        self.agora[0] += 61
        self.api.criar("cliente-ficticio", self.dados(request_id="99999999-1234-1234-1234-123456789abc", **{"print": ""}))

    def test_rejeita_sem_descricao_conta_invalida_imagem_grande_e_numero_invalido(self):
        with self.assertRaises(ValueError):
            self.api.criar("cliente-ficticio", self.dados(descricao="  "))
        with self.assertRaises(ValueError):
            self.api.criar("../conta", self.dados())
        with self.assertRaises(ValueError):
            self.api.criar("cliente-ficticio", self.dados(print="data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * (suporte.MAX_PRINT + 1)).decode()))
        with self.assertRaises(ValueError):
            self.api.configurar("número de teste")

    def test_origem_da_conta_so_aceita_cabecalho_injetado_pela_entrada(self):
        from email.message import Message
        headers = Message()
        headers["X-MarkCloud-Account"] = "crm-cliente-ficticio"
        self.assertEqual(suporte.tenant_autenticado(headers), "cliente-ficticio")
        headers.replace_header("X-MarkCloud-Account", "cliente-ficticio")
        self.assertEqual(suporte.tenant_autenticado(headers), "")


if __name__ == "__main__":
    unittest.main()
