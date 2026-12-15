"""Módulos do painel ligados ou desligados por conta.

Só os contratados vêm ligados por padrão. /api/modulos mostra ou muda a preferência
(só gestor). O estado fica em modulos.json da própria conta. Desligado, a portaria recusa a página
e as rotas do módulo na conta local, e o worker da conta recusa o repasse. Ligar um módulo não
liga disparos, IA nem integrações: só libera o acesso ao módulo.
"""
import http.client
import json
import os
import threading
import time
from urllib.parse import parse_qs, quote, urlparse, urlsplit

IDS = ("crm", "prospeccao", "hotel", "tarefas", "contatos", "agenda", "estoque", "financeiro", "automacoes",
       "campanhas", "relatorios", "agentes", "mapas", "ia")
CANAIS = ("integracao", "oficial", "sociais")
LEGADO = IDS + CANAIS
TODOS = LEGADO + ("mcp",)
ROTA = "/api/modulos"
ARQ = "modulos.json"
LIMITE_POST = 2048
_LOCK = threading.Lock()

WHATS_VENDAS = "5511970530923"
_NOMES = {"campanhas": "Marketing", "relatorios": "Relatórios", "agentes": "Agentes",
          "mapas": "Mapa mental", "prospeccao": "Prospecção", "hotel": "Hotel",
          "estoque": "Produtos e serviços", "financeiro": "Financeiro", "automacoes": "Automações",
          "integracao": "API e webhooks", "sociais": "Canais sociais", "mcp": "MCP"}

