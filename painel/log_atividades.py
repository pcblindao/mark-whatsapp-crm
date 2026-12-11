"""[log-atividades 10/12] Configurações > Log de atividades: quem fez o quê no painel, e quando.

Como registra:
- Um único gancho no fim da cadeia do Handler (instalado depois de acessos.py): todo POST em /api/... é anotado
  DEPOIS de tratado, com o código da resposta. GET não é anotado (leitura, barulho demais).
- Quem: a pessoa da sessão (acessos.py põe em self._ac_quem), o "Dono do painel", "Integração (token de API)"
  ou "Automação" (envios feitos pelo motor, fora de um pedido do navegador).
- Pedido sem sessão (robôs, sessão vencida) não entra, exceto o login.
- Pedido repassado pelo painel central à instância de outro número (multiconta.py) só é anotado no central.

Privacidade: nunca guarda senha, token, chave, segredo, cabeçalhos, cookies nem o texto das mensagens. Chaves
parecidas com segredo viram "[oculto]", texto livre vira "[N caracteres]", base64/arquivos viram "[dados]",
textos são cortados em 120 caracteres e o detalhe inteiro fica abaixo de 1 KB.

Guarda: log_atividades.db ao lado deste arquivo; 90 dias e no máximo 200 mil linhas.

Rotas (só Gestor e o dono):
  GET /api/log-atividades?pagina=&usuario=&area=&q=&de=&ate=&resultado=
  GET /api/log-atividades/exportar.csv  (mesmos filtros)
"""
import csv
import io
import json
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

API = "/api/log-atividades"
API_CSV = API + "/exportar.csv"
RETENCAO_S = 90 * 86400
LIMITE_LINHAS = 200_000
POR_PAGINA = 50
MAX_CSV = 50_000
MAX_CORPO = 64 * 1024          # corpo maior que isso não é lido para o detalhe (anexos, imagens)
MAX_TXT = 120
MAX_DETALHE = 1000
PODA_A_CADA = 200              # inserções entre uma poda e outra

SENSIVEL = re.compile(r"senha|password|passwd|token|secret|segredo|chave|key|authorization|cookie|pin|otp|cpf|cartao|card",
                      re.I)
TEXTO_LIVRE = re.compile(r"^(texto|text|mensagem|message|msg|corpo|body|conteudo|content|caption|legenda|html|prompt|"
                         r"transcricao|resposta|pergunta|nota|notas|observacao|observacoes|descricao_longa)$", re.I)
PARECE_DADOS = re.compile(r"^data:|^[A-Za-z0-9+/=_\-]{200,}$")
PARECE_SEGREDO = re.compile(r"^(bearer\s+)?[A-Za-z0-9_\-.+/=]{40,}$", re.I)

# rotas que não são "ação" (marcar como lida, presença, rascunho salvo sozinho...) e as do próprio log
RUIDO = {"/api/presenca", "/api/presence", "/api/lida", "/api/read", "/api/visto", "/api/seg-visto", "/api/csp-violacao",
         "/api/stream", "/api/live", "/api/subscribe", "/api/vivo", "/api/rascunhos", "/api/rascunho-chat",
         "/api/convites/previa", "/api/link-previa", "/api/miniatura", "/api/ia/transcrever-audio", "/api/historico-sync", "/api/history",
         "/api/download-documento-status", "/api/pair/status", "/api/sessao",
         "/api/ia/resumo-geral", "/api/ia/uso"}  # resumo do Início roda sozinho a cada poucos minutos
ACOES_LEITURA = {"list", "get", "report", "photo_get", "fiscal_list", "fiscal_file_get", "product_history", "status",
                 "listar", "ver", "buscar", "consultar", "preparar", "previa"}
ROTAS_LOGIN = {"/api/login", "/api/gestao/login", "/api/password-reset/request", "/api/password-reset/confirm"}

AREAS = {"conversas": "Conversas", "contatos": "Contatos", "crm": "CRM", "automacoes": "Automações",
         "campanhas": "Marketing", "agenda": "Agenda", "ia": "IA", "estoque": "Produtos e serviços",
         "financeiro": "Financeiro", "integracoes": "Integrações", "canais": "Canais",
         "configuracoes": "Configurações", "acessos": "Acessos", "acesso": "Acesso e segurança",
         "sistema": "Sistema", "outros": "Outros"}

