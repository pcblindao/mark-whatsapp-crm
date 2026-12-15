"""Módulos ligados ou desligados por conta: estado padrão, gravação e mapa de rotas (sem HTTP)."""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))

import hotel  # noqa: E402
import modulos  # noqa: E402

TZ = timezone(timedelta(hours=-3))
T0 = datetime(2030, 1, 10, 12, 0, tzinfo=TZ)

IDS_ESPERADOS = ("crm", "prospeccao", "hotel", "tarefas", "contatos", "agenda", "estoque", "financeiro", "automacoes",
                 "campanhas", "relatorios", "agentes", "mapas", "ia")


class ModulosEstadoTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_ids_sao_os_pedidos(self):
        self.assertEqual(modulos.IDS, IDS_ESPERADOS)

    def test_sem_arquivo_preserva_o_legado_sem_mcp(self):
        self.assertEqual(modulos.ler(self.dir), dict.fromkeys(IDS_ESPERADOS, True) | {"mcp": False})
        self.assertTrue(modulos.ativo(self.dir, "hotel"))
        self.assertFalse((self.dir / "modulos.json").exists())

    def test_arquivo_ilegivel_preserva_apenas_o_legado(self):
        (self.dir / "modulos.json").write_text("{ isto não é json", encoding="utf-8")
        self.assertEqual(modulos.ler(self.dir), dict.fromkeys(IDS_ESPERADOS, True) | {"mcp": False})

    def test_arquivo_com_tipo_errado_ignora_o_valor(self):
        (self.dir / "modulos.json").write_text('{"modulos": {"hotel": "nao", "crm": false}}', encoding="utf-8")
        mapa = modulos.ler(self.dir)
        self.assertTrue(mapa["hotel"])
        self.assertFalse(mapa["crm"])

    def test_definir_grava_e_so_muda_o_pedido(self):
        mapa = modulos.definir(self.dir, "hotel", False)
        self.assertFalse(mapa["hotel"])
        self.assertTrue(mapa["crm"])
        self.assertFalse(modulos.ativo(self.dir, "hotel"))
        self.assertEqual(json.loads((self.dir / "modulos.json").read_text(encoding="utf-8"))["modulos"]["hotel"], False)
        modulos.definir(self.dir, "hotel", True)
        self.assertTrue(modulos.ativo(self.dir, "hotel"))

    def test_pedido_invalido_nao_grava(self):
        with self.assertRaises(ValueError):
            modulos.definir(self.dir, "conversas", False)
        with self.assertRaises(ValueError):
            modulos.definir(self.dir, "hotel", "sim")
        self.assertFalse((self.dir / "modulos.json").exists())

    def test_modulo_fora_da_lista_nao_e_restrito(self):
        self.assertTrue(modulos.ativo(self.dir, "configuracoes"))


class ModulosRotasTest(unittest.TestCase):
    def test_rotas_de_modulo(self):
        casos = {
            "/modulos/hotel": "hotel", "/api/hotel": "hotel", "/api/hotel/foto": "hotel",
            "/modulos/tarefas": "tarefas", "/api/tarefas": "tarefas",
            "/api/tarefas/config": "tarefas", "/api/tarefas/equipe": "tarefas",
            "/crm": "crm", "/crm.html": "crm", "/api/crm": "crm", "/modulos/funil": "crm",
            "/api/crm/contatos": "contatos", "/api/contatos": "contatos", "/api/ficha": "contatos",
            "/modulos/prospeccao": "prospeccao", "/api/prospeccao/buscar": "prospeccao",
            "/api/agendamento": "agenda", "/api/gestao/estoque": "estoque",
            "/api/gestao/financeiro": "financeiro", "/api/automacoes": "automacoes",
            "/api/cadencias": "automacoes", "/api/campanhas": "campanhas", "/marketing": "campanhas",
            "/api/relatorios": "relatorios", "/api/marketing/visao": "relatorios",
            "/agentes": "agentes", "/api/agentes": "agentes", "/mapas-mentais": "mapas",
            "/api/ia/sugerir": "ia", "/api/conhecimento": "ia",
        }
        for caminho, modulo in casos.items():
            with self.subTest(caminho=caminho):
                self.assertEqual(modulos.modulo_da_rota(caminho), modulo)

    def test_rotas_essenciais_ficam_fora(self):
        for caminho in ("/", "/api/chats", "/api/mensagens", "/api/conta", "/api/canais", "/api/config-painel",
                        "/api/perfil", "/api/sessao", "/api/saude", "/api/modulos", "/api/login",
                        "/marketing/oauth/retorno", "/api/marketing/conexoes", "/api/marketing/oauth",
                        "/hotel/ical/abc.ics", "/api/contatosx", "/crmx"):
            with self.subTest(caminho=caminho):
                self.assertIsNone(modulos.modulo_da_rota(caminho))

    def test_query_nao_muda_o_modulo(self):
        self.assertEqual(modulos.modulo_da_rota("/api/hotel?acao=estado"), "hotel")


class HotelSegueModulosTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_ativo_por_padrao_mesmo_na_primeira_leitura(self):
        h = hotel.Hotel(self.dir, TZ, agora=lambda: T0.timestamp())
        self.assertTrue(h.config()["ativo"])
        self.assertTrue(h.ativo())
        self.assertTrue(h.executar("GET", "estado", {}, "Ana", 1)["ativo"])
        self.assertTrue(h.config()["ativo"])

    def test_config_nao_liga_nem_desliga(self):
        h = hotel.Hotel(self.dir, TZ, agora=lambda: T0.timestamp())
        h.config_salvar({"ativo": False, "nome": "Hotel Fictício"}, "QA fictício")
        self.assertTrue(h.ativo())
        self.assertEqual(h.config()["nome"], "Hotel Fictício")
        modulos.definir(self.dir, "hotel", False)
        h.config_salvar({"ativo": True, "nome": "Hotel Fictício 2"}, "QA fictício")
        self.assertFalse(h.ativo())
        self.assertEqual(h.config()["nome"], "Hotel Fictício 2")

    def test_desligado_nega_operacao_sem_criar_banco(self):
        modulos.definir(self.dir, "hotel", False)
        h = hotel.Hotel(self.dir, TZ, agora=lambda: T0.timestamp())
        with self.assertRaises(hotel.Problema) as cm:
            h.executar("POST", "pre_reservar", {}, "Ana", 3)
        self.assertEqual(cm.exception.status, 409)
        self.assertFalse((self.dir / "hotel.db").exists())


if __name__ == "__main__":
    unittest.main()
