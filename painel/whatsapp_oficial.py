"""[whatsapp-oficial 10/12] Configurações > Canais > WhatsApp > API oficial (WhatsApp Cloud API, da Meta).

Estrutura para configurar números da API oficial ao lado dos números conectados por QR Code:
  - cadastrar o número (ID do número, ID da conta WhatsApp Business, token permanente e chave secreta do app);
  - testar a conexão (nome verificado, número exibido, qualidade, modelos aprovados, recebimento ativo);
  - ativar o recebimento (assina o app na conta WhatsApp Business) e mostrar o endereço do webhook;
  - receber o webhook da Meta (assinatura conferida) e guardar as mensagens e os status que chegam.

Este módulo NUNCA envia mensagem a cliente. Token e chave secreta ficam criptografados (Fernet) e nunca
voltam para o navegador; o navegador só vê os 4 últimos caracteres.

Rotas:
  GET  /api/canais/oficial                 -> números oficiais, endereço do webhook e últimos eventos (gestor)
  POST /api/canais/oficial {acao, ...}     -> salvar | testar | assinar | excluir | novo_codigo (gestor)
  GET  /webhook/whatsapp/<id>              -> verificação da Meta (hub.challenge), público
  POST /webhook/whatsapp/<id>              -> eventos da Meta (assinatura X-Hub-Signature-256), público
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

API = "/api/canais/oficial"
GANCHO = "/webhook/whatsapp/"
ID = re.compile(r"[0-9a-f]{32}")
NUM_META = re.compile(r"[0-9]{5,25}")
MAX_CORPO_GANCHO = 512 * 1024
MAX_EVENTOS = 2000          # por número; os mais antigos saem
MAX_NUMEROS = 20
TIPOS = {"text": "texto", "image": "imagem", "audio": "áudio", "video": "vídeo", "document": "documento",
         "sticker": "figurinha", "location": "localização", "contacts": "contato", "button": "botão",
         "interactive": "resposta de botão/lista", "reaction": "reação", "order": "pedido", "system": "aviso do sistema",
         "unsupported": "tipo não suportado"}
STATUS = {"sent": "enviada", "delivered": "entregue", "read": "lida", "failed": "falhou", "deleted": "apagada"}


class ErroMeta(Exception):
    pass


def graph_url(caminho, **params):
    versao = os.environ.get("MARK_META_GRAPH_VERSION", "v27.0")
    return f"https://graph.facebook.com/{versao}/{caminho}" + ("?" + urlencode(params) if params else "")


def _explicar(corpo, codigo):
    try:
        e = (json.loads(corpo or b"{}").get("error") or {})
    except ValueError:
        e = {}
    c, msg = e.get("code"), re.sub(r"\s+", " ", str(e.get("message") or "")).strip()[:200]
    if c == 190 or codigo == 401:
        return "A Meta recusou o token (inválido ou vencido). Gere um token permanente de usuário do sistema e salve de novo."
    if c in (10, 200) or 200 <= (c or 0) <= 299 or codigo == 403:
        return "O token não tem permissão. Ele precisa de whatsapp_business_management e whatsapp_business_messaging."
    if c == 100:
        return "A Meta não achou esse ID. Confira o ID do número e o ID da conta WhatsApp Business." + (f" Detalhe: {msg}" if msg else "")
    if c in (4, 80007, 130429) or codigo == 429:
        return "A Meta pediu uma pausa (limite de uso). Tente de novo em alguns minutos."
    return f"A Meta recusou o pedido ({codigo})." + (f" Detalhe: {msg}" if msg else "")


def pedir_meta(url, token, metodo="GET", corpo=None, timeout=20):
    """Pedido à Graph API. Erros viram ErroMeta com mensagem em português simples."""
    dados = json.dumps(corpo).encode() if corpo is not None else (b"" if metodo == "POST" else None)
    cab = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": "painel-crm/1.0"}
    if dados is not None:
        cab["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, data=dados, headers=cab, method=metodo), timeout=timeout) as r:
            bruto = r.read(2_000_000)
    except HTTPError as e:
        try:
            det = e.read(40_000)
        except OSError:
            det = b""
        raise ErroMeta(_explicar(det, e.code)) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise ErroMeta("A Meta não respondeu. Tente novamente.") from None
    try:
        return json.loads(bruto or b"{}")
    except ValueError:
        raise ErroMeta("A Meta respondeu num formato inesperado.") from None


def _texto(v, limite, nome, obrigatorio=False):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    if obrigatorio and not v:
        raise ValueError(f"Preencha: {nome}.")
    if len(v) > limite or re.search(r"[<>\x00-\x1f]", v):
        raise ValueError(f"{nome}: texto inválido ou longo demais.")
    return v


def _mascara(v):
    return ("••••" + v[-4:]) if len(v) > 8 else "••••"


def _resumo_mensagem(m):
    tipo = str(m.get("type") or "")
    if tipo == "text":
        return str((m.get("text") or {}).get("body") or "")[:1000]
    if tipo in ("image", "video", "document", "audio", "sticker"):
        leg = str((m.get(tipo) or {}).get("caption") or (m.get(tipo) or {}).get("filename") or "")
        return f"[{TIPOS[tipo]}]" + (" " + leg[:300] if leg else "")
    if tipo == "button":
        return "[botão] " + str((m.get("button") or {}).get("text") or "")[:300]
    if tipo == "interactive":
        i = m.get("interactive") or {}
        r = i.get("button_reply") or i.get("list_reply") or {}
        return "[resposta] " + str(r.get("title") or "")[:300]
    if tipo == "reaction":
        return "[reação] " + str((m.get("reaction") or {}).get("emoji") or "")[:20]
    return f"[{TIPOS.get(tipo, tipo or 'mensagem')}]"


class Oficial:
    def __init__(self, pasta, pedir=pedir_meta):
        pasta = Path(pasta)
        self.arquivo = pasta / "whatsapp_oficial.db"
        self.chave = pasta / "whatsapp_oficial.key"
        self.pedir = pedir
        self._f = None
        self._trava = threading.Lock()
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS numeros(id TEXT PRIMARY KEY, nome TEXT NOT NULL, phone_id TEXT NOT NULL UNIQUE,
              waba_id TEXT NOT NULL DEFAULT '', credenciais BLOB NOT NULL, publico TEXT NOT NULL DEFAULT '{}',
              verificacao TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'nova', erro TEXT NOT NULL DEFAULT '',
              info TEXT NOT NULL DEFAULT '{}', testado INTEGER NOT NULL DEFAULT 0, verificado INTEGER NOT NULL DEFAULT 0,
              ultimo_evento INTEGER NOT NULL DEFAULT 0, criado INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS eventos(id INTEGER PRIMARY KEY AUTOINCREMENT, numero_id TEXT NOT NULL,
              tipo TEXT NOT NULL, de TEXT NOT NULL DEFAULT '', nome TEXT NOT NULL DEFAULT '', texto TEXT NOT NULL DEFAULT '',
              wamid TEXT NOT NULL DEFAULT '', situacao TEXT NOT NULL DEFAULT '', quando INTEGER NOT NULL,
              recebido INTEGER NOT NULL, UNIQUE(numero_id, wamid, tipo, situacao));
            CREATE INDEX IF NOT EXISTS ev_num ON eventos(numero_id, id);
            CREATE TABLE IF NOT EXISTS anuncios(numero_id TEXT NOT NULL, telefone TEXT NOT NULL, ctwa_clid TEXT NOT NULL,
              quando INTEGER NOT NULL, PRIMARY KEY(numero_id, telefone));""")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def cripto(self):
        if self._f is None:
            from cryptography.fernet import Fernet
            if not self.chave.exists():
                temp = self.chave.with_name(self.chave.name + "." + secrets.token_hex(8))
                try:
                    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                        f.write(Fernet.generate_key())
                    try:
                        os.link(temp, self.chave)
                    except FileExistsError:
                        pass
                finally:
                    temp.unlink(missing_ok=True)
            self._f = Fernet(self.chave.read_bytes())
        return self._f

    def _linha(self, id_):
        if not ID.fullmatch(str(id_ or "")):
            raise FileNotFoundError("Número oficial não encontrado.")
        with self.db() as c:
            r = c.execute("SELECT * FROM numeros WHERE id=?", (id_,)).fetchone()
        if not r:
            raise FileNotFoundError("Número oficial não encontrado.")
        return r

    def credenciais(self, id_):
        from cryptography.fernet import InvalidToken
        r = self._linha(id_)
        try:
            return r, json.loads(self.cripto().decrypt(r["credenciais"]))
        except InvalidToken:
            raise ErroMeta("Não foi possível abrir as credenciais deste número. Salve o token e a chave de novo.") from None

    # ---- leitura
    @staticmethod
    def _publico(r, eventos=None):
        info = json.loads(r["info"] or "{}")
        o = {"id": r["id"], "nome": r["nome"], "phone_id": r["phone_id"], "waba_id": r["waba_id"],
             "publico": json.loads(r["publico"] or "{}"), "verificacao": r["verificacao"], "status": r["status"],
             "erro": r["erro"], "info": info, "testado": r["testado"], "verificado": r["verificado"],
             "ultimo_evento": r["ultimo_evento"], "criado": r["criado"]}
        if eventos is not None:
            o["eventos"] = eventos
        return o

    def lista(self, com_eventos=8):
        with self.db() as c:
            linhas = c.execute("SELECT * FROM numeros ORDER BY criado").fetchall()
            out = []
            for r in linhas:
                ev = [dict(e) for e in c.execute(
                    "SELECT tipo, de, nome, texto, situacao, quando FROM eventos WHERE numero_id=? ORDER BY id DESC LIMIT ?",
                    (r["id"], com_eventos))]
                n = c.execute("SELECT count(*) FROM eventos WHERE numero_id=? AND tipo='mensagem'", (r["id"],)).fetchone()[0]
                o = self._publico(r, ev)
                o["mensagens"] = int(n)
                out.append(o)
        return out

    # ---- cadastro
    def salvar(self, dados):
        id_ = dados.get("id") or ""
        antigo, cred0 = (None, {})
        if id_:
            antigo, cred0 = self.credenciais(id_)
        nome = _texto(dados.get("nome"), 40, "Nome", obrigatorio=True)
        phone = re.sub(r"\D", "", str(dados.get("phone_id") or ""))
        if not NUM_META.fullmatch(phone):
            raise ValueError("ID do número: use só os números que a Meta mostra (de 5 a 25 dígitos).")
        waba = re.sub(r"\D", "", str(dados.get("waba_id") or ""))
        if waba and not NUM_META.fullmatch(waba):
            raise ValueError("ID da conta WhatsApp Business: use só os números (de 5 a 25 dígitos).")
        token = str(dados.get("token") or "").strip() or cred0.get("token", "")
        segredo = str(dados.get("app_secret") or "").strip() or cred0.get("app_secret", "")
        if not token:
            raise ValueError("Preencha: token de acesso.")
        if not re.fullmatch(r"[A-Za-z0-9_\-.|]{20,1024}", token):
            raise ValueError("Token de acesso: cole o token inteiro, sem espaços.")
        if not segredo:
            raise ValueError("Preencha: chave secreta do app. Sem ela o painel não consegue conferir que o aviso veio da Meta.")
        if not re.fullmatch(r"[A-Za-z0-9]{16,128}", segredo):
            raise ValueError("Chave secreta do app: cole a chave inteira (letras e números).")
        bloco = self.cripto().encrypt(json.dumps({"token": token, "app_secret": segredo}).encode())
        publico = {"token": _mascara(token), "app_secret": _mascara(segredo)}
        agora = int(time.time())
        with self._trava, self.db() as c:
            outro = c.execute("SELECT id FROM numeros WHERE phone_id=? AND id<>?", (phone, id_)).fetchone()
            if outro:
                raise ValueError("Este ID de número já está cadastrado aqui.")
            if antigo:
                mudou = phone != antigo["phone_id"] or waba != antigo["waba_id"] or token != cred0.get("token")
                c.execute("UPDATE numeros SET nome=?, phone_id=?, waba_id=?, credenciais=?, publico=?"
                          + (", status='nova', erro='', info='{}', testado=0" if mudou else "") + " WHERE id=?",
                          (nome, phone, waba, bloco, json.dumps(publico), id_))
            else:
                if c.execute("SELECT count(*) FROM numeros").fetchone()[0] >= MAX_NUMEROS:
                    raise ValueError(f"Limite de {MAX_NUMEROS} números oficiais.")
                id_ = secrets.token_hex(16)
                c.execute("INSERT INTO numeros(id, nome, phone_id, waba_id, credenciais, publico, verificacao, criado) "
                          "VALUES(?,?,?,?,?,?,?,?)",
                          (id_, nome, phone, waba, bloco, json.dumps(publico), secrets.token_urlsafe(24), agora))
        return id_

    def novo_codigo(self, id_):
        self._linha(id_)
        with self.db() as c:
            c.execute("UPDATE numeros SET verificacao=?, verificado=0 WHERE id=?", (secrets.token_urlsafe(24), id_))

    def excluir(self, id_):
        self._linha(id_)
        with self.db() as c:
            c.execute("DELETE FROM numeros WHERE id=?", (id_,))
            c.execute("DELETE FROM eventos WHERE numero_id=?", (id_,))
            c.execute("DELETE FROM anuncios WHERE numero_id=?", (id_,))

    # ---- [meta-eventos] clique em anúncio (referral.ctwa_clid) por contato, para o "Evento Meta" da conversa
    def anuncio_de(self, telefone):
        """Último clique em anúncio deste telefone: {ctwa_clid, waba_id, quando} ou None."""
        tel = re.sub(r"\D", "", str(telefone or ""))[:20]
        if not tel:
            return None
        with self.db() as c:
            r = c.execute("SELECT a.ctwa_clid, a.quando, n.waba_id FROM anuncios a JOIN numeros n ON n.id=a.numero_id "
                          "WHERE a.telefone=? ORDER BY a.quando DESC LIMIT 1", (tel,)).fetchone()
        return {"ctwa_clid": r["ctwa_clid"], "waba_id": r["waba_id"], "quando": r["quando"]} if r else None

    def waba_unica(self):
        """ID da conta WhatsApp Business quando há só uma cadastrada (senão vazio)."""
        with self.db() as c:
            ids = {r[0] for r in c.execute("SELECT waba_id FROM numeros WHERE waba_id != ''")}
        return ids.pop() if len(ids) == 1 else ""

    # ---- conversa com a Meta
    def testar(self, id_):
        r, cred = self.credenciais(id_)
        tk = cred["token"]
        info, avisos = {}, []
        try:
            p = self.pedir(graph_url(r["phone_id"], fields="display_phone_number,verified_name,quality_rating,"
                                     "code_verification_status,name_status,platform_type,throughput"), tk)
            info.update(numero=str(p.get("display_phone_number") or ""), nome_verificado=str(p.get("verified_name") or ""),
                        qualidade=str(p.get("quality_rating") or ""), verificacao_codigo=str(p.get("code_verification_status") or ""),
                        nome_status=str(p.get("name_status") or ""), plataforma=str(p.get("platform_type") or ""),
                        vazao=str((p.get("throughput") or {}).get("level") or ""))
            if r["waba_id"]:
                try:
                    m = self.pedir(graph_url(r["waba_id"] + "/message_templates", fields="name,status", limit=200), tk)
                    lst = m.get("data") or []
                    info["modelos"] = len(lst)
                    info["modelos_aprovados"] = sum(1 for x in lst if x.get("status") == "APPROVED")
                except ErroMeta as e:
                    avisos.append("Modelos: " + str(e))
                try:
                    s = self.pedir(graph_url(r["waba_id"] + "/subscribed_apps"), tk)
                    info["recebimento"] = bool(s.get("data"))
                except ErroMeta as e:
                    avisos.append("Recebimento: " + str(e))
            status, erro = "ok", " ".join(avisos)[:400]
        except ErroMeta as e:
            status, erro = "erro", str(e)
        with self.db() as c:
            if status == "ok":
                c.execute("UPDATE numeros SET status=?, erro=?, info=?, testado=? WHERE id=?",
                          (status, erro, json.dumps(info, ensure_ascii=False), int(time.time()), id_))
            else:
                c.execute("UPDATE numeros SET status=?, erro=?, testado=? WHERE id=?", (status, erro, int(time.time()), id_))
        return status, erro

    def assinar(self, id_):
        """Liga o recebimento: assina o app (dono do token) na conta WhatsApp Business."""
        r, cred = self.credenciais(id_)
        if not r["waba_id"]:
            raise ValueError("Preencha o ID da conta WhatsApp Business para ligar o recebimento.")
        d = self.pedir(graph_url(r["waba_id"] + "/subscribed_apps"), cred["token"], metodo="POST")
        if d.get("success") is False:
            raise ErroMeta("A Meta não confirmou o recebimento. Tente de novo.")
        with self.db() as c:
            info = json.loads(c.execute("SELECT info FROM numeros WHERE id=?", (id_,)).fetchone()[0] or "{}")
            info["recebimento"] = True
            c.execute("UPDATE numeros SET info=? WHERE id=?", (json.dumps(info, ensure_ascii=False), id_))

    # ---- webhook
    def verificar(self, id_, params):
        """GET da Meta ao salvar o webhook. (código HTTP, corpo)."""
        try:
            r = self._linha(id_)
        except FileNotFoundError:
            return 404, "não encontrado"
        modo = (params.get("hub.mode") or [""])[0]
        tok = (params.get("hub.verify_token") or [""])[0]
        desafio = (params.get("hub.challenge") or [""])[0]
        if modo != "subscribe" or not hmac.compare_digest(tok.encode(), r["verificacao"].encode()) \
                or not re.fullmatch(r"[A-Za-z0-9_\-]{1,200}", desafio):
            return 403, "recusado"
        with self.db() as c:
            c.execute("UPDATE numeros SET verificado=? WHERE id=?", (int(time.time()), id_))
        return 200, desafio

    def receber(self, id_, corpo, assinatura, agora=None):
        """POST da Meta. Confere a assinatura com a chave secreta do app e guarda mensagens e status."""
        agora = int(agora or time.time())
        try:
            r, cred = self.credenciais(id_)
        except (FileNotFoundError, ErroMeta):
            return 404, "não encontrado"
        esperado = "sha256=" + hmac.new(cred["app_secret"].encode(), corpo, hashlib.sha256).hexdigest()
        if not assinatura or not hmac.compare_digest(esperado.encode(), str(assinatura).strip().encode()):
            return 401, "assinatura inválida"
        try:
            d = json.loads(corpo or b"{}")
        except ValueError:
            return 400, "envie JSON"
        if not isinstance(d, dict):
            return 400, "envie um objeto JSON"
        linhas, anuncios = [], {}
        for ent in d.get("entry") or []:
            for ch in (ent or {}).get("changes") or []:
                v = (ch or {}).get("value") or {}
                if (ch or {}).get("field") != "messages" or not isinstance(v, dict):
                    continue
                pid = str((v.get("metadata") or {}).get("phone_number_id") or "")
                if pid and pid != r["phone_id"]:
                    continue    # aviso de outro número da mesma conta: não é deste cadastro
                nomes = {str(x.get("wa_id")): str((x.get("profile") or {}).get("name") or "")[:80]
                         for x in v.get("contacts") or [] if isinstance(x, dict)}
                for m in v.get("messages") or []:
                    if not isinstance(m, dict):
                        continue
                    de = re.sub(r"\D", "", str(m.get("from") or ""))[:20]
                    ref = m.get("referral") if isinstance(m.get("referral"), dict) else {}
                    clid = str(ref.get("ctwa_clid") or "").strip()
                    if de and re.fullmatch(r"[A-Za-z0-9_\-.=+/]{8,512}", clid):
                        anuncios[de] = clid   # veio de anúncio de clique para o WhatsApp
                    linhas.append(("mensagem", de, nomes.get(de, ""), _resumo_mensagem(m), str(m.get("id") or "")[:200],
                                   TIPOS.get(str(m.get("type") or ""), str(m.get("type") or "")[:30]),
                                   int(m.get("timestamp") or agora) if str(m.get("timestamp") or "").isdigit() else agora))
                for s in v.get("statuses") or []:
                    if not isinstance(s, dict):
                        continue
                    erros = "; ".join(str(e.get("title") or e.get("message") or "")[:120] for e in s.get("errors") or []
                                      if isinstance(e, dict))
                    linhas.append(("status", re.sub(r"\D", "", str(s.get("recipient_id") or ""))[:20], "", erros,
                                   str(s.get("id") or "")[:200], STATUS.get(str(s.get("status") or ""), str(s.get("status") or "")[:20]),
                                   int(s.get("timestamp") or agora) if str(s.get("timestamp") or "").isdigit() else agora))
        with self.db() as c:
            for tipo, de, nome, texto, wamid, sit, quando in linhas[:500]:
                c.execute("INSERT OR IGNORE INTO eventos(numero_id, tipo, de, nome, texto, wamid, situacao, quando, recebido) "
                          "VALUES(?,?,?,?,?,?,?,?,?)", (id_, tipo, de, nome, texto, wamid, sit, quando, agora))
            for de, clid in list(anuncios.items())[:200]:
                c.execute("INSERT INTO anuncios(numero_id, telefone, ctwa_clid, quando) VALUES(?,?,?,?) ON CONFLICT"
                          "(numero_id, telefone) DO UPDATE SET ctwa_clid=excluded.ctwa_clid, quando=excluded.quando",
                          (id_, de, clid, agora))
            c.execute("UPDATE numeros SET ultimo_evento=? WHERE id=?", (agora, id_))
            c.execute("DELETE FROM eventos WHERE numero_id=? AND id <= (SELECT id FROM eventos WHERE numero_id=? "
                      "ORDER BY id DESC LIMIT 1 OFFSET ?)", (id_, id_, MAX_EVENTOS))
        return 200, "ok"


