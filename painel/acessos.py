"""[acessos 03/12] Funções (papéis) e acessos de pessoas para o painel inteiro.

- Funções: regras por área (nenhum / ver / editar / administrar). O Gestor é fixo: tudo, sempre.
- Pessoas: nome, e-mail de login, senha (hash + sal), UMA função, números de WhatsApp permitidos.
- O dono (login do config.json) continua entrando como sempre e vale como Gestor total.
- O cumprimento é no servidor: Handler.portaria passa a conferir (rota -> área + nível) antes de qualquer rota.
- Registro de quem fez o quê em acessos_auditoria.jsonl.
Tudo em arquivos do próprio painel: acessos.json (sem senha em texto) e acessos_auditoria.jsonl.
"""
if __package__:
    from . import quota_plano
else:
    import quota_plano
if __package__:
    from . import modulos as _modulos
else:
    import modulos as _modulos
from contextlib import nullcontext
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlparse

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(AQUI, "acessos.json")
AUD = os.path.join(AQUI, "acessos_auditoria.jsonl")
_lock = threading.RLock()
_tl = threading.local()          # quem está na thread (CRM com escopo "só o dele", Gestão com a função da pessoa)
_cache = {"mt": None, "dados": None}
_falhas = {}                     # e-mail -> horários dos erros de senha (freio por conta, além do freio por aparelho)

NIVEIS = ["Sem acesso", "Ver", "Editar", "Administrar"]
# chave, nome, o que é, o que cada nível permite (ver, editar, administrar)
AREAS = [
    ("conversas", "Conversas / WhatsApp", "Mensagens, etiquetas, rascunhos, agenda de envios, figurinhas.",
     ["Ler conversas", "Responder e enviar", "Apagar, organizar etiquetas e exportar"]),
    ("contatos", "Contatos", "Agenda e fichas dos contatos.",
     ["Consultar", "Criar e alterar fichas", "—"]),
    ("crm", "CRM", "Clientes, oportunidades, propostas e tarefas.",
     ["Consultar", "Criar e alterar", "Mudar campos e colunas do funil"]),
    ("tarefas", "Tarefas", "Tarefas do CRM e sugestões do WhatsApp.",
     ["Consultar tarefas", "Revisar sugestões, criar e editar tarefas", "Administrar tarefas"]),
    ("prospeccao", "Prospecção", "Busca, mapa e carteira de empresas.",
     ["Pesquisar empresas e consultar a lista", "Salvar, qualificar e registrar permissão", "Remover bloqueios de contato"]),
    ("automacoes", "Automações", "Fluxos QUANDO → SE → ENTÃO e cadências.",
     ["Ver os fluxos", "Criar, ligar e desligar fluxos", "—"]),
    ("campanhas", "Marketing e campanhas", "Calendário editorial e programação de mensagens em grupos.",
     ["Ver", "Criar e programar", "—"]),
    ("ia", "IA", "Sugestões, resumos e base de conhecimento.",
     ["Usar a IA nas conversas", "Ajustar conhecimento e autonomia", "Conectar contas e chaves de IA"]),
    ("estoque", "Produtos e serviços", "Catálogo de produtos e serviços, preços, movimentos e reposição de estoque.",
     ["Consultar", "Lançar e alterar", "Apagar, importar e corrigir"]),
    ("financeiro", "Financeiro", "Contas a pagar e a receber, caixa, relatórios.",
     ["Consultar", "Lançar e baixar", "Contas, transferências e estornos"]),
    ("nota_fiscal", "Nota fiscal", "Dados fiscais e notas.",
     ["Consultar", "Preparar e emitir", "Configurar"]),
    ("configuracoes", "Configurações", "Conectar números, integrações e opções do painel.",
     ["Ver", "Alterar", "Conectar números, chaves e integrações"]),
    ("sistema", "Sistema", "Saúde do servidor e backup.",
     ["Ver a saúde", "—", "Fazer e testar backup"]),
    ("perfil", "Perfil", "Meu perfil e trocar a própria senha.",
     ["Ver", "Alterar", "—"]),
    ("hotel", "Hotel", "Quartos, reservas, tarifas e cadastro do hotel.",
     ["Consultar", "Reservar e atender", "Configurar, tarifas e estornos"]),
]
CHAVES = [a[0] for a in AREAS]

# Funções iniciais (o gestor pode ajustar; "Gestor" é fixa)
def _regras(**kw):
    r = {c: 0 for c in CHAVES}
    r.update(kw)
    return r

PADRAO = [
    {"id": "gestor", "nome": "Gestor", "descricao": "Tudo, em todas as áreas, e cria acessos e funções.",
     "regras": {c: 3 for c in CHAVES}, "crm_escopo": "todos", "sistema": True, "gestor": True},
    {"id": "atendente", "nome": "Atendente", "descricao": "Atende conversas e contatos; no CRM só vê e mexe no que é dele.",
     "regras": _regras(conversas=2, contatos=2, crm=2, ia=1, perfil=2), "crm_escopo": "proprio", "sistema": True},
    {"id": "vendedor", "nome": "Vendedor", "descricao": "Conversas, contatos, CRM completo (propostas, oportunidades), consulta preço no estoque.",
     "regras": _regras(conversas=2, contatos=2, crm=2, campanhas=1, ia=1, estoque=1, perfil=2), "crm_escopo": "todos", "sistema": True},
    {"id": "financeiro", "nome": "Financeiro", "descricao": "Financeiro e nota fiscal completos; consulta estoque, contatos e CRM.",
     "regras": _regras(financeiro=3, nota_fiscal=3, estoque=1, contatos=1, crm=1, perfil=2), "crm_escopo": "todos", "sistema": True},
    {"id": "estoque", "nome": "Estoque", "descricao": "Estoque completo; consulta nota fiscal.",
     "regras": _regras(estoque=3, nota_fiscal=1, perfil=2), "crm_escopo": "todos", "sistema": True},
    {"id": "leitura", "nome": "Somente leitura", "descricao": "Vê tudo do dia a dia, não altera nada nem enxerga Configurações.",
     "regras": _regras(conversas=1, contatos=1, crm=1, automacoes=1, campanhas=1, estoque=1, financeiro=1, nota_fiscal=1, perfil=1),
     "crm_escopo": "todos", "sistema": True},
]

