import importlib.util
import json
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

PAINEL = Path(__file__).resolve().parents[1] / "painel"
sys.path.insert(0, str(PAINEL))

import hotel
import marketing_relatorios
import mcp_gestao
import prospeccao
import quota_plano


CNPJ = "00000000000100"
ID_RELATORIO = "b" * 32
MARCADOR = "SEGREDO-FICTICIO"


class MCPGestaoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Rede fora do teste.")))
        self.g, self.acoes = self.conta("A")

    def conta(self, nome):
        pasta = self.raiz / nome
        pasta.mkdir()
        spec = importlib.util.spec_from_file_location(f"gestao_{nome}", PAINEL / "gestao.py")
        gestao = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gestao)
        gestao.DB = str(pasta / "gestao.db")
        relatorios = marketing_relatorios.Marketing(pasta)
        hotel_local = hotel.Hotel(pasta, agora=lambda: 1893456000)
        g = dict(AQUI=pasta, CONTA_ID=nome, _hotel=hotel_local,
                 gestao_mod=gestao, _marketing_relatorios=relatorios)
        with patch.dict(os.environ, {"PAINEL_PROSPECCAO_CATALOGO": str(pasta / "catalogo-cnpj.db")}):
            acoes = {item["name"]: item for item in mcp_gestao.ferramentas(g)}
        return g, acoes

    def chamar(self, ferramenta, /, **args):
        resultado = self.acoes[ferramenta]["executar"](args)
        json.dumps(resultado, allow_nan=False)
        return resultado

    def catalogo(self, g, nome):
        raiz = g["AQUI"]
        empresa = prospeccao.registro(dict(
            cnpj=CNPJ, nome=nome, uf="SP", cidade="Santo André", cnae="4721102",
            segmento="Padaria", telefone="(11) 0000-0001",
        ), "2030-01-01")
        catalogo = raiz / "catalogo-cnpj.db"
        prospeccao.gravar_catalogo([empresa], catalogo, "2030-01-01")
        return prospeccao.Carteira(raiz / "prospeccao.db", catalogo)

    def salvar_empresa(self, carteira):
        with carteira.abrir() as db, db:
            item = carteira.info(db, [carteira.item(db, CNPJ)])[0]
            carteira.atualizar(db, item, "salvar", {}, "Titular fictício")
            db.execute("UPDATE prospeccao SET permissao=?, permissao_por=?", (MARCADOR, MARCADOR))

    def salvar_relatorio(self, g, titulo):
        g["_marketing_relatorios"].guardar({
            "id": ID_RELATORIO, "cliente": {"id": "c1", "jid": MARCADOR}, "de": "2030-01-01",
            "ate": "2030-01-31", "modelo": "completo", "titulo": titulo,
            "fontes": [{"plataforma": "meta", "credenciais": MARCADOR}], "interno": {"crm": MARCADOR},
            "crm_externo": {"contatos": MARCADOR}, "avisos": [MARCADOR],
            "anuncios": {"gasto": 50, "cliques": 12, "moedas": ["BRL", MARCADOR], "extra": MARCADOR},
        }, MARCADOR)

    def test_contrato_e_validacao_de_argumentos(self):
        self.assertEqual(len(self.acoes), 12)
        self.assertEqual({item["area"] for item in self.acoes.values()},
                         {"prospeccao", "hotel", "estoque", "financeiro", "relatorios"})
        self.assertEqual({nome for nome, item in self.acoes.items() if item["escrita"]}, {
            "prospeccao_atualizar_situacao", "hotel_atualizar_limpeza",
            "estoque_cadastrar_produto", "financeiro_editar_classificacao",
        })
        for ferramenta in self.acoes.values():
            self.assertFalse(ferramenta["inputSchema"]["additionalProperties"])
            with self.assertRaises(ValueError):
                ferramenta["executar"]({"conta_id": "outra"})
            with self.assertRaises(ValueError):
                ferramenta["executar"]([])
        for args in ({"pagina": False}, {"pagina": 1001}, {"pagina": "1"}, {"busca": " " * 101},
                     {"busca": "Nulo\0"}, {"busca": "\ud800"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.chamar("estoque_listar", **args)
        with self.assertRaises(ValueError):
            self.chamar("prospeccao_buscar", uf="SP", telefone=1)
        with self.assertRaises(ValueError):
            self.chamar("prospeccao_buscar", uf="SP ")
        with self.assertRaises(ValueError):
            self.chamar("financeiro_editar_classificacao", id=1)
        with self.assertRaises(ValueError):
            self.chamar("financeiro_editar_classificacao", id=1, descricao="  ")
        with self.assertRaises(ValueError):
            self.chamar("hotel_atualizar_limpeza", quarto_id=1, limpeza="manutencao")

    def test_prospeccao_limita_buscas_e_so_edita_empresa_salva(self):
        carteira = self.catalogo(self.g, "Padaria A")
        with patch.object(quota_plano, "limite", return_value=1), self.assertRaisesRegex(ValueError, "mensal"):
            busca = self.chamar("prospeccao_buscar", uf="SP", cidade="Santo André", telefone=True)
            self.assertEqual(busca["empresas"][0]["nome"], "Padaria A")
            self.chamar("prospeccao_buscar", uf="SP")
        with self.assertRaisesRegex(ValueError, "carteira"):
            self.chamar("prospeccao_atualizar_situacao", cnpj=CNPJ, situacao="contatado")
        self.salvar_empresa(carteira)
        nova = self.chamar("prospeccao_atualizar_situacao", cnpj=CNPJ, situacao="contatado")
        self.assertEqual(nova["empresa"]["situacao"], "contatado")
        lista = self.chamar("prospeccao_listar")
        self.assertEqual(lista["empresas"][0]["situacao"], "contatado")
        self.assertNotIn(MARCADOR, json.dumps(lista))

    def test_conta_nova_sem_catalogo_ou_bancos_locais(self):
        for nome, chave in (("prospeccao_listar", "empresas"), ("hotel_listar_quartos", "quartos"),
                            ("hotel_listar_reservas", "reservas"), ("estoque_listar", "produtos"),
                            ("financeiro_listar", "lancamentos"), ("relatorios_listar", "relatorios")):
            with self.subTest(nome=nome):
                self.assertEqual(self.chamar(nome)[chave], [])
        for arquivo in ("prospeccao.db", "hotel.db", "gestao.db"):
            self.assertFalse((self.g["AQUI"] / arquivo).exists())
        for nome, arquivo, args in (
            ("prospeccao_atualizar_situacao", "prospeccao.db", dict(cnpj=CNPJ, situacao="novo")),
            ("hotel_atualizar_limpeza", "hotel.db", dict(quarto_id=1, limpeza="limpo")),
            ("financeiro_editar_classificacao", "gestao.db", dict(id=1, categoria="Inexistente")),
        ):
            with self.subTest(nome=nome):
                with self.assertRaises(ValueError):
                    self.chamar(nome, **args)
                self.assertFalse((self.g["AQUI"] / arquivo).exists())
        with self.assertRaisesRegex(ValueError, "catálogo"):
            self.chamar("prospeccao_buscar", uf="SP")

    def test_hotel_limpeza_sem_expor_hospede_nem_expirar_reserva(self):
        h = self.g["_hotel"]
        tipo = h.tipo_salvar({"nome": "Casal", "diaria_cent": 10000}, "Recepção")
        quarto = h.quarto_salvar({"nome": "Quarto 1", "tipo_id": tipo["id"]}, "Recepção")
        reserva = h.pre_reservar(dict(nome=MARCADOR, telefone="11900000000", quarto_id=quarto["id"],
                                      tipo_id=tipo["id"], entrada="2030-01-02", saida="2030-01-03", adultos=2),
                                  "Recepção", "recepcao")
        with closing(h._conectar()) as conn:
            conn.execute("UPDATE reservas SET expira_em=1 WHERE id=?", (reserva["id"],))
        quartos = self.chamar("hotel_listar_quartos")["quartos"]
        self.assertEqual(quartos[0]["id"], quarto["id"])
        self.assertEqual(self.chamar("hotel_listar_reservas", status="expirada")["reservas"], [])
        lista = self.chamar("hotel_listar_reservas", status="pre_reserva")["reservas"]
        self.assertEqual(lista[0]["id"], reserva["id"])
        self.assertNotIn(MARCADOR, json.dumps(lista))
        self.assertNotIn("telefone", lista[0])
        self.chamar("hotel_atualizar_limpeza", quarto_id=quarto["id"], limpeza="sujo")
        with closing(h._conectar()) as conn:
            self.assertEqual(conn.execute("SELECT limpeza FROM quartos").fetchone()[0], "sujo")
            self.assertEqual(conn.execute("SELECT status FROM reservas").fetchone()[0], "pre_reserva")
            registro = conn.execute("SELECT evento, autor FROM historico ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(tuple(registro), ("limpeza sujo", "MCP (titular)"))

    def test_estoque_cadastro_local_sem_movimentacao_e_lista_paginada(self):
        gestao = self.g["gestao_mod"]
        dados = dict(sku="P-000", nome="Item 000", unidade="un", deposito="Depósito")
        with patch.object(gestao, "push_to_crm", side_effect=AssertionError("CRM")) as push, \
             patch.object(gestao, "sync_catalog", side_effect=AssertionError("CRM")) as sync:
            novo = self.chamar("estoque_cadastrar_produto", **dados)
            with self.assertRaises(ValueError):
                self.chamar("estoque_cadastrar_produto", **dados)
            for i in range(1, 31):
                self.chamar("estoque_cadastrar_produto", **dict(dados, sku=f"P-{i:03}", nome=f"Item {i:03}"))
            primeira = self.chamar("estoque_listar")
            self.assertTrue(primeira["mais"])
            self.assertEqual(len(primeira["produtos"]), 30)
            self.assertEqual(primeira["produtos"][0]["id"], novo["id"])
            self.assertEqual(self.chamar("estoque_listar", pagina=2)["produtos"][0]["sku"], "P-030")
            self.assertEqual(len(self.chamar("estoque_listar", busca="p-001")["produtos"]), 1)
            self.assertEqual(self.chamar("estoque_listar", busca="%")["produtos"], [])
        push.assert_not_called()
        sync.assert_not_called()
        with gestao.db() as db:
            self.assertEqual(db.execute("SELECT SUM(balance) FROM products").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM stock_moves").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM finance_entries").fetchone()[0], 0)

    def test_financeiro_apenas_classifica_sem_cobranca_e_sem_materializar_recorrencia(self):
        gestao = self.g["gestao_mod"]
        dados = dict(action="entry", kind="payable", description="Despesa", party=MARCADOR, amount_cents=4300,
                     due_date="2030-01-12")
        numero = gestao.finance(gestao.panel_owner(), dados)["id"]
        with patch.object(gestao, "_generate_recurrences", side_effect=AssertionError("Recorrência")):
            self.assertEqual(self.chamar("financeiro_listar", tipo="receivable")["lancamentos"], [])
            self.assertNotIn(MARCADOR, json.dumps(self.chamar("financeiro_listar")))
            self.chamar("financeiro_editar_classificacao", id=numero, categoria="Material")
            with self.assertRaises(ValueError):
                self.chamar("financeiro_editar_classificacao", id=numero, categoria="Material", amount_cents=2)
            lancamento = self.chamar("financeiro_listar", tipo="payable", status="open")["lancamentos"][0]
            self.assertEqual(lancamento["categoria"], "Material")
            self.assertEqual(lancamento["descricao"], "Despesa")
            self.assertEqual(lancamento["valor_centavos"], 4300)
            self.assertEqual(lancamento["baixado_centavos"], 0)

    def test_mantem_isoladas_as_carteiras_os_relatorios_e_a_gestao(self):
        outra, acoes = self.conta("B")
        for g, nome in ((self.g, "A"), (outra, "B")):
            carteira = self.catalogo(g, f"Padaria {nome}")
            self.salvar_empresa(carteira)
            self.salvar_relatorio(g, f"Relatório {nome}")
        self.chamar("estoque_cadastrar_produto", sku="P-001", nome="Produto A", unidade="un", deposito="A")
        self.assertEqual(acoes["estoque_listar"]["executar"]({})["produtos"], [])
        self.chamar("prospeccao_atualizar_situacao", cnpj=CNPJ, situacao="respondeu")
        b = acoes["prospeccao_listar"]["executar"]({})["empresas"][0]
        self.assertEqual((b["nome"], b["situacao"]), ("Padaria B", "novo"))
        a = self.chamar("relatorios_obter", id=ID_RELATORIO)
        b = acoes["relatorios_obter"]["executar"]({"id": ID_RELATORIO})
        lista = self.chamar("relatorios_listar")
        self.assertEqual(lista["relatorios"][0]["titulo"], "Relatório A")
        self.assertEqual(a["relatorio"]["titulo"], "Relatório A")
        self.assertEqual(b["relatorio"]["titulo"], "Relatório B")
        self.assertEqual(a["relatorio"]["anuncios"], {"cliques": 12, "gasto": 50, "moedas": ["BRL"]})
        self.assertNotIn(MARCADOR, json.dumps([a, b, lista]))

    def test_mantem_isolados_quartos_e_lancamentos_com_os_mesmos_ids(self):
        outra, acoes = self.conta("B")
        for g, nome in ((self.g, "A"), (outra, "B")):
            h = g["_hotel"]
            tipo = h.tipo_salvar({"nome": "Casal", "diaria_cent": 10000}, "Recepção")
            quarto = h.quarto_salvar({"nome": f"Quarto {nome}", "tipo_id": tipo["id"]}, "Recepção")
            self.assertEqual(quarto["id"], 1)
            gestao = g["gestao_mod"]
            lancamento = gestao.finance(gestao.panel_owner(), {
                "action": "entry", "kind": "payable", "description": f"Lançamento {nome}",
                "amount_cents": 1000, "due_date": "2030-01-12",
            })
            self.assertEqual(lancamento["id"], 1)
        self.chamar("hotel_atualizar_limpeza", quarto_id=1, limpeza="sujo")
        self.chamar("financeiro_editar_classificacao", id=1, categoria="Revisado")
        quarto_b = acoes["hotel_listar_quartos"]["executar"]({})["quartos"][0]
        lancamento_b = acoes["financeiro_listar"]["executar"]({})["lancamentos"][0]
        self.assertEqual((quarto_b["nome"], quarto_b["limpeza"]), ("Quarto B", "limpo"))
        self.assertEqual((lancamento_b["descricao"], lancamento_b["categoria"]), ("Lançamento B", ""))

    def test_erro_de_banco_nao_repassa_detalhes_internos(self):
        path = Path(self.g["gestao_mod"].DB)
        path.write_text(MARCADOR, encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "^Os dados locais estão indisponíveis."):
            self.chamar("estoque_listar")
        with self.assertRaisesRegex(ValueError, "Registro não encontrado"):
            self.chamar("relatorios_obter", id=ID_RELATORIO)


if __name__ == "__main__":
    unittest.main()
