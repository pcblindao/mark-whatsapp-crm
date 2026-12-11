import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RAIZ = Path(__file__).resolve().parents[1]


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, RAIZ / caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


matriz = carregar("saas_matriz", "painel/saas_matriz.py")
publicador = carregar("publicar_matriz", "saas/matriz/publicar.py")


class TestMatriz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        self.registro = self.raiz / "registro.tsv"
        self.registro.write_text(
            "slug\tempresa\temail\tplano\testado\n"
            "matriz\tOperador Exemplo\tadmin@example.invalid\tessencial\tativo\n"
            "web-cliente\tEmpresa Web\tweb@example.invalid\tteste\tativo\n"
            "outro-cliente\tEmpresa Manual\tmanual@example.invalid\tessencial\tsuspenso\n",
            encoding="utf-8",
        )
        self.catalogo = self.raiz / "clientes.json"

    def test_todas_as_origens_sem_dados_privados(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        self.assertEqual([cliente["slug"] for cliente in dados["clientes"]], ["outro-cliente", "web-cliente"])
        self.assertNotIn("@example.invalid", json.dumps(dados))

    def test_matriz_precisa_ser_conta_existente(self):
        with self.assertRaises(ValueError):
            publicador.catalogo(self.registro, "nao-existe", "crm.example.invalid")
        with self.assertRaises(ValueError):
            publicador.catalogo(self.registro, "matriz", "http://crm.example.invalid")

    def test_catalogo_so_para_dono_autenticado_da_matriz(self):
        dados = publicador.catalogo(self.registro, "matriz", "crm.example.invalid")
        self.catalogo.write_text(json.dumps(dados), encoding="utf-8")
        with patch.object(matriz, "CATALOGO", self.catalogo):
            self.assertEqual(matriz.resposta("matriz", False)[0], 404)
            self.assertEqual(matriz.resposta("web-cliente", True)[0], 404)
            status, corpo = matriz.resposta("matriz", True)
            self.assertEqual(status, 200)
            self.assertEqual(corpo["clientes"][1]["url"], "https://web-cliente.crm.example.invalid/")

    def test_docker_individual_tem_uma_matriz_sem_clientes(self):
        self.assertEqual(matriz.resposta("matriz", True, True), (200, {"clientes": []}))
        self.assertEqual(matriz.resposta("matriz", False, True)[0], 404)
        self.assertEqual(matriz.resposta("outro-cliente", True, True)[0], 404)

    def test_instalacao_sem_matriz_e_catalogo_invalido(self):
        with patch.object(matriz, "CATALOGO", self.catalogo):
            self.assertEqual(matriz.resposta("matriz", True)[0], 404)
            self.catalogo.write_text("arquivo inválido", encoding="utf-8")
            self.assertEqual(matriz.resposta("matriz", True)[0], 503)
