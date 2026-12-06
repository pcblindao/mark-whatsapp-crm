import time
import unittest
from unittest.mock import patch

from painel import agenda as ag


def contato(chave, nome, **extra):
    base = {"chave": chave, "local_id": "", "wa_jid": "", "chat_jid": "", "ultima": 0, "telefone": "", "nome_whatsapp": "",
            "salvo_whatsapp": False, "crm_id": "", "nome_crm": "", "email": "", "empresa": "", "notas": "", "nome": nome}
    base.update(extra)
    return base


class FiltrosContatosTest(unittest.TestCase):
    def agenda(self, itens, etiquetas=None):
        a = ag.Agenda.__new__(ag.Agenda)
        a.g = {"estado_ler_cache": lambda: {"etiquetas": etiquetas or {}}}
        a._whatsapp = lambda atualizar=False: ({}, {}, True, 0)

        class Conexao:
            def __enter__(self): return self
            def __exit__(self, *a): return False

        a.crm = type("Crm", (), {"db": staticmethod(lambda: Conexao())})()
        a._catalogo = lambda c, w, al: {i["chave"]: i for i in itens}
        return a

    def nomes(self, r):
        return [c["nome"] for c in r["contatos"]]

    def test_combina_filtros_ordena_e_conta(self):
        agora = int(time.time())
        itens = [
            contato("1", "Ana", telefone="5511999990001", email="ana@ex.com", crm_id="c1", chat_jid="1@s.whatsapp.net",
                    wa_jid="1@s.whatsapp.net", ultima=agora - 86400, salvo_whatsapp=True, empresa="Loja"),
            contato("2", "Bruno", telefone="5521999990002", chat_jid="2@s.whatsapp.net", wa_jid="2@s.whatsapp.net",
                    ultima=agora - 200 * 86400),
            contato("3", "Carla", telefone="15558208655", local_id="x"),
            contato("4", "Davi", telefone="5511999990004", email="davi@ex.com", chat_jid="4@s.whatsapp.net",
                    wa_jid="4@s.whatsapp.net", ultima=agora - 5 * 86400),
        ]
        a = self.agenda(itens, {"1@s.whatsapp.net": ["Cliente"], "4@s.whatsapp.net": ["Cliente", "Lead"]})
        r = a.listar(origem="todos")
        self.assertEqual((r["total"], r["total_base"]), (4, 4))
        self.assertEqual(self.nomes(r), ["Ana", "Bruno", "Carla", "Davi"])
        self.assertEqual([d["ddd"] for d in r["opcoes"]["ddds"]], ["11", "21"])
        self.assertEqual(r["opcoes"]["etiquetas"][0], {"nome": "Cliente", "n": 2})
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"ddd": "11"})), ["Ana", "Davi"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"etiqueta": "Lead"})), ["Davi"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"email": "com", "atividade": "7"})), ["Ana", "Davi"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"atividade": "mais90"})), ["Bruno"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"atividade": "nunca"})), ["Carla"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"pais": "exterior"})), ["Carla"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"vinculo": "nao", "pais": "br"})), ["Bruno", "Davi"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"ordem": "recentes"})), ["Ana", "Davi", "Bruno", "Carla"])
        self.assertEqual(self.nomes(a.listar(origem="todos", filtros={"ordem": "nome_desc"})), ["Davi", "Carla", "Bruno", "Ana"])
        filtrado = a.listar(origem="todos", filtros={"conversa": "sem"})
        self.assertEqual((filtrado["total"], filtrado["total_base"]), (1, 4))

    def test_busca_acha_email_e_valores_invalidos_viram_padrao(self):
        itens = [contato("1", "Ana", email="ana@ex.com"), contato("2", "Bruno")]
        a = self.agenda(itens)
        self.assertEqual(self.nomes(a.listar(busca="ana@ex", origem="todos")), ["Ana"])
        r = a.listar(origem="todos", filtros={"email": "'; drop", "ddd": "abc", "ordem": "x", "etiqueta": "  "})
        self.assertEqual(r["total"], 2)
        self.assertEqual((r["filtros"]["email"], r["filtros"]["ddd"], r["filtros"]["ordem"]), ("todos", "", "nome"))


if __name__ == "__main__":
    unittest.main()
