import hashlib
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch


@unittest.skipIf(sys.platform == "win32", "A troca roda no host Linux")
class UnificacaoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        arquivo = Path(__file__).resolve().parents[1] / "saas/matriz/migracao/unificar-imagem.py"
        spec = importlib.util.spec_from_file_location("unificar_imagem", arquivo)
        cls.modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.modulo)

    def test_prontidao_exige_as_mesmas_sessoes_e_conexoes_anteriores(self):
        com = {"conectado": True, "sessao": "a"}
        sem = {"conectado": False, "sessao": "b"}
        self.assertTrue(self.modulo.sessoes_preservadas([com, sem], [com, sem]))
        self.assertFalse(self.modulo.sessoes_preservadas([sem, com], [com, sem]))
        self.assertFalse(self.modulo.sessoes_preservadas([com, {**sem, "sessao": None}], [com, sem]))
        self.assertFalse(self.modulo.sessoes_preservadas([{**com, "conectado": False}, sem], [com, sem]))

    def test_runtime_aceita_inicializador_que_preserva_os_paineis(self):
        m = self.modulo
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp).resolve()
            for nome in m.RUNTIME_LEGADO:
                (runtime / nome).write_bytes(b"runtime anterior")
            hashes = dict.fromkeys(m.RUNTIME_LEGADO, hashlib.sha256(b"runtime anterior").hexdigest())
            iniciar = runtime / "iniciar.py"
            with patch.object(m, "RUNTIME_LEGADO", hashes):
                m.validar_runtime(runtime)
                iniciar.write_bytes((m.AQUI / "iniciar.py").read_bytes())
                m.validar_runtime(runtime)
                iniciar.write_bytes(b"arquivo inesperado")
                with self.assertRaisesRegex(RuntimeError, "iniciar.py"):
                    m.validar_runtime(runtime)

    def test_retorno_recoloca_codigo_e_nao_escreve_nas_sessoes(self):
        m = self.modulo
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            home, runtime, copia = (raiz / nome for nome in ("home", "runtime", "copia"))
            runtime.mkdir()
            (copia / "runtime").mkdir(parents=True)
            (copia / "runtime/worker.py").write_bytes(b"worker antigo")
            (runtime / "worker.py").write_bytes(b"worker novo")
            (runtime / "iniciar.py").write_bytes(b"launcher novo")
            (raiz / "tenant.env").write_bytes(b"MARK_VERSION=nova\r\nEXEMPLO=continua\r\n")
            for i, painel in enumerate(m.LAYOUT):
                (copia / "painel" / painel).mkdir(parents=True)
                (home / painel).mkdir(parents=True)
                (copia / "painel" / painel / "server.py").write_bytes(f"antigo-{i}".encode())
                (home / painel / "server.py").write_bytes(b"novo")
                (home / painel / "adicionado.py").write_bytes(b"introduzido")
                (home / painel / "sessoes.json").write_bytes(b"estado")
            dados = {
                "arquivos": ["server.py", "adicionado.py"], "anterior": "antiga",
                "anterior_id": "sha256:1", "nova_id": "sha256:2", "qr": [True, False],
            }
            with patch.object(m, "atual_se_existir", return_value="sha256:2"), patch.object(
                m, "imagem", return_value="sha256:1",
            ), patch.object(m, "compose") as compose, patch.object(m, "aguardar") as aguardar, patch.object(
                m, "registrar",
            ) as registrar:
                m.restaurar("matriz", raiz, home, runtime, copia, dados)
            self.assertEqual((raiz / "tenant.env").read_bytes(), b"MARK_VERSION=antiga\r\nEXEMPLO=continua\r\n")
            self.assertEqual((runtime / "worker.py").read_bytes(), b"worker antigo")
            self.assertEqual((runtime / "iniciar.py").read_bytes(), (m.AQUI / "iniciar.py").read_bytes())
            for i, painel in enumerate(m.LAYOUT):
                self.assertEqual((home / painel / "server.py").read_bytes(), f"antigo-{i}".encode())
                self.assertFalse((home / painel / "adicionado.py").exists())
                self.assertEqual((home / painel / "sessoes.json").read_bytes(), b"estado")
            self.assertEqual([chamada.args[2] for chamada in compose.call_args_list], ["stop", "up"])
            aguardar.assert_called_once_with("matriz", "sha256:1", [True, False])
            registrar.assert_called_once_with("matriz", "antiga")

    def test_sem_confirmacao_nao_consulta_o_docker(self):
        proc = subprocess.run(
            [sys.executable, "-B", self.modulo.__file__, "aplicar", "matriz"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--confirmar", proc.stderr)

    def test_clientes_avancam_em_ordem_e_param_na_primeira_falha(self):
        m = self.modulo
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            for nome in ("piloto", "primeiro", "segundo"):
                (raiz / "tenants" / nome).mkdir(parents=True)
            falha = subprocess.CalledProcessError(1, ["markctl", "atualizar"])
            with patch.object(m, "RAIZ", raiz), patch.object(m, "imagem", return_value="sha256:novo"), patch.object(
                m, "atual", side_effect=["sha256:antigo", "sha256:novo", "sha256:antigo"],
            ), patch.object(m, "comando", side_effect=[None, falha]) as publicar:
                with self.assertRaises(subprocess.CalledProcessError):
                    m.clientes(["piloto", "primeiro", "segundo"], "matriz", "nova", "sha256:novo")
                self.assertEqual(
                    [chamada.args for chamada in publicar.call_args_list],
                    [("markctl", "atualizar", "nova", slug, "--somente-ativo") for slug in ("piloto", "primeiro")],
                )

    def test_aplicar_usa_o_runtime_da_imagem_e_reverte_se_a_prontidao_falha(self):
        m = self.modulo
        antiga, nova = "sha256:" + "a" * 64, "sha256:" + "b" * 64
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            pasta = raiz / "tenants/matriz"
            home, runtime = pasta / "home", pasta / "runtime"
            runtime.mkdir(parents=True)
            (pasta / "tenant.env").write_bytes(b"MARK_VERSION=antiga\n")
            backup = raiz / "backup.tar.zst"
            backup.touch()
            backup.with_suffix(".zst.sha256").touch()
            for nome in m.RUNTIME_LEGADO:
                (runtime / nome).write_bytes(b"runtime anterior")
            hashes = dict.fromkeys(m.RUNTIME_LEGADO, hashlib.sha256(b"runtime anterior").hexdigest())
            dados_qr = [{"conectado": True, "sessao": "a"}, {"conectado": False, "sessao": None}]
            argumentos = [
                "unificar-imagem.py", "aplicar", "matriz", "--versao", "nova", "--id", nova,
                "--confirmar", "matriz",
            ]

            def compose(_slug, _pasta, acao, *_args):
                if acao == "up" and m.versao_env(pasta) == "nova":
                    self.assertIn(b"MARK_MATRIZ_BRIDGE_IMAGEM", (runtime / "iniciar.py").read_bytes())
                    self.assertIn(b"PONTE_IMAGEM", (runtime / "worker.py").read_bytes())

            with patch.object(sys, "argv", argumentos), patch.object(m.os, "geteuid", return_value=0), patch.object(
                m.os, "umask",
            ), patch.object(m.signal, "signal"), patch.object(m, "RAIZ", raiz), patch.object(
                m, "RUNTIME_LEGADO", hashes,
            ), patch.object(m, "validar_layout", return_value=(home, runtime)), patch.object(
                m, "atual", return_value=antiga,
            ), patch.object(m, "atual_se_existir", return_value=nova), patch.object(
                m, "imagem", side_effect=lambda tag: antiga if tag == "antiga" else nova,
            ), patch.object(m, "travar", side_effect=nullcontext), patch.object(
                m, "nomes_imagem", return_value=["server.py"],
            ), patch.object(m, "comando", return_value=str(backup)), patch.object(m, "sonda", return_value=dados_qr), patch.object(
                m, "compose", side_effect=compose,
            ), patch.object(m, "aguardar", side_effect=[RuntimeError("Falhou"), None]) as prontidao, patch.object(
                m, "registrar",
            ) as registrar:
                with self.assertRaisesRegex(RuntimeError, "Retorno verificado"):
                    m.main()
            self.assertEqual(m.versao_env(pasta), "antiga")
            self.assertEqual((runtime / "worker.py").read_bytes(), b"runtime anterior")
            self.assertEqual([chamada.args[1] for chamada in prontidao.call_args_list], [nova, antiga])
            registrar.assert_called_once_with("matriz", "antiga")
