from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


BLOG = Path(__file__).resolve().parents[1] / "site" / "blog"


class FormatoDoPostTest(unittest.TestCase):
    def test_gerador_rejeita_formato_desconhecido_ou_ausente(self):
        original = (BLOG / "_posts" / "crm-ia-agendamentos.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            post = Path(tmp) / "exemplo.md"
            for campo in ("formato: Livre\n", ""):
                with self.subTest(campo=campo):
                    post.write_text(re.sub(r"(?m)^formato: .*\n", campo, original), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-B", "-c",
                         "from gerar import Path, read_post; import sys; read_post(Path(sys.argv[1]))",
                         str(post)], cwd=BLOG / "_gerador", capture_output=True, text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("formato ausente ou desconhecido", result.stderr)