# ---- rotas -> (área(s), nível no GET, nível no POST) ----
# "livre": qualquer pessoa logada. "gestor": só Gestor (e o dono). Rota que não está aqui = só Gestor (nega por padrão).
LIVRE, GESTOR = "livre", "gestor"
_R = []


def _r(prefixos, area, g=1, p=2):
    for x in prefixos.split():
        _R.append((x, area, g, p))


_r("/ /index.html /login /api/login /api/sair /api/sessao /api/disco/estado /api/vivo /api/contas /api/csp-violacao /gestao "
   "/api/gestao/login /api/gestao/logout /api/gestao/eu /api/acessos/eu /api/acessos/minha-senha "
   "/api/password-reset /fundo /api/ponte/estado", LIVRE, 0, 0)
_r("/api/seguranca/mfa", LIVRE, 0, 0)
_r("/api/convites/previa", "conversas", 1, 1)
_r("/api/convites/participar", "conversas", 2, 2)
_r("/api/meta-eventos", "conversas", 1, 2)   # [meta-eventos] informar resultado da conversa à Meta
_r("/api/agendamento", LIVRE, 0, 0)   # [multiagenda] cada pessoa vê a sua; permissões checadas em agendamento.py
_r("/api/chats /api/mensagens /api/history /api/historico /api/historico-sync /api/buscar /api/midia /api/midias "
   "/api/miniatura /api/download /api/download-documento-status /api/link-previa /api/stream /api/live /api/subscribe "
   "/api/presenca /api/presence /api/lida /api/read /api/visto /api/seg-visto /api/favoritar /api/favoritas /api/silenciar "
   "/api/etiquetas /api/etiquetas/catalogo /api/enviar /api/send /api/encaminhar /api/forward /api/reagir /api/react "
   "/api/apagar /api/editar /api/edit /api/reenviar-audio /api/revoke /api/upload /api/figurinhas /api/rapidas "
   "/api/rascunhos /api/rascunho-chat /api/agendar /api/agendar-cancelar /api/agendadas /api/lembrete /api/followup "
   "/api/pendentes /api/resolver /api/resumo /api/tempos /api/tempo-resposta /api/ranking-espera /api/relatorio "
   "/api/organizar /api/avatar /api/info /api/numero /api/demandas /api/eu /api/me /api/pair/status", "conversas", 1, 2)
_r("/api/etiquetas/gerenciar /api/exportar /api/apagar-tudo", "conversas", 3, 3)
_r("/api/contatos /api/crm/contatos /api/ficha", "contatos", 1, 2)
_r("/crm /crm.html /modulos/funil /api/crm /api/orcamento-auto", "crm", 1, 2)
_r("/modulos/tarefas /api/tarefas", "tarefas", 1, 2)
_r("/api/tarefas/config", GESTOR, 3, 3)
_r("/modulos/prospeccao /api/prospeccao", "prospeccao", 1, 1)
_r("/modulos/hotel /api/hotel /api/hotel/foto", "hotel", 1, 2)   # [hotel] ações de configurar e estornar exigem nível 3 em hotel.py
_r("/api/uso-conta", "configuracoes", 1, 3)
_r("/api/modulos", "configuracoes", 0, 3)   # [modulos] ver é livre; ligar ou desligar é só gestor (modulos.py confere)
_r("/api/prospeccao/buscar", "prospeccao", 1, 1)
_r("/mapas-mentais /api/mapas-mentais", "crm", 1, 1)
_r("/social/retorno", LIVRE, 0, 0)
_r("/conversas-sociais /api/social", "conversas", 1, 2)
_r("/api/conversas-oficiais", "conversas", 1, 2)
_r("/api/automacoes /api/cadencias", "automacoes", 1, 2)
_r("/api/campanhas /marketing /api/marketing/conteudo", "campanhas", 1, 2)
_r("/api/marketing/clientes /api/marketing/visao /api/relatorios", "campanhas", 1, 1)   # [marketing-relatorios] níveis finos no módulo
_r("/marketing/painel /api/marketing/conexoes", ("campanhas", "configuracoes"), 1, 1)
_r("/api/marketing/pixel", ("campanhas", "configuracoes"), 1, 1)   # [meta-integracao] Pixel e eventos: o módulo exige Configurações nível 3 para alterar
_r("/api/marketing/oauth", ("campanhas", "configuracoes"), 1, 3)   # entrar com Facebook/Google/LinkedIn: o módulo confere o nível
_r("/api/marketing/oauth/app", GESTOR, 0, 0)   # cadastro do app de cada plataforma: só gestor
_r("/marketing/oauth/retorno", LIVRE, 0, 0)   # volta da plataforma (pública; o state é conferido no módulo)
_r("/ponte/oauth", LIVRE, 0, 0)   # ponte central de login (pública, só com MARK_PONTE_OAUTH=1; freio por IP no módulo)
_r("/api/ia /api/ia/uso", "ia", 3, 3)
_r("/api/ia/sugerir /api/ia/resumir /api/ia/resumir-audios /api/ia/resumo-geral /api/ia/briefing /api/ia/corrigir "
   "/api/ia/transcrever-audio /api/ia/escopo-cliente /api/ia/perguntar-conversa", "ia", 1, 1)
_r("/api/ia/exportar-contexto /api/conhecimento /api/autonomia", "ia", 1, 2)
_r("/agentes /api/agentes", GESTOR, 0, 0)
_r("/api/gestao/estoque", "estoque", 1, 1)
_r("/api/gestao/financeiro", ("financeiro", "nota_fiscal"), 1, 1)
_r("/api/gestao/ia", ("estoque", "financeiro"), 1, 1)
_r("/api/gestao/assistente /api/gestao/usuarios /api/gestao", GESTOR, 0, 0)
_r("/api/config-painel /api/conta /api/pareamento /api/pair /api/qr /api/reconnect /api/ponte/retomar /api/integrations "
   "/api/recursos", "configuracoes", 3, 3)
