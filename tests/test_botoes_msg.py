# [botoes-fix] Testes dos botões de resposta rápida com dados fictícios (isolados em subprocesso temporário):
# parser estruturado do raw, remoção apenas do sufixo exato, filtro de raw na query e garantia de que o raw não sai do servidor.
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAINEL_DIR = RAIZ / "painel"


def _rodar_no_isolado(codigo):
    """Executa um trecho Python em subprocesso com cwd em pasta temporária, sem criar bancos na pasta do painel."""
    with tempfile.TemporaryDirectory() as tmp:
        script = f"""
import json, sqlite3, sys, tempfile, time, types
from pathlib import Path
from unittest.mock import patch

for _nome in ("pty", "fcntl", "termios", "tty"):
    sys.modules.setdefault(_nome, types.ModuleType(_nome))
sys.path.insert(0, {str(PAINEL_DIR)!r})
import server

{codigo}
"""
        res = subprocess.run(
            [sys.executable, "-c", script],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise AssertionError(f"Subprocesso falhou ({res.returncode}):\n{res.stderr}\n{res.stdout}")
        return json.loads(res.stdout.strip().splitlines()[-1])


class BotoesTest(unittest.TestCase):
    def test_parser_estruturado_e_malformados(self):
        out = _rodar_no_isolado("""
def varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out
def campo(num, valor):
    if isinstance(valor, int):
        return varint(num << 3) + varint(valor)
    return varint(num << 3 | 2) + varint(len(valor)) + valor
def buttons_message(conteudo="", rodape="", rotulos=()):
    b = b""
    if conteudo: b += campo(6, conteudo.encode("utf-8"))
    if rodape: b += campo(7, rodape.encode("utf-8"))
    for r in rotulos: b += campo(9, campo(2, campo(1, r.encode("utf-8"))))
    return b

raw_ok = campo(42, buttons_message("Escolha:", "Responda abaixo", ["Aceitar", "Recusar"]))
raw_iguais = campo(42, buttons_message("Confirma?", "", ["Sim", "Sim"]))
raw_outro = campo(5, b"x")
raw_malformado = b"\\xff\\xff\\xff\\x01"
raw_gigante = campo(42, b"A" * 70000)

print(json.dumps({
    "ok": server._texto_e_botoes_raw(raw_ok),
    "iguais": server._texto_e_botoes_raw(raw_iguais),
    "outro": server._texto_e_botoes_raw(raw_outro),
    "vazio": server._texto_e_botoes_raw(b""),
    "malformado": server._texto_e_botoes_raw(raw_malformado),
    "gigante": server._texto_e_botoes_raw(raw_gigante),
}))
""")
        self.assertEqual(out["ok"], ["Aceitar", "Recusar"])
        self.assertEqual(out["iguais"], ["Sim", "Sim"])
        self.assertIsNone(out["outro"])
        self.assertIsNone(out["vazio"])
        self.assertIsNone(out["malformado"])
        self.assertIsNone(out["gigante"])

    def test_texto_sem_botoes_remove_apenas_sufixo_exato(self):
        out = _rodar_no_isolado("""
print(json.dumps({
    "sufixo": server._texto_sem_botoes("Escolha:\\nResponda abaixo\\nAceitar\\nRecusar", ["Aceitar", "Recusar"]),
    "repeticao_corpo": server._texto_sem_botoes("Aceitar é bom\\nRecusar também\\nAceitar\\nRecusar", ["Aceitar", "Recusar"]),
    "sufixo_identico_repetido": server._texto_sem_botoes("Sim\\nSim\\nSim\\nSim", ["Sim", "Sim"]),
    "fora_de_ordem_preserva": server._texto_sem_botoes("Aceitar\\nRecusar", ["Recusar", "Aceitar"]),
    "meio_preserva": server._texto_sem_botoes("Aceitar\\nTexto depois", ["Aceitar"]),
}))
""")
        self.assertEqual(out["sufixo"], "Escolha:\nResponda abaixo")
        self.assertEqual(out["repeticao_corpo"], "Aceitar é bom\nRecusar também")
        self.assertEqual(out["sufixo_identico_repetido"], "Sim\nSim")
        self.assertEqual(out["fora_de_ordem_preserva"], "Aceitar\nRecusar")
        self.assertEqual(out["meio_preserva"], "Aceitar\nTexto depois")

    def test_api_devolve_botoes_sem_raw_e_filtra_raw_texto(self):
        out = _rodar_no_isolado("""
def varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out
def campo(num, valor):
    if isinstance(valor, int):
        return varint(num << 3) + varint(valor)
    return varint(num << 3 | 2) + varint(len(valor)) + valor
def buttons_message(conteudo="", rodape="", rotulos=()):
    b = b""
    if conteudo: b += campo(6, conteudo.encode("utf-8"))
    if rodape: b += campo(7, rodape.encode("utf-8"))
    for r in rotulos: b += campo(9, campo(2, campo(1, r.encode("utf-8"))))
    return b

JID = "551199@s.whatsapp.net"
with tempfile.TemporaryDirectory() as pasta:
    db_path = str(Path(pasta) / "messages.db")
    db = sqlite3.connect(db_path)
    db.executescript(\"\"\"
      create table chats(jid text, name text);
      create table messages(id text, chat_jid text, sender text, content text, timestamp text,
        is_from_me int, media_type text, filename text, quoted_id text, quoted_sender text,
        quoted_text text, mentions text, forwarded int, edited int, revoked int, status int, extra text, raw blob);
      create table panel_changes(id int, seq int);
      insert into panel_changes values (1, 1);
    \"\"\")
    db.execute("insert into chats values (?, ?)", (JID, "Cliente Exemplo"))
    db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("B1", JID, "5511990000000@s.whatsapp.net", "Orçamento pronto https://exemplo.com\\nAceitar\\nRecusar",
                "2026-12-01 10:00:00", 0, "", "", None, None, None, None, 0, 0, 0, 0, None,
                campo(42, buttons_message("Orçamento pronto", "Responda abaixo", ["Aceitar", "Recusar"]))))
    db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("B2", JID, "5511990000000@s.whatsapp.net", "Confirmar presença\\nVou\\nNão vou",
                "2026-12-01 10:01:00", 0, "", "", None, None, None, None, 0, 0, 0, 0, None,
                campo(42, buttons_message("Confirmar presença", "Responda abaixo", ["Vou", "Não vou"]))))
    db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("T1", JID, "5511990000000@s.whatsapp.net", "Aceitar\\nRecusar",
                "2026-12-01 10:02:00", 0, "", "", None, None, None, None, 0, 0, 0, 0, None, b"sem-proto-42"))
    # prévia HTTP > 64 KiB deve continuar sendo lida
    raw_link_grande = campo(6, campo(2, b"https://exemplo.com/grande") + campo(6, b"Titulo") + campo(16, b"x" * 70000))
    db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("L1", JID, "5511990000000@s.whatsapp.net", "Veja https://exemplo.com/grande",
                "2026-12-01 10:03:00", 0, "", "", None, None, None, None, 0, 0, 0, 0, None, raw_link_grande))
    # imagem com ButtonsMessage (preserva dimensão da mídia e extrai botões)
    raw_img_bot = campo(42, campo(3, campo(6, 800) + campo(7, 600) + campo(16, b"mini")) + buttons_message("Foto", "", ["Gostei", "Pular"]))
    db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("I1", JID, "5511990000000@s.whatsapp.net", "Foto\\nGostei\\nPular",
                "2026-12-01 10:04:00", 0, "image", "foto.jpg", None, None, None, None, 0, 0, 0, 0, None, raw_img_bot))
    raw_video = campo(42, campo(4, campo(9, 720) + campo(10, 1280) + campo(16, b"mini")) + buttons_message("", "", ["Sim", "Nao"]))
    for mid, rev in (("V1", 0), ("V2", 1)):
        db.execute("insert into messages values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (mid, JID, "5511990000000@s.whatsapp.net", "Sim\\nNao",
                    "2026-12-01 10:05:00", 0, "video", "teste.mp4", None, None, None, None, 0, 0, rev, 0, None, raw_video))
    db.commit()
    db.close()

    with patch.object(server, "MSG_DB", db_path), \\
         patch.object(server, "ro", lambda path: sqlite3.connect(path)), \\
         patch.object(server, "carregar_nomes", return_value=({}, {})), \\
         patch.object(server, "jids_da_conversa", lambda jid: [jid]), \\
         patch.object(server, "estado_ler_cache", return_value={"favoritas": []}), \\
         patch.object(server, "_colunas", {"ok": True, "t": time.time()}), \\
         patch.object(server, "TRANS_DB", str(Path(pasta) / "sem-transcricoes.db")), \\
         patch.object(server, "nome", side_effect=lambda snd, nomes, lid2pn, *, participante=False: snd.split("@")[0]):
        res = server._api_mensagens(JID, 50)
    print(json.dumps(res))
""")
        msgs = {m["id"]: m for m in out["mensagens"]}
        self.assertEqual(msgs["B1"]["botoes"], ["Aceitar", "Recusar"])
        self.assertEqual(msgs["B1"]["texto"], "Orçamento pronto https://exemplo.com")
        self.assertNotIn("raw", msgs["B1"])
        self.assertEqual(msgs["B2"]["botoes"], ["Vou", "Não vou"])
        self.assertEqual(msgs["B2"]["texto"], "Confirmar presença")
        self.assertNotIn("raw", msgs["B2"])
        self.assertNotIn("botoes", msgs["T1"])
        self.assertEqual(msgs["T1"]["texto"], "Aceitar\nRecusar")
        self.assertEqual(msgs["L1"]["link"]["url"], "https://exemplo.com/grande")
        self.assertNotIn("raw", msgs["L1"])
        self.assertEqual(msgs["I1"]["dim"], [600, 800])
        self.assertEqual(msgs["I1"]["botoes"], ["Gostei", "Pular"])
        self.assertEqual(msgs["I1"]["texto"], "Foto")
        self.assertNotIn("raw", msgs["I1"])
        self.assertTrue(msgs["I1"]["mini"])
        self.assertEqual(msgs["V1"]["dim"], [1280, 720])
        self.assertTrue(msgs["V1"]["mini"])
        self.assertEqual(msgs["V1"]["texto"], "")
        self.assertEqual(msgs["V1"]["botoes"], ["Sim", "Nao"])
        self.assertNotIn("botoes", msgs["V2"])


if __name__ == "__main__":
    unittest.main()
