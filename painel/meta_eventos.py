"""[meta-eventos 10/12] Conversa > menu direito > "Evento Meta".

Informa à Meta o resultado de uma conversa (Conversions API for Business Messaging) para melhorar a otimização
dos anúncios de clique para o WhatsApp. Usa o token da conexão Meta Ads salva em Marketing > Conexões
(marketing_relatorios.py); o token nunca vai para o navegador.

Rotas:
  GET  /api/meta-eventos/status[?chat=<jid>]  -> {conectado, datasets, ultimo_dataset, ctwa_clid_encontrado, ultimo}
  POST /api/meta-eventos/enviar {chat, evento, valor, moeda, dataset}
  GET  /api/meta-eventos/contato?chat=<jid>   -> só pela própria máquina (painel central -> instância do Número 2)

De onde vem o ctwa_clid (identificador do clique no anúncio):
  - números ligados por QR Code: a ponte já guarda a mensagem inteira (coluna messages.raw, protobuf). O anúncio
    vem em ContextInfo.externalAdReply.ctwaClid (campo 28 -> 13) da mensagem que o contato mandou após o clique;
  - API oficial: o webhook traz messages[].referral.ctwa_clid, guardado por whatsapp_oficial.py.
Sem ctwa_clid, o evento vai só com o telefone (hash SHA-256).

Multi-conta: a rota é do painel central (multiconta.py). Se o painel central tem a conexão Meta, ele envia e busca
o telefone/anúncio do contato na instância do número pedido. Se não tem, repassa o pedido inteiro à instância
do número, que usa a conexão Meta dela.
"""
import hashlib
import http.client
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

API = "/api/meta-eventos"
API_STATUS = API + "/status"
API_ENVIAR = API + "/enviar"
API_CONTATO = API + "/contato"
ROTAS = (API_STATUS, API_ENVIAR, API_CONTATO)

# rótulo na tela -> event_name da Meta (ordem da lista na tela)
EVENTOS = [
    ("Purchase", "Compra realizada"),
    ("LeadSubmitted", "Lead enviado"),
    ("InitiateCheckout", "Checkout iniciado"),
    ("AddToCart", "Adicionado ao carrinho"),
    ("ViewContent", "Conteúdo visualizado"),
    ("OrderCreated", "Pedido criado"),
    ("OrderShipped", "Pedido enviado"),
    ("OrderDelivered", "Pedido entregue"),
    ("OrderCanceled", "Pedido cancelado"),
    ("OrderReturned", "Pedido devolvido"),
    ("CartAbandoned", "Carrinho abandonado"),
    ("QualifiedLead", "Lead qualificado"),
    ("RatingProvided", "Avaliação recebida"),
    ("ReviewProvided", "Comentário de avaliação recebido"),
]
NOMES = dict(EVENTOS)
EVENTO_PADRAO = "QualifiedLead"
COM_VALOR = frozenset({"Purchase", "InitiateCheckout", "AddToCart", "OrderCreated"})
VALOR_OBRIGATORIO = frozenset({"Purchase"})

CHAT = re.compile(r"[0-9]{5,20}(:[0-9]{1,4})?@(s\.whatsapp\.net|lid)")
DATASET = re.compile(r"[0-9]{5,25}")
MOEDA = re.compile(r"[A-Z]{3}")
CTWA = re.compile(r"[A-Za-z0-9_\-.=+/]{8,512}")
CACHE_DATASETS = 10 * 60
INTERVALO_MIN = 3          # segundos entre dois envios da mesma conversa (clique duplo)
TIMEOUT = 20


class ErroMeta(Exception):
    pass


# ---------------------------------------------------------------- telefone e hash

def normalizar_telefone(valor):
    """Só dígitos, com código do país. Números brasileiros sem o 55 (10 ou 11 dígitos) ganham o 55."""
    d = re.sub(r"\D", "", str(valor or ""))
    if d.startswith("00"):
        d = d[2:]
    if len(d) in (10, 11) and not d.startswith("55"):
        d = "55" + d
    return d if 8 <= len(d) <= 15 else ""


def variantes_telefone(d):
    """Celular do Brasil aparece com e sem o 9 extra no WhatsApp: manda os dois jeitos para a Meta casar."""
    out = [d] if d else []
    if d.startswith("55") and len(d) == 12 and d[4] in "6789":
        out.append(d[:4] + "9" + d[4:])
    elif d.startswith("55") and len(d) == 13 and d[4] == "9" and d[5] in "6789":
        out.append(d[:4] + d[5:])
    return out