def instalar(Handler, g):
    base = Oficial(g["AQUI"])
    g["_whatsapp_oficial"] = base
    get0, post0 = Handler.do_GET, Handler.do_POST
    nc = {"Cache-Control": "no-store, private"}

    def pode(req):
        quem = getattr(req, "_ac_quem", None)
        return g["_cn_permitidas"](quem) is None

    def entrar(req, post):
        if not req.portaria(post) or not g["_pa_autorizado"](req):
            return False
        if not pode(req):
            req.json({"success": False, "erro": "Só o gestor configura a API oficial."}, 403, extra=nc)
            return False
        return True

    def falha(req, e):
        if isinstance(e, FileNotFoundError):
            cod = 404
        elif isinstance(e, ErroMeta):
            cod = 502
        elif isinstance(e, ValueError):
            cod = 400
        else:
            g["registrar"]("oficial_erro", repetir=60, erro=type(e).__name__)
            return req.json({"success": False, "erro": "Erro interno nesta tela. Tente novamente."}, 500, extra=nc)
        return req.json({"success": False, "erro": str(e)}, cod, extra=nc)

    def gancho(req, post):
        req.close_connection = True
        u = urlparse(req.path)
        id_ = u.path[len(GANCHO):].strip("/")
        if not ID.fullmatch(id_):
            return req.enviar(404, "não encontrado", "text/plain; charset=utf-8")
        if not post:
            cod, txt = base.verificar(id_, parse_qs(u.query))
            if cod != 200:
                g["registrar"]("oficial_verificacao_recusada", repetir=60, codigo=cod)
            return req.enviar(cod, txt, "text/plain; charset=utf-8")
        try:
            tam = int(req.headers.get("Content-Length") or 0)
        except ValueError:
            tam = -1
        if not 0 < tam <= MAX_CORPO_GANCHO:
            return req.enviar(413, "corpo inválido", "text/plain; charset=utf-8")
        cod, txt = base.receber(id_, req.rfile.read(tam), req.headers.get("X-Hub-Signature-256"))
        if cod != 200:
            g["registrar"]("oficial_aviso_recusado", repetir=60, codigo=cod)
        return req.enviar(cod, txt, "text/plain; charset=utf-8")

    def do_GET(self):
        p = urlparse(self.path).path
        if p.startswith(GANCHO):
            return gancho(self, False)
        if p.rstrip("/") != API:
            return get0(self)
        if not entrar(self, False):
            return
        try:
            return self.json({"success": True, "numeros": base.lista(), "gancho": GANCHO,
                              "versao": os.environ.get("MARK_META_GRAPH_VERSION", "v27.0")}, extra=nc)
        except Exception as e:
            return falha(self, e)

    def do_POST(self):
        p = urlparse(self.path).path
        if p.startswith(GANCHO):
            return gancho(self, True)
        if p.rstrip("/") != API:
            return post0(self)
        if not entrar(self, True):
            return
        self.close_connection = True
        try:
            tam = int(self.headers.get("Content-Length") or 0)
            if not 0 < tam <= 16_000:
                raise ValueError("Pedido vazio ou grande demais.")
            d = json.loads(self.rfile.read(tam))
            if not isinstance(d, dict):
                raise ValueError("Pedido inválido.")
            acao = d.get("acao")
            reg = lambda ev, **k: g["registrar"]("oficial_" + ev, **k)
            if acao == "salvar":
                id_ = base.salvar(d)
                reg("salvar", novo=not d.get("id"))
                status, erro = base.testar(id_)
                return self.json({"success": True, "id": id_, "status": status, "erro": erro}, extra=nc)
            if acao == "testar":
                status, erro = base.testar(d.get("id"))
                reg("testar", status=status)
                return self.json({"success": True, "status": status, "erro": erro}, extra=nc)
            if acao == "assinar":
                base.assinar(d.get("id"))
                reg("assinar")
                return self.json({"success": True}, extra=nc)
            if acao == "novo_codigo":
                base.novo_codigo(d.get("id"))
                reg("novo_codigo")
                return self.json({"success": True}, extra=nc)
            if acao == "excluir":
                r = base._linha(d.get("id"))
                if str(d.get("confirmacao") or "").strip().lower() != r["nome"].strip().lower():
                    raise ValueError("Digite o nome do número para confirmar.")
                base.excluir(r["id"])
                reg("excluir")
                return self.json({"success": True}, extra=nc)
            raise ValueError("Ação desconhecida.")
        except Exception as e:
            return falha(self, e)

    Handler.do_GET, Handler.do_POST = do_GET, do_POST
    return base
