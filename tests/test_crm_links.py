import re
import unittest
from pathlib import Path


class TestLinksCRM(unittest.TestCase):
    def test_documentos_sem_destino_avulso(self):
        raiz = Path(__file__).resolve().parents[1]
        rota = re.compile(r"""["'`](?:[^"'\s]*?/)?crm\.html\b|["'`]/crm(?=[?#"'`])""", re.I)
        for pagina in raiz.rglob("*.html"):
            if any(parte.startswith(".") for parte in pagina.relative_to(raiz).parts):
                continue
            with self.subTest(pagina=pagina.relative_to(raiz)):
                self.assertIsNone(rota.search(pagina.read_text(encoding="utf-8-sig")))
        self.assertFalse((raiz / "painel" / "crm.html").exists())
