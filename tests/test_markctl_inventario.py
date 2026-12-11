import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


RAIZ = Path(__file__).resolve().parents[1]


def carregar(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, RAIZ / arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


inv = carregar("inventario", "saas/host/inventario.py")
launcher = carregar("iniciar_unificado", "saas/matriz/migracao/iniciar-unificado.py")


class InventarioTest(unittest.TestCase):
    def test_normaliza_texto_e_respeita_bytes_de_ativo(self):
        self.assertEqual(inv.digest("server.py", b"a\r\nb"), inv.digest("server.py", b"a\nb"))
        self.assertNotEqual(inv.digest("fonte.woff2", b"a\r\nb"), inv.digest("fonte.woff2", b"a\nb"))

    def test_comparacao_exige_toda_a_arvore_versionada(self):
        refs = {"atual": {"a.py": "a", "b.py": "b"}, "antiga": {"a.py": "a"}}
        arquivos = {"a.py": {"sha256": "a"}, "b.py": {"estado": "ausente"}}
        self.assertEqual(inv.comparar(refs, arquivos), ["antiga"])
        self.assertEqual(arquivos["a.py"]["refs"], ["atual", "antiga"])
        arquivos["b.py"]["estado"] = "leitura_falhou"
        self.assertEqual(inv.comparar(refs, arquivos), [])
        arquivos["b.py"] = {"sha256": "b"}
        self.assertEqual(inv.comparar(refs, arquivos), ["atual"])

    def test_docker_cp_le_arquivo_regular_e_recusa_link(self):
        for link in (False, True):
            with self.subTest(link=link):
                pacote = io.BytesIO()
                with tarfile.open(fileobj=pacote, mode="w") as tar:
                    info = tarfile.TarInfo("server.py")
                    if link:
                        info.type = tarfile.SYMTYPE
                        info.linkname = "config.json"
                        tar.addfile(info)
                    else:
                        info.size = 3
                        tar.addfile(info, io.BytesIO(b"abc"))
                com = subprocess.CompletedProcess([], 0, pacote.getvalue(), b"")
                with patch.object(inv, "executar", return_value=com) as docker:
                    esperado = (None, "arquivo_irregular") if link else (b"abc", None)
                    self.assertEqual(inv.arquivo_docker("crm-teste", "/painel", "server.py"), esperado)
                docker.assert_called_once_with("docker", "cp", "crm-teste:/painel/server.py", "-")

    def test_matriz_conta2_cliente_parado_e_registro_sem_container(self):
        def comando(*args):
            if args[1] == "ps":
                return b"crm-matriz\ncrm-piloto\n"
            if args[1] == "image":
                return b'[null,null]'
            if args[-1] == "crm-matriz":
                return b'["running","mark-crm:dev","sha256:1",["python","/opt/markcloud/migracao/iniciar.py"]]'
            return b'["exited","mark-crm:dev","sha256:2",["python","/app/deploy/start.py"]]'

        with tempfile.TemporaryDirectory() as pasta:
            registro = Path(pasta) / "registro.tsv"
            registro.write_text("slug\testado\nnovo\tativo\n", encoding="utf-8")
            with patch.object(inv, "comando", side_effect=comando), patch.object(
                inv, "painel", side_effect=lambda _repo, _refs, _nome, raiz, _imagem, papel: (papel, raiz),
            ):
                matriz, novo, cliente = inv.inventario(None, ["head"], registro)
        self.assertEqual(matriz["paineis"], [("matriz", inv.MATRIZ), ("conta2", inv.CONTA2)])
        self.assertEqual(matriz["imagem"]["digests"], [])
        self.assertEqual(novo["estado"], "sem_container")
        self.assertEqual(cliente["estado"], "exited")
        self.assertEqual(cliente["paineis"], [("cliente", inv.CLIENTE_PAINEL)])
        json.dumps([matriz, novo, cliente])

    def test_copia_mesmos_arquivos_e_preserva_dados_dos_dois_paineis(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta).resolve()
            fonte = raiz / "imagem"
            fonte.mkdir()
            (fonte / "server.py").write_bytes(b"codigo novo")
            (fonte / "assets").mkdir()
            (fonte / "assets/index.html").write_bytes(b"html")
            for nome in ("matriz", "conta2"):
                destino = raiz / nome
                destino.mkdir()
                (destino / "config.json").write_bytes(nome.encode())
                (destino / "server.py").write_bytes(b"codigo antigo")
                launcher.sincronizar(fonte, destino)
                self.assertEqual((destino / "server.py").read_bytes(), b"codigo novo")
                self.assertEqual((destino / "assets/index.html").read_bytes(), b"html")
                self.assertEqual((destino / "config.json").read_bytes(), nome.encode())
