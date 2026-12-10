import importlib.util
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

PAINEL = Path(__file__).resolve().parents[1] / "painel"


def carregar_modulo():
    spec = importlib.util.spec_from_file_location("teste_painel_assistente", PAINEL / "painel_assistente.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GestaoFalsa:
    def panel_owner(self):
        return "dono"

    def inventory(self, owner, data):
        return {"example_count": 0, "products": [], "stock_value_cents": 0, "unpriced_count": 0,
                "low_stock": [], "reorder": [], "history": []}

    def finance(self, owner, data):
        base = {k: 0 for k in ("payable_open_cents", "receivable_open_cents", "overdue_payable_cents",
                               "overdue_receivable_cents", "due_7_days_payable_cents", "due_7_days_receivable_cents",
                               "cash_realized_cents", "cash_forecast_cents", "balance_cents", "example_count")}
        base.update(monthly=[], entries=[], accounts=[])
        return base


def g_falso(pasta, chamadas):
    def ia_chamar(instrucao, conteudo, limite):
        chamadas.append((instrucao, conteudo))
        return "Vá em Menu lateral > Automações > Cadências."
    return {"CONTA_ID": "principal", "ACCOUNT_IDS": ["principal"], "gestao_mod": GestaoFalsa(),
            "PAINEL_ACCOUNT_BACKENDS": {}, "AQUI": pasta, "ro": sqlite3.connect, "sqlite3": sqlite3,
            "api_chats_cache": lambda: [{"jid": "5500000000000@s.whatsapp.net", "nome": "Cliente Exemplo"}],
            "api_buscar": lambda q, limite=20: [], "api_mensagens": lambda jid, n: {"mensagens": []},
            "time": time, "ia_chamar": ia_chamar}


class GuiaDoMarkCrm(unittest.TestCase):
    def setUp(self):
        self.mod = carregar_modulo()

    def test_guia_existe_e_carrega(self):
        texto = self.mod.guia_ferramenta()
        self.assertTrue(texto)
        self.assertIn("Cadências", texto)
        self.assertIn("Meta Ads", texto)
        self.assertIn("NÃO faz", texto)

    def test_guia_recarrega_quando_o_arquivo_muda(self):
        with tempfile.TemporaryDirectory() as pasta:
            arq = os.path.join(pasta, "guia.md")
            Path(arq).write_text("versão um", encoding="utf-8")
            self.assertEqual(self.mod.guia_ferramenta(arq), "versão um")
            Path(arq).write_text("versão dois", encoding="utf-8")
            os.utime(arq, (time.time() + 10, time.time() + 10))
            self.assertEqual(self.mod.guia_ferramenta(arq), "versão dois")
            self.assertEqual(self.mod.guia_ferramenta(os.path.join(pasta, "nao_existe.md")), "")

    def test_guia_e_regra_de_funcao_inexistente_vao_no_prompt(self):
        chamadas = []
        with tempfile.TemporaryDirectory() as pasta:
            r = self.mod.ask(g_falso(pasta, chamadas), {"question": "Onde configuro cadências?"})
        self.assertTrue(r["success"])
        self.assertEqual(len(chamadas), 1)
        instrucao, conteudo = chamadas[0]
        self.assertIn("=== GUIA DO MARK CRM ===", instrucao)
        self.assertIn(self.mod.guia_ferramenta(), instrucao)
        self.assertIn("o Mark CRM ainda não tem essa função", instrucao)
        self.assertIn("Nunca invente menus", instrucao)
        self.assertNotIn("GUIA DO MARK CRM", conteudo)

    def test_sem_guia_o_assistente_continua_funcionando(self):
        chamadas = []
        self.mod._GUIA_PATH = os.path.join(tempfile.gettempdir(), "guia_inexistente_teste.md")
        with tempfile.TemporaryDirectory() as pasta:
            r = self.mod.ask(g_falso(pasta, chamadas), {"question": "Como está meu estoque?"})
        self.assertTrue(r["success"])
        self.assertNotIn("GUIA DO MARK CRM", chamadas[0][0])

    def test_frontend_menciona_o_guia(self):
        html = (PAINEL / "index.html").read_text(encoding="utf-8")
        self.assertIn("ao guia do Mark CRM", html)
        self.assertIn("Onde configuro cadências?", html)
        self.assertIn("Como conecto o Meta Ads?", html)


if __name__ == "__main__":
    unittest.main()