# prefixo -> (área, rótulo). O prefixo mais longo vence.
_ROTAS = [
    ("/api/login", "acesso", "Entrou no painel"),
    ("/api/sair-todos", "acesso", "Desconectou todos os aparelhos"),
    ("/api/sair", "acesso", "Saiu do painel"),
    ("/api/gestao/login", "acesso", "Entrou na Gestão"),
    ("/api/gestao/logout", "acesso", "Saiu da Gestão"),
    ("/api/password-reset", "acesso", "Alterou a recuperação de senha"),
    ("/api/password-reset/request", "acesso", "Pediu recuperação de senha"),
    ("/api/password-reset/confirm", "acesso", "Redefiniu a senha pelo e-mail"),
    ("/api/nova-senha", "acesso", "Trocou a senha do painel"),
    ("/api/acesso", "acesso", "Alterou o acesso pela rede"),
    ("/api/acessos/minha-senha", "acessos", "Trocou a própria senha"),
    ("/api/acessos", "acessos", "Alterou acessos e funções"),
    ("/api/enviar", "conversas", "Enviou mensagem"),
    ("/api/send", "conversas", "Enviou mensagem"),
    ("/api/convites/participar", "conversas", "Respondeu a convite do WhatsApp"),
    ("/api/encaminhar", "conversas", "Encaminhou mensagem"),
    ("/api/forward", "conversas", "Encaminhou mensagem"),
    ("/api/reagir", "conversas", "Reagiu a uma mensagem"),
    ("/api/react", "conversas", "Reagiu a uma mensagem"),
    ("/api/apagar-tudo", "conversas", "Apagou todas as mensagens"),
    ("/api/apagar", "conversas", "Apagou mensagem"),
    ("/api/revoke", "conversas", "Apagou mensagem"),
    ("/api/editar", "conversas", "Editou mensagem"),
    ("/api/edit", "conversas", "Editou mensagem"),
    ("/api/reenviar-audio", "conversas", "Reenviou áudio"),
    ("/api/upload", "conversas", "Enviou arquivo"),
    ("/api/figurinhas", "conversas", "Alterou figurinhas"),
    ("/api/rapidas", "conversas", "Alterou respostas rápidas"),
    ("/api/agendar-cancelar", "conversas", "Cancelou mensagem agendada"),
    ("/api/agendar", "conversas", "Agendou mensagem"),
    ("/api/lembrete", "conversas", "Criou lembrete"),
    ("/api/followup", "conversas", "Alterou retorno da conversa"),
    ("/api/resolver", "conversas", "Marcou conversa como resolvida"),
    ("/api/favoritar", "conversas", "Favoritou mensagem"),
    ("/api/silenciar", "conversas", "Silenciou conversa"),
    ("/api/etiquetas/gerenciar", "conversas", "Gerenciou etiquetas"),
    ("/api/etiquetas", "conversas", "Alterou etiquetas da conversa"),
    ("/api/organizar", "conversas", "Organizou conversas"),
    ("/api/exportar", "conversas", "Exportou conversas"),
    ("/api/meta-eventos", "conversas", "Enviou evento para a Meta"),
    ("/api/social", "conversas", "Ação em redes sociais"),
    ("/api/contatos", "contatos", "Salvou contato"),
    ("/api/ficha", "contatos", "Alterou ficha do contato"),
    ("/api/crm/arquivos", "crm", "Alterou arquivos do CRM"),
    ("/api/crm", "crm", "Alterou o CRM"),
    ("/api/orcamento-auto", "crm", "Alterou orçamento automático"),
    ("/api/mapas-mentais", "crm", "Alterou mapa mental"),
    ("/api/automacoes", "automacoes", "Alterou automações"),
    ("/api/cadencias", "automacoes", "Alterou cadências"),
    ("/api/campanhas", "campanhas", "Alterou campanhas"),
    ("/api/marketing", "campanhas", "Alterou o marketing"),
    ("/api/marketing/oauth", "integracoes", "Alterou conexão de anúncios"),
    ("/api/agendamento", "agenda", "Alterou a agenda"),
    ("/api/ia", "ia", "Usou a IA"),
    ("/api/ia/salvar", "integracoes", "Alterou a IA do painel"),
    ("/api/ia/escolha", "integracoes", "Alterou a IA do painel"),
    ("/api/ia/testar", "integracoes", "Testou a IA do painel"),
    ("/api/ia/conta", "integracoes", "Alterou a conta de IA"),
    ("/api/ia/conta-claude", "integracoes", "Alterou a conta de IA"),
    ("/api/conhecimento", "ia", "Alterou a base de conhecimento"),
    ("/api/autonomia", "ia", "Alterou a autonomia da IA"),
    ("/api/agentes", "ia", "Alterou agentes"),
    ("/api/gestao/estoque", "estoque", "Alterou produtos e serviços"),
    ("/api/gestao/financeiro", "financeiro", "Alterou o financeiro"),
    ("/api/gestao/ia", "financeiro", "Consultou a Gestão com IA"),
    ("/api/gestao/assistente", "financeiro", "Usou o assistente da Gestão"),
    ("/api/gestao/usuarios", "acessos", "Alterou usuários da Gestão"),
    ("/api/gestao", "financeiro", "Ação na Gestão da empresa"),
    ("/api/integrations", "integracoes", "Alterou integrações (API e webhooks)"),
    ("/api/canais", "canais", "Alterou canais"),
    ("/api/pareamento", "canais", "Alterou a conexão do WhatsApp"),
    ("/api/pair", "canais", "Alterou a conexão do WhatsApp"),
    ("/api/qr", "canais", "Alterou a conexão do WhatsApp"),
    ("/api/reconnect", "canais", "Reconectou o WhatsApp"),
    ("/api/ponte/retomar", "canais", "Retomou a conexão do WhatsApp"),
    ("/api/config-painel", "configuracoes", "Alterou configurações"),
    ("/api/recursos", "configuracoes", "Alterou recursos do painel"),
    ("/api/perfil", "configuracoes", "Alterou o perfil"),
    ("/api/backup", "sistema", "Ação no backup"),
    ("/api/saude", "sistema", "Ação na saúde do sistema"),
    ("/api/saude-sistema", "sistema", "Ação na saúde do sistema"),
]
_ROTAS.sort(key=lambda x: -len(x[0]))