PAGINA_BLOQUEADA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Módulo indisponível | Mark CRM</title>
<style>body{color-scheme:light dark;background:Canvas;color:CanvasText;font:16px/1.5 system-ui;
display:grid;min-height:90vh;place-items:center}main{max-width:25em;padding:1.5em}h1{font-size:1.4em}
a{display:block;margin:.6em 0;text-align:center;padding:.75em 1em;border-radius:1em;color:white;
background:#00745f;text-decoration:none}</style><main><h1>Este módulo está bloqueado</h1>
<p>Se já contratou, confira a ativação em Configurações → Módulos.</p>
<a href="__VENDAS__" target="_blank" rel="noopener noreferrer">Contratar pelo WhatsApp</a>
<a href="/" target="_top" style="background:none;color:inherit;text-decoration:underline">Voltar ao painel</a></main></html>"""


def pagina_bloqueada(opcoes):
    nomes = " ou ".join(_NOMES[m] for m in opcoes if m in _NOMES)
    pedido = (f"Olá, quero contratar o módulo {nomes} no Mark CRM." if nomes else
              "Olá, preciso de ajuda para ativar um módulo do Mark CRM.")
    pagina = PAGINA_BLOQUEADA
    if "mcp" in opcoes:
        pedido = "Olá, quero consultar o valor e contratar o módulo MCP no Mark CRM."
        pagina = pagina.replace("Este módulo está bloqueado", "MCP · Módulo pago à parte").replace(
            "Contratar pelo WhatsApp", "Consultar valor pelo WhatsApp")
    return pagina.replace("__VENDAS__", f"https://wa.me/{WHATS_VENDAS}?text={quote(pedido)}")



# (caminho, módulo, aceita subcaminhos). Caminho exato ou, quando marcado, prefixo com "/".
# Conversas, configurações básicas, perfil e sistema ficam livres.
_ROTAS = (
    ("/mcp", "mcp", True), ("/api/mcp", "mcp", True),
    ("/api/integrations", "integracao", True), ("/api/v1", "integracao", True),
    ("/api/canais/oficial", "oficial", True), ("/api/conversas-oficiais", "oficial", True),
    ("/conversas-sociais", "sociais", True), ("/api/social", "sociais", True),
    ("/crm", "crm", True), ("/crm.html", "crm", False), ("/modulos/funil", "crm", False),
    ("/api/crm", "crm", True), ("/api/orcamento-auto", "automacoes", False),
    ("/api/crm/contatos", "contatos", True), ("/api/contatos", "contatos", True), ("/api/ficha", "contatos", True),
    ("/modulos/prospeccao", "prospeccao", False), ("/api/prospeccao", "prospeccao", True),
    ("/modulos/hotel", "hotel", False), ("/api/hotel", "hotel", True),
    ("/modulos/tarefas", "tarefas", False), ("/api/tarefas", "tarefas", True),
    ("/api/agendamento", "agenda", True),
    ("/api/gestao/estoque", "estoque", True), ("/api/gestao/financeiro", "financeiro", True),
    ("/api/automacoes", "automacoes", True), ("/api/cadencias", "automacoes", True),
    ("/api/campanhas", "campanhas", True), ("/marketing", "campanhas", False),
    ("/api/marketing/conteudo", "campanhas", True),
    ("/api/relatorios", "relatorios", True), ("/api/marketing/visao", "relatorios", True),
    ("/agentes", "agentes", False), ("/api/agentes", "agentes", True),
    ("/mapas-mentais", "mapas", True), ("/api/mapas-mentais", "mapas", True),
    ("/api/ia", "ia", True), ("/api/conhecimento", "ia", True), ("/api/autonomia", "ia", True),
    ("/api/gestao/assistente", "ia", True),
)

# Telas e serviços usados por dois produtos vendidos separadamente.
_ANUNCIOS = ("campanhas", "relatorios")
_GESTAO = ("estoque", "financeiro")


def modulos_da_rota(url):
    """Uma das opções precisa estar ativa. Tupla vazia indica rota sem exigência comercial."""
    u = urlsplit(url)
    c = u.path.rstrip("/")
    if c == "/marketing/painel":
        vista = parse_qs(u.query).get("v", ["visao"])[0]
        return _ANUNCIOS if vista in ("clientes", "conexoes") else ("relatorios",)
    modulo = modulo_da_rota(c)
    if modulo:
        return (modulo,)
    if c in ("/api/marketing", "/api/meta-eventos") or c.startswith(("/api/marketing/", "/api/meta-eventos/")):
        return _ANUNCIOS
    if c in ("/gestao", "/api/gestao/ia", "/api/gestao/login", "/api/gestao/eu", "/api/gestao/usuarios"):
        return _GESTAO
    return ()


def modulo_da_rota(caminho):
    """Dono exclusivo do caminho. Para autorização, use modulos_da_rota, que inclui páginas compartilhadas."""
    # Mesmo tratamento de parâmetros de caminho adotado pelo servidor.
    c = urlparse(caminho).path.rstrip("/") or "/"
    melhor = None
    for pref, modulo, sub in _ROTAS:
        if c == pref or (sub and c.startswith(pref + "/")):
            if melhor is None or len(pref) > len(melhor[0]):
                melhor = (pref, modulo)
    return melhor[1] if melhor else None


def _arquivo(aqui):
    return os.path.join(aqui, ARQ)


def _preferencias(aqui):
    """Mapa {módulo: ligado}. Sem arquivo, ou com arquivo ilegível, tudo fica ligado (padrão)."""
    mapa = {m: True for m in IDS}
    mapa["mcp"] = True  # Preferência local. A contratação é conferida em toda leitura.
    try:
        with open(_arquivo(aqui), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError, RecursionError):
        return mapa
    salvos = dados.get("modulos") if isinstance(dados, dict) else None
    if isinstance(salvos, dict):
        for m in TODOS:
            if isinstance(salvos.get(m), bool):
                mapa[m] = salvos[m]
    return mapa


def _mcp_contratado(quota):
    # A matriz não recebe quota. Nunca use nome de exibição, conta local ou
    # duas identidades conflitantes como prova de que este painel é a matriz.
    slugs = {os.getenv("MARK_TENANT_SLUG"), os.getenv("SLUG")} - {None, ""}
    if len(slugs) != 1 or os.getenv("MARK_SAAS_MATRIZ_LOCAL") == "1":
        return False
    slug, = slugs
    if slug == "marcos":
        return True
    lista = quota.get("modulos")
    validade = quota.get("mcp_valido_ate")
    agora = time.time()
    return (isinstance(lista, list) and all(isinstance(m, str) for m in lista)
            and "mcp" in lista and quota.get("mcp_conta") == slug
            and type(validade) is int and agora < validade <= agora + 120)


def contratados():
    try:
        import quota_plano
    except ModuleNotFoundError:
        from painel import quota_plano
    try:
        quota = quota_plano.documento()
        # Compatibilidade com o cadastro antigo que só entregava a franquia numérica.
        franquia = "contatos_incluidos" in quota and "agendas_incluidas" in quota
        lista = quota.get("modulos", list(quota_plano.MODULOS_GRATIS if franquia else LEGADO))
    except (ValueError, RecursionError):
        return set()
    if not isinstance(lista, list):
        return set()
    compra = set(LEGADO).intersection(m for m in lista if isinstance(m, str))
    if _mcp_contratado(quota):
        compra.add("mcp")
    if franquia:
        # Inclui contas por uso cuja matriz ainda entregou a lista anterior.
        compra.add("oficial")
    return compra


def _mapa(aqui, compra):
    mapa = _preferencias(aqui)
    if not set(LEGADO) <= compra:
        for m in CANAIS:
            mapa.setdefault(m, True)
    return {m: ligado and m in compra for m, ligado in mapa.items()}


def ler(aqui):
    return _mapa(aqui, contratados())


def ativo(aqui, modulo):
    """Só áreas não comerciais e canais legados podem ficar implícitos."""
    return ler(aqui).get(modulo, modulo not in TODOS or modulo in CANAIS)


def ativo_remoto(g, conta, modulo):
    """Estado do módulo numa conta remota, lido do worker dela. Sem resposta válida, fica desligado."""
    destino = (g.get("PAINEL_ACCOUNT_BACKENDS") or {}).get(conta)
    if not destino:
        return False
    alvo = urlsplit(destino)
    con = None
    try:
        con = http.client.HTTPConnection(alvo.hostname, alvo.port, timeout=5)
        con.request("GET", ROTA)
        resposta = con.getresponse()
        if resposta.status != 200:
            return False
        dados = json.loads(resposta.read())
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        return False
    finally:
        if con is not None:
            con.close()
    mapa = dados.get("modulos") if isinstance(dados, dict) else None
    if modulo == "mcp":
        compra = dados.get("contratados") if isinstance(dados, dict) else None
        return (isinstance(mapa, dict) and mapa.get(modulo) is True
                and isinstance(compra, list) and modulo in compra)
    return isinstance(mapa, dict) and mapa.get(modulo, modulo in CANAIS and set(IDS) <= mapa.keys()) is True


def definir(aqui, modulo, ligado):
    if modulo not in TODOS:
        raise ValueError("Módulo desconhecido.")
    if not isinstance(ligado, bool):
        raise ValueError("Informe ligado como verdadeiro ou falso.")
    with _LOCK:
        if ligado and modulo not in contratados():
            raise ValueError("Contrate este módulo para ativá-lo.")
        mapa = _preferencias(aqui)
        mapa[modulo] = ligado
        caminho = _arquivo(aqui)
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"versao": 1, "modulos": mapa}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, caminho)
    return ler(aqui)


def _pode_gerir(quem):
    # Dono (no próprio computador ou com sessão de dono) ou pessoa com função de gestor.
    return quem is None or quem.get("tipo") == "dono" or bool(quem.get("gestor"))


def _resposta(g, quem):
    compra = contratados()
    return {"success": True, "modulos": _mapa(g["AQUI"], compra), "gerir": _pode_gerir(quem),
            "contratados": sorted(compra)}


def instalar(Handler, g):
    get0, post0 = Handler.do_GET, Handler.do_POST

    def get(self):
        if urlsplit(self.path).path != ROTA:
            return get0(self)
        if not self.portaria(False):
            return
        return self.json(_resposta(g, getattr(self, "_ac_quem", None)))

    def post(self):
        if urlsplit(self.path).path != ROTA:
            return post0(self)
        if not self.portaria(True):
            return
        quem = getattr(self, "_ac_quem", None)
        if not _pode_gerir(quem):
            self.close_connection = True
            return self.json({"success": False, "erro": "Só o gestor liga ou desliga módulos.",
                              "sem_permissao": True}, 403)
        try:
            tam = int(self.headers.get("Content-Length", "0"))
            if not 0 < tam <= LIMITE_POST:
                raise ValueError("Pedido inválido.")
            dados = json.loads(self.rfile.read(tam))
            if not isinstance(dados, dict):
                raise ValueError("Pedido inválido.")
            definir(g["AQUI"], dados.get("modulo"), dados.get("ativo"))
        except (ValueError, TypeError, UnicodeError) as exc:
            self.close_connection = True
            return self.json({"success": False, "erro": str(exc) or "Pedido inválido."}, 400)
        return self.json(_resposta(g, quem))

    Handler.do_GET, Handler.do_POST = get, post
