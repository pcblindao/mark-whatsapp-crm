"""Usuários do Mark: quantas instalações do Mark WhatsApp estão rodando e quantas pessoas usam cada uma.

Cada cópia do painel avisa a central uma vez por dia com um código aleatório da instalação, a versão,
o nome que o dono escolheu (opcional) e duas contagens: pessoas com acesso e números de WhatsApp.
Nunca vão conversas, contatos, nomes de pessoas, e-mails, telefones ou endereço do servidor.
Para não avisar: MARK_SEM_REGISTRO=1. Para dar um nome: MARK_NOME_INSTALACAO="Minha empresa".
A central (o painel cujo PAINEL_PROXY é o endereço de MARK_REGISTRO_URL) guarda e mostra a lista.
"""
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from urllib.parse import urlparse

CENTRAL_PADRAO = "https://whatsapp.mktcommarcos.com.br/registro-mark"
ROTA = "/registro-mark"
API = "/api/usuarios-mark"
INTERVALO = 24 * 3600
MIN_ENTRE_AVISOS = 30 * 60      # a mesma instalação só atualiza a cada 30 min
MAX_POR_MINUTO = 120            # avisos aceitos por minuto, no total
MAX_INSTALACOES = 5000
_ID = re.compile(r"[0-9a-f]{32}")


def _txt(v, n):
    return re.sub(r"[\x00-\x1f\x7f<>]", "", str(v if v is not None else "")).strip()[:n]


def _num(v, maximo):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return max(0, min(n, maximo))


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Registro:
    """Lista de instalações guardada pela central."""

    def __init__(self, caminho):
        self.caminho = caminho
        self.trava = threading.Lock()
        self.vez = []
        db = self._db()
        try:
            db.execute("create table if not exists instalacoes (id text primary key, nome text, versao text,"
                       " pessoas integer, numeros integer, primeira text, ultima text, avisos integer)")
            db.commit()
        finally:
            db.close()

    def _db(self):
        db = sqlite3.connect(self.caminho, timeout=10)
        return db

    def receber(self, dados, agora=None):
        """Grava um aviso. Retorna (código http, mensagem)."""
        if not isinstance(dados, dict):
            return 400, "envie um objeto JSON"
        iid = str(dados.get("instalacao") or "")
        if not _ID.fullmatch(iid):
            return 400, "instalação inválida"
        t = time.time() if agora is None else agora
        with self.trava:
            self.vez = [x for x in self.vez if t - x < 60]
            if len(self.vez) >= MAX_POR_MINUTO:
                return 429, "muitos avisos; tente mais tarde"
            self.vez.append(t)
            quando = datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
            linha = (_txt(dados.get("nome"), 60), _txt(dados.get("versao"), 40),
                     _num(dados.get("pessoas"), 100000), _num(dados.get("numeros"), 1000))
            db = self._db()
            try:
                velho = db.execute("select ultima from instalacoes where id=?", (iid,)).fetchone()
                if velho:
                    try:
                        antes = datetime.strptime(velho[0], "%Y-%m-%d %H:%M:%S").timestamp()
                    except (TypeError, ValueError):
                        antes = 0
                    if t - antes < MIN_ENTRE_AVISOS:
                        return 200, "recebido"
                    db.execute("update instalacoes set nome=?, versao=?, pessoas=?, numeros=?, ultima=?,"
                               " avisos=avisos+1 where id=?", (*linha, quando, iid))
                else:
                    if db.execute("select count(*) from instalacoes").fetchone()[0] >= MAX_INSTALACOES:
                        return 507, "lista cheia"
                    db.execute("insert into instalacoes values (?,?,?,?,?,?,?,1)", (iid, *linha, quando, quando))
                db.commit()
            finally:
                db.close()
        return 200, "recebido"

    def resumo(self, esta="", agora=None):
        t = datetime.now() if agora is None else agora
        d7 = (t - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
        d30 = (t - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        db = self._db()
        try:
            linhas = db.execute("select id, nome, versao, pessoas, numeros, primeira, ultima from instalacoes"
                                " order by ultima desc limit 500").fetchall()
            total = db.execute("select count(*) from instalacoes").fetchone()[0]
        finally:
            db.close()
        lista = [{"codigo": r[0][:6], "nome": r[1] or "", "versao": r[2] or "", "pessoas": r[3] or 0,
                  "numeros": r[4] or 0, "desde": r[5], "ultimo_aviso": r[6], "ativa": r[6] >= d30,
                  "esta": bool(esta) and r[0] == esta} for r in linhas]
        ativas = [x for x in lista if x["ativa"]]
        return {"total": total, "ativas_7d": sum(1 for x in lista if x["ultimo_aviso"] >= d7),
                "ativas_30d": len(ativas), "pessoas": sum(x["pessoas"] for x in ativas),
                "numeros": sum(x["numeros"] for x in ativas), "lista": lista}


def codigo_instalacao(pasta):
    """Código aleatório desta instalação, criado uma vez e guardado ao lado do painel."""
    arq = os.path.join(pasta, "instalacao_mark.json")
    try:
        with open(arq, encoding="utf-8") as f:
            iid = str(json.load(f).get("instalacao") or "")
        if _ID.fullmatch(iid):
            return iid
    except (OSError, ValueError, AttributeError):
        pass
    iid = secrets.token_hex(16)
    tmp = arq + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"instalacao": iid}, f)
    os.replace(tmp, arq)
    return iid


