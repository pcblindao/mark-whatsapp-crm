import contextlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, ROOT / caminho)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


painel = carregar("painel_saude", "painel/saude.py")
host = carregar("host_saude", "saas/host/saude.py")


def amostra():
    return {"versao": 1, "medido_em": 5000, "disco_percentual": 70, "falhas": [],
            "numeros": [{"id": "principal", "canal": "qr", "estado": "conectado", "final": "1234",
                         "desde": 3500, "ultimo_evento": 4500, "fila_bridge_s": 0}],
            "filas_s": {"campanhas": 0, "webhooks": 0}}


class Prontidao(unittest.TestCase):
    def test_tabelas_e_filas(self):
        agora = round(time.time())
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.closing(sqlite3.connect(Path(tmp) / "whatsapp_oficial.db")) as db:
                db.executescript("CREATE TABLE numeros(id, status, ultimo_evento, nome, credenciais);"
                                 "INSERT INTO numeros VALUES ('ofc1','ok',3400,'Privado','privado');")
            with contextlib.closing(sqlite3.connect(Path(tmp) / "messages.db")) as db:
                db.executescript("CREATE TABLE messages(timestamp, content);"
                                 "INSERT INTO messages VALUES ('2025-01-01 00:00:00','privado');")
            g = {"AQUI": tmp, "STORE": tmp, "ACCOUNT_IDS_TODOS": ["principal"],
                 "_cn_req": lambda *a, **k: (200, b'{"success":true,"connected":false}'),
                 "_cn_json": json.loads, "_cn_store": lambda _: tmp,
                 "_cn_identidade": lambda *a: {"conectado": False, "numero": "15550001234", "desde": agora - 1500},
                 "ESTADO": "estado", "_json_arq": lambda *a, **k: {
                     "campanhas": {"fila": [{"quando": datetime.fromtimestamp(agora + 300).isoformat()}]}},
                 "_camp_dt": datetime.fromisoformat,
                 "_webhooks_fila": SimpleNamespace(filas_idade=lambda: {"automacoes": 605, "integracoes": 12})}
            with patch.object(painel.time, "time", return_value=agora):
                dados = painel.coletar(g)
            self.assertNotIn("privado", json.dumps(dados).lower())
            self.assertNotIn("15550001234", json.dumps(dados))
            self.assertEqual(dados["filas_s"], {"campanhas": 0, "webhooks": 605})
            self.assertIsNone(dados["numeros"][0]["fila_bridge_s"])
            self.assertEqual(dados["numeros"][0]["ultimo_evento"], 1735689600)
            self.assertEqual(dados["numeros"][1]["ultimo_evento"], 3400)
            self.assertEqual(painel.avaliar(dados)[0], 2)

    def test_chave_e_origem(self):
        class Pedido:
            path = "/api/prontidao"
            client_address = ("192.0.2.3", 1000)
            headers = {"Host": "localhost", "X-Forwarded-For": "127.0.0.1"}

            def do_GET(self):
                return "original"

            def json(self, dados, code=200, extra=None):
                return code

        painel.instalar(Pedido, {})
        req = Pedido()
        with patch.dict(os.environ, MARK_SAUDE_CHAVE="teste"), patch.object(painel, "coletar", return_value=amostra()):
            self.assertEqual(req.do_GET(), 403)
            req.headers["X-Mark-Saude"] = "teste"
            self.assertEqual(req.do_GET(), 200)
            with patch.object(painel, "coletar", return_value={**amostra(), "disco_percentual": 98}):
                self.assertEqual(req.do_GET(), 503)
            req.path = "/api/vivo"
            self.assertEqual(req.do_GET(), "original")
        # Pedido local por socket de pilha dupla, sem chave e sem cabeçalho de repasse.
        local = Pedido()
        local.client_address = ("::ffff:127.0.0.1", 1000)
        local.headers = {"Host": "127.0.0.1:8780"}
        with patch.dict(os.environ, MARK_SAUDE_CHAVE=""), patch.object(painel, "coletar", return_value=amostra()):
            self.assertEqual(local.do_GET(), 200)

    def test_limites(self):
        d = amostra()
        n = d["numeros"][0]
        n["estado"] = "desconectado"
        for idade, esperado in ((299, 0), (300, 1), (899, 1), (900, 2)):
            n["desde"] = d["medido_em"] - idade
            self.assertEqual(painel.avaliar(d)[0], esperado)
        n["estado"] = "conectado"
        for uso, esperado in ((84, 0), (85, 1), (95, 2)):
            d["disco_percentual"] = uso
            self.assertEqual(painel.avaliar(d)[0], esperado)
        d["disco_percentual"] = 10
        n["fila_bridge_s"] = 900
        self.assertEqual(painel.avaliar(d)[0], 2)

    def test_falha_e_registro_ausente(self):
        with patch.object(host.subprocess, "run", side_effect=OSError) as docker:
            grau, conta = host.consultar("exemplo", 8780, time.monotonic() + 3)
        self.assertEqual(docker.call_count, 2)
        self.assertEqual((grau, conta["estado"]), (2, "problema"))
        self.assertEqual(host.executar(Path("ausente.tsv"))[0], 2)

    @unittest.skipUnless(os.name == "posix", "markctl é instalado no host Linux")
    def test_comando_e_codigos(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            matriz = raiz / "tenants" / "matriz"
            matriz.mkdir(parents=True)
            (matriz / "compose.matriz.yaml").touch()
            (raiz / "registro.tsv").write_text("slug\testado\nmatriz\tativo\nloja\tativo\nteste\tsuspenso\n")
            # Exercita o mesmo despachante com os caminhos da instalação isolados.
            ctl = (ROOT / "saas/bin/markctl").read_text().replace("RAIZ=/srv/markcloud/markcrm", "RAIZ=" + tmp)
            ctl = ctl.replace("CONF=/etc/markcloud/markcrm.conf", "CONF=/dev/null")
            ctl = ctl.replace("/usr/local/lib/markcrm/saude.py", '"' + str(ROOT / "saas/host/saude.py") + '"')
            (raiz / "markctl").write_text(ctl)
            docker = raiz / "docker"
            docker.write_text('#!/bin/sh\n[ "$1" = exec ] && [ "$3" = python ] && [ "$4" = -c ] || exit 1\ncat "$AMOSTRA"')
            docker.chmod(0o755)
            env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"], AMOSTRA=str(raiz / "amostra"))
            for uso, codigo in ((50, 0), (90, 1), (98, 2)):
                dados = amostra()
                dados["disco_percentual"] = uso
                grau, motivos = painel.avaliar(dados)
                dados.update(estado=host.NIVEIS[grau], motivos=motivos)
                (raiz / "amostra").write_text(json.dumps(dados))
                p = subprocess.run(["bash", str(raiz / "markctl"), "saude"], capture_output=True,
                                   text=True, env=env, timeout=10)
                self.assertEqual(p.returncode, codigo, p.stderr)
                contas = json.loads(p.stdout)["contas"]
                self.assertEqual([(c["conta"], c["painel"]) for c in contas],
                                 [("matriz", "principal"), ("matriz", "conta2"), ("loja", "principal")])
                self.assertIn("matriz/conta2", p.stderr)
            docker.write_text("#!/bin/sh\nexec sleep 30\n")
            inicio = time.monotonic()
            p = subprocess.run(["bash", str(raiz / "markctl"), "saude", "--json"], capture_output=True,
                               text=True, env=env, timeout=10)
            self.assertLess(time.monotonic() - inicio, 10)
            self.assertEqual((p.returncode, p.stderr), (2, ""))
            self.assertTrue(all(c["estado"] == "problema" for c in json.loads(p.stdout)["contas"]))
