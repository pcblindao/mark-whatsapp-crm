import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from painel import retencao_midia as midia, saas_planos
from tests.test_saas_matriz import carregar, matriz, publicador

with patch.dict(sys.modules, {"publicar": publicador}):
    host = carregar("quota_disco_host", "saas/matriz/quotas.py")


@unittest.skipUnless(sys.platform.startswith("linux"), "Validação do volume Linux da conta.")
class RetencaoDiscoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.slug = "loja-teste"
        self.criado = "2026-01-02T08:00:00"
        self.conta = dict(slug=self.slug, criado_em=self.criado)
        self.data = self.raiz / "tenants" / self.slug / "data"
        self.store = self.data / "store"
        self.store.mkdir(parents=True)
        self.quota = self.data / host.NOME
        self.cfg = self.raiz / "config"
        self.cfg.write_text(json.dumps(dict(matriz="marcos", dominio="example.test")))
        self.db = self.raiz / "tenants/marcos/data/store/saas-planos.db"
        self.db.parent.mkdir(parents=True)
        (self.raiz / "registro.tsv").write_text("slug\tempresa\testado\tplano\tcriado_em\tarmaz_extra_10gb\n"
            "marcos\tMatriz\tativo\tx\t\t0\n" + self.slug + "\tLoja\tativo\tx\t" + self.criado + "\t2\n")
        self.enterContext(patch.object(midia, "UID_MATRIZ", os.getuid()))

    def sincronizar(self):
        host.sincronizar(self.raiz, self.cfg, self.raiz / "lock")
        return json.loads(self.quota.read_bytes())

    def salvar(self, **d):
        return saas_planos.atualizar(self.db, dict(revisao=saas_planos.consultar(self.db)["revisao"], **d), [self.conta])

    def test_disco_sem_banco_renovacao_extras_troca_e_ficha(self):
        env = self.data.parent / "tenant.env"
        env.write_text("MARK_DISCO_GB=7\n")
        gib = 1024**3
        self.assertEqual(self.sincronizar(), {"disco_limite_bytes": 7 * gib})
        env.write_text("MARK_DISCO_GB=8\n")
        self.assertEqual(self.sincronizar(), {"disco_limite_bytes": 8 * gib})
        pasta = self.raiz / "templates"
        pasta.mkdir()
        (pasta / "planos.json").write_text('{"x":{"disco_gb":5}}')
        plano, = self.salvar(acao="plano", nome="Plano", fixo=0, modulos=["crm"])["planos"]
        self.salvar(acao="vinculo", plano=plano, extras={"disco":3}, **self.conta)
        self.assertEqual(self.sincronizar()["disco_limite_bytes"], 28 * gib)
        catalogo = self.raiz / "matriz/catalogo/clientes.json"
        catalogo.write_text(json.dumps({"matriz":"marcos","dominio":"example.test","clientes":[dict(
            self.conta, empresa="Teste", estado="ativo", plano="x", disco_limite_bytes=25*gib)]}))
        with patch.object(matriz, "CATALOGO", catalogo):
            self.assertEqual(matriz.resposta("marcos", True)[1]["clientes"][0]["disco_limite_bytes"], 28*gib)
            self.salvar(acao="vinculo", plano=None, extras={}, **self.conta)
            self.assertEqual(self.sincronizar()["disco_limite_bytes"], 25*gib)
            self.assertEqual(matriz.resposta("marcos", True)[1]["clientes"][0]["disco_limite_bytes"], 25*gib)

    def test_confirmacao_validade_e_conta_recriada(self):
        with self.assertRaises(ValueError):
            self.salvar(acao="retencao", dias=30, confirmacao="", **self.conta)
        estado = self.salvar(acao="retencao", dias=30, confirmacao=self.slug, **self.conta)
        self.assertEqual(saas_planos.apresentar(estado,[self.conta])["retencoes"][self.slug], 30)
        self.sincronizar()
        self.assertEqual(midia.prazo(self.quota, self.slug), 30)
        self.assertEqual(midia.prazo(self.quota, "marcos"), 0)
        self.assertEqual(midia.prazo(self.quota, "outra"), 0)
        with patch.object(time, "time", return_value=time.time()+121):
            self.assertEqual(midia.prazo(self.quota, self.slug), 0)
            self.sincronizar()
            self.assertEqual(midia.prazo(self.quota, self.slug), 30)
        self.salvar(acao="retencao", dias=0, **self.conta)
        self.assertNotIn(self.slug, saas_planos.apresentar(saas_planos.consultar(self.db),[self.conta])["retencoes"])
        self.salvar(acao="retencao", dias=90, confirmacao=self.slug, **self.conta)
        reg = self.raiz / "registro.tsv"
        reg.write_text(reg.read_text().replace(self.criado, "2026-01-03T08:00:00"))
        host.sincronizar(self.raiz, self.cfg, self.raiz / "lock")
        self.assertEqual(midia.prazo(self.quota, self.slug), 0)

    def test_revogacao_durante_a_expiracao_restaura_sem_perder_o_arquivo(self):
        arquivo = self.store / "TESTE.png"
        blob = b"\x89PNG\r\n\x1a\n" + b"teste"
        arquivo.write_bytes(blob)
        os.utime(arquivo, (1,1))
        fd = os.open(self.store, os.O_RDONLY | os.O_DIRECTORY)
        permissoes = iter([True, False])
        try:
            self.assertFalse(midia.expirar_arquivo(fd, arquivo.name, "image", len(blob),
                hashlib.sha256(blob).digest(), time.time(), lambda: next(permissoes)))
        finally:
            os.close(fd)
        self.assertEqual(arquivo.read_bytes(), blob)
        self.assertEqual(list(self.store.iterdir()), [arquivo])

    def test_expira_apenas_arquivo_recebido_com_hash_tipo_e_id_comprovados(self):
        jid = "5511000000000@s.whatsapp.net"
        chat = self.store / jid
        chat.mkdir()
        (self.store / "backup.db").write_bytes(b"copia")
        imagem = b"\x89PNG\r\n\x1a\n" + b"teste"
        antigo = int(time.time()) - 100*86400
        banco = self.store / "messages.db"
        with closing(sqlite3.connect(banco)) as db, db:
            db.execute("CREATE TABLE messages(chat_jid,id,media_type,filename,file_length,file_sha256,is_from_me,timestamp)")
            for nome in ("recebida","enviada","hash","recente","link","hard","documento","falsa","nova_msg","semhash"):
                conteudo = b"SQLite format 3" if nome=="falsa" else imagem
                caminho = chat / (nome+".png")
                if nome=="link":
                    caminho.symlink_to(self.store / "backup.db")
                else:
                    caminho.write_bytes(conteudo)
                    if nome=="hard":
                        os.link(caminho, self.store / "copia.png")
                    if nome!="recente":
                        os.utime(caminho,(antigo,antigo))
                db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?,datetime(?,'unixepoch'))",
                    (jid,nome,"document" if nome=="documento" else "image","arquivo.png",len(conteudo),
                     None if nome=="semhash" else hashlib.sha256(b"x" if nome=="hash" else conteudo).digest(),
                     int(nome=="enviada"),int(time.time()) if nome=="nova_msg" else antigo))
            (self.store / "441@lid").symlink_to(chat, target_is_directory=True)
            db.execute("INSERT INTO messages SELECT '441@lid',id,media_type,filename,file_length,file_sha256,0,timestamp FROM messages WHERE id='enviada'")
        self.assertEqual(midia.executar(self.store, self.quota, self.slug), 0)
        self.salvar(acao="retencao", dias=30, confirmacao=self.slug, **self.conta)
        self.sincronizar()
        self.assertEqual(midia.executar(self.store, self.quota, self.slug), 1)
        self.assertTrue((chat / "link.png").is_symlink())
        self.assertFalse((chat / "recebida.png").exists())
        self.assertEqual(len(list(chat.iterdir())), 9)
        self.assertEqual((self.store / "backup.db").read_bytes(), b"copia")
        with closing(sqlite3.connect(banco)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages").fetchone()[0], 11)
        self.assertEqual(midia.executar(self.store,self.quota,self.slug),0)
