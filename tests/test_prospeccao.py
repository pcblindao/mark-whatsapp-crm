import csv
import json
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))

import acessos
import crm
import prospeccao
import prospeccao_geo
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

    def test_pagina_carrega_mapas_com_csp_limitada(self):
        class Handler:
            path = prospeccao.PAGINA
            do_GET = do_POST = lambda self: None

            def portaria(self, _):
                return True

            def enviar(self, status, html, mime, headers):
                return status, html, headers

        csp_base = ("default-src 'none'; img-src 'self' data: blob:; connect-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; worker-src 'none'; script-src 'sha256-ficticio'")
        prospeccao.instalar(Handler, {
            "AQUI": self.raiz, "CONTA_ID": "conta-teste", "usuarios_do_painel": lambda: [],
            "_acessos_mod": SimpleNamespace(resumo_eu=lambda _: {"success": True, "niveis": {}, "tipo": "dono"}),
            "csp_com_scripts": lambda _: csp_base,
        })
        status, html, headers = Handler().do_GET()
        self.assertEqual(status, 200)
        self.assertIn("https://tiles.openfreemap.org/styles/liberty", html)
        self.assertIn("https://tiles.maps.eox.at/wmts/", html)
        diretivas = dict(d.strip().split(" ", 1) for d in headers["Content-Security-Policy"].split(";"))
        origens = "https://tiles.openfreemap.org https://tiles.maps.eox.at"
        self.assertEqual(diretivas["connect-src"], "'self' " + origens)
        self.assertEqual(diretivas["img-src"], "'self' data: blob: " + origens)
        self.assertEqual(diretivas["default-src"], "'none'")
        self.assertEqual(diretivas["worker-src"], "blob:")
        self.assertNotIn("'unsafe-inline'", diretivas["script-src"])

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

    def arquivos_geocodificacao(self):
        cadastros = [
            ("Av.", "Dr. Árvore", "000100-A", "", "13000-001"),
            ("Avenida", "Doutor Árvore", "100", "", "13000001"),
            ("Rua", "Conflito", "2", "", "13000002"),
            ("Rua", "Estimativa", "3", "", "13000003"),
            ("Rua", "Setor", "4", "", "13000004"),
            ("Rua", "Ignorada", "S/N", "Bairro A", ""),
            ("", "", "", "", "00000000"),
        ]
        empresas, estabelecimentos = [], []
        for indice, cadastro in enumerate(cadastros, 1):
            cnpj = f"{indice:08d}"
            linha = [""] * 30
            linha[:6] = [cnpj, "0001", "00", "1", "", "02"]
            linha[10:12] = ["20120115", "4721102"]
            linha[13:21] = [*cadastro[:3], "", *cadastro[3:], "SP", "6291"]
            estabelecimentos.append(linha)
            empresas.append([cnpj, f"Empresa fictícia {indice}", "", "", "", "01", ""])
        caminhos = [self.raiz / nome for nome in ("estabelecimentos", "empresas", "cnaes")]
        for caminho, linhas in zip(caminhos, (estabelecimentos, empresas, [["4721102", "Padaria"]])):
            with caminho.open("w", encoding="latin-1", newline="") as arquivo:
                csv.writer(arquivo, delimiter=";").writerows(linhas)

        csv_cnefe = self.raiz / "cnefe.csv"
        campos = sorted(prospeccao_geo.CAMPOS_CNEFE)
        endereco = dict(COD_MUNICIPIO="3509502", CEP="13000001", DSC_LOCALIDADE="Bairro A",
                        NOM_TIPO_SEGLOGR="AVENIDA", NOM_TITULO_SEGLOGR="DOUTOR", NOM_SEGLOGR="ÁRVORE",
                        NUM_ENDERECO="100", DSC_MODIFICADOR="A", LATITUDE="-22,9",
                        LONGITUDE="-47,1", NV_GEO_COORD="1")
        conflito = dict(endereco, CEP="13000002", NOM_TIPO_SEGLOGR="RUA", NOM_TITULO_SEGLOGR="",
                        NOM_SEGLOGR="CONFLITO", DSC_MODIFICADOR="", NUM_ENDERECO="2")
        linhas = [
            endereco,
            dict(endereco, LATITUDE="-22,8", DSC_MODIFICADOR="1"),
            dict(endereco, LATITUDE="NaN"),
            conflito,
            dict(conflito, LATITUDE="-22,88", NV_GEO_COORD="2"),
            dict(conflito, CEP="13000003", NOM_SEGLOGR="ESTIMATIVA", NUM_ENDERECO="3", NV_GEO_COORD="3"),
            dict(conflito, CEP="13000004", NOM_SEGLOGR="SETOR", NUM_ENDERECO="4", NV_GEO_COORD="6"),
        ]
        with csv_cnefe.open("w", encoding="utf-8-sig", newline="") as arquivo:
            gravador = csv.DictWriter(arquivo, campos, delimiter=";")
            gravador.writeheader()
            gravador.writerows(linhas)
        return caminhos, csv_cnefe

    def test_geocodifica_importacao_e_expoe_precisao_sem_inventar_raio_municipal(self):
        caminhos, csv_cnefe = self.arquivos_geocodificacao()
        zip_cnefe = self.raiz / "municipio.zip"
        with ZipFile(zip_cnefe, "w") as arquivo:
            arquivo.write(csv_cnefe, arcname="3509502_CAMPINAS.csv")
        linhas = prospeccao.recorte_receita(*caminhos, "6291", "Campinas", "SP",
                                           cnefe=(zip_cnefe, "3509502"))
        self.assertEqual(prospeccao.gravar_catalogo(linhas, self.base, "2026-11-14"), 7)
        cidade = self.carteira.pesquisa(dict(uf="SP", cidade="Campinas"))["empresas"]
        self.assertEqual([e["localizacao_fonte"] for e in cidade], [
            prospeccao_geo.PRECISOES[1], prospeccao_geo.FONTE_CEP, prospeccao_geo.FONTE_CEP,
            prospeccao_geo.PRECISOES[3], prospeccao_geo.PRECISOES[6], prospeccao_geo.PRECISOES[5],
            prospeccao_geo.FONTE_MUNICIPIO,
        ])
        self.assertTrue(all(e["lat"] is not None and e["lon"] == -47.1 for e in cidade))
        self.assertEqual([e["lat"] for e in cidade[:3]], [-22.9, -22.85, -22.89])
        perto = self.carteira.pesquisa(dict(raio=20, lat=cidade[-1]["lat"], lon=-47.1))["empresas"]
        self.assertEqual(len(perto), 6)
        self.assertNotIn(cidade[-1]["cnpj"], {e["cnpj"] for e in perto})

    def test_cnefe_de_outro_municipio_ou_layout_invalido_preserva_catalogo(self):
        caminhos, csv_cnefe = self.arquivos_geocodificacao()
        for codigo, mensagem in (("9999999", "apenas o município"), ("3509502", "cabeçalho")):
            if codigo == "3509502":
                csv_cnefe.write_text("cep;latitude;longitude\n", encoding="utf-8")
            com_erro = prospeccao.recorte_receita(*caminhos, "6291", "Campinas", "SP",
                                                cnefe=(csv_cnefe, codigo))
            with self.assertRaisesRegex(ValueError, mensagem):
                prospeccao.gravar_catalogo(com_erro, self.base, "2026-11-14")
            self.assertEqual(len(self.carteira.pesquisa({"uf": "SP"})["empresas"]), 2)
            self.assertFalse(self.base.with_suffix(".importando").exists())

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
