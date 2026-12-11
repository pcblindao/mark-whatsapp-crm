import ast
import hashlib
import os
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


FONTE = Path(__file__).resolve().parents[1] / "painel" / "server.py"
ARVORE = ast.parse(FONTE.read_text(encoding="utf-8-sig"))
with patch.object(sys, "path", [str(FONTE.parent), *sys.path]):
    import assistente_anexos


def carregar(nomes, env=None):
    nomes = set(nomes) | {"ErroEnvio", "_limite_env"}
    nos = []
    for no in ARVORE.body:
        if isinstance(no, (ast.FunctionDef, ast.ClassDef)) and no.name in nomes:
            nos.append(no)
        if isinstance(no, ast.Assign) and any(
            isinstance(alvo, ast.Name) and alvo.id in nomes for alvo in no.targets
        ):
            nos.append(no)
    g = dict(globals(), _cdt=datetime, _ctd=timedelta, AQUI="")
    with patch.dict(os.environ, env or {}, clear=True):
        exec(compile(ast.Module(body=nos, type_ignores=[]), str(FONTE), "exec"), g)
    return g


class TranscricoesTest(unittest.TestCase):
    def carregar_conta(self, **env):
        g = carregar("""
            _TRANSCRICAO_WORKERS _TRANSCRICAO_FILA _transcritor _transcricoes_em_andamento
            _transcricoes_pendentes _transcricoes_fila_lock _submeter_transcricao
            _transcricoes_lock _solicitar_transcricao_audio iniciar_transcricao_audio status_transcricao_audio
            _briefing_audios_vaga _briefing_preparar_audios
        """.split(), env)
        g["_ler_transcricao_audio"] = lambda jid, mid: ""
        self.addCleanup(g["_transcritor"].shutdown, cancel_futures=True)
        return g

    def test_fila_compartilhada_limitada_com_workers_ativos_e_deduplicacao(self):
        g = self.carregar_conta(PAINEL_TRANSCRICAO_WORKERS="2", PAINEL_TRANSCRICAO_FILA="1")
        liberar = threading.Event()
        iniciou = {mid: threading.Event() for mid in "abc"}

        def executar(jid, mid, hora, python):
            iniciou[mid].set()
            if not liberar.wait(5):
                raise TimeoutError("Teste não liberou o trabalhador")

        g["_executar_transcricao_audio"] = executar
        with tempfile.TemporaryDirectory() as temp:
            caminho = Path(temp) / "mensagens.db"
            with closing(sqlite3.connect(caminho)) as db, db:
                db.execute("create table messages (id text, chat_jid text, timestamp text, media_type text)")
                db.executemany("insert into messages values (?, 'chat', '2026-12-11', 'audio')", [(m,) for m in "abcd"])
            g.update(MSG_DB=caminho, ro=sqlite3.connect, colunas_novas=lambda _: False)

            def pedir(mid):
                return g["iniciar_transcricao_audio"]({"jid": "chat", "id": mid})
            try:
                manual = pedir("a")
                chave_b, trabalho_b = g["_solicitar_transcricao_audio"]("chat", "b", "", recusar=False)
                self.assertTrue(iniciou["a"].wait(3))
                self.assertTrue(iniciou["b"].wait(3))
                self.assertEqual(pedir("b")["chave"], chave_b)
                self.assertEqual(pedir("a"), manual)
                terceiro = pedir("c")
                self.assertFalse(iniciou["c"].is_set())
                self.assertEqual(g["status_transcricao_audio"](terceiro["chave"]), {"estado": "processando"})
                with self.assertRaises(g["ErroEnvio"]) as erro:
                    pedir("d")
                self.assertEqual(erro.exception.code, 503)
                self.assertEqual(g["_solicitar_transcricao_audio"]("chat", "d", "", recusar=False), (None, None))

                outra_conta = self.carregar_conta(PAINEL_TRANSCRICAO_FILA="0")
                outra_conta["_executar_transcricao_audio"] = Mock()
                _, trabalho = outra_conta["_solicitar_transcricao_audio"]("chat", "d", "")
                trabalho.result(timeout=3)
                outra_conta["_executar_transcricao_audio"].assert_called_once()
            finally:
                liberar.set()
            trabalho_b.result(timeout=3)
            _, trabalho_c = g["_transcricoes_em_andamento"][terceiro["chave"]]
            trabalho_c.result(timeout=3)
            self.assertEqual(g["status_transcricao_audio"](terceiro["chave"]), {"estado": "pronto"})

    def test_configuracao_invalida_retorna_ao_padrao(self):
        g = self.carregar_conta(PAINEL_TRANSCRICAO_WORKERS="muitos", PAINEL_TRANSCRICAO_FILA="-2")
        self.assertEqual((g["_TRANSCRICAO_WORKERS"], g["_TRANSCRICAO_FILA"]), (1, 2))

    def test_anexo_e_audio_da_conversa_dividem_trabalhador_e_fila(self):
        g = self.carregar_conta(PAINEL_TRANSCRICAO_FILA="1")
        anexo_iniciou = threading.Event()
        conversa_iniciou = threading.Event()
        liberar = threading.Event()
        solicitar = g["_solicitar_transcricao_audio"]
        g["_executar_transcricao_audio"] = lambda *args: conversa_iniciou.set()

        def whisper(cmd, **kwargs):
            anexo_iniciou.set()
            if not liberar.wait(5):
                raise TimeoutError("Teste não liberou o Whisper")
            if cmd[-2] == "longo.wav":
                return SimpleNamespace(returncode=2)
            return SimpleNamespace(returncode=0, stdout=" Fala  do anexo.\n")

        with (
            patch.object(assistente_anexos, "_whisper_python", return_value=sys.executable),
            patch.object(assistente_anexos.subprocess, "run", side_effect=whisper) as comando,
            ThreadPoolExecutor(max_workers=1) as chamador,
        ):
            anexo = chamador.submit(assistente_anexos._transcrever, g, "anexo.wav")
            try:
                self.assertTrue(anexo_iniciou.wait(3))
                chave, conversa = solicitar("chat", "audio", "")
                self.assertIsNotNone(conversa)
                self.assertFalse(conversa_iniciou.is_set())
                self.assertEqual(solicitar("chat", "audio", "", recusar=False), (chave, conversa))
                self.assertEqual(solicitar("chat", "outro", "", recusar=False), (None, None))
                with self.assertRaisesRegex(RuntimeError, "transcritor ocupado"):
                    assistente_anexos._transcrever(g, "outro.wav")
                comando.assert_called_once()
            finally:
                liberar.set()
            self.assertEqual(anexo.result(timeout=3), "Fala do anexo.")
            conversa.result(timeout=3)
            self.assertTrue(conversa_iniciou.is_set())
            with self.assertRaisesRegex(RuntimeError, "áudio acima de 15 minutos"):
                assistente_anexos._transcrever(g, "longo.wav")
            self.assertEqual(assistente_anexos._transcrever(g, "novo.wav"), "Fala do anexo.")

    def test_briefing_ocupado_nao_cria_falha_de_transcricao(self):
        g = self.carregar_conta(PAINEL_TRANSCRICAO_FILA="0")
        liberar = threading.Event()
        g["_executar_transcricao_audio"] = lambda *args: liberar.wait(5)
        g["_briefing_audio_falhas"] = {}
        g["_ac_corrigir_chat"] = Mock()
        try:
            _, trabalho = g["_solicitar_transcricao_audio"]("chat", "manual", "")
            self.assertTrue(g["_briefing_audios_vaga"].acquire(blocking=False))
            g["_briefing_preparar_audios"]("chat", [("auto", "chat", "")])
            self.assertEqual(g["_briefing_audio_falhas"], {})
            self.assertTrue(g["_briefing_audios_vaga"].acquire(blocking=False))
            g["_briefing_audios_vaga"].release()
            g["_ac_corrigir_chat"].assert_called_once_with("chat", 3)
        finally:
            liberar.set()
        trabalho.result(timeout=3)


