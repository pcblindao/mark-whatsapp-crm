import json
import os
import sys
import sqlite3
from contextlib import closing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from painel import saas_planos
from tests.test_saas_matriz import carregar, operacoes, publicador

with patch.dict(sys.modules, {"publicar": publicador}):
    host = carregar("quotas_host", "saas/matriz/quotas.py")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import acessos
import gestao
import modulos
import quota_plano


@unittest.skipUnless(os.name == "posix", "O serviço da matriz roda em Linux.")
class QuotasTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.slug = "loja-teste"
        self.cliente = {"slug": self.slug, "criado_em": "2026-12-11T08:10:00"}
        pasta = self.raiz / "tenants" / self.slug / "data"
        pasta.mkdir(parents=True)
        self.arq = pasta / host.NOME
        self.db = self.raiz / "tenants/marcos/data/store/saas-planos.db"
        self.db.parent.mkdir(parents=True)
        self.cfg = self.raiz / "config.json"
        self.cfg.write_text(json.dumps({"matriz": "marcos", "dominio": "example.test"}))
        self.reg = self.raiz / "registro.tsv"
        self.reg.write_text("slug\tempresa\testado\tplano\tcriado_em\nmarcos\tMatriz\tativo\tx\t\n"
                            "loja-teste\tLoja\tativo\tx\t2026-12-11T08:10:00\n")
        self.enterContext(patch.dict(os.environ, MARK_TENANT_SLUG=self.slug, SLUG=self.slug))
        self.enterContext(patch.object(quota_plano, "ARQUIVO", self.arq))

    def salvar(self, **dados):
        dados["revisao"] = saas_planos.consultar(self.db)["revisao"]
        return saas_planos.atualizar(self.db, dados, [self.cliente])

    def distribuir(self):
        host.sincronizar(self.raiz, self.cfg, self.raiz / "trava")

    def test_mcp_distribui_renova_e_revoga_no_volume(self):
        self.salvar(acao="mcp", contratado=True, **self.cliente)
        self.distribuir()
        self.assertTrue(modulos.ativo(self.raiz, "mcp"))
        with patch("time.time", return_value=quota_plano.documento()["mcp_valido_ate"]):
            self.assertFalse(modulos.ativo(self.raiz, "mcp"))
            self.distribuir()
            self.assertTrue(modulos.ativo(self.raiz, "mcp"))
            self.salvar(acao="mcp", contratado=False, **self.cliente)
            self.distribuir()
            self.assertFalse(modulos.ativo(self.raiz, "mcp"))
            self.assertFalse(self.arq.exists())

    def test_distribui_cotas_de_prospeccao_ao_volume(self):
        plano = dict(acao="plano", nome="Prospecção", modulos=["prospeccao"], fixo=0)
        chave, = self.salvar(**plano, prospeccao_buscas=50, prospeccao_contatos=25)["planos"]
        self.salvar(acao="vinculo", plano=chave, extras={}, **self.cliente)
        self.distribuir()
        self.assertEqual(quota_plano.limite("prospeccao_buscas"), 50)
        self.assertEqual(quota_plano.limite("prospeccao_contatos"), 25)
        self.salvar(**plano, id=chave, prospeccao_buscas=None)
        self.distribuir()
        self.assertIsNone(quota_plano.limite("prospeccao_buscas"))

    def test_distribuicao_editar_trocar_desvincular_e_reutilizar_slug(self):
        def plano(nome, n, **extra):
            return self.salvar(acao="plano", nome=nome, modulos=["crm"], usuarios_incluidos=n,
                               numeros_incluidos=n, fixo=9000, **extra)["planos"]
        chave, = plano("Um", 1)
        self.salvar(acao="vinculo", plano=chave, extras={"whatsapp": 1}, **self.cliente)
        self.distribuir()
        self.assertEqual(json.loads(self.arq.read_text()), {"usuarios_incluidos": 1, "numeros_incluidos": 2})
        plano("Um", 4, id=chave)
        self.distribuir()
        self.assertEqual(quota_plano.limite("usuarios_incluidos"), 4)
        outro, = set(plano("Dois", 2)) - {chave}
        self.salvar(acao="vinculo", plano=outro, extras={}, **self.cliente)
        self.distribuir()
        self.assertEqual(quota_plano.limite("numeros_incluidos"), 2)
        self.salvar(acao="vinculo", plano=None, extras={}, **self.cliente)
        self.distribuir()
        self.assertFalse(self.arq.exists())
        self.salvar(acao="vinculo", plano=chave, extras={}, **self.cliente)
        self.reg.write_text(self.reg.read_text().replace("08:10", "09:10"))
        self.distribuir()
        self.assertFalse(self.arq.exists())
        self.assertFalse((self.db.parent.parent / host.NOME).exists())

    def test_socket_privado_distribui_e_repete_entrega_sem_provisionar(self):
        chave, = self.salvar(acao="plano", nome="Equipe", modulos=["crm"], fixo=None)["planos"]
        self.salvar(acao="vinculo", plano=chave, extras={}, **self.cliente)
        gerencia = operacoes.Operacoes(self.raiz, self.cfg, comando=self.fail, gestao=self.fail)
        sincronizar = host.sincronizar
        with patch.dict(sys.modules, {"quotas": host}), patch.object(
                host, "sincronizar", side_effect=lambda app, cfg: sincronizar(app, cfg, self.raiz / "trava")):
            with patch.object(operacoes, "ler_cobranca", side_effect=AssertionError("Cobrança chamada")):
                with patch.object(host, "entregar", side_effect=OSError("Volume indisponível")):
                    with self.assertRaises(OSError):
                        gerencia.agir("marcos", {"acao": "sincronizar-quotas"})
                self.assertEqual(gerencia.agir("marcos", {"acao": "sincronizar-quotas"})[0], 200)
                self.assertEqual(quota_plano.limite("usuarios_incluidos"), 1)
                with self.assertRaises(operacoes.ErroCadastro):
                    gerencia.agir("outra-conta", {"acao": "sincronizar-quotas"})

    def test_sem_quota_legado_e_matriz(self):
        estado = {"vinculos": {self.slug: {"plano": "antigo", "extras": {"whatsapp": 1},
                                           "criado_em": self.cliente["criado_em"]}},
                  "planos": {"antigo": {"fixo": 100}}}
        self.assertEqual(host.limites(estado, self.cliente), {})
        self.assertIsNone(quota_plano.limite("usuarios_incluidos"))
        self.arq.write_text('{"usuarios_incluidos":1}')
        self.assertIsNone(quota_plano.limite("numeros_incluidos"))
        with patch.dict(os.environ, MARK_TENANT_SLUG="marcos"):
            self.assertIsNone(quota_plano.limite("usuarios_incluidos"))

    def test_usuarios_concorrentes_reativar_e_preservar_acima(self):
        self.arq.write_text('{"usuarios_incluidos":2}')
        self.enterContext(patch.object(acessos, "ARQ", str(self.raiz / "acessos.json")))
        self.enterContext(patch.object(acessos, "AUD", str(self.raiz / "aud.jsonl")))
        self.enterContext(patch.object(acessos, "_cache", {"mt": None, "dados": None}))
        dono = {"tipo": "dono", "nome": "Dono"}
        def agir(acao, **d):
            return acessos.agir(dict(acao=acao, **d), dono, "127.0.0.1")
        def criar(i):
            try:
                return agir("pessoa_criar", nome="Teste", funcao="gestor", email=f"p{i}@example.test",
                            senha="Exemplo-local-42!")["id"]
            except ValueError as erro:
                self.assertIn("2 usuários", str(erro))
                return None
        with ThreadPoolExecutor(2) as pool:
            ids = [i for i in pool.map(criar, (1, 2)) if i]
        self.assertEqual(len(ids), 1)
        self.arq.write_text('{"usuarios_incluidos":1}')
        agir("pessoa_editar", id=ids[0], nome="Nome atualizado")
        self.assertTrue(acessos._ler()["pessoas"][0]["ativo"])
        agir("pessoa_desativar", id=ids[0])
        with self.assertRaisesRegex(ValueError, "1 usuário"):
            agir("pessoa_ativar", id=ids[0])
        self.arq.unlink()
        agir("pessoa_ativar", id=ids[0])

    def test_gestao_respeita_quota_inclusive_na_reativacao(self):
        self.enterContext(patch.object(gestao, "DB", str(self.raiz / "gestao.db")))
        self.arq.write_text('{"usuarios_incluidos":2}')
        user = gestao.panel_owner()
        payload = dict(username="teste", password="Exemplo-local-42!", grants={"estoque": ["read"]})
        gestao.manage_users(user, payload)
        with self.assertRaisesRegex(ValueError, "2 usuários"):
            gestao.manage_users(user, dict(payload, username="outro"))
        with gestao.db() as conn:
            conn.execute("UPDATE users SET enabled=0 WHERE username='teste'")
        self.arq.write_text('{"usuarios_incluidos":1}')
        with self.assertRaisesRegex(ValueError, "1 usuário"):
            gestao.create_user(**payload)

    def test_perfis_tecnicos_nao_ocupam_vagas_adicionais(self):
        acessos_arq = self.raiz / "acessos.json"
        acessos_arq.write_text('{"pessoas":[{"id":"p1","ativo":true}]}')
        banco = self.raiz / "gestao.db"
        with closing(sqlite3.connect(banco)) as db, db:
            db.execute("CREATE TABLE users (username TEXT, enabled INTEGER)")
            db.executemany("INSERT INTO users VALUES (?, 1)", [
                ("ac:p1",), ("api_0123456789abcdef",), ("__painel__",), ("pessoa-legada",)])
        with closing(sqlite3.connect(self.raiz / "integracoes.db")) as db, db:
            db.execute("CREATE TABLE api_keys (id TEXT, owner_uid INTEGER)")
            db.execute("INSERT INTO api_keys VALUES ('0123456789abcdef12345678', 2)")
        quota_plano.conferir_usuarios(4, acessos_arq, banco)
        with self.assertRaisesRegex(ValueError, "3 usuários"):
            quota_plano.conferir_usuarios(3, acessos_arq, banco)

    def test_qr_pendente_e_oficial_disputam_a_mesma_vaga(self):
        self.arq.write_text('{"numeros_incluidos":1}')
        status = {"logged_in": False, "active": False}
        oficiais = []
        def adicionar(alvo):
            try:
                with quota_plano.numero(alvo, ["qr"], lambda _: status, lambda: oficiais):
                    if alvo:
                        status["active"] = True
                    else:
                        oficiais.append("oficial")
                return True
            except ValueError as erro:
                self.assertIn("1 número de WhatsApp", str(erro))
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(adicionar, ("qr", None))), 1)
        oficiais[:] = ["oficial"]
        status.update(logged_in=True, active=False)
        self.assertTrue(adicionar("qr"))
        with self.assertRaisesRegex(ValueError, "1 número de WhatsApp"):
            with quota_plano.numero("qr", ["qr"], lambda _: status, lambda: oficiais, substituir=True):
                self.fail("A troca forçada não deve desligar o aparelho existente.")
        self.assertFalse(adicionar(None))
        self.arq.unlink()
        self.assertTrue(adicionar(None))