ENTIDADES_CRM = {"oportunidades": "oportunidade", "clientes": "cliente", "propostas": "proposta", "tarefas": "tarefa",
                 "produtos": "produto", "atividades": "atividade", "contatos": "contato", "funis": "funil"}
VERBOS = {"criar": "criar", "create": "criar", "novo": "criar", "update": "alterar", "atualizar": "alterar",
          "editar": "alterar", "salvar": "salvar", "delete": "apagar", "apagar": "apagar", "remover": "apagar",
          "excluir": "apagar", "move": "mover", "mover": "mover", "settle": "baixar", "cancel": "cancelar",
          "cancelar": "cancelar", "transfer": "transferir", "adjust": "ajustar", "import": "importar",
          "entry": "lançar", "ligar": "ligar", "desligar": "desligar", "arquivar": "arquivar", "restaurar": "restaurar"}

_tl = threading.local()
_REPASSE = object()


def rotulo_area(area):
    return AREAS.get(area, area or "Outros")


def classificar(rota, corpo=None):
    """(área, rótulo em português) da rota; rota desconhecida -> ("outros", "Ação em /api/xyz")."""
    rota = rota.rstrip("/") or "/"
    area, rot = "outros", "Ação em " + rota[:80]
    for pref, a, r in _ROTAS:
        if rota == pref or rota.startswith(pref + "/"):
            area, rot = a, r
            break
    d = corpo if isinstance(corpo, dict) else {}
    acao = str(d.get("acao") or d.get("action") or "").strip()[:40]
    if rota == "/api/crm":
        ent = ENTIDADES_CRM.get(str(d.get("entidade") or ""), str(d.get("entidade") or "registro")[:30])
        if acao == "configurar":
            return area, "Alterou configurações do CRM"
        if acao == "criar_oportunidade_conversa":
            return area, "Criou oportunidade a partir da conversa"
        if acao == "arquivar":
            return area, "Arquivou %s no CRM" % ent
        if acao == "restaurar":
            return area, "Restaurou %s no CRM" % ent
        if acao in ("", "salvar", "salvar_oportunidade_com_contato"):
            if ent == "oportunidade" and d.get("etapa") and d.get("id") and len(d) <= 6:
                return area, "Moveu oportunidade no CRM"
            return area, ("Alterou %s no CRM" if d.get("id") else "Criou %s no CRM") % ent
    if acao and re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", acao):
        verbo = VERBOS.get(acao.lower())
        rot += " (" + (verbo or acao.replace("_", " ")) + ")"
    return area, rot


