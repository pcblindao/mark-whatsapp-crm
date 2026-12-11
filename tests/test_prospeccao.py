import csv
import json
import os
import sqlite3
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from zipfile import ZipFile

import httpx
import openai

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))

import acessos
import crm
import ia_uso
import kimi_api
import prospeccao
import prospeccao_geo
import prospeccao_cnpj
import prospeccao_pesquisas
import prospeccao_web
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
                         telefone="(11) 0000-0001", email="contato@example.invalid", site="",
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
        estab[27] = "contato@example.invalid"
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


class PesquisaWebTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.carteira = prospeccao.Carteira(self.raiz / "carteira.db", self.raiz / "sem-catalogo.db")
        self.config = {"provedor": "openai", "chave_openai": "chave-ficticia-do-cliente"}
        self.pesquisas = prospeccao_pesquisas.Pesquisas(self.carteira, {"_ia_cfg": lambda: self.config})
        self.fonte = "https://example.com/fonte-ficticia"
        self.empresa = dict(nome="Padaria Oficina Fictícia", endereco="Rua da Demostração, 42",
                            segmento="Padaria", telefone="(11) 0000-0000", cidade="Santo André",
                            uf="SP", fonte=self.fonte, site="https://example.com")

    def esperar(self, id_pesquisa):
        prazo = time.monotonic() + 3
        while time.monotonic() < prazo:
            r = self.pesquisas.detalhe(id_pesquisa)
            if r["estado"] != "em_curso" and not self.pesquisas.vaga.locked():
                return r
            time.sleep(.02)
        self.fail("A pesquisa não terminou.")

    def test_fonte_precisa_vir_da_ferramenta_e_conteudo_e_limitado(self):
        resposta = json.dumps({"empresas": [
            dict(self.empresa, cnpj="99999999000191"),
            dict(self.empresa, fonte="https://example.org/inventada"),
            dict(self.empresa, fonte="javascript:alert(1)"),
            dict(self.empresa, fonte="https://127.0.0.1/"),
        ], "proxima": " padarias artesanais "})
        itens, proxima = prospeccao_web.interpretar(resposta, [self.fonte, "javascript:alert(1)", "https://127.0.0.1"])
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["fonte"], self.fonte)
        self.assertEqual(itens[0]["cnpj_web"], "99999999000191")
        self.assertEqual(proxima, "padarias artesanais")

    def kimi_simulado(self, passos):
        chamadas = []
        restantes = iter(passos)

        def responder(req):
            chamadas.append((req.url.path, json.loads(req.content)))
            resposta = next(restantes)
            if callable(resposta):
                resposta = resposta(req)
            if isinstance(resposta, int):
                return httpx.Response(resposta, json={"error": {"message": self.config["chave_kimi"]}})
            return httpx.Response(200, json=resposta)

        self.config = {"provedor": "kimi", "chave_kimi": "credencial-ficticia-do-cliente",
                       "modelo_kimi": "kimi-k3"}
        cliente = openai.OpenAI(api_key=self.config["chave_kimi"], base_url="https://mock.example.com/v1",
                                max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(responder)))
        return patch.object(kimi_api, "cliente", return_value=cliente), chamadas

    def kimi_resposta(self, *, conteudo=None, consulta=None, id_chamada="search-1"):
        mensagem = {"role": "assistant", "content": conteudo, "reasoning_content": "Raciocínio fictício"}
        if consulta:
            mensagem["tool_calls"] = [{"id": id_chamada, "type": "function", "function": {
                "name": "buscar_empresas", "arguments": json.dumps({"consulta": consulta})}}]
        return {"choices": [{"index": 0, "message": mensagem, "finish_reason": "tool_calls" if consulta else "stop"}],
                "usage": {"prompt_tokens": 110, "completion_tokens": 40, "total_tokens": 150}}

    def test_kimi_duas_buscas_cliente_sem_catalogo_e_fontes_da_ferramenta(self):
        bruto = json.dumps({"empresas": [self.empresa, dict(self.empresa, fonte="https://example.org/inventada")]})
        busca = {"search_results": [{"url": self.fonte, "title": "Demonstração",
                                    "chunks": [{"text": "Padaria Oficina Fictícia na Rua da Demonstração."}]},
                                    {"url": "http://127.0.0.1/"}]}
        api, chamadas = self.kimi_simulado([self.kimi_resposta(consulta="Padarias Santo André"), busca,
                                            self.kimi_resposta(consulta="Padarias ABC", id_chamada="search-2"),
                                            {"search_results": []}, self.kimi_resposta(conteudo=bruto)])
        uso = ia_uso.UsoIA(self.raiz / "uso.db")
        self.pesquisas = prospeccao_pesquisas.Pesquisas(self.carteira, {
            "_ia_cfg": lambda: self.config, "_ia_uso_recurso": ia_uso.recurso,
            "_ia_uso_tentativa": uso.tentativa, "_ia_uso_tokens": ia_uso.tokens,
        })
        with api:
            consulta = self.pesquisas.iniciar("Padarias em Santo André", "Operador do cliente")
            r = self.esperar(consulta["id"])
        self.assertEqual((r["estado"], r["provedor"]), ("concluida", "kimi"), r)
        self.assertEqual([e["fonte"] for e in r["empresas"]], [self.fonte])
        self.assertIsNotNone(r["empresas"][0]["lat"])
        self.assertEqual([path for path, _ in chamadas],
                         ["/v1/chat/completions", "/v1/tools/search_pro", "/v1/chat/completions",
                          "/v1/tools/search_pro", "/v1/chat/completions"])
        primeira, segunda, ultima = (chamadas[i][1] for i in (0, 2, 4))
        self.assertEqual(primeira["model"], "kimi-k3")
        self.assertEqual(primeira["tool_choice"], "required")
        self.assertIn("reasoning_content", segunda["messages"][-2])
        self.assertEqual(segunda["messages"][-1]["tool_call_id"], "search-1")
        self.assertNotIn("127.0.0.1", segunda["messages"][-1]["content"])
        self.assertEqual(ultima["messages"][-1]["tool_call_id"], "search-2")
        self.assertNotIn("tools", ultima)
        self.assertEqual(ultima["max_completion_tokens"], prospeccao_web.MAX_SAIDA - 80)
        self.assertIn("Kimi analisando 1 fonte da busca 1…", r["etapas"])
        linha, = uso.resumo(7)["linhas"]
        self.assertEqual((linha["chamadas"], linha["entrada"], linha["saida"]), (3, 330, 120))
        self.assertNotIn(self.config["chave_kimi"], json.dumps(r))

    def test_kimi_erros_publicos_e_respostas_sem_fonte(self):
        def timeout(req):
            raise httpx.ReadTimeout(self.config["chave_kimi"], request=req)

        busca = self.kimi_resposta(consulta="Padarias Santo André")
        texto = self.kimi_resposta(conteudo=json.dumps({"empresas": [self.empresa]}))
        for passos, status, trecho in (
            ([401], 400, "inválida"),
            ([busca, 403], 502, "acesso à busca"),
            ([busca, 429], 429, "limite de uso"),
            ([busca, timeout], 504, "demorou demais"),
            ([texto], 502, "não executou a busca"),
            ([busca, {"search_results": []}, self.kimi_resposta(conteudo="JSON inválido")], 502, "pesquisa inválida"),
            ([busca, {"search_results": [{"snippet": self.fonte}]}, texto], None, ""),
        ):
            with self.subTest(status=status, trecho=trecho):
                api, chamadas = self.kimi_simulado(passos)
                with api:
                    def rodar():
                        return prospeccao_web.rodada(self.config, "Padarias", "padarias", [], lambda _: None,
                                                     lambda: None, time.monotonic() + 10, {}, 2)
                    if status is None:
                        self.assertEqual(rodar(), ([], ""))
                    else:
                        with self.assertRaises(prospeccao_web.Falha) as erro:
                            rodar()
                        self.assertEqual(erro.exception.status, status)
                        self.assertIn(trecho, str(erro.exception))
                        self.assertNotIn(self.config["chave_kimi"], str(erro.exception))
                self.assertEqual(len(chamadas), len(passos))

    def test_kimi_cancelada_enquanto_busca_nao_chama_modelo_de_novo(self):
        bateu, seguir = threading.Event(), threading.Event()

        def fonte(_):
            bateu.set()
            self.assertTrue(seguir.wait(3))
            return {"search_results": [{"url": self.fonte}]}

        api, chamadas = self.kimi_simulado([self.kimi_resposta(consulta="Padarias"), fonte])
        with api:
            consulta = self.pesquisas.iniciar("Padarias", "Operador")
            try:
                self.assertTrue(bateu.wait(3))
                self.pesquisas.alterar(consulta["id"], "pesquisa_cancelar")
            finally:
                seguir.set()
            r = self.esperar(consulta["id"])
        self.assertEqual(r["estado"], "cancelada")
        self.assertEqual(r["empresas"], [])
        self.assertEqual(len(chamadas), 2)

    def test_cliente_com_ia_propria_sem_catalogo_salve_reabra_e_isole(self):
        bateu = threading.Event()
        seguir = threading.Event()

        def rodada(config, pergunta, termo, anteriores, progresso, conferir, prazo, g, max_ferramentas):
            self.assertEqual(config, self.config)
            if not anteriores:
                progresso("Abrindo fonte 1…")
                return [self.empresa], "outro termo"
            bateu.set()
            self.assertTrue(seguir.wait(2))
            return [self.empresa, dict(self.empresa, nome="Forno Fictício", cidade="", telefone="")], ""

        with patch.object(prospeccao_web, "rodada", side_effect=rodada) as prov:
            consulta = self.pesquisas.iniciar("Padarias artesanais", "Operador do cliente")
            self.assertTrue(bateu.wait(2))
            parcial = self.pesquisas.detalhe(consulta["id"])
            self.assertEqual(parcial["estado"], "em_curso")
            self.assertEqual(len(parcial["empresas"]), 1)
            with self.assertRaises(prospeccao_web.Falha):
                self.pesquisas.iniciar("Outra pesquisa", "Operador do cliente")
            seguir.set()
            resultado = self.esperar(consulta["id"])
            self.assertEqual(resultado["estado"], "concluida")
            self.assertEqual(resultado["autor"], "Operador do cliente")
            self.assertEqual(resultado["provedor"], "openai")
            self.assertEqual(len(resultado["empresas"]), 2)
            mapeada, sem_pino = resultado["empresas"]
            self.assertIn("município aproximado", mapeada["localizacao_fonte"])
            self.assertIsNone(sem_pino["lat"])
            self.assertIn("Abrindo fonte 1…", resultado["etapas"])
            self.assertFalse(mapeada["salvo"])
            self.assertEqual(self.carteira.lista(1)["empresas"], [])
            with self.carteira.abrir() as db, db:
                self.assertEqual(db.execute("SELECT count(*) FROM prospeccao_cota").fetchone()[0], 0)
                self.carteira.atualizar(db, mapeada, "salvar", {}, "Operador do cliente")
                self.assertEqual(db.execute("SELECT usos FROM prospeccao_cota WHERE tipo='contatos'").fetchone()[0], 1)
            self.pesquisas.alterar(consulta["id"], "pesquisa_renomear", "Pesquisa da semana")
            self.assertEqual(self.pesquisas.lista()[0]["titulo"], "Pesquisa da semana")
            self.assertTrue(self.pesquisas.detalhe(consulta["id"])["empresas"][0]["salvo"])
            outra = prospeccao_pesquisas.Pesquisas(
                prospeccao.Carteira(self.raiz / "outro-cliente.db", self.raiz / "sem-catalogo.db"), {})
            self.assertEqual(outra.lista(), [])
            with self.assertRaises(prospeccao_web.Falha) as erro:
                outra.detalhe(consulta["id"])
            self.assertEqual(erro.exception.status, 404)
            self.pesquisas.alterar(consulta["id"], "pesquisa_apagar")
            self.assertEqual(len(self.carteira.lista(1)["empresas"]), 1)
            with self.assertRaises(prospeccao_web.Falha):
                self.pesquisas.detalhe(consulta["id"])
            self.assertEqual(prov.call_count, 2)

    def test_cancelar_impede_lote_posterior_e_apagar_nao_devolve_cota(self):
        bateu, seguir = threading.Event(), threading.Event()

        def rodada(config, pergunta, termo, anteriores, progresso, conferir, prazo, g, max_ferramentas):
            bateu.set()
            self.assertTrue(seguir.wait(2))
            return [self.empresa], ""

        with patch.dict(os.environ, {"PAINEL_PROSPECCAO_IA_DIA": "1"}), patch.object(
                prospeccao_web, "rodada", side_effect=rodada):
            r = self.pesquisas.iniciar("Padarias", "Operador")
            self.assertTrue(bateu.wait(2))
            self.pesquisas.alterar(r["id"], "pesquisa_cancelar")
            seguir.set()
            self.assertEqual(self.esperar(r["id"])["empresas"], [])
            self.pesquisas.alterar(r["id"], "pesquisa_apagar")
            with self.assertRaises(prospeccao_web.Falha) as erro:
                self.pesquisas.iniciar("Padarias", "Operador")
            self.assertEqual(erro.exception.status, 429)

    def test_fallback_catalogo_com_cobertura_e_cota(self):
        p = self.raiz / "sp.db"
        prospeccao.gravar_catalogo([dict(cnpj="00000000000100", nome="Padaria Fictícia", cnae="4721102",
            segmento="Padaria", cidade="Santo André", uf="SP")], p, "2026-11-14")
        self.carteira.catalogo = p
        self.config["provedor"] = "chatgpt"
        self.pesquisas.g["ia_chamar"] = lambda *a, **kw: '{"segmento":"floricultura","cidade":"Santo André","uf":"SP"}'
        with patch.object(prospeccao_web, "rodada") as web:
            r = self.pesquisas.iniciar("Floriculturas", "Operador")
            final = self.esperar(r["id"])
            self.assertIn("só o catálogo", final["aviso"])
            self.assertEqual(final["empresas"], [])
            self.assertEqual(self.carteira.cobertura(), ["Santo André · SP"])
            with self.carteira.abrir() as db:
                self.assertEqual(db.execute("SELECT usos FROM prospeccao_cota WHERE tipo='buscas'").fetchone()[0], 1)
            web.assert_not_called()

    def test_api_cnpj_limites_cache_timeout_e_baixada(self):
        cnpj = next("999999990001" + str(n).zfill(2) for n in range(100)
                    if prospeccao_cnpj.digitos("999999990001" + str(n).zfill(2)))
        payload = dict(cnpj=cnpj, situacao_cadastral=8, municipio="Santo André", uf="SP",
                       razao_social="Pessoa Fictícia 12345678901", edicao_receita="2026-11", qsa=[{"cpf": "deve ser descartado"}])
        ficha = prospeccao_cnpj.Cadastros(self.carteira)
        limites, pausas = {}, {}
        now = time.monotonic()
        with patch.object(prospeccao_cnpj, "_proxima", limites), patch.object(prospeccao_cnpj, "_aguardar", pausas), patch.object(
                prospeccao_cnpj, "_http", side_effect=[HTTPError("",429,"",{"Retry-After":"90"},None), payload]) as http:
            self.assertIsNone(ficha.validar("123", lambda: None, now + 30))
            http.assert_not_called()
            item = ficha.validar(cnpj, lambda: None, now + 30)
            self.assertFalse(item["ativo"])
            self.assertEqual(item["cadastro_fonte"], "BrasilAPI")
            self.assertEqual(ficha.validar(cnpj, lambda: None, now + 30), item)
            self.assertEqual(http.call_count, 2)
            self.assertGreaterEqual(pausas["Minha Receita"], now + 89)
            with self.carteira.abrir() as db:
                cache = db.execute("SELECT dados FROM prospeccao_cnpj_cache").fetchone()[0]
                self.assertNotIn("deve ser descartado", cache)
                self.assertNotIn("12345678901", cache)

        with patch.object(prospeccao_cnpj, "_proxima", {}), patch.object(prospeccao_cnpj, "_aguardar", {}), patch.object(
                prospeccao_cnpj, "_http", side_effect=TimeoutError) as http:
            self.assertEqual(prospeccao_cnpj._consultar("BrasilAPI", "https://example.com/", 1, lambda: None, now + 30), (0,None))
            self.assertEqual(http.call_count, 1)

    def test_descarta_cnpj_baixado_e_enriquece_ativo_sem_catalogo(self):
        base1, base2 = "999999990001", "999999980001"
        chaves = [next(b + str(n).zfill(2) for n in range(100) if prospeccao_cnpj.digitos(b + str(n).zfill(2)))
                  for b in (base1, base2)]
        empresas = [dict(self.empresa, nome="Padaria Fictícia " + str(i), cnpj_web=c)
                    for i,c in enumerate(chaves)]
        respostas = [dict(cnpj=chaves[0], situacao_cadastral=8),
                     dict(cnpj=chaves[1], situacao_cadastral=2, municipio="Santo André", uf="SP",
                          logradouro="Rua Fictícia", numero="20", email="contato@example.invalid",
                          ddd_telefone_1="1100000000", cnae_fiscal=4721102, cnae_fiscal_descricao="Padaria",
                          codigo_porte="01", data_inicio_atividade="2020-01-03")]
        itens = [prospeccao_cnpj._normalizar(p,c,"BrasilAPI") for p,c in zip(respostas,chaves)]
        verificadas = [dict(i,cadastro_fonte="BrasilAPI",edicao="",cadastro_consultado="2026-11-15") for i in itens]
        with patch.object(prospeccao_web, "rodada", return_value=(empresas,"")), patch.object(
                prospeccao_cnpj.Cadastros,"validar",side_effect=verificadas):
            r = self.pesquisas.iniciar("Padarias", "Operador")
            final = self.esperar(r["id"])
        (empresa,) = final["empresas"]
        self.assertEqual(empresa["cnpj"], chaves[1])
        self.assertTrue(empresa["confirmado"])
        self.assertEqual(empresa["email"], "contato@example.invalid")
        self.assertEqual(empresa["porte"], "micro")
        self.assertIn("Rua Fictícia", empresa["endereco"])

    def test_rota_exige_ia_e_prospeccao_antes_de_iniciar(self):
        class Erro(Exception):
            code = 502

        class Handler:
            def __init__(self, liberado=True):
                self.path = prospeccao.ROTA
                payload = b'{"acao":"pesquisa_iniciar","pergunta":"Padarias"}'
                self.headers = {"Content-Length": len(payload)}
                self.rfile = BytesIO(payload)
                self.liberado = liberado
            def portaria(self, post):
                return self.liberado
            def json(self, dados, status=200):
                return status, dados
            do_GET = do_POST = lambda self: None

        niveis = {"prospeccao": 1, "ia": 0}
        prospeccao.instalar(Handler, {
            "AQUI": self.raiz, "CONTA_ID": "cliente-ficticio", "usuarios_do_painel": lambda: [],
            "_acessos_mod": SimpleNamespace(resumo_eu=lambda _: {"success": True, "niveis": niveis, "tipo": "dono"}),
            "ErroEnvio": Erro, "_ia_cfg": lambda: self.config,
        })
        self.assertIsNone(Handler(False).do_POST())
        self.assertEqual(Handler().do_POST()[0], 403)
        niveis["ia"] = 1
        with patch.object(prospeccao_web, "rodada", return_value=([], "")):
            status, payload = Handler().do_POST()
            self.assertEqual(status, 202)
            self.assertTrue(payload["success"])
            limite = time.monotonic() + 2
            while time.monotonic() < limite:
                handler = Handler()
                handler.path += "?pesquisa=" + payload["pesquisa"]["id"]
                if handler.do_GET()[1]["pesquisa"]["estado"] != "em_curso":
                    break
                time.sleep(.02)
            else:
                self.fail("Busca da rota não concluiu.")

    def test_cnpj_alfanumerico_e_limites_por_pedido(self):
        self.assertEqual(prospeccao_cnpj.digitos("12.ABC.345/01DE-35"), "12ABC34501DE35")
        self.assertEqual(prospeccao_cnpj.digitos("12.ABC.345/01DE-36"), "")
        self.assertEqual(prospeccao_cnpj.digitos("99.999.999/0001-92"), "")
        numerico = next("999999990001" + str(i).zfill(2) for i in range(100)
                        if prospeccao_cnpj.digitos("999999990001" + str(i).zfill(2)))
        self.assertEqual(prospeccao_cnpj.digitos(numerico), numerico)
        with patch.dict(os.environ, {"PAINEL_PROSPECCAO_IA_CHAMADAS": "1"}), patch.object(
                prospeccao_web, "rodada", return_value=([self.empresa],"outra busca")) as rodada:
            r = self.pesquisas.iniciar("Padarias", "Operador")
            self.assertIn("limite de chamadas", self.esperar(r["id"])["aviso"])
            self.assertEqual(rodada.call_count, 1)
            self.assertEqual(rodada.call_args.args[-1], 1)

    def test_catalogo_local_confirma_e_geocodifica_antes_da_api(self):
        cnpj = "12ABC34501DE35"
        local = self.raiz / "abc.db"
        prospeccao.gravar_catalogo([dict(cnpj=cnpj, nome=self.empresa["nome"], cnae="4721102", segmento="Padaria",
            cidade="Santo André", uf="SP", endereco="Rua da Demostração, 42", lat="-23.66", lon="-46.53",
            localizacao_fonte=prospeccao_geo.PRECISOES[1])], local, "2026-11-14")
        self.carteira.catalogo = local
        with patch.object(prospeccao_web, "rodada", return_value=([dict(self.empresa, cnpj_web=cnpj)], "")), patch.object(
                prospeccao_cnpj.Cadastros, "validar") as api:
            r = self.pesquisas.iniciar("Padaria", "Operador")
            (item,) = self.esperar(r["id"])["empresas"]
            api.assert_not_called()
        self.assertTrue(item["confirmado"])
        self.assertEqual(item["cnpj"], cnpj)
        self.assertEqual(item["localizacao_fonte"], prospeccao_geo.PRECISOES[1])

    def test_cnpja_open_confirma_sem_persistir_ficha(self):
        chave = "12ABC34501DE35"
        ficha = prospeccao_cnpj.Cadastros(self.carteira, consultar=lambda prov, *_: (404,None) if prov != "CNPJá Open"
             else (200, dict(taxId=chave, status={"id":2}, alias="Empresa Fictícia",
                             company={"members":[{"sobrenome":"Informação descartada"}]})))
        r = ficha.validar(chave, lambda:None, time.monotonic()+20)
        self.assertTrue(r["ativo"])
        self.assertTrue(r["validacao_sem_ficha"])
        r = prospeccao_pesquisas.Referencias(None, prospeccao.normalizar, prospeccao.numero,
                                            prospeccao.centros_cidades(), prospeccao.CAMPOS).enriquecer(self.empresa,r)
        self.assertEqual(r["cadastro_fonte"], "CNPJá Open")
        self.assertEqual(r["nome"], self.empresa["nome"])
        with self.carteira.abrir() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM prospeccao_cnpj_cache").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