_r("/api/canais", "configuracoes", 3, 3)   # [canais 03/12] Configurações > Canais: só quem administra Configurações
_r("/api/saude /api/saude-sistema", "sistema", 1, 3)
_r("/api/backup", "sistema", 1, 3)
_r("/api/perfil", "perfil", 1, 2)
_r("/api/primeiros-passos", "configuracoes", 1, 3)
_r("/api/novidades", LIVRE, 0, 0)   # notas de atualização: todo mundo logado vê
_r("/api/metricas/catalogo /api/metricas/painel", LIVRE, 0, 0)   # [metricas] cada pessoa arruma o seu Início; o módulo filtra
_r("/api/acesso /api/nova-senha /api/sair-todos /api/acessos", GESTOR, 0, 0)
_r("/api/log-atividades", GESTOR, 0, 0)   # [log-atividades 10/12] Configurações > Log de atividades: só gestor
_R.sort(key=lambda x: -len(x[0]))


def registrar_rotas(rotas):
    """[metricas] Rotas criadas por módulos: (prefixo, área, nível GET, nível POST). Não troca rota já existente."""
    for pref, area, g_, p_ in rotas or ():
        if not any(x[0] == pref for x in _R):
            _R.append((pref, area, g_, p_))
    _R.sort(key=lambda x: -len(x[0]))


def classificar(metodo, caminho):
    """(área ou tupla de áreas | 'livre' | 'gestor', nível exigido)."""
    caminho = caminho.rstrip("/") or "/"
    for pref, area, g, p in _R:
        if caminho == pref or (pref != "/" and caminho.startswith(pref + "/")):
            return area, (p if metodo == "POST" else g)
    return GESTOR, 3


# ---- armazenamento ----
def _agora():
    return int(time.time())


def _padrao_copia():
    return json.loads(json.dumps(PADRAO))


def _vazio():
    return {"versao": 1, "funcoes": _padrao_copia(), "pessoas": []}


def _ler():
    with _lock:
        try:
            mt = os.stat(ARQ).st_mtime_ns
        except OSError:
            mt = None
        if _cache["dados"] is not None and _cache["mt"] == mt:
            return _cache["dados"]
        if mt is None:
            d = _vazio()
        else:
            try:
                with open(ARQ, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = _vazio()
        ids = {f["id"] for f in d.get("funcoes", [])}
        for f in PADRAO:                      # função de fábrica que sumiu volta; o Gestor é sempre o de fábrica
            if f["id"] not in ids:
                d.setdefault("funcoes", []).append(json.loads(json.dumps(f)))
        for i, f in enumerate(d["funcoes"]):
            if f["id"] == "gestor":
                d["funcoes"][i] = json.loads(json.dumps(PADRAO[0]))
        d.setdefault("pessoas", [])
        _cache.update(mt=mt, dados=d)
        return d


def _gravar(d):
    with _lock:
        tmp = ARQ + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, ARQ)
        _cache["dados"] = None


def auditar(quem, acao, alvo="", ip="", **detalhe):
    try:
        with _lock:
            try:
                if os.path.getsize(AUD) > 2_000_000:
                    os.replace(AUD, AUD + ".1")
            except OSError:
                pass
            linha = {"t": _agora(), "quem": quem, "acao": acao, "alvo": alvo, "ip": ip}
            linha.update({k: v for k, v in detalhe.items() if v not in (None, "")})
            fd = os.open(AUD, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        pass


def auditoria(n=80):
    try:
        with open(AUD, encoding="utf-8") as f:
            linhas = f.readlines()[-n:]
    except OSError:
        return []
    out = []
    for l in reversed(linhas):
        try:
            out.append(json.loads(l))
        except ValueError:
            pass
    return out


# ---- senha ----
def _hash(senha, sal):
    return hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), 300000).hex()


def _senha_ok(p, senha):
    if not p or not isinstance(senha, str) or len(senha) > 1024:
        return False
    return hmac.compare_digest(_hash(senha, p["sal"]), p["hash"])


def _validar_senha(senha, email):
    from politica_senha import verificar
    from tenant import empresa

    erro = verificar(senha, email, empresa())
    if erro:
        raise ValueError(erro)


def _def_senha(p, senha, trocar):
    p["sal"] = secrets.token_hex(16)
    p["hash"] = _hash(senha, p["sal"])
    p["trocar_senha"] = bool(trocar)
    p["epoca"] = int(p.get("epoca", 0)) + 1   # derruba as sessões abertas


# ---- consulta ----
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,}$")


def _norm_email(e):
    return str(e or "").strip().lower()


def pessoa_por_email(email):
    e = _norm_email(email)
    if not e:
        return None
    for p in _ler()["pessoas"]:
        if p["email"] == e:
            return p
    return None


def pessoa_por_id(pid):
    for p in _ler()["pessoas"]:
        if p["id"] == pid:
            return p
    return None


def funcao_por_id(fid):
    for f in _ler()["funcoes"]:
        if f["id"] == fid:
            return f
    return None


def marca_sessao(p):
    return "u:%s:%s:%s" % (p["id"], p.get("epoca", 0), p["hash"][:10])


def sessao_pessoa(marca):
    """Pessoa dona da marca de sessão, ou None (inativa, senha/época mudou)."""
    try:
        _, pid, ep, h = str(marca).split(":")
    except ValueError:
        return None
    p = pessoa_por_id(pid)
    if not p or not p.get("ativo") or str(p.get("epoca", 0)) != ep or p["hash"][:10] != h:
        return None
    return p


def _tocar(p):
    if _agora() - int(p.get("ultimo_acesso") or 0) > 300:
        with _lock:
            d = _ler()
            q = next((x for x in d["pessoas"] if x["id"] == p["id"]), None)
            if q:
                q["ultimo_acesso"] = _agora()
                _gravar(d)


def nivel(quem, area):
    if not quem:
        return 0
    if quem["tipo"] == "dono" or quem.get("gestor"):
        return 3
    return int((quem["funcao"]["regras"].get(area) or 0))