def eh_leitura(corpo):
    d = corpo if isinstance(corpo, dict) else {}
    acao = str(d.get("acao") or d.get("action") or "").lower()
    return acao in ACOES_LEITURA


# ---------------------------------------------------------------- limpeza do detalhe (privacidade)

def _texto(v):
    s = str(v)
    if PARECE_DADOS.match(s):
        return "[dados, %d caracteres]" % len(s)
    if PARECE_SEGREDO.match(s.strip()):
        return "[oculto]"
    return s if len(s) <= MAX_TXT else s[:MAX_TXT - 1] + "…"


def limpar(v, prof=0):
    """Cópia pequena e sem segredos de um valor vindo do corpo do pedido."""
    if isinstance(v, dict):
        out = {}
        for i, (k, x) in enumerate(v.items()):
            if i >= 15:
                out["…"] = "+%d campos" % (len(v) - 15)
                break
            k = str(k)[:40]
            if SENSIVEL.search(k):
                out[k] = "[oculto]"
            elif TEXTO_LIVRE.match(k) and isinstance(x, str):
                out[k] = "[%d caracteres]" % len(x)
            elif prof >= 2 and isinstance(x, (dict, list)):
                out[k] = "[%d itens]" % len(x)
            else:
                out[k] = limpar(x, prof + 1)
        return out
    if isinstance(v, (list, tuple)):
        if prof >= 2:
            return "[%d itens]" % len(v)
        out = [limpar(x, prof + 1) for x in list(v)[:5]]
        if len(v) > 5:
            out.append("+%d itens" % (len(v) - 5))
        return out
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, (bytes, bytearray)):
        return "[dados, %d bytes]" % len(v)
    return _texto(v)


def detalhe_json(d):
    """JSON do detalhe com no máximo MAX_DETALHE bytes."""
    if not d:
        return ""
    s = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if len(s.encode("utf-8")) <= MAX_DETALHE:
        return s
    if isinstance(d, dict):     # grande demais: só os nomes dos campos
        s = json.dumps({"campos": [str(k)[:40] for k in list(d)[:30]]}, ensure_ascii=False, separators=(",", ":"))
        if len(s.encode("utf-8")) <= MAX_DETALHE:
            return s
    return json.dumps({"resumo": "detalhe grande demais"}, ensure_ascii=False)


def alvo_de(corpo, query=None):
    """Nome, conversa ou id do registro tocado, quando vem no pedido."""
    for fonte in (corpo if isinstance(corpo, dict) else {}, query or {}):
        for k in ("nome", "titulo", "title", "name", "jid", "chat", "chat_jid", "para", "to", "id"):
            v = fonte.get(k)
            if isinstance(v, list):
                v = v[0] if v else ""
            if isinstance(v, (str, int)) and str(v).strip() and not SENSIVEL.search(k):
                return _texto(str(v).strip())[:80]
    return ""


def mascarar_email(e):
    e = str(e or "").strip()
    if "@" not in e:
        return e[:40]
    u, _, dom = e.partition("@")
    return (u[:2] + "***@" + dom)[:60]


# ---------------------------------------------------------------- armazenamento

