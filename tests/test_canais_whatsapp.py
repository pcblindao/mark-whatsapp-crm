"""Canais do WhatsApp (@newsletter), Status e listas de transmissão (@broadcast) na lista de conversas.

Antes eles apareciam como telefone ("+1203634...") com avatar de iniciais. Dados fictícios."""
import ast
import json
import re
import shutil
import sqlite3
import subprocess
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FONTE = (RAIZ / "painel" / "server.py").read_text(encoding="utf-8")
HTML = (RAIZ / "painel" / "index.html").read_text(encoding="utf-8")

CANAL = "120363000000000001@newsletter"
CANAL_NOMEADO = "120363000000000002@newsletter"
LISTA = "1700000000@broadcast"
STATUS = "status@broadcast"
PESSOA = "5511900000000@s.whatsapp.net"
GRUPO = "120363000000000003@g.us"

FUNCOES = ("nome", "nome_chat", "nome_chat_especial", "tipo_chat", "oculto", "com_nomes", "nomes_mencionados", "_ids_mencoes", "_api_chats",
           "colunas_novas", "_aviso_protegido", "_citacoes_protegidas")


def carregar(db):
    partes = [n for n in ast.parse(FONTE).body
              if (isinstance(n, ast.FunctionDef) and n.name in FUNCOES)
              or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("_RE_MENCAO", "_colunas", "_AVISOS_PROTEGIDOS", "_AVISO_CELULAR"))]
    achadas = {n.name for n in partes if isinstance(n, ast.FunctionDef)}
    assert achadas == set(FUNCOES), set(FUNCOES) - achadas

    class SemFechar:  # _api_chats fecha a conexão; o teste reaproveita o banco em memória
        def __getattr__(self, k):
            return getattr(db, k)

        def close(self):
            pass

    g = {"re": re, "time": time, "json": json, "sqlite3": sqlite3,
         "meus_ids": lambda: set(), "_nomes_cache": {"locais": {}},
         "carregar_nomes": lambda: ({}, {}),
         "config": lambda: {"ignorar_grupos_com": [], "ignorar_jids": ["status@broadcast"]},
         "ro": lambda _p: SemFechar(), "MSG_DB": ":memory:",
         "contar_naolidas": lambda _db: {CANAL: 42},
         "estado_ler_cache": lambda: {"silenciados": [], "fixados": [], "arquivados": [], "etiquetas": {}, "resolvidas": {},
                                      "lembretes": [], "fichas": {}, "favoritas": []},
         "aliases": lambda: ({}, {})}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "server.py", "exec"), g)
    return g