def montar_quem(p):
    f = funcao_por_id(p["funcao"]) or {"id": "", "nome": "(função apagada)", "regras": {c: 0 for c in CHAVES}, "crm_escopo": "proprio"}
    return {"tipo": "pessoa", "pessoa": p, "funcao": f, "gestor": bool(f.get("gestor")), "nome": p["nome"]}


INVALIDA = {"tipo": "invalida"}
DONO = {"tipo": "dono", "gestor": True, "nome": "Dono do painel", "funcao": PADRAO[0]}


def resumo_eu(quem):
    if not quem:
        return {"success": False}
    r = {c: nivel(quem, c) for c in CHAVES}
    o = {"success": True, "tipo": quem["tipo"], "gestor": bool(quem.get("gestor")), "nome": quem["nome"],
         "funcao": quem["funcao"]["nome"], "niveis": r}
    if quem["tipo"] == "pessoa":
        o["trocar_senha"] = bool(quem["pessoa"].get("trocar_senha"))
        o["email"] = quem["pessoa"]["email"]
        o["crm_escopo"] = quem["funcao"].get("crm_escopo", "todos") if not quem.get("gestor") else "todos"
    return o


# ---- gerenciamento (só Gestor chega aqui) ----
def _limpar_funcao(dados, atual=None):
    nome = str(dados.get("nome", "")).strip()
    if not 2 <= len(nome) <= 40:
        raise ValueError("Dê um nome de 2 a 40 letras para a função.")
    desc = str(dados.get("descricao", "")).strip()[:160]
    regras = dados.get("regras")
    if not isinstance(regras, dict):
        raise ValueError("Regras inválidas.")
    novo = {}
    for c in CHAVES:
        v = regras.get(c, 0)
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 3:
            raise ValueError("Nível inválido em " + c + ".")
        novo[c] = v
    esc = dados.get("crm_escopo", "todos")
    if esc not in ("todos", "proprio"):
        raise ValueError("Escopo do CRM inválido.")
    return nome, desc, novo, esc


def _nome_livre(d, nome, ignorar=None):
    n = nome.casefold()
    return not any(f["nome"].casefold() == n and f["id"] != ignorar for f in d["funcoes"])


def estado(contas, quem_id=None):
    d = _ler()
    uso = {}
    for p in d["pessoas"]:
        uso[p["funcao"]] = uso.get(p["funcao"], 0) + 1
    return {
        "success": True,
        "niveis": NIVEIS,
        "areas": [{"chave": a[0], "nome": a[1], "desc": a[2], "niveis": a[3]} for a in AREAS],
        "funcoes": [dict(f, pessoas=uso.get(f["id"], 0)) for f in d["funcoes"]],
        "pessoas": [{"id": p["id"], "nome": p["nome"], "email": p["email"], "funcao": p["funcao"], "ativo": bool(p.get("ativo")),
                     "contas": p.get("contas") or ["*"], "criado": p.get("criado"), "ultimo_acesso": p.get("ultimo_acesso"),
                     "trocar_senha": bool(p.get("trocar_senha"))} for p in d["pessoas"]],
        "contas": contas,
        "auditoria": auditoria(60),
    }


