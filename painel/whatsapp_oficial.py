"""[whatsapp-oficial 10/12] Configurações > Canais > WhatsApp > API oficial (WhatsApp Cloud API, da Meta).

Estrutura para configurar números da API oficial ao lado dos números conectados por QR Code:
  - cadastrar o número (ID do número, ID da conta WhatsApp Business, token permanente e chave secreta do app);
  - testar a conexão (nome verificado, número exibido, qualidade, modelos aprovados, recebimento ativo);
  - ativar o recebimento (assina o app na conta WhatsApp Business) e mostrar o endereço do webhook;
  - receber o webhook da Meta (assinatura conferida) e guardar as mensagens e os status que chegam.

As respostas manuais saem pela Cloud API. Token e chave secreta ficam criptografados (Fernet) e nunca
voltam para o navegador; o navegador só vê os 4 últimos caracteres.

Rotas:
  GET  /api/canais/oficial                 -> números oficiais, endereço do webhook e últimos eventos (gestor)
  POST /api/canais/oficial {acao, ...}     -> salvar | testar | assinar | excluir | novo_codigo (gestor)
  GET  /api/conversas-oficiais[/mensagens|/modelos|/midia]
  POST /api/conversas-oficiais/enviar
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
from contextlib import closing, contextmanager, nullcontext
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

import disco_conta

API = "/api/canais/oficial"
CONVERSAS = "/api/conversas-oficiais"
GANCHO = "/webhook/whatsapp/"
ID = re.compile(r"[0-9a-f]{32}")
NUM_META = re.compile(r"[0-9]{5,25}")
MAX_CORPO_GANCHO = 512 * 1024
MAX_NUMEROS = 20
JANELA = 24 * 60 * 60
TELEFONE = re.compile(r"[0-9]{5,20}")
VARIAVEL = re.compile(r"\{\{\s*([0-9]+|[a-z][a-z0-9_]*)\s*\}\}")
MIDIAS = {
    "image": (5, {"image/jpeg", "image/png"}),
    "audio": (16, {"audio/aac", "audio/amr", "audio/mpeg", "audio/mp4", "audio/ogg", "audio/opus"}),
    "document": (100, {"application/octet-stream"}),
}
TIPOS = {"text": "texto", "image": "imagem", "audio": "áudio", "video": "vídeo", "document": "documento",
         "sticker": "figurinha", "location": "localização", "contacts": "contato", "button": "botão",
         "interactive": "resposta de botão/lista", "reaction": "reação", "order": "pedido", "system": "aviso do sistema",
         "unsupported": "tipo não suportado"}
STATUS = {"sent": "enviada", "delivered": "entregue", "read": "lida", "failed": "falhou", "deleted": "apagada"}


class ErroMeta(Exception):
    pass


class EnvioIncerto(ErroMeta):
    pass


class JanelaEncerrada(ValueError):
    pass


class SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Os pedidos com credenciais nunca seguem um redirecionamento.
urlopen = build_opener(SemRedirecionamento()).open


def graph_url(caminho, **params):
    versao = os.environ.get("MARK_META_GRAPH_VERSION", "v27.0")
    return f"https://graph.facebook.com/{versao}/{caminho}" + ("?" + urlencode(params) if params else "")


def _explicar(corpo, codigo):
    try:
        e = json.loads(corpo or b"{}").get("error") or {}
        c = int(e.get("code") or 0)
    except (ValueError, TypeError, AttributeError):
        c = 0
    if c == 190 or codigo == 401:
        return "A Meta recusou o token (inválido ou vencido). Gere um token permanente de usuário do sistema e salve de novo."
    if c in (10, 200) or 200 <= (c or 0) <= 299 or codigo == 403:
        return "O token não tem permissão. Ele precisa de whatsapp_business_management e whatsapp_business_messaging."
    if c == 131047:
        return "O prazo para responder com texto terminou. Envie um modelo aprovado."
    if c == 131026:
        return "A Meta não conseguiu entregar a mensagem. Confira se o contato ainda usa este WhatsApp."
    if c == 132001:
        return "A Meta não encontrou este modelo no idioma escolhido. Atualize a lista de modelos."
    if c in (132000, 132012):
        return "A Meta recusou os campos do modelo. Confira os valores e o idioma."
    if c in (132015, 132016):
        return "A Meta pausou ou desativou este modelo. Escolha outro modelo aprovado."
    if c == 100:
        return "A Meta não aceitou os dados do pedido. Confira os campos e a configuração do número."
    if c in (4, 80007, 130429) or codigo == 429:
        return "A Meta pediu uma pausa (limite de uso). Tente de novo em alguns minutos."
    return f"A Meta recusou o pedido ({c or codigo}). Confira a conexão ou tente novamente."


def pedir_meta(url, token, metodo="GET", corpo=None, timeout=20):
    """Pedido à Graph API. Erros viram ErroMeta com mensagem em português simples."""
    dados = json.dumps(corpo).encode() if corpo is not None else (b"" if metodo == "POST" else None)
    cab = {"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": "painel-crm/1.0"}
    if dados is not None:
        cab["Content-Type"] = "application/json"
    envio = metodo == "POST" and url.endswith("/messages")
    try:
        with urlopen(Request(url, data=dados, headers=cab, method=metodo), timeout=timeout) as r:
            bruto = r.read(2_000_000)
    except HTTPError as e:
        if envio and (e.code == 408 or e.code >= 500):
            raise EnvioIncerto("A Meta ainda não confirmou o envio.") from None
        try:
            det = e.read(40_000)
        except (OSError, HTTPException):
            det = b""
        raise ErroMeta(_explicar(det, e.code)) from None
    except (OSError, ValueError, HTTPException):
        if envio:
            raise EnvioIncerto("A Meta ainda não confirmou o envio.") from None
        raise ErroMeta("A Meta não respondeu. Tente novamente.") from None
    try:
        return json.loads(bruto or b"{}")
    except ValueError:
        if envio:
            raise EnvioIncerto("A Meta ainda não confirmou o envio.") from None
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
        return str((m.get("text") or {}).get("body") or "")[:4096]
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


def _modelo_aprovado(m):
    partes, textos = [], {}
    suportado = True
    for c in m.get("components") or []:
        tipo = str(c.get("type") or "").lower()
        if tipo in ("header", "body", "footer"):
            texto = str(c.get("text") or "")
            textos[tipo] = texto
            chaves = list(dict.fromkeys(VARIAVEL.findall(texto)))
            if tipo == "header" and c.get("format") != "TEXT":
                suportado = False
            if tipo == "footer" and chaves:
                suportado = False
            if chaves:
                if all(k.isdigit() for k in chaves):
                    chaves.sort(key=int)
                partes.append({"tipo": tipo, "chaves": chaves})
        elif tipo == "buttons":
            for i, b in enumerate(c.get("buttons") or []):
                formato = b.get("type")
                if formato == "URL":
                    chaves = VARIAVEL.findall(str(b.get("url") or ""))
                    if chaves == ["1"]:
                        partes.append({"tipo": "button", "indice": i, "chaves": chaves, "rotulo": b.get("text") or ""})
                    elif chaves:
                        suportado = False
                elif formato not in ("QUICK_REPLY", "PHONE_NUMBER"):
                    suportado = False
        else:
            suportado = False
    return {"nome": m["name"], "idioma": m["language"], "texto": "\n".join(filter(None, textos.values())),
            "textos": textos,
            "partes": partes, "disponivel": suportado and m.get("category") != "AUTHENTICATION"}


class Oficial:
    def __init__(self, pasta, pedir=pedir_meta, admitir_numero=nullcontext):
        self.admitir_numero = admitir_numero
        pasta = Path(pasta)
        self.arquivo = pasta / "whatsapp_oficial.db"
        self.chave = pasta / "whatsapp_oficial.key"
        self.pedir = pedir
        self._f = None
        self._trava = threading.Lock()
        self.ao_chegar_anuncio = None   # função(telefone, {ctwa_clid, campanha, quando}) chamada quando a Meta avisa um clique em anúncio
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
              quando INTEGER NOT NULL, campanha TEXT NOT NULL DEFAULT '', PRIMARY KEY(numero_id, telefone));
            CREATE TABLE IF NOT EXISTS avisos_waba(id TEXT PRIMARY KEY, waba_id TEXT NOT NULL UNIQUE,
              verificacao TEXT NOT NULL, segredo BLOB NOT NULL, endereco TEXT NOT NULL DEFAULT '');""")
            c.execute("BEGIN IMMEDIATE")
            colunas_num = {r["name"] for r in c.execute("PRAGMA table_info(numeros)")}
            if "gancho_numero" not in colunas_num:
                c.execute("ALTER TABLE numeros ADD COLUMN gancho_numero TEXT NOT NULL DEFAULT ''")
            colunas = {r["name"] for r in c.execute("PRAGMA table_info(eventos)")}
            for coluna in ("phone_id", "midia", "midia_id", "arquivo"):
                if coluna not in colunas:
                    c.execute(f"ALTER TABLE eventos ADD COLUMN {coluna} TEXT NOT NULL DEFAULT ''")
            if "phone_id" not in colunas:
                c.execute("UPDATE eventos SET phone_id=COALESCE((SELECT phone_id FROM numeros WHERE id=numero_id),'')")
            if "envio_ref" not in colunas:
                c.execute("ALTER TABLE eventos ADD COLUMN envio_ref TEXT")
            if "campanha" not in {r["name"] for r in c.execute("PRAGMA table_info(anuncios)")}:
                c.execute("ALTER TABLE anuncios ADD COLUMN campanha TEXT NOT NULL DEFAULT ''")   # título do anúncio (referral.headline)
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ev_envio_ref ON eventos(envio_ref) WHERE envio_ref IS NOT NULL")
            c.execute("CREATE INDEX IF NOT EXISTS ev_conversa ON eventos(numero_id, phone_id, de, tipo, quando)")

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
                    "SELECT tipo, de, nome, texto, situacao, quando FROM eventos "
                    "WHERE numero_id=? AND phone_id=? AND tipo IN ('mensagem','status') ORDER BY id DESC LIMIT ?",
                    (r["id"], r["phone_id"], com_eventos))]
                n = c.execute("SELECT count(*) FROM eventos WHERE numero_id=? AND phone_id=? AND tipo='mensagem'",
                              (r["id"], r["phone_id"])).fetchone()[0]
                o = self._publico(r, ev)
                gancho = c.execute("SELECT endereco FROM avisos_waba WHERE waba_id=?", (r["waba_id"],)).fetchone()
                o["gancho_conta"] = gancho["endereco"] if gancho else ""
                o["gancho_numero"] = r["gancho_numero"]
                o["mensagens"] = int(n)
                out.append(o)
        return out

    def numeros_conversas(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT id, nome FROM numeros ORDER BY criado, id")]

    def conversas(self, permitidas):
        if permitidas is not None and not permitidas:
            return []
        args = tuple(permitidas or ())
        filtro = (" AND n.id IN (" + ",".join("?" for _ in args) + ")") if args else ""
        with self.db() as c:
            rows = c.execute("""
                WITH ultimas AS (
                    SELECT e.*, n.nome AS canal, n.info,
                           row_number() OVER (PARTITION BY e.numero_id, e.de ORDER BY e.quando DESC, e.id DESC) AS ordem
                      FROM eventos e JOIN numeros n ON n.id=e.numero_id AND n.phone_id=e.phone_id
                     WHERE e.de != '' AND e.tipo IN ('mensagem','envio') """ + filtro + """
                )
                SELECT u.*, (SELECT nome FROM eventos
                    WHERE numero_id=u.numero_id AND phone_id=u.phone_id AND de=u.de AND tipo='mensagem' AND nome!=''
                    ORDER BY quando DESC, id DESC LIMIT 1) AS contato
                  FROM ultimas u WHERE ordem=1 ORDER BY quando DESC, id DESC
                """, args)
            return [{"numero_id": r["numero_id"], "canal": r["canal"],
                     "numero": json.loads(r["info"]).get("numero") or "",
                     "telefone": r["de"], "nome": r["contato"] or "+" + r["de"],
                     "previa": r["texto"] or r["arquivo"] or TIPOS.get(r["midia"], "Mensagem"),
                     "quando": r["quando"]} for r in rows if TELEFONE.fullmatch(r["de"])]

    @staticmethod
    def _janela(c, r, telefone):
        if not TELEFONE.fullmatch(str(telefone or "")):
            raise FileNotFoundError("Conversa não encontrada.")
        ultimo = c.execute(
            "SELECT max(quando) FROM eventos WHERE numero_id=? AND phone_id=? AND de=? AND tipo='mensagem' "
            "AND situacao NOT IN ('reação', 'aviso do sistema')", (r["id"], r["phone_id"], telefone)).fetchone()[0]
        if ultimo is None:
            existe = c.execute("SELECT 1 FROM eventos WHERE numero_id=? AND phone_id=? AND de=? AND tipo='mensagem'",
                               (r["id"], r["phone_id"], telefone)).fetchone()
            if not existe:
                raise FileNotFoundError("Conversa não encontrada.")
        return ultimo + JANELA if ultimo is not None else 0

    def mensagens(self, id_, telefone, limite=100, antes=None):
        r = self._linha(id_)
        with self.db() as c:
            janela = self._janela(c, r, telefone)
            pagina = ""
            args = [id_, r["phone_id"], telefone]
            if antes is not None:
                pagina = """ AND (m.quando, m.id) < (SELECT quando, id FROM eventos
                    WHERE id=? AND numero_id=m.numero_id AND phone_id=m.phone_id AND de=m.de)"""
                args.append(antes)
            rows = c.execute("""
                SELECT m.id, m.texto, m.quando, m.tipo='envio' AS eu, m.midia, m.arquivo,
                       COALESCE((SELECT s.situacao FROM eventos s WHERE m.tipo='envio' AND s.numero_id=m.numero_id
                         AND s.phone_id=m.phone_id AND s.de=m.de AND s.wamid=m.wamid AND s.tipo='status'
                         AND s.situacao IN ('lida','entregue','falhou','enviada')
                         ORDER BY CASE s.situacao WHEN 'lida' THEN 4 WHEN 'entregue' THEN 3 WHEN 'falhou' THEN 2 ELSE 1 END DESC,
                                  s.quando DESC, s.id DESC LIMIT 1), CASE WHEN m.tipo='envio' THEN m.situacao ELSE '' END) AS status
                  FROM eventos m WHERE m.numero_id=? AND m.phone_id=? AND m.de=? AND m.tipo IN ('mensagem','envio')
                """ + pagina + " ORDER BY m.quando DESC, m.id DESC LIMIT ?", (*args, limite + 1)).fetchall()
        return {"mensagens": [dict(x) for x in reversed(rows[:limite])], "mais": len(rows) > limite,
                "prazo": janela, "agora": int(time.time())}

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
        with (nullcontext() if antigo else self.admitir_numero()), self._trava, self.db() as c:
            outro = c.execute("SELECT id FROM numeros WHERE phone_id=? AND id<>?", (phone, id_)).fetchone()
            if outro:
                raise ValueError("Este ID de número já está cadastrado aqui.")
            if antigo:
                outro_numero = phone != antigo["phone_id"] or waba != antigo["waba_id"]
                mudou = outro_numero or token != cred0.get("token") or segredo != cred0.get("app_secret")
                c.execute("UPDATE numeros SET nome=?, phone_id=?, waba_id=?, credenciais=?, publico=?"
                          + (", status='nova', erro='', info='{}', testado=0" if mudou else "")
                          + (", gancho_numero='', verificado=0, ultimo_evento=0" if outro_numero else "") + " WHERE id=?",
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
        """Último clique em anúncio deste telefone: {ctwa_clid, campanha, waba_id, quando} ou None."""
        tel = re.sub(r"\D", "", str(telefone or ""))[:20]
        if not tel:
            return None
        with self.db() as c:
            r = c.execute("SELECT a.ctwa_clid, a.campanha, a.quando, n.waba_id FROM anuncios a JOIN numeros n ON n.id=a.numero_id "
                          "WHERE a.telefone=? ORDER BY a.quando DESC LIMIT 1", (tel,)).fetchone()
        return {"ctwa_clid": r["ctwa_clid"], "campanha": r["campanha"], "waba_id": r["waba_id"], "quando": r["quando"]} if r else None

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

    def assinar(self, id_, origem, escopo="conta"):
        """Define um endereço alternativo para a conta ou para um número."""
        r, cred = self.credenciais(id_)
        if not r["waba_id"]:
            raise ValueError("Preencha o ID da conta WhatsApp Business para ligar o recebimento.")
        if not re.fullmatch(r"https://[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?::[0-9]{1,5})?", origem):
            raise ValueError("Abra o painel pelo endereço público HTTPS para ligar o recebimento.")
        if escopo not in ("conta", "numero"):
            raise ValueError("Escolha onde ligar o recebimento.")
        rota = r["waba_id"] + "/subscribed_apps"
        if escopo == "conta":
            with self.db() as c:
                c.execute("BEGIN IMMEDIATE")
                aviso = c.execute("SELECT * FROM avisos_waba WHERE waba_id=?", (r["waba_id"],)).fetchone()
                if aviso:
                    try:
                        coincide = hmac.compare_digest(self.cripto().decrypt(aviso["segredo"]), cred["app_secret"].encode())
                    except Exception:
                        coincide = False
                    if not coincide:
                        raise ValueError("Esta conta já tem um endereço configurado para outro app. Use o recebimento por número.")
                    gancho_id, verificacao = aviso["id"], aviso["verificacao"]
                else:
                    gancho_id, verificacao = secrets.token_hex(16), secrets.token_urlsafe(24)
                    c.execute("INSERT INTO avisos_waba(id,waba_id,verificacao,segredo) VALUES(?,?,?,?)",
                              (gancho_id, r["waba_id"], verificacao, self.cripto().encrypt(cred["app_secret"].encode())))
        else:
            gancho_id, verificacao = r["id"], r["verificacao"]
        endereco = origem + GANCHO + gancho_id
        if len(endereco) > 200:
            raise ValueError("O endereço do painel ultrapassa o tamanho aceito pela Meta.")
        dados = {"override_callback_uri": endereco, "verify_token": verificacao}
        caminho = rota if escopo == "conta" else r["phone_id"]
        corpo = dados if escopo == "conta" else {"webhook_configuration": dados}
        d = self.pedir(graph_url(caminho), cred["token"], metodo="POST", corpo=corpo)
        if d.get("success") is not True:
            raise ErroMeta("A Meta não confirmou o endereço de recebimento.")
        with self.db() as c:
            if escopo == "conta":
                c.execute("UPDATE avisos_waba SET endereco=? WHERE id=?", (endereco, gancho_id))
            else:
                c.execute("UPDATE numeros SET gancho_numero=? WHERE id=? AND phone_id=? AND waba_id=?",
                          (endereco, id_, r["phone_id"], r["waba_id"]))
        return endereco

    def modelos(self, id_, nome="", idioma=""):
        r, cred = self.credenciais(id_)
        if not r["waba_id"]:
            raise ValueError("Informe o ID da conta WhatsApp Business em Configurações para consultar os modelos.")
        params = {"fields": "name,language,status,category,components", "status": "APPROVED", "limit": 100}
        if nome:
            params.update(name=nome, language=idioma)
        itens, vistos = [], set()
        while True:
            d = self.pedir(graph_url(r["waba_id"] + "/message_templates", **params), cred["token"])
            for m in d.get("data") or []:
                if m.get("status") == "APPROVED" and m.get("name") and m.get("language"):
                    modelo = _modelo_aprovado(m)
                    if not nome or (modelo["nome"], modelo["idioma"]) == (nome, idioma):
                        itens.append(modelo)
            pag = d.get("paging") or {}
            cursor = (pag.get("cursors") or {}).get("after")
            if not pag.get("next") or not cursor or cursor in vistos:
                break
            vistos.add(cursor)
            params["after"] = cursor
        return sorted(itens, key=lambda m: (m["nome"], m["idioma"]))

    def enviar(self, id_, telefone, dados, simular=False):
        """Grava a intenção antes do POST e aguarda a Meta quando o resultado é incerto."""
        r, cred = self.credenciais(id_)
        solicitacao = dados.get("solicitacao")
        if solicitacao is not None and (not isinstance(solicitacao, str) or not re.fullmatch(r"[a-f0-9]{32}", solicitacao)):
            raise ValueError("Identificador do envio inválido.")
        ref = "mark:" + hashlib.sha256(f"{id_}:{r['phone_id']}:{solicitacao or secrets.token_hex(16)}".encode()).hexdigest()[:32]
        with self.db() as c:
            anterior = self._envio_existente(c, ref, telefone)
            if anterior:
                return anterior
            prazo = self._janela(c, r, telefone)
        tipo = dados.get("tipo")
        corpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": telefone, "type": tipo}
        if tipo == "text":
            if time.time() >= prazo:
                raise JanelaEncerrada("O prazo de 24 horas terminou. Envie um modelo aprovado.")
            texto = str(dados.get("texto") or "").strip()
            if not texto or len(texto) > 4096:
                raise ValueError("Escreva uma mensagem de até 4.096 caracteres.")
            corpo["text"] = {"body": texto}
        elif tipo == "template":
            nome, idioma = str(dados.get("nome") or ""), str(dados.get("idioma") or "")
            if not re.fullmatch(r"[a-z0-9_]{1,512}", nome) or not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", idioma):
                raise ValueError("Escolha um modelo e um idioma.")
            modelos = self.modelos(id_, nome, idioma)
            if not modelos or not modelos[0]["disponivel"]:
                raise ValueError("Este modelo não está disponível para envio. Escolha outro modelo aprovado.")
            modelo = modelos[0]
            valores = dados.get("valores")
            if not isinstance(valores, list) or len(valores) != sum(len(p["chaves"]) for p in modelo["partes"]):
                raise ValueError("Preencha todos os campos do modelo.")
            componentes, textos = [], dict(modelo["textos"])
            entradas = iter(valores)
            for p in modelo["partes"]:
                comp = {"type": p["tipo"], "parameters": []}
                if p["tipo"] == "button":
                    comp.update(sub_type="url", index=str(p["indice"]))
                substituicoes = {}
                for chave in p["chaves"]:
                    valor = next(entradas)
                    if not isinstance(valor, str) or not valor.strip() or len(valor) > 1024 or re.search(r"[\x00-\x1f]", valor):
                        raise ValueError("Preencha cada campo do modelo com até 1.024 caracteres em uma linha.")
                    param = {"type": "text", "text": valor.strip()}
                    if not chave.isdigit():
                        param["parameter_name"] = chave
                    comp["parameters"].append(param)
                    substituicoes[chave] = param["text"]
                if p["tipo"] in textos:
                    textos[p["tipo"]] = VARIAVEL.sub(lambda m: substituicoes[m[1]], textos[p["tipo"]])
                componentes.append(comp)
            corpo["template"] = {"name": nome, "language": {"code": idioma}}
            if componentes:
                corpo["template"]["components"] = componentes
            texto = "\n".join(filter(None, textos.values())) or "[Modelo] " + nome + " (" + idioma + ")"
        else:
            raise ValueError("Escolha texto ou modelo para enviar.")
        if simular:
            return {"dry_run": True}
        corpo["biz_opaque_callback_data"] = ref
        agora = int(time.time())
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            anterior = self._envio_existente(c, ref, telefone)
            if anterior:
                return anterior
            criado = c.execute("""INSERT INTO eventos(numero_id,phone_id,tipo,de,texto,wamid,situacao,quando,recebido,envio_ref)
                                  SELECT id,phone_id,'envio',?,?,?,'a confirmar',?,?,? FROM numeros WHERE id=? AND phone_id=?""",
                               (telefone, texto, ref, agora, agora, ref, id_, r["phone_id"])).rowcount
            if not criado:
                raise FileNotFoundError("Número oficial não encontrado.")
        try:
            d = self.pedir(graph_url(r["phone_id"] + "/messages"), cred["token"], metodo="POST", corpo=corpo)
        except (EnvioIncerto, TimeoutError, URLError):
            d = {}
        except ErroMeta:
            with self.db() as c:
                recusado = c.execute("DELETE FROM eventos WHERE envio_ref=? AND wamid=?", (ref, ref)).rowcount
            if recusado:
                raise
            d = {}
        mensagens = d.get("messages") if isinstance(d, dict) else None
        resposta = mensagens[0] if isinstance(mensagens, list) and mensagens and isinstance(mensagens[0], dict) else {}
        wamid = str(resposta.get("id") or "")[:200]
        with self.db() as c:
            if wamid and wamid != ref:
                status = "em análise" if resposta.get("message_status") == "held_for_quality_assessment" else "enviada"
                c.execute("UPDATE eventos SET wamid=?, situacao=? WHERE envio_ref=? AND wamid=?",
                          (wamid, status, ref, ref))
            return self._envio_existente(c, ref, telefone) or {}

    @staticmethod
    def _envio_existente(c, ref, telefone):
        linha = c.execute("SELECT de,situacao FROM eventos WHERE envio_ref=?", (ref,)).fetchone()
        if linha:
            if linha["de"] != telefone:
                raise ValueError("Identificador já usado em outra conversa.")
            return {"status": linha["situacao"]}

    @contextmanager
    def midia(self, id_, telefone, mensagem):
        r, cred = self.credenciais(id_)
        with self.db() as c:
            m = c.execute("SELECT midia, midia_id, arquivo FROM eventos WHERE numero_id=? AND phone_id=? "
                          "AND de=? AND id=? AND tipo='mensagem'", (id_, r["phone_id"], telefone, mensagem)).fetchone()
        if not m or m["midia"] not in MIDIAS or not m["midia_id"]:
            raise FileNotFoundError("Mídia não encontrada.")
        token = cred["token"]
        meta = self.pedir(graph_url(m["midia_id"], phone_number_id=r["phone_id"]), token)
        url = str(meta.get("url") or "")
        u = urlparse(url)
        if u.scheme != "https" or u.netloc not in {"lookaside.fbsbx.com", "lookaside.facebook.com", "graph.facebook.com"}:
            raise ErroMeta("A Meta não forneceu um endereço de mídia válido.")
        mb, tipos = MIDIAS[m["midia"]]
        limite = mb * 1024 * 1024
        tamanho = int(meta.get("file_size") or limite)
        if not 0 < tamanho <= limite:
            raise ErroMeta("O arquivo ultrapassa o tamanho aceito para este tipo de mídia.")
        with disco_conta.reservar(tamanho, download=True), TemporaryDirectory(prefix="mark-midia-") as pasta:
            caminho = Path(pasta) / "midia"
            try:
                req = Request(url, headers={"Authorization": "Bearer " + token})
                with urlopen(req, timeout=20) as download, caminho.open("wb") as f:
                    tipo = download.headers.get_content_type()
                    if m["midia"] != "document" and tipo not in tipos:
                        raise ErroMeta("Este formato de mídia não está disponível para reprodução.")
                    if m["midia"] == "document":
                        tipo = "application/octet-stream"
                    total = 0
                    for bloco in iter(lambda: download.read(256 * 1024), b""):
                        total += len(bloco)
                        if total > tamanho:
                            raise ErroMeta("O arquivo ultrapassa o tamanho aceito para este tipo de mídia.")
                        f.write(bloco)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                raise ErroMeta("Não foi possível baixar a mídia da Meta. Ela pode ter expirado.") from None
            yield caminho, m["midia"], m["arquivo"], tipo

    # ---- webhook
    def verificar(self, id_, params):
        """GET da Meta ao salvar o webhook. (código HTTP, corpo)."""
        try:
            r = self._linha(id_)
        except FileNotFoundError:
            with self.db() as c:
                r = c.execute("SELECT verificacao FROM avisos_waba WHERE id=?", (id_,)).fetchone()
            if not r:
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
        from cryptography.fernet import InvalidToken

        agora = int(agora or time.time())
        aviso = None
        try:
            r, cred = self.credenciais(id_)
            segredo = cred["app_secret"].encode()
        except FileNotFoundError:
            with self.db() as c:
                aviso = c.execute("SELECT * FROM avisos_waba WHERE id=?", (id_,)).fetchone()
            if not aviso:
                return 404, "não encontrado"
            try:
                segredo = self.cripto().decrypt(aviso["segredo"])
            except InvalidToken:
                return 404, "não encontrado"
        except ErroMeta:
            return 404, "não encontrado"
        esperado = "sha256=" + hmac.new(segredo, corpo, hashlib.sha256).hexdigest()
        if not assinatura or not hmac.compare_digest(esperado.encode(), str(assinatura).strip().encode()):
            return 401, "assinatura inválida"
        try:
            d = json.loads(corpo or b"{}")
        except ValueError:
            return 400, "envie JSON"
        if not isinstance(d, dict):
            return 400, "envie um objeto JSON"
        if not aviso:
            return self._registrar_eventos(r, d, agora)
        with self.db() as c:
            destinos = c.execute("SELECT id FROM numeros WHERE waba_id=?", (aviso["waba_id"],)).fetchall()
        for destino in destinos:
            try:
                r, cred = self.credenciais(destino["id"])
            except (FileNotFoundError, ErroMeta):
                continue
            if r["waba_id"] == aviso["waba_id"] and hmac.compare_digest(segredo, cred["app_secret"].encode()):
                self._registrar_eventos(r, d, agora, waba=aviso["waba_id"])
        return 200, "ok"

    def _registrar_eventos(self, r, d, agora, waba=""):
        id_ = r["id"]
        linhas, anuncios = [], {}
        referencias = {}
        def data_evento(item):
            ts = str(item.get("timestamp") or "")
            return min(agora, int(ts)) if re.fullmatch(r"[0-9]{1,12}", ts) else agora

        for ent in d.get("entry") or []:
            if not isinstance(ent, dict) or (waba and str(ent.get("id") or "") != waba):
                continue
            for ch in (ent or {}).get("changes") or []:
                v = (ch or {}).get("value") or {}
                if (ch or {}).get("field") != "messages" or not isinstance(v, dict):
                    continue
                pid = str((v.get("metadata") or {}).get("phone_number_id") or "")
                if (waba or pid) and pid != r["phone_id"]:
                    continue    # aviso de outro número da mesma conta: não é deste cadastro
                nomes = {str(x.get("wa_id")): str((x.get("profile") or {}).get("name") or "")[:80]
                         for x in v.get("contacts") or [] if isinstance(x, dict)}
                for m in v.get("messages") or []:
                    if not isinstance(m, dict):
                        continue
                    de = re.sub(r"\D", "", str(m.get("from") or ""))[:20]
                    wamid = str(m.get("id") or "")[:200]
                    if not TELEFONE.fullmatch(de) or not wamid:
                        continue
                    ref = m.get("referral") if isinstance(m.get("referral"), dict) else {}
                    clid = str(ref.get("ctwa_clid") or "").strip()
                    headline = str(ref.get("headline") or "").strip()[:200]   # título do anúncio
                    if de and re.fullmatch(r"[A-Za-z0-9_\-.=+/]{8,512}", clid):
                        anuncios[de] = (clid, headline)   # veio de anúncio de clique para o WhatsApp
                    tipo = str(m.get("type") or "")
                    anexo = m.get(tipo) if tipo in MIDIAS else None
                    mid = str(anexo.get("id") or "") if isinstance(anexo, dict) else ""
                    arquivo = _resumo_mensagem(m)
                    nome_arq = ""
                    if NUM_META.fullmatch(mid):
                        arquivo = str(anexo.get("caption") or "")[:4096]
                        nome_arq = re.sub(r"[/\\\x00-\x1f\x7f]", "_", str(anexo.get("filename") or ""))[:180]
                    else:
                        mid = ""
                    linhas.append(("mensagem", de, nomes.get(de, ""), arquivo, wamid, TIPOS.get(tipo, tipo[:30]),
                                   data_evento(m), tipo if mid else "", mid, nome_arq))
                for s in v.get("statuses") or []:
                    if not isinstance(s, dict):
                        continue
                    erros = " ".join(_explicar(json.dumps({"error": e}), 400) for e in (s.get("errors") or [])[:3]
                                     if isinstance(e, dict))
                    de = re.sub(r"\D", "", str(s.get("recipient_id") or ""))[:20]
                    wamid = str(s.get("id") or "")[:200]
                    sit = STATUS.get(str(s.get("status") or ""), str(s.get("status") or "")[:20])
                    linhas.append(("status", de, "", erros, wamid, sit, data_evento(s), "", "", ""))
                    ref = s.get("biz_opaque_callback_data")
                    if pid == r["phone_id"] and isinstance(ref, str) and re.fullmatch(r"mark:[a-f0-9]{32}", ref):
                        referencias[(de, wamid, sit)] = ref
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM numeros WHERE id=? AND phone_id=? AND waba_id=?",
                             (id_, r["phone_id"], r["waba_id"])).fetchone():
                return 404, "não encontrado"
            for tipo, de, nome, texto, wamid, sit, quando, midia, mid, arquivo in linhas[:500]:
                c.execute("INSERT INTO eventos(numero_id, phone_id, tipo, de, nome, texto, wamid, situacao, quando, "
                          "recebido, midia, midia_id, arquivo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
                          "ON CONFLICT(numero_id, wamid, tipo, situacao) DO UPDATE SET texto=excluded.texto, "
                          "midia=excluded.midia, midia_id=excluded.midia_id, arquivo=excluded.arquivo "
                          "WHERE eventos.midia_id='' AND excluded.midia_id!='' AND eventos.phone_id=excluded.phone_id",
                          (id_, r["phone_id"], tipo, de, nome, texto, wamid, sit, quando, agora, midia, mid, arquivo))
                ref = referencias.get((de, wamid, sit)) if tipo == "status" else None
                if ref and wamid and wamid != ref and sit in STATUS.values():
                    c.execute("""UPDATE eventos SET wamid=?, situacao=? WHERE envio_ref=? AND wamid=?
                                 AND numero_id=? AND phone_id=? AND de=?""", (wamid, sit, ref, ref, id_, r["phone_id"], de))
            for de, (clid, headline) in list(anuncios.items())[:200]:
                c.execute("INSERT INTO anuncios(numero_id, telefone, ctwa_clid, quando, campanha) VALUES(?,?,?,?,?) ON CONFLICT"
                          "(numero_id, telefone) DO UPDATE SET ctwa_clid=excluded.ctwa_clid, quando=excluded.quando, campanha=excluded.campanha",
                          (id_, de, clid, agora, headline))
            if linhas:
                c.execute("UPDATE numeros SET ultimo_evento=? WHERE id=?", (agora, id_))
        if anuncios and self.ao_chegar_anuncio:
            for de, (clid, headline) in list(anuncios.items())[:200]:
                try:
                    self.ao_chegar_anuncio(de, {"ctwa_clid": clid, "campanha": headline, "quando": agora})
                except Exception:
                    pass   # o aviso da Meta foi registrado; a origem no CRM é complementar
        return 200, "ok"


def instalar(Handler, g):
    base = Oficial(g["AQUI"], admitir_numero=lambda: g["_quota_numero"](None))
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
        if isinstance(e, disco_conta.Recusa):
            cod = e.code
        elif isinstance(e, FileNotFoundError):
            cod = 404
        elif isinstance(e, JanelaEncerrada):
            cod = 409
        elif isinstance(e, ErroMeta):
            cod = 502
        elif isinstance(e, ValueError):
            cod = 400
        else:
            g["registrar"]("oficial_erro", repetir=60, erro=type(e).__name__)
            return req.json({"success": False, "erro": "Erro interno nesta tela. Tente novamente."}, 500, extra=nc)
        return req.json({"success": False, "erro": str(e)}, cod, extra=nc)

    def corpo_json(req, limite):
        req.close_connection = True
        tam = int(req.headers.get("Content-Length") or 0)
        if not 0 < tam <= limite:
            raise ValueError("Pedido vazio ou grande demais.")
        try:
            d = json.loads(req.rfile.read(tam))
        except ValueError:
            raise ValueError("Pedido inválido.") from None
        if not isinstance(d, dict):
            raise ValueError("Pedido inválido.")
        return d

    def origem_publica(req):
        return g["_wofi_origem_publica"](req)

    def tratar_conversas(req, u, post):
        if not req.portaria(post) or not g["_pa_autorizado"](req):
            return
        quem = getattr(req, "_ac_quem", None)
        permitidas = g["_cn_permitidas"](quem)
        rota = u.path.rstrip("/")
        q = parse_qs(u.query)
        id_ = (q.get("numero") or [""])[0]
        telefone = (q.get("telefone") or [""])[0]
        try:
            if not post and rota == CONVERSAS:
                return req.json({"conversas": base.conversas(permitidas)}, extra=nc)
            if permitidas is not None and id_ not in permitidas:
                return req.json({"success": False, "erro": "Você não tem acesso a este número de WhatsApp."}, 403, extra=nc)
            if not post and rota == CONVERSAS + "/mensagens":
                antes = int(q["antes"][0]) if "antes" in q else None
                pode_enviar = not quem or g["_acessos_mod"].nivel(quem, "conversas") >= 2
                return req.json({**base.mensagens(id_, telefone, antes=antes), "pode_enviar": pode_enviar}, extra=nc)
            if not post and rota == CONVERSAS + "/modelos":
                return req.json({"modelos": base.modelos(id_)}, extra=nc)
            if not post and rota == CONVERSAS + "/midia":
                mensagem = int((q.get("mensagem") or ["0"])[0])
                with base.midia(id_, telefone, mensagem) as (caminho, midia, arquivo, tipo):
                    return req.servir_arquivo(caminho, midia, arquivo or "Documento", privado=True, tipo_seguro=tipo)
            if post and rota == CONVERSAS + "/enviar":
                retorno = base.enviar(id_, telefone, corpo_json(req, 32768), simular=g.get("DRYRUN", False))
                return req.json({"success": True, **retorno}, extra=nc)
            raise FileNotFoundError("Rota inexistente.")
        except Exception as e:
            return falha(req, e)

    def gancho(req, post):
        req.close_connection = True
        u = urlparse(req.path)
        import modulos
        if not modulos.ativo(g["AQUI"], "oficial"):
            return req.enviar(403, "Canal indisponível.", "text/plain; charset=utf-8")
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
        u = urlparse(self.path)
        p = u.path
        if p.startswith(GANCHO):
            return gancho(self, False)
        if p == CONVERSAS or p.startswith(CONVERSAS + "/"):
            return tratar_conversas(self, u, False)
        if p.rstrip("/") != API:
            return get0(self)
        if not entrar(self, False):
            return
        try:
            return self.json({"success": True, "numeros": base.lista(), "gancho": GANCHO,
                              "origem": origem_publica(self), "versao": os.environ.get("MARK_META_GRAPH_VERSION", "v27.0")}, extra=nc)
        except Exception as e:
            return falha(self, e)

    def do_POST(self):
        u = urlparse(self.path)
        p = u.path
        if p.startswith(GANCHO):
            return gancho(self, True)
        if p == CONVERSAS or p.startswith(CONVERSAS + "/"):
            self.close_connection = True
            return tratar_conversas(self, u, True)
        if p.rstrip("/") != API:
            return post0(self)
        if not entrar(self, True):
            return
        try:
            d = corpo_json(self, 16_000)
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
                escopo = d.get("escopo", "conta")
                if escopo == "conta" and d.get("confirma_conta") is not True:
                    raise ValueError("Confirme a alteração do recebimento da conta inteira.")
                endereco = base.assinar(d.get("id"), origem_publica(self), escopo)
                reg("assinar")
                return self.json({"success": True, "endereco": endereco}, extra=nc)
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