def banco():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table chats (jid text primary key, name text, last_message_time timestamp);
        create table messages (id text, chat_jid text, sender text, content text, timestamp timestamp, is_from_me boolean,
                               media_type text, revoked integer default 0);""")
    chats = [(CANAL, CANAL.split("@")[0]), (CANAL_NOMEADO, "Ofertas Exemplo"), (LISTA, ""), (STATUS, "111222333444555"),
             (PESSOA, "5511900000000"), (GRUPO, "Grupo Exemplo")]
    for i, (jid, nome) in enumerate(chats):
        ts = "2026-12-10 10:%02d:00-03:00" % i
        db.execute("insert into chats values (?, ?, ?)", (jid, nome, ts))
        db.execute("insert into messages values (?, ?, ?, ?, ?, 0, ?, 0)",
                   ("m%d" % i, jid, jid.split("@")[0], "Produto exemplo", ts, "image" if jid == CANAL else ""))
    return db


class NomeDosChats(unittest.TestCase):
    def setUp(self):
        self.g = carregar(banco())

    def nome(self, jid, nome_db=""):
        return self.g["nome_chat"](jid, nome_db, {}, {})

    def test_canal_sem_nome_nunca_vira_telefone(self):
        for nome_db in ("", None, CANAL.split("@")[0]):
            n = self.nome(CANAL, nome_db)
            self.assertFalse(n.startswith("+"), n)
            self.assertEqual(n, "Canal do WhatsApp (final 0001)")

    def test_canal_com_nome_da_ponte(self):
        self.assertEqual(self.nome(CANAL_NOMEADO, "Ofertas Exemplo"), "Ofertas Exemplo")

    def test_status_e_lista(self):
        self.assertEqual(self.nome(STATUS, "111222333444555"), "Status")
        self.assertEqual(self.nome(LISTA, ""), "Lista de transmissão (final 0000)")
        self.assertEqual(self.nome(LISTA, "Clientes VIP"), "Clientes VIP")

    def test_contato_e_grupo_continuam_iguais(self):
        self.assertEqual(self.nome(PESSOA, "5511900000000"), "+5511900000000")
        self.assertEqual(self.nome(GRUPO, "Grupo Exemplo"), "Grupo Exemplo")

    def test_tipos(self):
        t = self.g["tipo_chat"]
        self.assertEqual([t(CANAL), t(LISTA), t(STATUS), t(PESSOA), t(GRUPO)],
                         ["canal", "broadcast", "broadcast", "individual", "grupo"])


class ApiChats(unittest.TestCase):
    def test_aviso_protegido_previa_e_citacao_isolada(self):
        db = banco()
        for coluna in ("mentions", "extra", "quoted_id", "status"):
            db.execute("alter table messages add column " + coluna + " text")
        g = carregar(db)
        antigo = g["_AVISOS_PROTEGIDOS"][0]
        db.execute("update messages set content=?, id='repetido' where chat_jid in (?,?)", (antigo, PESSOA, GRUPO))
        db.execute("update messages set extra=? where chat_jid=?", (json.dumps({"aviso_formato": True}), GRUPO))
        por = {c["jid"]: c["previa"] for c in g["_api_chats"]()}
        self.assertIn("Conteúdo protegido. Abra no celular.", por[GRUPO])
        self.assertEqual(por[PESSOA], antigo)
        linhas = [(None,) * 7 + ("repetido", None, antigo, jid) for jid in (PESSOA, GRUPO)]
        self.assertEqual(g["_citacoes_protegidas"](db, linhas), {(GRUPO, "repetido")})
        db.execute("update messages set extra='invalido'")
        self.assertFalse(g["_citacoes_protegidas"](db, linhas))
        db.close()

    def test_lista_de_conversas(self):
        g = carregar(banco())
        por = {c["jid"]: c for c in g["_api_chats"]()}
        canal = por[CANAL]
        self.assertEqual(canal["tipo"], "canal")
        self.assertEqual(canal["nome"], "Canal do WhatsApp (final 0001)")
        self.assertEqual(canal["tel"], "")
        self.assertTrue(canal["oculto"])  # não entra na contagem de não lidas da aba do navegador
        self.assertEqual(canal["naolidas"], 42)
        self.assertEqual(canal["espera"], 0)  # canal nunca fica "esperando resposta"
        self.assertTrue(canal["previa"].startswith("📷 Imagem"))
        self.assertEqual(por[CANAL_NOMEADO]["nome"], "Ofertas Exemplo")
        self.assertEqual(por[STATUS]["nome"], "Status")
        self.assertEqual(por[LISTA]["tel"], "")
        self.assertEqual(por[PESSOA]["tel"], "5511900000000")
        for c in por.values():
            if c["tipo"] != "individual":
                self.assertFalse(c["nome"].startswith("+"), c)


class Tela(unittest.TestCase):
    def test_aba_canais_e_filtro_nao_lidas(self):
        self.assertIn('data-f="canal" id="aba-canais" hidden', HTML)
        self.assertIn('st.filtro === "canal" ? chatEspecial(c)', HTML)
        self.assertIn('naoLidasDe(c) > 0 && !c.oculto', HTML)  # "Não lidas" igual à contagem do título
        self.assertIn("pintarAbaCanais();", HTML)
        # filtros rápidos continuam os mesmos 5 (o Canais fica no menu Filtros)
        self.assertEqual(len(re.findall(r'data-filtro-rapido="', HTML)), 5)

    @unittest.skipUnless(shutil.which("node"), "node não instalado")
    def test_rotulos_e_icones(self):
        m = re.search(r"function chatEspecial\(c\)\{.*?\n(?=// ícone)", HTML, re.S)
        a = re.search(r"function avTipo\(c\)\{[^\n]*", HTML)
        self.assertTrue(m and a)
        js = m.group(0) + a.group(0) + """
const cs = [{tipo: "canal", jid: "%s"}, {tipo: "broadcast", jid: "%s"}, {tipo: "broadcast", jid: "%s"},
            {tipo: "grupo", jid: "%s"}, {tipo: "individual", jid: "%s"}];
console.log(JSON.stringify(cs.map(c => [chatEspecial(c), rotuloTipoChat(c), avTipo(c)])));""" % (CANAL, STATUS, LISTA, GRUPO, PESSOA)
        out = subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), [
            [True, "Canal", "megaphone"], [True, "Status", "circle-dashed"], [True, "Lista de transmissão", "radio"],
            [False, "Grupo", True], [False, "", False]])


if __name__ == "__main__":
    unittest.main()