def agir(dados, quem, ip, email_dono=""):
    """Executa uma ação do gestor. Levanta ValueError com texto para o usuário."""
    if not isinstance(dados, dict):
        raise ValueError("Pedido inválido.")
    acao = dados.get("acao")
    ator = quem["nome"] if quem["tipo"] == "dono" else quem["pessoa"]["email"]
    inclusao = acao in ("pessoa_criar", "pessoa_ativar")
    with _lock, (quota_plano.inclusao("usuarios_incluidos") if inclusao else nullcontext()) as limite:
        d = _ler()
        d = json.loads(json.dumps(d))
        if acao == "funcao_criar":
            nome, desc, regras, esc = _limpar_funcao(dados)
            if not _nome_livre(d, nome):
                raise ValueError("Já existe uma função com esse nome.")
            fid = "f" + secrets.token_hex(4)
            d["funcoes"].append({"id": fid, "nome": nome, "descricao": desc, "regras": regras, "crm_escopo": esc, "sistema": False})
            _gravar(d)
            auditar(ator, "funcao_criar", nome, ip)
            return {"success": True, "id": fid}
        if acao in ("funcao_editar", "funcao_restaurar", "funcao_apagar"):
            f = next((x for x in d["funcoes"] if x["id"] == dados.get("id")), None)
            if not f:
                raise ValueError("Função não encontrada.")
            if f.get("gestor"):
                raise ValueError("O Gestor é fixo: tem acesso a tudo e não pode ser alterado nem apagado.")
            if acao == "funcao_editar":
                nome, desc, regras, esc = _limpar_funcao(dados)
                if not _nome_livre(d, nome, f["id"]):
                    raise ValueError("Já existe uma função com esse nome.")
                f.update(nome=nome, descricao=desc, regras=regras, crm_escopo=esc)
            elif acao == "funcao_restaurar":
                fab = next((x for x in PADRAO if x["id"] == f["id"]), None)
                if not fab:
                    raise ValueError("Só as funções de fábrica têm padrão para restaurar.")
                f.clear()
                f.update(json.loads(json.dumps(fab)))
            else:
                if f.get("sistema"):
                    raise ValueError("As funções de fábrica não se apagam (ajuste as regras ou deixe sem uso).")
                if any(p["funcao"] == f["id"] for p in d["pessoas"]):
                    raise ValueError("Há pessoas com essa função. Troque a função delas antes de apagar.")
                d["funcoes"] = [x for x in d["funcoes"] if x["id"] != f["id"]]
            _gravar(d)
            auditar(ator, acao, f["nome"], ip)
            return {"success": True}
        # ---- pessoas ----
        if acao == "pessoa_criar":
            nome = str(dados.get("nome", "")).strip()
            email = _norm_email(dados.get("email"))
            if not 2 <= len(nome) <= 80:
                raise ValueError("Informe o nome da pessoa.")
            if not EMAIL_RE.match(email) or len(email) > 254:
                raise ValueError("Informe um e-mail válido.")
            if email == _norm_email(email_dono) or any(p["email"] == email for p in d["pessoas"]):
                raise ValueError("Esse e-mail já tem acesso.")
            if not next((f for f in d["funcoes"] if f["id"] == dados.get("funcao")), None):
                raise ValueError("Escolha a função.")
            senha = dados.get("senha")
            _validar_senha(senha, email)
            p = {"id": "p" + secrets.token_hex(5), "nome": nome, "email": email, "funcao": dados["funcao"], "ativo": True,
                 "contas": _limpar_contas(dados.get("contas")), "criado": _agora(), "ultimo_acesso": 0, "epoca": 0}
            quota_plano.conferir_usuarios(limite, ARQ, os.getenv("GESTAO_DB", os.path.join(AQUI, "gestao.db")))
            _def_senha(p, senha, True)
            d["pessoas"].append(p)
            _gravar(d)
            auditar(ator, "pessoa_criar", email, ip, funcao=p["funcao"])
            return {"success": True, "id": p["id"]}
        p = next((x for x in d["pessoas"] if x["id"] == dados.get("id")), None)
        if not p:
            raise ValueError("Pessoa não encontrada.")
        eu = quem["tipo"] == "pessoa" and quem["pessoa"]["id"] == p["id"]
        if acao == "pessoa_editar":
            nome = str(dados.get("nome", p["nome"])).strip()
            email = _norm_email(dados.get("email", p["email"]))
            if not 2 <= len(nome) <= 80:
                raise ValueError("Informe o nome da pessoa.")
            if not EMAIL_RE.match(email) or len(email) > 254:
                raise ValueError("Informe um e-mail válido.")
            if email == _norm_email(email_dono) or any(x["email"] == email and x["id"] != p["id"] for x in d["pessoas"]):
                raise ValueError("Esse e-mail já tem acesso.")
            fid = dados.get("funcao", p["funcao"])
            if not next((f for f in d["funcoes"] if f["id"] == fid), None):
                raise ValueError("Escolha a função.")
            if eu and fid != p["funcao"]:
                raise ValueError("Você não pode mudar a própria função.")
            antes = p["funcao"]
            p.update(nome=nome, email=email, funcao=fid, contas=_limpar_contas(dados.get("contas", p.get("contas"))))
            _gravar(d)
            auditar(ator, "pessoa_editar", email, ip, funcao_antes=antes if antes != fid else "", funcao=fid)
            return {"success": True}
        if acao in ("pessoa_ativar", "pessoa_desativar"):
            if eu:
                raise ValueError("Você não pode desativar o próprio acesso.")
            if acao == "pessoa_ativar" and not p.get("ativo"):
                quota_plano.conferir_usuarios(limite, ARQ, os.getenv("GESTAO_DB", os.path.join(AQUI, "gestao.db")))
            p["ativo"] = acao == "pessoa_ativar"
            p["epoca"] = int(p.get("epoca", 0)) + 1
            _gravar(d)
            auditar(ator, acao, p["email"], ip)
            return {"success": True}
        if acao == "pessoa_senha":
            senha = dados.get("senha")
            _validar_senha(senha, p["email"])
            _def_senha(p, senha, not eu)
            _gravar(d)
            auditar(ator, "pessoa_senha", p["email"], ip)
            return {"success": True}
        if acao == "pessoa_sair":
            p["epoca"] = int(p.get("epoca", 0)) + 1
            _gravar(d)
            auditar(ator, "pessoa_sair", p["email"], ip)
            return {"success": True}
        if acao == "pessoa_apagar":
            if eu:
                raise ValueError("Você não pode apagar o próprio acesso.")
            d["pessoas"] = [x for x in d["pessoas"] if x["id"] != p["id"]]
            _gravar(d)
            auditar(ator, "pessoa_apagar", p["email"], ip)
            return {"success": True}
    raise ValueError("Ação desconhecida.")


_CONTAS_OK = None


def _limpar_contas(v):
    if v in (None, "", [], ["*"]) or v == "*":
        return ["*"]
    if not isinstance(v, list) or len(v) > 20 or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", x) for x in v):
        raise ValueError("Números inválidos.")
    if _CONTAS_OK is not None and any(x not in _CONTAS_OK() for x in v):
        raise ValueError("Número de WhatsApp desconhecido.")
    return sorted(set(v)) or ["*"]


def trocar_propria_senha(quem, dados, ip):
    if quem["tipo"] != "pessoa":
        raise ValueError("A senha do dono é trocada em Configurações > Meu perfil.")
    p = quem["pessoa"]
    if not _senha_ok(p, dados.get("atual")):
        raise ValueError("A senha atual não confere.")
    nova = dados.get("nova")
    _validar_senha(nova, p["email"])
    if nova == dados.get("atual"):
        raise ValueError("Escolha uma senha diferente da atual.")
    with _lock:
        d = json.loads(json.dumps(_ler()))
        q = next(x for x in d["pessoas"] if x["id"] == p["id"])
        _def_senha(q, nova, False)
        _gravar(d)
    auditar(p["email"], "senha_propria", p["email"], ip)


# ---- login ----
def freio_conta(email):
    agora = time.time()
    h = [t for t in _falhas.get(email, []) if agora - t < 900]
    _falhas[email] = h
    return len(h) >= 8


def falhou(email):
    _falhas.setdefault(email, []).append(time.time())


def senha_dummy():
    _hash("x", "00" * 16)


# ---- escopo do CRM ("só o que é dele") ----
def _meu_nome(q):
    return str(q["pessoa"]["nome"]).strip().casefold()


def _proprio(q):
    return bool(q and q["tipo"] == "pessoa" and not q.get("gestor") and q["funcao"].get("crm_escopo") == "proprio")


