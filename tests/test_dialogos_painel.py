"""Evita reintroduzir janelas do navegador nas páginas do painel."""
import re
import unittest
from pathlib import Path

PAINEL = Path(__file__).resolve().parents[1] / "painel"


class DialogosDoPainel(unittest.TestCase):
    def test_paginas_sem_janela_nativa(self):
        chamadas = re.compile(r"\b(?:confirm|alert|prompt)\s*\(")
        for extensao in ("*.html", "*.tpl"):
            for pagina in PAINEL.glob(extensao):
                with self.subTest(pagina=pagina.name):
                    self.assertNotRegex(pagina.read_text(encoding="utf-8-sig"), chamadas)

    def test_telas_com_dialogos_carregam_um_unico_componente(self):
        for nome in ("index.html", "crm_modulo.tpl", "prospeccao.tpl", "gestao_portal.html"):
            with self.subTest(pagina=nome):
                pagina = (PAINEL / nome).read_text(encoding="utf-8-sig")
                self.assertEqual(pagina.count("<!-- DIALOGOS_PAINEL -->"), 1)
                self.assertLess(pagina.index("<!-- DIALOGOS_PAINEL -->"), pagina.index("dialogosPainel."))
