import json
import multiprocessing
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import disco_conta as disco


class CotaDisco(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.volume = Path(pasta)
        self.enterContext(patch.object(disco, "VOLUME", self.volume))
        self.quota = self.volume / "quota-plano.json"
        self.enterContext(patch.object(disco.quota_plano, "ARQUIVO", self.quota))
        self.enterContext(patch.dict(os.environ, {"MARK_TENANT_SLUG": "demo", "MARK_DISCO_GB": "3"}))
        self.quota.write_text(json.dumps({"disco_limite_bytes": 1000}))

    def test_avisos_e_limite_individual(self):
        for uso, esperado in [(899, "normal"), (900, "aviso"), (999, "aviso"), (1000, "bloqueado")]:
            with patch.object(disco, "medir", return_value=uso), patch.object(disco, "_medicao", (0, None)):
                self.assertEqual(disco.estado()["estado"], esperado)
        self.quota.unlink()
        self.assertEqual(disco.limite(), 3 * 1024**3)

    @unittest.skipUnless(sys.platform.startswith("linux"), "travas do volume Linux")
    def test_reservas_compartilhadas_e_liberadas(self):
        with patch.object(disco, "medir", return_value=800), patch.object(disco, "downloads", return_value=1):
            with disco.reservar(120, download=True):
                with self.assertRaises(disco.Recusa) as erro, disco.reservar(1, download=True):
                    self.fail()
                self.assertEqual(erro.exception.code, 429)
                with self.assertRaises(disco.Recusa) as erro, disco.reservar(81):
                    self.fail()
                self.assertEqual(erro.exception.code, 507)
                with disco.reservar(80):
                    pass
            with disco.reservar(200, download=True):
                pass
            self.assertEqual(len(list((self.volume / ".reservas-midia").glob("vaga-*"))), 2)

    @unittest.skipUnless(sys.platform.startswith("linux"), "travas do volume Linux")
    def test_queda_do_processo_libera_a_reserva(self):
        ctx = multiprocessing.get_context("fork")
        pronto, terminar = ctx.Event(), ctx.Event()

        def transferir():
            with disco.reservar(100):
                pronto.set()
                terminar.wait(10)

        with patch.object(disco, "medir", return_value=900):
            processo = ctx.Process(target=transferir)
            processo.start()
            try:
                self.assertTrue(pronto.wait(5))
                with self.assertRaises(disco.Recusa), disco.reservar(1):
                    self.fail()
            finally:
                processo.terminate()
                processo.join(5)
            with disco.reservar(100):
                pass

    @unittest.skipUnless(sys.platform.startswith("linux"), "travas do volume Linux")
    def test_cheio_recusa_novo_arquivo_sem_apagar(self):
        existente = self.volume / "gravacao.ogg"
        existente.write_bytes(b"audio")
        with patch.object(disco, "medir", return_value=1000):
            for download in (False, True):
                with self.assertRaises(disco.Recusa), disco.reservar(1, download=download):
                    self.fail()
        self.assertEqual(existente.read_bytes(), b"audio")