class CampanhasTest(unittest.TestCase):
    def setUp(self):
        self.g = carregar("""
            _CAMP_WORKERS _camp_vagas _camp_teste _camp_teste_lock _camp_envio_lock _camp_envios_ativos
            CAMP_MEU_JID CAMP_DIAS_NOME CAMP_GAP_GLOBAL CAMP_ATRASO_MAX CAMP_RETRY_SEG
            _camp_iso _camp_dt _camp_dow _camp_estado _camp_ro _camp_agora _camp_texto _camp_escolher_var
            _camp_hash _camp_transitorio _camp_tratar_proximo campanhas_enviar_proximo campanhas_post
            _campanhas_iniciar_workers _cad_lock_global cad_enviar_proximo
        """.split(), {"PAINEL_CAMPANHA_WORKERS": "2", "PAINEL_MEU_JID": "15550000001@s.whatsapp.net"})
        self.agora = datetime(2026, 12, 11, 10)
        self.estado = {}
        self.g.update(_estado_lock=threading.Lock(), estado_ler=lambda: deepcopy(self.estado),
                      estado_ler_cache=lambda: deepcopy(self.estado), estado_gravar=self.gravar,
                      _camp_agora=lambda: self.agora, jid_conhecido=lambda _: True,
                      _camp_no_silencio=lambda *args: False, _camp_ja_saiu=lambda *args: False,
                      _camp_midia_origem=lambda _: None, PonteIndisponivel=ConnectionError,
                      _cad_epoch=lambda quando: quando.timestamp())

    def gravar(self, estado):
        self.estado = estado

    def agendar(self, *grupos):
        ce = self.g["_camp_estado"](self.estado)
        ce["lista"].append(dict(id="campanha", ativo=True, grupos=list(grupos),
                                variacoes=["Um {hora}", "Dois {hora}"]))
        hora = self.g["_camp_iso"](self.agora)
        for i, jid in enumerate(grupos):
            chave = str(i)
            ce["execucoes"][chave] = dict(status="fila", cid="campanha", jid=jid)
            ce["fila"].append(dict(chave=chave, quando=hora))

    def test_inicia_os_dois_workers_da_conta(self):
        chegou = threading.Barrier(3)
        nomes = []

        def executar():
            nomes.append(threading.current_thread().name)
            chegou.wait(timeout=3)

        self.g["_campanhas_worker"] = executar
        self.g["_campanhas_iniciar_workers"]()
        chegou.wait(timeout=3)
        self.assertCountEqual(nomes, ["campanha-envio-1", "campanha-envio-2"])

    def test_dois_envios_em_voo_respeitam_intervalo_e_limite_inclusive_teste(self):
        grupos = ("10001@g.us", "10002@g.us", "10003@g.us")
        self.agendar(*grupos)
        iniciou = {grupo: threading.Event() for grupo in grupos}
        liberar = threading.Event()
        envios = {}

        def enviar(dados):
            jid = dados["jid"]
            envios[jid] = dados
            iniciou[jid].set()
            if not liberar.wait(5):
                raise AssertionError("Teste não liberou o envio")
            return {"success": True}

        self.g["enviar_mensagem"] = enviar
        proximo = self.g["campanhas_enviar_proximo"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            um = pool.submit(proximo, self.agora)
            try:
                self.assertTrue(iniciou[grupos[0]].wait(3))
                self.assertIsNone(proximo(self.agora + timedelta(seconds=19)))
                dois = pool.submit(proximo, self.agora + timedelta(seconds=20))
                self.assertTrue(iniciou[grupos[1]].wait(3))
                self.assertIsNone(proximo(self.agora + timedelta(seconds=40)))
                self.assertEqual(self.g["cad_enviar_proximo"](self.agora), "espera")
                with self.assertRaises(self.g["ErroEnvio"]) as erro:
                    self.g["campanhas_post"](dict(acao="enviar_agora_teste", variacoes=["Mensagem de teste"]))
                self.assertEqual(erro.exception.code, 503)
                self.assertEqual([x["chave"] for x in self.estado["campanhas"]["fila"]], ["2"])
            finally:
                liberar.set()
            self.assertEqual((um.result(timeout=3), dois.result(timeout=3)), ("0", "1"))
        self.assertEqual(proximo(self.agora + timedelta(seconds=40)), "2")
        self.assertEqual([envios[g]["texto"] for g in grupos], ["Um 10:00", "Dois 10:00", "Um 10:00"])
        self.assertTrue(all(d["sem_ler"] for d in envios.values()))
        self.assertEqual(self.g["_camp_envios_ativos"], set())

    def test_mesmo_grupo_aguarda_envio_anterior_mesmo_com_vaga(self):
        self.agendar("10001@g.us", "10001@g.us")
        iniciou = threading.Event()
        liberar = threading.Event()

        def enviar(dados):
            iniciou.set()
            if not liberar.wait(5):
                raise AssertionError("Teste não liberou o envio")
            return {"success": True}

        self.g["enviar_mensagem"] = enviar
        proximo = self.g["campanhas_enviar_proximo"]
        depois = self.agora + timedelta(seconds=30)
        with ThreadPoolExecutor(max_workers=1) as pool:
            um = pool.submit(proximo, self.agora)
            try:
                self.assertTrue(iniciou.wait(3))
                self.assertIsNone(proximo(depois))
            finally:
                liberar.set()
            self.assertEqual(um.result(timeout=3), "0")
        self.assertEqual(proximo(depois), "1")

    def test_retentativa_preserva_texto_e_teste_usa_numero_do_dono(self):
        self.agendar("10001@g.us")
        enviar = Mock(side_effect=[self.g["ErroEnvio"]("ponte ocupada", 503), {"success": True},
                                    {"success": True, "dry_run": True}])
        self.g["enviar_mensagem"] = enviar
        proximo = self.g["campanhas_enviar_proximo"]
        self.assertEqual(proximo(self.agora), "0")
        self.assertEqual(self.estado["campanhas"]["execucoes"]["0"]["status"], "fila")
        self.agora += timedelta(minutes=2)
        self.assertEqual(proximo(self.agora), "0")
        self.assertEqual(self.estado["campanhas"]["execucoes"]["0"]["status"], "enviado")
        self.assertEqual([c.args[0]["texto"] for c in enviar.call_args_list], ["Um 10:00", "Um 10:00"])
        pedido = dict(acao="enviar_agora_teste", variacoes=["Teste {hora}"])
        destino = self.g["CAMP_MEU_JID"]
        self.assertEqual(self.g["campanhas_post"](pedido), dict(success=True, para=destino, dry_run=True))
        self.assertEqual((enviar.call_args.args[0]["jid"], enviar.call_args.args[0]["texto"]), (destino, "Teste 10:02"))
        with self.assertRaises(self.g["ErroEnvio"]) as erro:
            self.g["campanhas_post"](pedido)
        self.assertEqual(erro.exception.code, 429)


if __name__ == "__main__":
    unittest.main()
