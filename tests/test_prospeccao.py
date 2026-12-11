import csv
import json
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))

import acessos
import crm
import prospeccao
import quota_plano


class ProspeccaoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.base = self.raiz / "catalogo.db"
        self.csv = self.raiz / "amostra.csv"
        self.item = dict(cnpj="00000000000100", nome="Padaria Horizonte Fictícia",
                         cnae="4721102", segmento="Padaria e confeitaria", cidade="São Paulo", uf="SP",
                         porte="micro", abertura="2012-01-01", endereco="Rua de Exemplo, 100",
                         telefone="(11) 0000-0001", email="padaria@example.invalid", site="",
                         lat="-23.55", lon="-46.63", localizacao_fonte="Simulada")
        self.outra = dict(self.item, cnpj="00000000000200", nome="Padaria Nuvem Fictícia",
                          telefone="", email="", lat="", lon="", localizacao_fonte="")
        self.gravar_csv([self.item, self.outra])
        self.assertEqual(prospeccao.importar(self.csv, self.base, "2026-12-01"), 2)
        self.carteira = prospeccao.Carteira(self.raiz / "prospeccao.db", self.base)
        self.crm = crm.CRM(str(self.raiz / "crm.db"))
        crm.Agenda(self.crm, {})

    def gravar_csv(self, itens):
        with self.csv.open("w", encoding="utf-8", newline="") as arquivo:
            w = csv.DictWriter(arquivo, self.item.keys(), delimiter=";")
            w.writeheader()
            w.writerows(itens)

    def mudar(self, cnpj, acao, **dados):
        with self.carteira.abrir() as db, db:
            db.execute("BEGIN IMMEDIATE")
            item = self.carteira.info(db, [self.carteira.item(db, cnpj)])[0]
            return self.carteira.atualizar(db, item, acao, dados, "Operador Fictício")

    def test_busca_com_filtros_e_distancia(self):
        filtro = dict(uf="sp", cidade="Sao Paulo", segmento="47211-02", porte="micro", idade="5")
        self.assertEqual(len(self.carteira.pesquisa(filtro)["empresas"]), 2)
        self.assertEqual(len(self.carteira.pesquisa(dict(filtro, telefone=True))["empresas"]), 1)
        perto = dict(raio="2", lat="-23.55", lon="-46.63")
        self.assertEqual(self.carteira.pesquisa(perto)["empresas"][0]["cnpj"], self.item["cnpj"])
        self.assertEqual(self.carteira.pesquisa(dict(perto, lat="1"))["empresas"], [])
        with self.assertRaises(prospeccao.Problema):
            self.carteira.pesquisa(dict(raio=2, lat="NaN", lon=0))

    def test_busca_vazia_posiciona_mapa_na_cidade_do_catalogo(self):
        filtro = dict(uf="SP", cidade="Sao Paulo", segmento="livraria")
        resposta = self.carteira.pesquisa(filtro)
        self.assertEqual(resposta["empresas"], [])
        self.assertEqual(resposta["centro_regiao"], [-46.579, -23.5548])
        self.assertEqual(self.carteira.pesquisa(dict(filtro, cidade="Campinas"))["centro_regiao"], [-47.0573, -22.9011])
        self.assertNotIn("centro_regiao", self.carteira.pesquisa(dict(filtro, uf="RJ")))
        self.assertNotIn("centro_regiao", self.carteira.pesquisa(dict(filtro, raio=2, lat=-23.55, lon=-46.63)))

    def test_importacao_invalida_preserva_catalogo_anterior(self):
        self.gravar_csv([self.item, self.item])
        with self.assertRaises(prospeccao.Problema):
            prospeccao.importar(self.csv, self.base, "2026-12-02")
        self.assertEqual(len(self.carteira.pesquisa({"uf":"SP"})["empresas"]), 2)

    def test_recorte_nativo_aceita_cnpj_alfanumerico_e_filtra_inativos(self):
        estab = [""] * 30
        estab[:6] = ["000XYZ12", "00A1", "00", "1", "", "02"]
        estab[10:12] = ["20120115", "4721102"]
        estab[19:25] = ["SP", "0001", "", "", "11", "00000001"]
        estab[27] = "padaria@example.invalid"
        outro = list(estab)
        outro[5] = "08"
        paths = [self.raiz / nome for nome in ("estabelecimentos", "empresas", "cnaes")]
        for caminho, linhas in zip(paths, ([estab, outro],
                [["000XYZ12","Padaria Fictícia","","","","03",""]], [["4721102","Padaria"]])):
            with caminho.open("w", encoding="latin-1", newline="") as arquivo:
                csv.writer(arquivo, delimiter=";").writerows(linhas)
        self.assertEqual(prospeccao.gravar_catalogo(
            prospeccao.recorte_receita(*paths, "0001", "Campinas", "SP"), self.base, "2026-12-01"), 1)
        item = self.carteira.pesquisa({"uf":"SP", "cidade":"Campinas"})["empresas"][0]
        self.assertEqual((item["cnpj"], item["porte"], item["telefone"], item["abertura"]),
                         ("000XYZ1200A100", "pequena", "551100000001", "2012-01-15"))

    def test_lista_situacao_e_bloqueio_por_telefone(self):
        self.outra["telefone"] = self.item["telefone"]
        self.gravar_csv([self.item, self.outra])
        prospeccao.importar(self.csv, self.base, "2026-12-01")
        cnpj = self.item["cnpj"]
        self.assertFalse(self.mudar(cnpj, "salvar")["permissao"])
        self.assertTrue(self.mudar(cnpj, "permissao", origem="Formulário fictício")["permissao"])
        self.assertEqual(self.mudar(cnpj, "situacao", situacao="respondeu")["situacao"], "respondeu")
        self.assertFalse(self.mudar(cnpj, "bloquear")["permissao"])
        empresas = self.carteira.pesquisa({"uf":"SP"})["empresas"]
        self.assertTrue(all(e["bloqueado"] for e in empresas))
        self.assertFalse(self.mudar(cnpj, "desbloquear")["permissao"])
        self.assertEqual(len(self.carteira.lista(1)["empresas"]), 1)

    def test_cota_mensal_e_inclusao_repetida(self):
        with patch.object(quota_plano, "limite", return_value=1):
            self.carteira.pesquisa({"uf":"RJ"})
            with self.assertRaisesRegex(ValueError, "busca mensal"):
                self.carteira.pesquisa({"uf":"SP"})
            self.mudar(self.item["cnpj"], "salvar")
            self.mudar(self.item["cnpj"], "salvar")
        with closing(sqlite3.connect(self.carteira.caminho)) as db:
            self.assertEqual(dict(db.execute("SELECT tipo,usos FROM prospeccao_cota")), {"buscas":1,"contatos":1})

    def test_bloqueio_antes_de_salvar_nao_consume_cota(self):
        cnpj = self.item["cnpj"]
        self.assertFalse(self.mudar(cnpj, "bloquear")["salvo"])
        self.assertEqual(self.carteira.lista(1)["empresas"], [])
        self.assertFalse(self.mudar(cnpj, "desbloquear")["bloqueado"])
        self.assertTrue(self.mudar(cnpj, "salvar")["salvo"])
        with closing(sqlite3.connect(self.carteira.caminho)) as db:
            self.assertEqual(dict(db.execute("SELECT tipo,usos FROM prospeccao_cota")), {"contatos":1})

    def test_crm_reaproveita_contato_e_retry_concorrente(self):
        autor = "Operador Fictício"
        existente = self.crm.salvar(dict(entidade="clientes", nome="Ficha fictícia",
                                         telefone="(11) 0000-0001", responsavel=autor))["id"]
        with self.carteira.abrir() as db:
            item = self.carteira.item(db, self.item["cnpj"])
        with ThreadPoolExecutor(max_workers=3) as executor:
            retornos = list(executor.map(lambda _: prospeccao.oportunidade(self.crm, item, autor, "proprio"), range(3)))
        self.assertEqual(len({r["id"] for r in retornos}), 1)
        self.assertEqual(sum(not r["existente"] for r in retornos), 1)
        info = self.crm.listar()
        self.assertEqual(len(info["clientes"]), 1)
        self.assertEqual(info["oportunidades"][0]["cliente_id"], existente)
        self.assertEqual(info["oportunidades"][0]["responsavel"], autor)
        with self.assertRaises(prospeccao.Problema) as erro:
            prospeccao.oportunidade(self.crm, item, "Outro Usuário", "proprio")
        self.assertEqual(erro.exception.status, 403)

    def test_ia_valida_respostas_e_nao_acessa_contatos(self):
        observado = []
        def chamar(instrucao, dados, max_tokens):
            observado.append(json.loads(dados))
            return '{"nota":82,"resumo":"Resumo fictício","motivo":"Compatível","mensagem":"Olá, equipe."}'
        self.assertEqual(prospeccao.resposta_ia(chamar, {"perfil":"Padarias locais"}, self.item)["nota"], 82)
        self.assertNotIn("email", observado[0]["empresa"])
        self.assertNotIn("telefone", observado[0]["empresa"])
        with self.assertRaises(prospeccao.Problema):
            prospeccao.resposta_ia(lambda *a, **k: '{"telefone":"sim"}', {"pergunta":"Padarias com telefone"})
        with self.assertRaises(prospeccao.Problema):
            prospeccao.resposta_ia(lambda *a, **k: '{"nota":101}', {"perfil":"Padarias"}, self.item)

    def test_rotas_exigem_permissao_de_prospeccao(self):
        for metodo, rota in (("GET", "/modulos/prospeccao"), ("GET", "/api/prospeccao"),
                             ("POST", "/api/prospeccao/buscar"), ("POST", "/api/prospeccao")):
            self.assertEqual(acessos.classificar(metodo, rota), ("prospeccao", 1))


if __name__ == "__main__":
    unittest.main()