def montar_aviso(g):
    pasta = g["AQUI"]
    versao = ""
    try:
        with open(os.path.join(pasta, "release_painel.json"), encoding="utf-8") as f:
            versao = str(json.load(f).get("versao") or "")
    except (OSError, ValueError, AttributeError):
        pass
    pessoas = 1  # o dono
    try:
        pessoas += sum(1 for p in g["_acessos_mod"]._ler().get("pessoas", []) if p.get("ativo"))
    except Exception:
        pass
    return {"instalacao": codigo_instalacao(pasta), "versao": _txt(versao, 40),
            "nome": _txt(os.environ.get("MARK_NOME_INSTALACAO"), 60),
            "pessoas": pessoas, "numeros": len(g.get("ACCOUNT_IDS") or ()) or 1}


def _enviar(url, dados):
    req = urllib.request.Request(url, data=json.dumps(dados).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "MarkWhatsApp-registro"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def instalar(Handler, g):
    url = (os.environ.get("MARK_REGISTRO_URL") or CENTRAL_PADRAO).strip()
    host = (urlparse(url).hostname or "").lower()
    central = bool(host) and (g.get("PROXY") or "") == host or os.environ.get("MARK_REGISTRO_CENTRAL") == "1"
    trabalhador = (os.environ.get("ACCOUNT_ID") or "").strip() not in ("", "principal")
    reg = Registro(os.path.join(g["AQUI"], "usuarios_mark.db")) if central and not trabalhador else None
    g["_usuarios_mark"] = reg
    get0, post0 = Handler.do_GET, Handler.do_POST

    def avisar():
        dados = montar_aviso(g)
        if reg is not None:
            return reg.receber(dados)[0]
        return _enviar(url, dados)

    def laco():
        time.sleep(120)
        while True:
            try:
                avisar()
            except Exception as e:
                g["registrar"]("usuarios_mark_falhou", repetir=86400, motivo=type(e).__name__)
            time.sleep(INTERVALO)

    def do_POST(self):
        if urlparse(self.path).path != ROTA:
            return post0(self)
        self.close_connection = True
        if reg is None:
            return self.json({"success": False, "erro": "não encontrado"}, 404)
        try:
            tam = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            tam = -1
        if not 0 < tam <= 2048:
            return self.json({"success": False, "erro": "corpo inválido"}, 413)
        try:
            dados = json.loads(self.rfile.read(tam))
        except ValueError:
            return self.json({"success": False, "erro": "envie JSON"}, 400)
        cod, msg = reg.receber(dados)
        return self.json({"success": cod == 200, ("ok" if cod == 200 else "erro"): msg}, cod)

    def do_GET(self):
        if urlparse(self.path).path != API:
            return get0(self)
        if not self.portaria(post=False):
            return
        if reg is None:
            return self.json({"success": True, "central": False})
        try:
            r = reg.resumo(esta=codigo_instalacao(g["AQUI"]))
        except Exception:
            return self.json({"success": False, "erro": "Lista indisponível. Tente novamente."}, 503)
        return self.json(dict(r, success=True, central=True), extra={"Cache-Control": "no-store, private"})

    Handler.do_GET, Handler.do_POST = do_GET, do_POST
    sem_aviso = os.environ.get("MARK_SEM_REGISTRO") == "1" or g.get("DRYRUN") or trabalhador
    if g.get("__name__") == "__main__" and not sem_aviso:
        threading.Thread(target=laco, daemon=True, name="usuarios-mark").start()
    return reg