class Registro:
    def __init__(self, pasta):
        self.arquivo = Path(pasta) / "log_atividades.db"
        self._n = 0
        self._trava = threading.Lock()
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL,
              usuario TEXT NOT NULL DEFAULT '', conta TEXT NOT NULL DEFAULT '', metodo TEXT NOT NULL DEFAULT '',
              rota TEXT NOT NULL DEFAULT '', acao TEXT NOT NULL DEFAULT '', area TEXT NOT NULL DEFAULT '',
              alvo TEXT NOT NULL DEFAULT '', detalhe TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '',
              resultado TEXT NOT NULL DEFAULT 'ok', status INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS log_ts ON log(ts);
            CREATE INDEX IF NOT EXISTS log_usuario ON log(usuario, id);
            CREATE INDEX IF NOT EXISTS log_area ON log(area, id);""")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(str(self.arquivo), timeout=10)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def inserir(self, usuario, acao, area="outros", rota="", metodo="POST", conta="", alvo="", detalhe=None, ip="",
                resultado="ok", status=200, ts=None):
        linha = (int(ts or time.time()), str(usuario or "")[:80], str(conta or "")[:40], str(metodo or "")[:8],
                 str(rota or "")[:160], str(acao or "")[:120], str(area or "outros")[:30], str(alvo or "")[:80],
                 detalhe_json(detalhe) if not isinstance(detalhe, str) else detalhe[:MAX_DETALHE],
                 str(ip or "").replace("::ffff:", "")[:45], "erro" if resultado == "erro" else "ok", int(status or 0))
        with self._trava:
            self._n += 1
            podar = self._n % PODA_A_CADA == 1
        with self.db() as c:
            c.execute("INSERT INTO log(ts, usuario, conta, metodo, rota, acao, area, alvo, detalhe, ip, resultado, status) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", linha)
        if podar:
            self.podar()

    def podar(self, agora=None):
        with self.db() as c:
            c.execute("DELETE FROM log WHERE ts < ?", (int((agora or time.time()) - RETENCAO_S),))
            c.execute("DELETE FROM log WHERE id <= (SELECT id FROM log ORDER BY id DESC LIMIT 1 OFFSET ?)",
                      (LIMITE_LINHAS,))

    @staticmethod
    def _onde(f):
        w, a = [], []
        if f.get("usuario"):
            w.append("usuario = ?"); a.append(f["usuario"])
        if f.get("area"):
            w.append("area = ?"); a.append(f["area"])
        if f.get("resultado") in ("ok", "erro"):
            w.append("resultado = ?"); a.append(f["resultado"])
        if f.get("de"):
            w.append("ts >= ?"); a.append(int(f["de"]))
        if f.get("ate"):
            w.append("ts <= ?"); a.append(int(f["ate"]))
        if f.get("q"):
            termo = "%" + re.sub(r"([\\%_])", r"\\\1", f["q"]) + "%"
            w.append("(acao LIKE ? ESCAPE '\\' OR alvo LIKE ? ESCAPE '\\' OR usuario LIKE ? ESCAPE '\\' "
                     "OR rota LIKE ? ESCAPE '\\' OR detalhe LIKE ? ESCAPE '\\')")
            a += [termo] * 5
        return (" WHERE " + " AND ".join(w)) if w else "", a

    def consultar(self, filtros, pagina=1, por_pagina=POR_PAGINA):
        onde, args = self._onde(filtros)
        pagina = max(1, int(pagina or 1))
        with self.db() as c:
            total = c.execute("SELECT COUNT(*) FROM log" + onde, args).fetchone()[0]
            linhas = c.execute("SELECT * FROM log" + onde + " ORDER BY id DESC LIMIT ? OFFSET ?",
                               args + [por_pagina, (pagina - 1) * por_pagina]).fetchall()
            usuarios = [r[0] for r in c.execute("SELECT DISTINCT usuario FROM log WHERE usuario != '' "
                                                "ORDER BY usuario COLLATE NOCASE LIMIT 300")]
            areas = [r[0] for r in c.execute("SELECT DISTINCT area FROM log ORDER BY area")]
        return {"total": total, "pagina": pagina, "por_pagina": por_pagina,
                "tem_mais": pagina * por_pagina < total, "itens": [self._item(r) for r in linhas],
                "usuarios": usuarios, "areas": [{"id": a, "nome": rotulo_area(a)} for a in areas]}

    @staticmethod
    def _item(r):
        try:
            det = json.loads(r["detalhe"]) if r["detalhe"] else None
        except ValueError:
            det = None
        return {"id": r["id"], "ts": r["ts"], "usuario": r["usuario"], "conta": r["conta"], "metodo": r["metodo"],
                "rota": r["rota"], "acao": r["acao"], "area": r["area"], "area_nome": rotulo_area(r["area"]),
                "alvo": r["alvo"], "detalhe": det, "ip": r["ip"], "resultado": r["resultado"], "status": r["status"]}

    def csv(self, filtros):
        onde, args = self._onde(filtros)
        saida = io.StringIO()
        w = csv.writer(saida, delimiter=";", lineterminator="\r\n")
        w.writerow(["Quando", "Quem", "O que", "Área", "Alvo", "Número", "Método", "Rota", "Resultado", "Código",
                    "IP", "Detalhe"])
        seguro = lambda v: ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
        with self.db() as c:
            for r in c.execute("SELECT * FROM log" + onde + " ORDER BY id DESC LIMIT ?", args + [MAX_CSV]):
                w.writerow([seguro(x) for x in (
                    datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M:%S"), r["usuario"], r["acao"],
                    rotulo_area(r["area"]), r["alvo"], r["conta"], r["metodo"], r["rota"],
                    "erro" if r["resultado"] == "erro" else "ok", r["status"], r["ip"], r["detalhe"])])
        return "﻿" + saida.getvalue()


def _data(v, fim=False):
    v = str(v or "").strip()
    if not v:
        return None
    if v.isdigit():
        return int(v)
    try:
        d = datetime.strptime(v[:10], "%Y-%m-%d")
    except ValueError:
        raise ValueError("Data inválida (use AAAA-MM-DD).")
    t = int(time.mktime(d.timetuple()))
    return t + 86399 if fim else t


def filtros_da_url(path):
    q = parse_qs(urlsplit(path).query, max_num_fields=20)
    v = lambda k: (q.get(k) or [""])[0].strip()
    res = v("resultado").lower()
    return {"usuario": v("usuario")[:80], "area": v("area")[:30], "q": v("q")[:80],
            "de": _data(v("de")), "ate": _data(v("ate"), fim=True),
            "resultado": res if res in ("ok", "erro") else ""}, v("pagina")


# ---------------------------------------------------------------- corpo lido e devolvido ao handler

class _Reposto:
    """rfile que entrega primeiro o corpo já lido (para o detalhe) e depois segue no original."""

    def __init__(self, dados, original):
        self._b, self._o = io.BytesIO(dados), original

    def read(self, n=-1):
        if n is None or n < 0:
            return self._b.read()
        d = self._b.read(n)
        return d if d else self._o.read(n)

    def readline(self, *a):
        if self._b.tell() < len(self._b.getbuffer()):
            return self._b.readline(*a)
        return self._o.readline(*a)

    def __getattr__(self, nome):
        return getattr(self._o, nome)


def _ler_corpo(req):
    try:
        n = int(req.headers.get("Content-Length") or 0)
    except ValueError:
        return None
    tipo = (req.headers.get("Content-Type") or "").lower()
    if n <= 0:
        return None
    if n > MAX_CORPO or any(x in tipo for x in ("multipart", "octet-stream", "audio/", "image/", "video/", "pdf")):
        return {"_arquivo": "[dados, %d bytes]" % n}
    bruto = req.rfile.read(n)
    req._la_rfile0 = req.rfile
    req.rfile = _Reposto(bruto, req.rfile)
    try:
        d = json.loads(bruto.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        try:
            d = {k: v[0] for k, v in parse_qs(bruto.decode("utf-8", "replace"), max_num_fields=30).items()}
        except ValueError:
            d = None
    return d if isinstance(d, dict) else ({"_lista": "[%d itens]" % len(d)} if isinstance(d, list) else None)


# ---------------------------------------------------------------- instalação no servidor

def _eh_loopback(ip):
    ip = str(ip or "")
    return ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "localhost") or ip.startswith("127.")


def instalar(Handler, g, pasta=None):
    reg = Registro(pasta or g["AQUI"])
    g["_log_atividades"] = reg
    get0, post0 = Handler.do_GET, Handler.do_POST
    sr0, json0 = Handler.send_response, Handler.json
    nc = {"Cache-Control": "no-store, private"}
    acessos = g.get("_acessos_mod")

    def send_response(self, code, message=None):
        if getattr(self, "_la_ativo", False):
            self._la_status = code
        return sr0(self, code, message)

    def json_(self, obj, *a, **kw):
        if getattr(self, "_la_ativo", False) and isinstance(obj, dict) and obj.get("success") is False:
            self._la_erro = str(obj.get("erro") or obj.get("message") or "falhou")[:MAX_TXT]
        return json0(self, obj, *a, **kw)

    Handler.send_response, Handler.json = send_response, json_

    def conta_de(req):
        h = (req.headers.get("X-WhatsApp-Account-ID") or "").strip()
        q = (parse_qs(urlsplit(req.path).query).get("account_id") or [""])[0].strip()
        return (h or q or g.get("CONTA_ID") or "")[:40]

    def usuario_de(req, rota, corpo, ok):
        quem = getattr(req, "_ac_quem", None)
        if quem and quem.get("tipo") in ("dono", "pessoa"):
            return str(quem.get("nome") or "Dono do painel")
        if rota in ROTAS_LOGIN:
            d = corpo if isinstance(corpo, dict) else {}
            email = str(d.get("email") or d.get("username") or d.get("usuario") or "").strip()
            if email and acessos is not None and "@" in email:
                try:
                    p = acessos.pessoa_por_email(email)
                    if p:
                        return str(p.get("nome") or mascarar_email(email))
                except Exception:
                    pass
            if not email:
                return "Dono do painel"
            return email[:60] if ok and "@" not in email else mascarar_email(email)
        if (req.headers.get("Authorization") or "").lower().startswith("bearer "):
            return "Integração (token de API)" if ok else ""
        return ""

    def anotar(req, rota, corpo):
        status = int(getattr(req, "_la_status", None) or 500)
        erro = getattr(req, "_la_erro", "")
        ok = status < 400 and not erro
        usuario = usuario_de(req, rota, corpo, ok)
        if not usuario:
            return     # sem sessão (robôs, sessão vencida): não é ação feita no painel
        if rota == "/api/convites/participar":
            # O código concede acesso ao grupo ou canal e não deve ir para o histórico.
            tipo = corpo.get("tipo") if isinstance(corpo, dict) else ""
            corpo = {"tipo": tipo} if tipo in ("grupo", "canal") else {}
        if eh_leitura(corpo):
            return
        query = parse_qs(urlsplit(req.path).query, max_num_fields=20)
        area, acao = classificar(rota, corpo)
        if rota in ROTAS_LOGIN:
            det = {}
            if rota == "/api/login" and not ok:
                acao = "Tentou entrar (não conseguiu)"
        else:
            det = limpar(corpo) if isinstance(corpo, dict) else {}
            seguros = {k: v[0] for k, v in query.items() if k != "account_id" and not SENSIVEL.search(k)}
            if seguros and rota != "/api/convites/participar":
                det["_url"] = limpar(seguros)
        if erro:
            det["_erro"] = _texto(erro)
        reg.inserir(usuario, acao, area, rota, req.command or "POST", conta_de(req),
                    "" if rota in ROTAS_LOGIN else alvo_de(corpo, query), det, req.client_address[0],
                    "ok" if ok else "erro", status)

    def do_POST(self):
        rota = urlsplit(self.path).path.rstrip("/") or "/"
        repasse = self.headers.get("X-Painel-Repasse") == "1" and _eh_loopback(self.client_address[0])
        if repasse:     # o painel central já anotou; envio feito aqui é de uma pessoa, não da automação
            _tl.req = _REPASSE
            try:
                return post0(self)
            finally:
                _tl.req = None
        if not rota.startswith("/api/") or rota in RUIDO or rota == API or rota.startswith(API + "/"):
            return post0(self)
        self._la_ativo, self._la_status, self._la_erro, self._ac_quem = True, None, "", None
        corpo = None
        try:
            if rota not in ("/api/seguranca/mfa", "/api/saas/seguranca", "/api/gestao/mfa"):
                corpo = _ler_corpo(self)
                if rota == "/api/login" and corpo:
                    corpo = {"email": corpo.get("email")}
                if rota == "/api/gestao/login" and corpo:
                    corpo = {"username": corpo.get("username")}
        except (OSError, ValueError):
            pass
        _tl.req = self
        try:
            return post0(self)
        finally:
            _tl.req = None
            self._la_ativo = False
            if getattr(self, "_la_rfile0", None) is not None:
                self.rfile, self._la_rfile0 = self._la_rfile0, None
            try:
                anotar(self, rota, corpo)
            except Exception as e:     # o log nunca derruba o pedido
                print("[log-atividades] erro ao anotar:", type(e).__name__, flush=True)

    def pode_ver(req):
        quem = getattr(req, "_ac_quem", None)
        if quem is None:
            return not getattr(req, "remoto", True)
        return quem.get("tipo") == "dono" or bool(quem.get("gestor"))

    def do_GET(self):
        rota = urlsplit(self.path).path.rstrip("/")
        if rota not in (API, API_CSV):
            return get0(self)
        self._ac_quem = None
        if not self.portaria(False):
            return
        aut = g.get("_pa_autorizado")
        if aut is not None and not aut(self):
            return
        if not pode_ver(self):
            return self.json({"success": False, "sem_permissao": True,
                              "erro": "Só o gestor do painel pode ver o log de atividades."}, 403, extra=nc)
        try:
            filtros, pagina = filtros_da_url(self.path)
            if rota == API_CSV:
                nome = "log-atividades-%s.csv" % datetime.now().strftime("%Y%m%d-%H%M")
                return self.enviar(200, reg.csv(filtros), "text/csv; charset=utf-8",
                                   dict(nc, **{"Content-Disposition": 'attachment; filename="%s"' % nome}))
            pg = int(pagina) if pagina.isdigit() else 1
            r = reg.consultar(filtros, min(pg, 10_000))
            nomes = g.get("PAINEL_ACCOUNT_NAMES") or {}
            r["contas"] = {a: nomes.get(a, "Conta principal" if a == g.get("CONTA_ID") else a)
                           for a in (g.get("ACCOUNT_IDS") or ())}
            r["success"] = True
            return self.json(r, extra=nc)
        except ValueError as e:
            return self.json({"success": False, "erro": str(e)[:200]}, 400, extra=nc)
        except sqlite3.Error:
            return self.json({"success": False, "erro": "Não foi possível ler o log agora. Tente de novo."}, 500,
                             extra=nc)

    Handler.do_GET, Handler.do_POST = do_GET, do_POST

    # envios automáticos (agendador, cadências, campanhas, fluxos): saem de enviar_mensagem fora de um pedido
    env0 = g.get("enviar_mensagem")
    if callable(env0):
        def enviar_mensagem(dados, *a, **kw):
            req = getattr(_tl, "req", None)
            if req is not None and (req is _REPASSE or getattr(req, "_ac_quem", None)
                                    or (req.headers.get("Authorization") or "").lower().startswith("bearer ")):
                return env0(dados, *a, **kw)     # envio de uma pessoa (ou integração): já anotado pelo pedido
            d = dados if isinstance(dados, dict) else {}
            origem = str(getattr(g.get("_cad_origem_tl"), "v", "") or threading.current_thread().name)[:40]
            det = {"origem": origem, "tipo": "arquivo" if d.get("path") else "texto"}
            res, st = "ok", 200
            try:
                r = env0(dados, *a, **kw)
                if isinstance(r, dict) and r.get("success") is False:
                    res, st = "erro", 0
                    det["_erro"] = _texto(r.get("erro") or r.get("message") or "falhou")
                return r
            except Exception as e:
                res, st = "erro", int(getattr(e, "code", 0) or 500) if isinstance(getattr(e, "code", 0), int) else 500
                det["_erro"] = _texto(str(e) or type(e).__name__)
                raise
            finally:
                try:
                    reg.inserir("Automação", "Enviou mensagem automática", "automacoes", "(automático)", "AUTO",
                                g.get("CONTA_ID", ""), _texto(d.get("jid") or "")[:80], det, "", res, st)
                except Exception:
                    pass
        g["enviar_mensagem"] = enviar_mensagem
    return reg