def sha256(texto):
    return hashlib.sha256(str(texto).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- evento

def validar_evento(evento):
    evento = str(evento or "").strip()
    if evento not in NOMES:
        raise ValueError("Escolha o resultado da conversa.")
    return evento


def validar_dataset(dataset):
    d = re.sub(r"\s", "", str(dataset or ""))
    if not DATASET.fullmatch(d):
        raise ValueError("Escolha o conjunto de dados (pixel) ou digite o ID dele (só números).")
    return d


def montar_evento(evento, telefone="", ctwa_clid="", valor=None, moeda="BRL", waba_id="", page_id="",
                  agora=None, event_id=None):
    """Um item de data[] da Conversions API for Business Messaging (WhatsApp)."""
    evento = validar_evento(evento)
    tel = normalizar_telefone(telefone)
    ctwa_clid = str(ctwa_clid or "").strip()
    if ctwa_clid and not CTWA.fullmatch(ctwa_clid):
        ctwa_clid = ""
    if not tel and not ctwa_clid:
        raise ValueError("Não foi possível identificar o telefone deste contato.")
    user = {}
    if ctwa_clid:
        user["ctwa_clid"] = ctwa_clid
    if tel:
        user["ph"] = [sha256(v) for v in variantes_telefone(tel)]
    if waba_id and re.fullmatch(r"[0-9]{5,25}", str(waba_id)):
        user["whatsapp_business_account_id"] = str(waba_id)
    if page_id and re.fullmatch(r"[0-9]{5,25}", str(page_id)):
        user["page_id"] = str(page_id)
    item = {"event_name": evento, "event_time": int(agora or time.time()),
            "event_id": event_id or uuid.uuid4().hex,
            "action_source": "business_messaging", "messaging_channel": "whatsapp", "user_data": user}
    if evento in COM_VALOR:
        v = _valor(valor)
        if v is None and evento in VALOR_OBRIGATORIO:
            raise ValueError("Informe o valor da compra.")
        if v is not None:
            m = str(moeda or "BRL").strip().upper()
            if not MOEDA.fullmatch(m):
                raise ValueError("Moeda inválida: use 3 letras, como BRL ou USD.")
            item["custom_data"] = {"value": v, "currency": m}
    return item


def _valor(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError("Valor inválido.")
    if isinstance(v, str):
        s = v.strip().replace("R$", "").replace(" ", "")
        if "," in s:                      # 1.234,56 -> 1234.56
            s = s.replace(".", "").replace(",", ".")
        v = s
    try:
        n = round(float(v), 2)
    except (TypeError, ValueError):
        raise ValueError("Valor inválido: use números, como 150,00.") from None
    if not 0 < n < 100_000_000:
        raise ValueError("O valor precisa ser maior que zero.")
    return n


# ---------------------------------------------------------------- ctwa_clid guardado pela ponte (protobuf)

def _varint(b, i):
    r = s = 0
    while True:
        if i >= len(b) or s > 63:
            raise ValueError
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, i
        s += 7


def _campos(b):
    """Campos de uma mensagem protobuf: [(número, tipo, valor)]. ValueError se não for protobuf válido."""
    i, n, out = 0, len(b), []
    while i < n:
        chave, i = _varint(b, i)
        num, tipo = chave >> 3, chave & 7
        if num == 0:
            raise ValueError
        if tipo == 0:
            v, i = _varint(b, i)
        elif tipo == 1:
            v, i = b[i:i + 8], i + 8
        elif tipo == 5:
            v, i = b[i:i + 4], i + 4
        elif tipo == 2:
            tam, i = _varint(b, i)
            v, i = b[i:i + tam], i + tam
        else:
            raise ValueError
        if i > n:
            raise ValueError
        out.append((num, tipo, v))
    return out


def _sub(b):
    try:
        return _campos(b)
    except ValueError:
        return []


def anuncio_da_mensagem(raw):
    """Message -> (qualquer tipo de mensagem) -> ContextInfo -> externalAdReply (28) -> ctwaClid (13) e title (1).
    (ctwa_clid, título do anúncio) ou ('', '') quando a mensagem não veio de anúncio."""
    if not raw or b"\xe2\x01" not in raw:      # 0xE2 0x01 = chave do campo 28 (externalAdReply): filtro rápido
        return "", ""
    for _, t1, v1 in _sub(bytes(raw)):
        if t1 != 2:
            continue
        for _, t2, v2 in _sub(v1):
            if t2 != 2:
                continue
            for n3, t3, v3 in _sub(v2):
                if n3 != 28 or t3 != 2:
                    continue
                clid, titulo = "", ""
                for n4, t4, v4 in _sub(v3):
                    if t4 != 2:
                        continue
                    if n4 == 13:
                        try:
                            s = v4.decode("ascii")
                        except UnicodeDecodeError:
                            continue
                        if CTWA.fullmatch(s):
                            clid = s
                    elif n4 == 1:
                        titulo = re.sub(r"[\x00-\x1f\x7f]", " ", v4.decode("utf-8", "replace")).strip()[:200]
                if clid:
                    return clid, titulo
    return "", ""


def ctwa_da_mensagem(raw):
    return anuncio_da_mensagem(raw)[0]


def anuncio_das_mensagens(db, jids, limite=500):
    """Último clique em anúncio nas mensagens recebidas da conversa (a mais recente vale: novo clique, novo anúncio):
    {ctwa_clid, campanha, quando} ou None."""
    if not jids:
        return None
    marcas = ",".join("?" * len(jids))
    try:
        linhas = db.execute(f"SELECT raw, timestamp FROM messages WHERE chat_jid IN ({marcas}) AND is_from_me=0 "
                            f"AND raw IS NOT NULL ORDER BY timestamp DESC LIMIT ?", (*jids, int(limite))).fetchall()
    except sqlite3.Error:
        return None
    for raw, quando in linhas:
        if isinstance(raw, (bytes, bytearray)) and len(raw) < 4_000_000:
            clid, titulo = anuncio_da_mensagem(raw)
            if clid:
                return {"ctwa_clid": clid, "campanha": titulo, "quando": quando}
    return None


def ctwa_das_mensagens(db, jids, limite=500):
    a = anuncio_das_mensagens(db, jids, limite)
    return (a["ctwa_clid"], a["quando"]) if a else ("", 0)


# ---------------------------------------------------------------- Graph API

def graph_url(caminho, **params):
    versao = os.environ.get("MARK_META_GRAPH_VERSION", "v27.0")
    return f"https://graph.facebook.com/{versao}/{caminho}" + ("?" + urlencode(params) if params else "")


def explicar_erro(corpo, codigo):
    """Mensagem da Meta + causa + como resolver, em português simples."""
    try:
        e = (json.loads(corpo or b"{}").get("error") or {})
    except (ValueError, AttributeError):
        e = {}
    if not isinstance(e, dict):
        e = {}
    c, sub = e.get("code"), e.get("error_subcode")
    msg = re.sub(r"\s+", " ", str(e.get("error_user_msg") or e.get("message") or "")).strip()[:300]
    det = f" (Meta: {msg})" if msg else ""
    if c == 190 or codigo == 401:
        return ("A Meta recusou o acesso: o token da conexão venceu ou foi revogado" + det +
                ". Como resolver: em Marketing > Conexões, entre com o Facebook de novo.")
    if c in (10, 200, 294) or (isinstance(c, int) and 200 <= c <= 299) or codigo == 403:
        return ("O acesso conectado não pode enviar eventos para este conjunto de dados" + det +
                ". Como resolver: no Gerenciador de Negócios, dê ao usuário/app da conexão acesso ao conjunto de dados "
                "(pixel) e a permissão ads_management ou business_management; depois conecte de novo em Marketing > Conexões.")
    if c == 100 and sub == 33 or (c == 100 and "does not exist" in msg.lower()):
        return ("A Meta não achou esse conjunto de dados" + det +
                ". Como resolver: confira o ID do conjunto de dados (pixel) no Gerenciador de Eventos.")
    if c == 100:
        return ("A Meta não aceitou o evento" + det +
                ". Como resolver: confira se o conjunto de dados está ligado à conta do WhatsApp Business no "
                "Gerenciador de Eventos e se o resultado escolhido faz sentido para esta conversa.")
    if c in (4, 17, 32, 613) or codigo == 429:
        return "A Meta pediu uma pausa (limite de uso). Tente de novo em alguns minutos."
    return f"A Meta recusou o evento ({codigo}){det}. Tente de novo; se continuar, confira a conexão em Marketing > Conexões."


def pedir_meta(url, token, metodo="GET", corpo=None, timeout=TIMEOUT, abrir=None):
    abrir = abrir or urlopen
    dados = json.dumps(corpo).encode() if corpo is not None else None
    cab = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": "painel-crm/1.0"}
    if dados is not None:
        cab["Content-Type"] = "application/json"
    try:
        with abrir(Request(url, data=dados, headers=cab, method=metodo), timeout=timeout) as r:
            bruto = r.read(2_000_000)
    except HTTPError as e:
        try:
            det = e.read(40_000)
        except OSError:
            det = b""
        raise ErroMeta(explicar_erro(det, e.code)) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise ErroMeta("A Meta não respondeu a tempo. Confira a internet do servidor e tente de novo.") from None
    try:
        return json.loads(bruto or b"{}")
    except ValueError:
        raise ErroMeta("A Meta respondeu num formato inesperado. Tente de novo.") from None


def enviar_evento(dataset, token, item, pedir=pedir_meta):
    """POST /<dataset>/events. Devolve quantos eventos a Meta recebeu."""
    r = pedir(graph_url(validar_dataset(dataset) + "/events"), token, "POST", {"data": [item]})
    try:
        recebidos = int((r or {}).get("events_received") or 0)
    except (TypeError, ValueError):
        recebidos = 0
    if recebidos < 1:
        raise ErroMeta("A Meta respondeu, mas não confirmou o recebimento do evento. Tente de novo em instantes.")
    return recebidos


def listar_datasets(token, pedir=pedir_meta, max_contas=15):
    """Conjuntos de dados (pixels) que o token enxerga: das contas de anúncios e, se nada, das empresas."""
    vistos, out = set(), []

    def juntar(lista):
        for p in lista or []:
            pid = str((p or {}).get("id") or "")
            if DATASET.fullmatch(pid) and pid not in vistos:
                vistos.add(pid)
                out.append({"id": pid, "nome": str(p.get("name") or pid)[:120]})

    erro = None
    try:
        contas = (pedir(graph_url("me/adaccounts", fields="id,name", limit=50), token) or {}).get("data") or []
    except ErroMeta as e:
        contas, erro = [], e
    for c in contas[:max_contas]:
        cid = str((c or {}).get("id") or "")
        if not re.fullmatch(r"act_[0-9]{3,25}", cid):
            continue
        try:
            juntar((pedir(graph_url(cid + "/adspixels", fields="id,name", limit=100), token) or {}).get("data"))
        except ErroMeta as e:
            erro = erro or e
    if not out:
        try:
            emp = (pedir(graph_url("me/businesses", fields="id,name", limit=25), token) or {}).get("data") or []
            for b in emp[:5]:
                bid = str((b or {}).get("id") or "")
                if DATASET.fullmatch(bid):
                    juntar((pedir(graph_url(bid + "/owned_pixels", fields="id,name", limit=100), token) or {}).get("data"))
        except ErroMeta as e:
            erro = erro or e
    if not out and erro:
        raise erro
    return sorted(out, key=lambda x: x["nome"].lower())


# ---------------------------------------------------------------- armazenamento (sem tokens)

class Registro:
    def __init__(self, pasta):
        self.arquivo = Path(pasta) / "meta_eventos.db"
        self._trava = threading.Lock()
        self._ultimo_envio = {}
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS config(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS envios(id INTEGER PRIMARY KEY AUTOINCREMENT, conta TEXT NOT NULL, chat TEXT NOT NULL,
              evento TEXT NOT NULL, valor REAL, moeda TEXT NOT NULL DEFAULT '', dataset TEXT NOT NULL,
              com_ctwa INTEGER NOT NULL DEFAULT 0, autor TEXT NOT NULL DEFAULT '', quando INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS envios_chat ON envios(conta, chat, id);""")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.arquivo, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def config(self, chave, padrao=""):
        with self.db() as c:
            r = c.execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
        return r["valor"] if r else padrao

    def guardar_config(self, chave, valor):
        with self.db() as c:
            c.execute("INSERT INTO config(chave, valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                      (chave, str(valor)))

    def pode_enviar(self, conta, chat, agora=None):
        agora = agora or time.time()
        with self._trava:
            if agora - self._ultimo_envio.get((conta, chat), 0) < INTERVALO_MIN:
                return False
            self._ultimo_envio[(conta, chat)] = agora
            if len(self._ultimo_envio) > 5000:
                self._ultimo_envio.clear()
            return True

    def registrar(self, conta, chat, evento, dataset, valor=None, moeda="", com_ctwa=False, autor="", agora=None):
        with self.db() as c:
            c.execute("INSERT INTO envios(conta, chat, evento, valor, moeda, dataset, com_ctwa, autor, quando) "
                      "VALUES(?,?,?,?,?,?,?,?,?)", (conta, chat, evento, valor, moeda or "", dataset, int(bool(com_ctwa)),
                                                    autor[:80], int(agora or time.time())))
            c.execute("DELETE FROM envios WHERE id <= (SELECT id FROM envios ORDER BY id DESC LIMIT 1 OFFSET 20000)")

    def ultimo(self, conta, chat):
        with self.db() as c:
            r = c.execute("SELECT evento, valor, moeda, quando, com_ctwa FROM envios WHERE conta=? AND chat=? "
                          "ORDER BY id DESC LIMIT 1", (conta, chat)).fetchone()
        if not r:
            return None
        return {"evento": r["evento"], "rotulo": NOMES.get(r["evento"], r["evento"]), "valor": r["valor"],
                "moeda": r["moeda"], "quando": r["quando"], "com_ctwa": bool(r["com_ctwa"])}


# ---------------------------------------------------------------- dados do contato

def validar_chat(chat):
    chat = str(chat or "").strip()
    if not CHAT.fullmatch(chat):
        raise ValueError("Abra uma conversa individual (grupos não têm resultado de anúncio).")
    return chat


def contato_local(g, chat):
    """Telefone, ctwa_clid e conta WhatsApp Business (se souber) da conversa, neste número."""
    chat = validar_chat(chat)
    usuario, dominio = chat.split("@")
    usuario = usuario.split(":")[0]
    try:
        _, lid2pn = g["carregar_nomes"]()
    except Exception:
        lid2pn = {}
    jids = {chat, usuario + "@" + dominio}
    if dominio == "lid":
        tel = str(lid2pn.get(usuario) or "")
        if tel:
            jids.add(tel + "@s.whatsapp.net")
    else:
        tel = usuario
        for lid, pn in lid2pn.items():
            if pn == usuario:
                jids.add(lid + "@lid")
                break
    tel = normalizar_telefone(tel)
    ctwa, origem, waba = "", "", ""
    try:
        db = g["ro"](g["MSG_DB"])
        try:
            ctwa, _ = ctwa_das_mensagens(db, sorted(jids))
        finally:
            db.close()
        if ctwa:
            origem = "whatsapp"
    except (sqlite3.Error, KeyError, OSError):
        pass
    oficial = g.get("_whatsapp_oficial")
    if oficial is not None:
        try:
            if not ctwa and tel:
                for t in variantes_telefone(tel):
                    a = oficial.anuncio_de(t)
                    if a:
                        ctwa, waba, origem = a["ctwa_clid"], a["waba_id"], "api_oficial"
                        break
            if not waba:
                waba = oficial.waba_unica()
        except (sqlite3.Error, AttributeError, OSError):
            pass
    return {"telefone": tel, "ctwa_clid": ctwa, "origem_ctwa": origem, "waba_id": waba}


def token_meta(g):
    """(token, nome da conexão) da conexão Meta Ads salva em Marketing > Conexões. Prefere a que testou ok."""
    base = g.get("_marketing_relatorios")
    if base is None:
        return "", ""
    try:
        conexoes = [c for c in base.conexoes() if c.get("plataforma") == "meta"]
    except (sqlite3.Error, OSError, ValueError):
        return "", ""
    conexoes.sort(key=lambda c: (c.get("status") != "ok", -(c.get("testado") or 0)))
    for c in conexoes:
        try:
            _, cred = base.credenciais(c["id"])
        except Exception:
            continue
        tok = str((cred or {}).get("token") or "")
        if tok:
            return tok, str(c.get("nome") or "")
    return "", ""


def selecao_meta(g):
    """Pixel escolhido no fluxo SaaS; nunca expõe credenciais."""
    base = g.get("_marketing_relatorios")
    if base is None:
        return {}
    try:
        conexoes = [c for c in base.conexoes() if c.get("plataforma") == "meta"]
        conexoes.sort(key=lambda c: (c.get("status") != "ok", -(c.get("testado") or 0)))
        return base.meta_selecao(conexoes[0]["id"]) if conexoes else {}
    except (sqlite3.Error, OSError, ValueError, AttributeError):
        return {}


# ---------------------------------------------------------------- HTTP do painel

def instalar(Handler, g):
    reg = Registro(g["AQUI"])
    g["_meta_eventos"] = reg
    get0, post0 = Handler.do_GET, Handler.do_POST
    nc = {"Cache-Control": "no-store, private"}
    cache = {}
    cache_trava = threading.Lock()

    def conta_pedida(req):
        h = (req.headers.get("X-WhatsApp-Account-ID") or "").strip()
        q = (parse_qs(urlsplit(req.path).query).get("account_id") or [""])[0].strip()
        conta = h or q or g["CONTA_ID"]
        if conta != g["CONTA_ID"] and conta not in g.get("PAINEL_ACCOUNT_BACKENDS", {}):
            raise FileNotFoundError("Esta conta de WhatsApp não está configurada.")
        return conta

    def autor(req):
        quem = getattr(req, "_ac_quem", None)
        if not quem or quem.get("tipo") == "dono":
            return "dono"
        return "p:" + str((quem.get("pessoa") or {}).get("id", ""))

    def remoto(conta, metodo, caminho, corpo=None):
        """Pedido à instância local (127.0.0.1) do outro número. Devolve (status, json)."""
        alvo = urlsplit(g["PAINEL_ACCOUNT_BACKENDS"][conta])
        if alvo.scheme != "http" or alvo.hostname not in ("127.0.0.1", "::1", "localhost"):
            raise ValueError("Conta de WhatsApp inválida.")
        dados = json.dumps(corpo).encode() if corpo is not None else None
        cab = {"Host": alvo.netloc, "Accept": "application/json", "X-WhatsApp-Account-ID": conta}
        if metodo == "POST":
            cab.update({"Content-Type": "application/json", "Origin": "http://" + alvo.netloc, "X-Painel": "1",
                        "Content-Length": str(len(dados or b""))})
        con = http.client.HTTPConnection(alvo.hostname, alvo.port, timeout=TIMEOUT + 15)
        try:
            con.request(metodo, caminho, body=dados, headers=cab)
            r = con.getresponse()
            bruto = r.read(2_000_001)
        except (OSError, http.client.HTTPException):
            raise ErroMeta("A instância deste número não respondeu. Tente de novo em instantes.") from None
        finally:
            con.close()
        try:
            return r.status, json.loads(bruto or b"{}")
        except ValueError:
            raise ErroMeta("A instância deste número respondeu num formato inesperado.") from None

    def contato(conta, chat):
        if conta == g["CONTA_ID"]:
            return contato_local(g, chat)
        st, d = remoto(conta, "GET", API_CONTATO + "?" + urlencode({"chat": chat}))
        if st != 200 or not d.get("success"):
            raise ErroMeta(d.get("erro") or "Não foi possível ler os dados do contato neste número.")
        return {k: str(d.get(k) or "") for k in ("telefone", "ctwa_clid", "origem_ctwa", "waba_id")}

    def datasets(token):
        chave = sha256(token)
        with cache_trava:
            c = cache.get(chave)
            if c and time.time() - c[0] < CACHE_DATASETS:
                return c[1]
        lista = listar_datasets(token)
        with cache_trava:
            cache.clear()
            cache[chave] = (time.time(), lista)
        return lista

    def responder(req, dados, codigo=200):
        return req.json(dados, codigo, extra=nc)

    def falha(req, e):
        if isinstance(e, PermissionError):
            cod = 403
        elif isinstance(e, FileNotFoundError):
            cod = 404
        elif isinstance(e, ErroMeta):
            cod = 502
        elif isinstance(e, ValueError):
            cod = 400
        else:
            try:
                g["registrar"]("meta_eventos_erro", repetir=60, erro=type(e).__name__)
            except Exception:
                pass
            return responder(req, {"success": False, "erro": "Erro interno ao falar com a Meta. Tente novamente."}, 500)
        return responder(req, {"success": False, "erro": str(e)}, cod)

    def status(req):
        url = urlsplit(req.path)
        q = parse_qs(url.query, max_num_fields=8)
        chat = (q.get("chat") or [""])[0].strip()
        conta = conta_pedida(req)
        token, nome = token_meta(g)
        sel = selecao_meta(g)
        if not token and conta != g["CONTA_ID"]:
            st, d = remoto(conta, "GET", url.path + ("?" + url.query if url.query else ""))
            return responder(req, d, st)
        saida = {"success": True, "conectado": bool(token), "conexao": nome,
                 "eventos": [{"id": k, "nome": v} for k, v in EVENTOS], "padrao": EVENTO_PADRAO,
                 "com_valor": sorted(COM_VALOR), "ultimo_dataset": sel.get("pixel_id") or reg.config("ultimo_dataset"),
                 "datasets": [], "ctwa_clid_encontrado": False, "telefone_ok": False, "ultimo": None}
        if not token or not chat:
            return responder(req, saida)
        chat = validar_chat(chat)
        try:
            saida["datasets"] = datasets(token)
        except ErroMeta as e:
            saida["aviso_datasets"] = "Não consegui listar os conjuntos de dados: " + str(e) + " Você pode digitar o ID."
        try:
            info = contato(conta, chat)
            saida["ctwa_clid_encontrado"] = bool(info["ctwa_clid"])
            saida["telefone_ok"] = bool(info["telefone"])
        except ErroMeta as e:
            saida["aviso_contato"] = str(e)
        saida["ultimo"] = reg.ultimo(conta, chat)
        return responder(req, saida)

    def enviar(req):
        try:
            tam = int(req.headers.get("Content-Length") or 0)
        except ValueError:
            tam = -1
        if not 0 < tam <= 8000:
            req.close_connection = True
            raise ValueError("Pedido vazio ou grande demais.")
        try:
            dados = json.loads(req.rfile.read(tam))
        except (ValueError, RecursionError):
            raise ValueError("Pedido inválido.") from None
        if not isinstance(dados, dict):
            raise ValueError("Pedido inválido.")
        conta = conta_pedida(req)
        token, _ = token_meta(g)
        if not token and conta != g["CONTA_ID"]:
            st, d = remoto(conta, "POST", API_ENVIAR, dados)
            return responder(req, d, st)
        if not token:
            raise ValueError("Não há conexão com a Meta. Como resolver: conecte a Meta Ads em Marketing > Conexões.")
        chat = validar_chat(dados.get("chat"))
        evento = validar_evento(dados.get("evento"))
        sel = selecao_meta(g)
        dataset = validar_dataset(dados.get("dataset") or sel.get("pixel_id"))
        moeda = str(dados.get("moeda") or "BRL").strip().upper()
        valor = dados.get("valor") if evento in COM_VALOR else None
        if not reg.pode_enviar(conta, chat):
            raise ValueError("Aguarde alguns segundos antes de enviar de novo.")
        info = contato(conta, chat)
        item = montar_evento(evento, info["telefone"], info["ctwa_clid"], valor, moeda, info["waba_id"])
        recebidos = enviar_evento(dataset, token, item)
        cd = item.get("custom_data") or {}
        reg.guardar_config("ultimo_dataset", dataset)
        reg.registrar(conta, chat, evento, dataset, cd.get("value"), cd.get("currency", ""),
                      bool(info["ctwa_clid"]), autor(req))
        try:
            g["registrar"]("meta_evento_enviado", repetir=0, evento=evento, ctwa=bool(info["ctwa_clid"]))
        except Exception:
            pass
        return responder(req, {"success": True, "recebidos": recebidos, "com_ctwa": bool(info["ctwa_clid"]),
                               "ultimo": reg.ultimo(conta, chat)})

    def contato_interno(req):
        # só a própria máquina (o painel central pedindo à instância do número); nada disso vai ao navegador
        if getattr(req, "remoto", True) or not g["ip_local"](req.client_address[0]):
            return responder(req, {"success": False, "erro": "Rota inexistente."}, 404)
        chat = (parse_qs(urlsplit(req.path).query).get("chat") or [""])[0]
        return responder(req, dict(contato_local(g, chat), success=True))

    def do_GET(self):
        p = urlsplit(self.path).path.rstrip("/")
        if p not in (API_STATUS, API_CONTATO):
            return get0(self)
        if not self.portaria(False) or not g["_pa_autorizado"](self):
            return
        try:
            return contato_interno(self) if p == API_CONTATO else status(self)
        except Exception as e:
            return falha(self, e)

    def do_POST(self):
        p = urlsplit(self.path).path.rstrip("/")
        if p != API_ENVIAR:
            return post0(self)
        if not self.portaria(True) or not g["_pa_autorizado"](self):
            return
        self.close_connection = True
        try:
            return enviar(self)
        except Exception as e:
            return falha(self, e)

    Handler.do_GET, Handler.do_POST = do_GET, do_POST
    return reg