def instalar_crm(crm):
    listar0, salvar0 = crm.listar, crm.salvar
    contexto0, cliente_da_conversa0 = crm.contexto_conversa, crm.cliente_da_conversa

    def listar():
        r = listar0()
        # O mesmo catálogo é sincronizado com a Gestão. Propostas continuam
        # disponíveis com itens digitados à mão e seus valores históricos.
        if not _modulos.ativo(AQUI, "estoque"):
            r["catalogo_bloqueado"] = True
            r["produtos"] = []
            r["historico"] = [h for h in r.get("historico", []) if h.get("entidade") != "produtos"]
        q = getattr(_tl, "quem", None)
        if not _proprio(q):
            return r
        eu = _meu_nome(q)
        meus = {c["id"] for c in r.get("clientes", []) if str(c.get("responsavel", "")).strip().casefold() == eu}
        for t in ("clientes", "oportunidades", "tarefas"):
            r[t] = [x for x in r.get(t, []) if str(x.get("responsavel", "")).strip().casefold() == eu or x.get("id") in meus or x.get("cliente_id") in meus]
        for t in ("propostas", "atividades"):
            r[t] = [x for x in r.get(t, []) if x.get("cliente_id") in meus]
        vis = {x["id"] for t in ("clientes", "oportunidades", "tarefas", "propostas", "atividades") for x in r.get(t, [])}
        r["historico"] = [h for h in r.get("historico", []) if h.get("registro_id") in vis]
        return r

    def salvar(d, conexao=None):
        if isinstance(d, dict) and d.get("entidade") == "produtos" and not _modulos.ativo(AQUI, "estoque"):
            raise PermissionError("O catálogo de produtos e serviços requer o módulo Estoque.")
        q = getattr(_tl, "quem", None)
        if q and q["tipo"] == "pessoa" and isinstance(d, dict):
            if d.get("acao") == "configurar" and nivel(q, "crm") < 3:
                raise ValueError("Mudar campos e colunas do CRM é só para quem administra o CRM.")
            if _proprio(q) and d.get("acao") != "configurar":
                eu = _meu_nome(q)
                t = d.get("entidade")
                if d.get("acao") == "salvar_oportunidade_com_contato":
                    with crm.db() as c:
                        alvo = c.execute("SELECT responsavel FROM clientes WHERE id=? AND arquivado=0",
                                         (d.get("cliente_id"),)).fetchone()
                    if not alvo or str(alvo["responsavel"]).strip().casefold() != eu:
                        raise ValueError("Esse cliente é de outra pessoa.")
                if t in ("clientes", "oportunidades", "tarefas"):
                    if d.get("id"):
                        with crm.db() as c:
                            ant = c.execute("SELECT * FROM " + t + " WHERE id=?", (str(d["id"]),)).fetchone()
                            dono = str(ant["responsavel"] if ant else "").strip().casefold()
                            if ant and t != "clientes" and ant["cliente_id"]:
                                cl = c.execute("SELECT responsavel FROM clientes WHERE id=?", (ant["cliente_id"],)).fetchone()
                                dono = dono or (str(cl["responsavel"]).strip().casefold() if cl else "")
                        if ant and dono != eu:
                            raise ValueError("Esse registro é de outra pessoa.")
                    d = dict(d)
                    d["responsavel"] = q["pessoa"]["nome"]
                elif t in ("propostas", "atividades") and d.get("id"):
                    with crm.db() as c:
                        ant = c.execute("SELECT cliente_id FROM " + t + " WHERE id=?", (str(d["id"]),)).fetchone()
                        cl = c.execute("SELECT responsavel FROM clientes WHERE id=?", (ant["cliente_id"],)).fetchone() if ant and ant["cliente_id"] else None
                    if not cl or str(cl["responsavel"]).strip().casefold() != eu:
                        raise ValueError("Esse registro é de outra pessoa.")
        return salvar0(d, conexao) if conexao is not None else salvar0(d)

    def cliente_da_conversa(c, jids):
        cliente = cliente_da_conversa0(c, jids)
        q = getattr(_tl, "quem", None)
        if cliente and _proprio(q) and str(cliente["responsavel"]).strip().casefold() != _meu_nome(q):
            raise ValueError("Esse cliente é de outra pessoa.")
        return cliente

    def contexto_conversa(jids):
        resultado = contexto0(jids)
        if _proprio(getattr(_tl, "quem", None)) and not resultado["cliente"]:
            telefone = next((j.split("@")[0] for j in jids if j.endswith("@s.whatsapp.net")), "")
            resultado["contato"] = {"telefone": telefone}
        return resultado

    crm.listar, crm.salvar = listar, salvar
    crm.contexto_conversa, crm.cliente_da_conversa = contexto_conversa, cliente_da_conversa


# ---- instalação no servidor ----
RUIDO = ("/api/presenca", "/api/presence", "/api/lida", "/api/read", "/api/visto", "/api/seg-visto", "/api/csp-violacao",
         "/api/stream", "/api/live", "/api/subscribe", "/api/sair")


