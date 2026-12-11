import tempfile
import unittest
from pathlib import Path

from painel import saas_planos as comercial


class PlanosTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.db = Path(pasta.name, "planos.db")
        self.clientes = [{"slug": "loja-exemplo", "criado_em": "2026-01-01"}]

    def salvar(self, **dados):
        return comercial.atualizar(self.db, dict(revisao=comercial.consultar(self.db)["revisao"], **dados), self.clientes)

    def test_catalogo_valido(self):
        catalogo = comercial.CATALOGO
        ids = []
        raiz = Path(__file__).resolve().parents[1]
        for modulo in catalogo["modulos"]:
            ids.append(modulo["id"])
            self.assertTrue(modulo["funcoes"])
            for funcao in modulo["funcoes"]:
                self.assertTrue(funcao["id"].startswith(modulo["id"] + "."))
                self.assertTrue(funcao["nome"] and funcao["descricao"])
                self.assertTrue((raiz / funcao.get("fonte", modulo["fonte"])).is_file())
                ids.append(funcao["id"])
        ids.extend(comercial.EXTRAS)
        self.assertEqual(len(ids), len(set(ids)))

    def test_persistencia_calculo_e_troca_de_plano(self):
        estado = self.salvar(acao="plano", nome="Atendimento", modulos=["crm"], fixo=None)
        chave, = estado["planos"]
        funcao = comercial.MODULOS["crm"]["funcoes"][0]["id"]
        self.salvar(acao="precos", precos={funcao: 1001, "whatsapp": 500, "disco": 20})
        self.salvar(acao="vinculo", plano=chave, **self.clientes[0], extras={"whatsapp": 2, "disco": 3})
        def ler():
            return comercial.apresentar(comercial.consultar(self.db), self.clientes)
        self.assertEqual(ler()["vinculos"]["loja-exemplo"]["mensal"], 2061)
        self.assertEqual(ler()["planos"][chave]["clientes"], 1)
        self.salvar(acao="plano", id=chave, nome="Atendimento", modulos=["crm"], fixo=0)
        self.assertEqual(ler()["vinculos"]["loja-exemplo"]["mensal"], 1060)
        self.salvar(acao="vinculo", plano=None, **self.clientes[0], extras={})
        self.assertEqual(ler()["planos"][chave]["clientes"], 0)
        self.assertEqual(ler()["vinculos"], {})

    def test_falhas_preservam_estado(self):
        estado = self.salvar(acao="precos", precos={"disco": 150})
        for dados in [dict(acao="precos", precos={"disco": -1}),
                      dict(acao="precos", precos={"outro": 10}),
                      dict(acao="plano", nome="Teste", modulos=["ausente"], fixo=None),
                      dict(acao="vinculo", slug="inexistente", plano=None, extras={})]:
            with self.subTest(dados=dados), self.assertRaises(ValueError):
                self.salvar(**dados)
        with self.assertRaises(ValueError):
            comercial.atualizar(self.db, {"acao": "precos", "precos": {"disco": 20}, "revisao": 0}, [])
        self.assertEqual(comercial.consultar(self.db), estado)

    def test_slug_reutilizado_com_nova_data(self):
        chave, = self.salvar(acao="plano", nome="Inicial", modulos=["crm"], fixo=100)["planos"]
        estado = self.salvar(acao="vinculo", plano=chave, **self.clientes[0], extras={})
        novo = [dict(self.clientes[0], criado_em="2027-02-01")]
        self.assertEqual(comercial.apresentar(estado, novo)["vinculos"], {})

    def test_selecao_parcial_e_arquivo_preservam_contratos(self):
        funcoes = comercial.MODULOS["crm"]["funcoes"]
        uma, outra = [f["id"] for f in funcoes[:2]]
        self.salvar(acao="precos", precos={uma: 100, outra: 250})
        plano = dict(nome="Parcial", modulos=["crm"], fixo=None, excluidas=[outra])
        chave, = self.salvar(acao="plano", **plano)["planos"]
        self.salvar(acao="vinculo", plano=chave, **self.clientes[0], extras={})
        estado = self.salvar(acao="arquivar", id=chave, arquivado=True)
        ficha = comercial.apresentar(estado, self.clientes)
        self.assertEqual(ficha["vinculos"]["loja-exemplo"]["mensal"], 100)
        self.assertTrue(ficha["planos"][chave]["arquivado"])
        self.clientes.append({"slug": "outra-loja", "criado_em": "2026-02-01"})
        with self.assertRaises(ValueError):
            self.salvar(acao="vinculo", plano=chave, **self.clientes[1], extras={})
        self.salvar(acao="arquivar", id=chave, arquivado=False)
        self.salvar(acao="vinculo", plano=chave, **self.clientes[1], extras={})

    def test_limites_comerciais_e_compatibilidade(self):
        plano = dict(acao="plano", nome="Equipe", modulos=["crm"], fixo=4990)
        chave, = self.salvar(**plano)["planos"]
        self.assertEqual(comercial.consultar(self.db)["planos"][chave]["numeros_incluidos"], 1)
        self.salvar(**plano, id=chave, usuarios_incluidos=5, numeros_incluidos=2)
        estado = self.salvar(**plano, id=chave)
        salvo = estado["planos"][chave]
        self.assertEqual((salvo["usuarios_incluidos"], salvo["numeros_incluidos"]), (5, 2))
        self.assertEqual(comercial.mensal(salvo, {"whatsapp": 1000}, {"whatsapp": 2}), 6990)
        for campo in ("usuarios_incluidos", "numeros_incluidos"):
            for invalido in (0, -1, True, 1.5, 1000, None):
                with self.subTest(campo=campo, valor=invalido), self.assertRaises(ValueError):
                    self.salvar(**plano, id=chave, **{campo: invalido})
        self.assertEqual(comercial.consultar(self.db), estado)

    def test_plano_legado_abre_sem_inventar_quantidades(self):
        legado = {"fixo": None, "modulos": ["crm"], "nome": "Legado"}
        estado = {"revisao": 4, "planos": {"antigo": legado}, "precos": {}, "vinculos": {}}
        plano = comercial.apresentar(estado, [])["planos"]["antigo"]
        self.assertEqual(plano["mensal"], 0)
        self.assertNotIn("usuarios_incluidos", plano)

    def test_cotas_de_prospeccao_sao_opcionais_e_editaveis(self):
        plano = dict(acao="plano", nome="Prospecção", modulos=["crm", "prospeccao"], fixo=0)
        chave, = self.salvar(**plano, prospeccao_buscas=50, prospeccao_contatos=25)["planos"]
        self.assertEqual(self.salvar(**plano, id=chave)["planos"][chave]["prospeccao_buscas"], 50)
        self.assertNotIn("prospeccao_buscas",
                         self.salvar(**plano, id=chave, prospeccao_buscas=None)["planos"][chave])
        with self.assertRaises(ValueError):
            self.salvar(**plano, id=chave, prospeccao_contatos=True)