def instalar(Handler, g):
    global _CONTAS_OK
    def ids_disponiveis():
        oficial = g.get("_whatsapp_oficial")
        ids = set(g.get("ACCOUNT_IDS") or ())
        if oficial:
            ids.update(n["id"] for n in oficial.numeros_conversas())
        return ids

    _CONTAS_OK = ids_disponiveis
    _chave, _sessoes, _lk = g["_chave"], g["_sessoes"], g["_acesso_lock"]
    sv0, tl0, gu0 = g["sessao_valida"], g["tentar_login"], Handler._gestao_user
    mfa = g["MFA"]
    gm = g["gestao_mod"]
    registrar_rotas(g.get("_metricas_rotas"))   # [metricas] /api/metricas/calcular/<fonte> -> área da fonte

    def email_dono():
        try:
            return str(g["_cfg_painel"]().get("email_login") or "")
        except Exception:
            return ""

    def sessao_valida(token):
        if not token:
            return False
        chave = _chave(token)
        with _lk:
            s_ = _sessoes.get(chave)
            if s_ and str(s_[1]).startswith("u:"):
                agora = time.time()
                if s_[0] <= agora:
                    return False
                p = sessao_pessoa(s_[1])
                if not p or not mfa.sessao_atual("pessoa:" + p["id"], s_):
                    return False
                if s_[0] - agora <= g["SESSAO_SEG"] - 86400:
                    _sessoes[chave] = (agora + g["SESSAO_SEG"], *s_[1:])
                    g["_sessoes_gravar"]()
            else:
                p = None
        if p:
            _tocar(p)
            return True
        return sv0(token)
    g["sessao_valida"] = sessao_valida

    def tentar_login(ip, senha, email="", codigo=""):
        e = _norm_email(email)
        if e and "@" in e:
            p = pessoa_por_email(e)
            if p is None:
                senha_dummy()
            else:
                agora = time.time()
                with _lk:
                    f = [t for t in g["_falhas"].get(ip, []) if agora - t < 900]
                    bloq = len(f) >= 5 or freio_conta(e)
                if not bloq and p.get("ativo") and _senha_ok(p, senha):
                    versao_mfa = mfa.login("pessoa:" + p["id"], codigo)
                    token = secrets.token_urlsafe(32)
                    with _lk:
                        g["_falhas"].pop(ip, None)
                        for t in [t for t, v in _sessoes.items() if v[0] < agora]:
                            _sessoes.pop(t, None)
                        _sessoes[_chave(token)] = (agora + g["SESSAO_SEG"], marca_sessao(p), versao_mfa)
                        g["_sessoes_gravar"]()
                    _tocar_agora(p)
                    auditar(p["email"], "login_ok", "", ip)
                    return True, token
                if not bloq:
                    falhou(e)
                    auditar(e, "login_errado" if p.get("ativo") else "login_inativo", "", ip)
        return tl0(ip, senha, email, codigo)
    g["tentar_login"] = tentar_login

    def _tocar_agora(p):
        with _lock:
            d = json.loads(json.dumps(_ler()))
            q = next((x for x in d["pessoas"] if x["id"] == p["id"]), None)
            if q:
                q["ultimo_acesso"] = _agora()
                _gravar(d)

    def identificar(self):
        tok = self._token()
        if tok:
            with _lk:
                s_ = _sessoes.get(_chave(tok))
            if s_ and str(s_[1]).startswith("u:"):
                p = sessao_pessoa(s_[1]) if s_[0] > time.time() else None
                return montar_quem(p) if p and mfa.sessao_atual("pessoa:" + p["id"], s_) else INVALIDA
            if sv0(tok):
                return DONO
            if getattr(self, "remoto", True):
                return None
        if not getattr(self, "remoto", True):
            return DONO          # no próprio computador, sem login: como sempre foi (dono)
        return None

    def _conta_pedida(self):
        h = (self.headers.get("X-WhatsApp-Account-ID") or "").strip()
        if h:
            return h
        q = parse_qs(urlparse(self.path).query).get("account_id", [""])[0].strip()
        return q or g["CONTA_ID"]

    def negar(self, post, msg, **extra):
        if post:
            self.close_connection = True
        self.json(dict({"success": False, "erro": msg, "sem_permissao": True}, **extra), 403)
        return False

    portaria0 = Handler.portaria

    def portaria(self, post):
        if not portaria0(self, post):
            return False
        caminho = urlparse(self.path).path
        metodo = "POST" if post else "GET"
        quem = identificar(self)
        self._ac_quem = quem
        _tl.quem = quem
        if quem is INVALIDA:       # cookie de pessoa vencido, desativado ou com senha trocada
            self._ac_quem = None
            if post:
                self.close_connection = True
            self.json({"success": False, "erro": "faça login", "login": True}, 401)
            return False
        # Módulo desligado na conta pedida: a conta local confere aqui; uma conta remota é perguntada ao worker dela
        # (rota servida pelo central, como /api/prospeccao, não chega ao worker, então confere-se aqui).
        opcoes = _modulos.modulos_da_rota(self.path)
        if opcoes:
            conta_pedida = _conta_pedida(self)
            if conta_pedida == g["CONTA_ID"]:
                ligado = any(_modulos.ativo(AQUI, m) for m in opcoes)
            else:
                ligado = any(_modulos.ativo_remoto(g, conta_pedida, m) for m in opcoes)
            if not ligado:
                if not post and not caminho.startswith("/api/") and "text/html" in self.headers.get("Accept", ""):
                    self.enviar(403, _modulos.pagina_bloqueada(opcoes), "text/html; charset=utf-8",
                                {"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
                    return False
                return negar(self, post, "Confira o módulo em Configurações → Módulos. Para contratar pelo WhatsApp, clique no cadeado.",
                             modulo_desligado=opcoes[0])
        if quem is None or quem["tipo"] == "dono":
            return True
        if caminho in ("/saas", "/api/saas/clientes"):
            # O catálogo e a página também verificam se a sessão pertence ao dono da matriz.
            return True
        ip = self.client_address[0]
        pes = quem["pessoa"]
        area, nv = classificar(metodo, caminho)
        if area == LIVRE:
            return True
        if pes.get("trocar_senha"):
            return negar(self, post, "Troque a senha inicial para continuar.", trocar_senha=True)
        if quem["gestor"]:
            return True
        ok = False
        if area != GESTOR:
            ok = any(nivel(quem, a) >= nv for a in ((area,) if isinstance(area, str) else area))
        if not ok:
            auditar(pes["email"], "negado", caminho, ip, metodo=metodo)
            return negar(self, post, "Você não tem permissão para isso. Fale com o gestor.")
        contas = pes.get("contas") or ["*"]
        # As conversas oficiais conferem o número do destinatário no próprio módulo, sem delegar à conta QR da aba.
        oficial = caminho == "/api/conversas-oficiais" or caminho.startswith("/api/conversas-oficiais/")
        if contas != ["*"] and caminho.startswith("/api/") and caminho != "/api/contas" and not oficial:
            if _conta_pedida(self) not in contas:
                auditar(pes["email"], "negado_numero", caminho, ip, conta=_conta_pedida(self))
                return negar(self, post, "Você não tem acesso a este número de WhatsApp.")
        if post and caminho not in RUIDO and nv >= 2 and area not in ("conversas",):
            auditar(pes["email"], "acao", caminho, ip, conta=_conta_pedida(self))
        elif post and caminho in ("/api/convites/participar", "/api/enviar", "/api/send", "/api/apagar", "/api/encaminhar", "/api/forward"):
            auditar(pes["email"], "acao", caminho, ip, conta=_conta_pedida(self))
        return True
    Handler.portaria = portaria

    # Gestão (Estoque/Financeiro/Nota fiscal): quem entra por função usa as regras da função
    _ctx = threading.local()
    allowed0, finance0 = gm.allowed, gm.finance

    def allowed(user, module, permission):
        ac = user.get("_ac") if isinstance(user, dict) else None
        if ac is None:
            return allowed0(user, module, permission)
        if module not in gm.PERMS or permission not in gm.PERMS[module] or not _modulos.ativo(AQUI, module):
            return False
        area = "nota_fiscal" if (module == "financeiro" and getattr(_ctx, "fiscal", False)) else module
        return int(ac.get(area, 0)) >= {"read": 1, "write": 2, "admin": 3}[permission]

    def finance(user, data):
        _ctx.fiscal = isinstance(data, dict) and str(data.get("action", "")).startswith("fiscal_")
        try:
            return finance0(user, data)
        finally:
            _ctx.fiscal = False
    gm.allowed, gm.finance = allowed, finance

    def _user_gestao(quem):
        gm.init()
        nome = "ac:" + quem["pessoa"]["id"]
        with gm.db() as c:
            row = c.execute("SELECT id FROM users WHERE username=?", (nome,)).fetchone()
            if row:
                uid = row["id"]
            else:
                sal = secrets.token_hex(16)
                uid = c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?)",
                                (nome, sal, gm._pw(secrets.token_urlsafe(48), sal))).lastrowid
        niv = {a: nivel(quem, a) for a in ("estoque", "financeiro", "nota_fiscal")}
        return {"id": uid, "username": quem["nome"], "_ac": niv}

    def _gestao_user(self):
        q = getattr(self, "_ac_quem", None) or identificar(self)
        if q and q["tipo"] == "pessoa":
            return _user_gestao(q)
        return gu0(self)
    Handler._gestao_user = _gestao_user

    # CRM com escopo
    crm = g.get("_crm_domain")
    if crm is not None:
        instalar_crm(crm)

    # ---- rotas novas ----
    def _contas():
        nomes = g.get("PAINEL_ACCOUNT_NAMES", {})
        return [{"id": a, "nome": nomes.get(a, "Conta principal" if a == g["CONTA_ID"] else a)} for a in g["ACCOUNT_IDS"]]

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= 200000:
            self.close_connection = True
            raise ValueError("Pedido grande demais.")
        d = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(d, dict):
            raise ValueError("Pedido inválido.")
        return d

    def tratar(self, post):
        caminho = urlparse(self.path).path.rstrip("/")
        if not self.portaria(post):
            return
        quem = self._ac_quem
        nc = {"Cache-Control": "no-store"}
        try:
            if caminho == "/api/acessos/eu" and not post:
                return self.json(resumo_eu(quem), extra=nc)
            if caminho == "/api/contas":
                return self.json(_contas_filtradas(self, quem), extra=nc)
            if quem is None or not quem.get("gestor"):
                if not (caminho == "/api/acessos/minha-senha" and post and quem):
                    return negar(self, post, "Só o gestor pode ver e mudar acessos.")
            if caminho == "/api/acessos/minha-senha" and post:
                trocar_propria_senha(quem, _corpo(self), self.client_address[0])
                # A senha nova invalida a marca de todas as sessões anteriores.
                return self.json({"success": True})
            if caminho == "/api/acessos" and not post:
                oficial = g.get("_whatsapp_oficial")
                numeros = [] if oficial is None else [
                    {"id": n["id"], "nome": n["nome"] + " (API oficial)"} for n in oficial.numeros_conversas()]
                return self.json(estado(_contas() + numeros), extra=nc)
            if caminho == "/api/acessos" and post:
                r = agir(_corpo(self), quem, self.client_address[0], email_dono())
                return self.json(r, extra=nc)
        except (ValueError, PermissionError) as e:
            return self.json({"success": False, "erro": str(e)[:200]}, 400)
        return self.json({"success": False, "erro": "Rota inexistente."}, 404)

    def _contas_filtradas(self, quem, ):
        todas = _contas()
        permitidas = ["*"] if (quem is None or quem["tipo"] == "dono" or quem.get("gestor")) else (quem["pessoa"].get("contas") or ["*"])
        ids = [c["id"] for c in todas if permitidas == ["*"] or c["id"] in permitidas]
        pad = g.get("CANAIS_PADRAO") or g["CONTA_ID"]   # [canais 03/12] número que abre primeiro
        atual = pad if pad in ids else (g["CONTA_ID"] if g["CONTA_ID"] in ids else (ids[0] if ids else g["CONTA_ID"]))
        return {"conta_atual": atual, "contas": {a: True for a in ids}, "nomes": {c["id"]: c["nome"] for c in todas if c["id"] in ids}}

    ROTAS = ("/api/acessos", "/api/acessos/eu", "/api/acessos/minha-senha", "/api/contas")
    PERFIL = ("/api/perfil", "/api/perfil/foto")
    get0, post0 = Handler.do_GET, Handler.do_POST

    def perfil_pessoa(self, post):
        """Pessoa com função não lê nem grava o perfil do dono: vê o próprio nome e e-mail."""
        if not self.portaria(post):
            return True
        q = self._ac_quem
        if not q or q["tipo"] != "pessoa":
            return False
        if post:
            negar(self, True, "O nome e o e-mail do seu acesso são mudados pelo gestor. A senha você troca em Minha senha.")
        elif urlparse(self.path).path.endswith("/foto"):
            self.enviar(404, "sem foto", "text/plain; charset=utf-8")
        else:
            self.json({"success": True, "nome": q["nome"], "cargo": q["funcao"]["nome"], "telefone": "", "foto": False,
                       "foto_versao": 0, "email_login": q["pessoa"]["email"]})
        return True

    def do_GET(self):
        p = urlparse(self.path).path.rstrip("/")
        if p in ROTAS:
            return tratar(self, False)
        if p in PERFIL and perfil_pessoa(self, False):
            return
        return get0(self)

    def do_POST(self):
        p = urlparse(self.path).path.rstrip("/")
        if p in ROTAS and p != "/api/contas":
            return tratar(self, True)
        if p in PERFIL and perfil_pessoa(self, True):
            return
        return post0(self)
    Handler.do_GET, Handler.do_POST = do_GET, do_POST
