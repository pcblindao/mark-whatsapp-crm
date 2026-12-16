"""Tarefas, sugestões e preferências por conta, no mesmo banco do CRM."""
import base64
import io
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if __package__:
    from . import modulos
else:
    import modulos

PAGINA = "/modulos/tarefas"
ROTA = "/api/tarefas"
CONFIG = ROTA + "/config"
EQUIPE = ROTA + "/equipe"
REPASSE = "X-Painel-Contexto-Tarefas"
LIMITE_POST = 32_768
JID = re.compile(r"[0-9]{5,25}@(s\.whatsapp\.net|lid|g\.us)")
TELEFONE = re.compile(r"[1-9][0-9]{7,14}")
JID_PROPRIO = re.compile(r"[1-9][0-9]{7,14}@s\.whatsapp\.net")
HORARIO = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
TIPOS = ("me_pediram", "eu_prometi", "estou_esperando")
SITUACOES = ("a_fazer", "fazendo", "esperando", "feita")
URGENCIAS = ("Urgente", "Alta", "Normal", "Baixa")
PREFERENCIAS = {
    "ia_ligada": False, "grupos_excluidos": [], "limite_diario": 50,
    "avisos": False, "resumo": False, "numero": "", "horario": "08:00",
    "fuso": "America/Sao_Paulo",
}
TABELAS = """
CREATE TABLE IF NOT EXISTS tarefas_config (
    id INTEGER PRIMARY KEY CHECK(id=1), dados TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tarefas_sugestoes (
    id TEXT PRIMARY KEY, conversa_jid TEXT NOT NULL, chave TEXT NOT NULL,
    acao TEXT NOT NULL, tarefa_id TEXT, dados TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendente', revisao INTEGER NOT NULL DEFAULT 1,
    atualizado TEXT NOT NULL,
    UNIQUE(conversa_jid, chave, acao)
);
CREATE INDEX IF NOT EXISTS idx_tarefas_sugestoes_estado ON tarefas_sugestoes(estado, atualizado);
CREATE TABLE IF NOT EXISTS tarefas_leitura (
    jid TEXT PRIMARY KEY, lido INTEGER NOT NULL, disponivel INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tarefas_varredura (
    id INTEGER PRIMARY KEY CHECK(id=1), cursor INTEGER NOT NULL, desde TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tarefas_diario (
    dia TEXT PRIMARY KEY, chamadas INTEGER NOT NULL DEFAULT 0, resumo TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tarefas_envio_notas (
    tarefa_id TEXT PRIMARY KEY REFERENCES tarefas(id) ON DELETE CASCADE,
    conta TEXT NOT NULL, autor_titular INTEGER NOT NULL, jid TEXT NOT NULL DEFAULT '', habilitado INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT '', em TEXT NOT NULL DEFAULT '', mensagem_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tarefas_envio_notas ON tarefas_envio_notas(conta, status);
-- Alterações pelo CRM, MCP ou outro autor não podem mudar um envio já autorizado.
CREATE TRIGGER IF NOT EXISTS cancelar_envio_notas_ao_editar
AFTER UPDATE ON tarefas
WHEN NEW.notas IS NOT OLD.notas OR NEW.prazo IS NOT OLD.prazo
  OR NEW.prazo_hora IS NOT OLD.prazo_hora OR NEW.cliente_id IS NOT OLD.cliente_id
  OR NEW.cliente_nome IS NOT OLD.cliente_nome OR NEW.responsavel_id IS NOT OLD.responsavel_id
  OR NEW.responsavel IS NOT OLD.responsavel OR NEW.conta_origem IS NOT OLD.conta_origem
  OR NEW.conversa_jid IS NOT OLD.conversa_jid OR NEW.mensagem_id IS NOT OLD.mensagem_id
  OR NEW.concluida IS NOT OLD.concluida OR NEW.arquivado IS NOT OLD.arquivado
BEGIN
    UPDATE tarefas_envio_notas SET habilitado=0,status='cancelado',em=strftime('%Y-%m-%dT%H:%M:%f+00:00','now')
    WHERE tarefa_id=NEW.id AND status='agendado';
END;
"""


class Problema(ValueError):
    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.status = status


def texto(valor, tamanho, campo, obrigatorio=False):
    if not isinstance(valor, str) or len(valor) > tamanho or (obrigatorio and not valor.strip()):
        raise Problema(f"Confira o campo {campo}.")
    return valor.strip()


def normalizar(valor):
    plano = unicodedata.normalize("NFKD", (valor or "").casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in plano if not unicodedata.combining(c))))


def mudancas_sugeridas(tarefa, dados):
    novos = {k: dados[k] for k in ("quem_pediu", "empresa", "pessoa", "cliente_nome", "cliente_id")
             if dados.get(k) and not tarefa.get(k)}
    if dados.get("prazo") and (dados["prazo"] != tarefa["prazo"] or
                               dados["prazo_hora"] and dados["prazo_hora"] != tarefa["prazo_hora"]):
        novos.update(prazo=dados["prazo"], prazo_hora=dados["prazo_hora"])
    if dados.get("cobranca") and not tarefa["cobranca"]:
        novos["cobranca"] = 1
    return novos


def fuso(nome):
    if not isinstance(nome, str) or len(nome) > 80:
        raise Problema("Selecione um fuso horário válido.")
    try:
        return ZoneInfo(nome)
    except (ZoneInfoNotFoundError, ValueError):
        if nome == "America/Sao_Paulo":
            return timezone(timedelta(hours=-3))
        raise Problema("Selecione um fuso horário válido.") from None


def vencimento(tarefa, zona):
    try:
        dia = date.fromisoformat(tarefa["prazo"])
        hora = time.fromisoformat(tarefa["prazo_hora"]) if tarefa["prazo_hora"] else time.max
        return datetime.combine(dia, hora, zona)
    except (TypeError, ValueError):
        return None


def urgencia(tarefa, agora):
    prazo = vencimento(tarefa, agora.tzinfo)
    if tarefa["urgencia_manual"]:
        return tarefa["urgencia_manual"]
    if tarefa["cobranca"] or (prazo and prazo.date() <= agora.date()):
        return "Urgente"
    if prazo:
        return "Alta" if prazo.date() <= agora.date() + timedelta(days=2) else "Normal"
    return "Baixa"


def ler_preferencias(con):
    linha = con.execute("SELECT dados FROM tarefas_config WHERE id=1").fetchone()
    return dict(PREFERENCIAS, **json.loads(linha["dados"])) if linha else dict(PREFERENCIAS)


def pessoas_da_conta(g, conta):
    ac = g["_acessos_mod"]
    pessoas = [{"id": "dono", "nome": g["usuarios_do_painel"]()[0]}]
    for pessoa in ac._ler()["pessoas"]:
        contas = pessoa.get("contas") or ["*"]
        if pessoa.get("ativo") and ("*" in contas or conta in contas):
            pessoas.append({"id": pessoa["id"], "nome": pessoa["nome"]})
    return pessoas


def ator_da_requisicao(req, g, conta, pedido=None):
    ac = g["_acessos_mod"]
    quem = getattr(req, "_ac_quem", None)
    if not quem:
        raise Problema("Entre no painel novamente.", 401)
    pessoa = quem.get("pessoa")
    pessoas = pessoas_da_conta(g, conta)
    atual = next((p for p in pessoas if p["id"] == (pessoa["id"] if pessoa else "dono")), None)
    if not atual:
        raise Problema("Você não tem acesso a este número de WhatsApp.", 403)
    ator = dict(atual, nivel=ac.nivel(quem, "tarefas"), gestor=bool(quem.get("gestor")),
               conversas=ac.nivel(quem, "conversas") >= 1, proprio=ac._proprio(quem), atribuido=None,
               titular=quem.get("tipo") == "dono")
    if pedido:
        campos = pedido.get("campos", {})
        if not isinstance(campos, dict):
            raise Problema("Confira os dados da tarefa.")
        if "responsavel_id" in campos:
            escolhido = next((p for p in pessoas if p["id"] == campos["responsavel_id"]), None)
            if not escolhido or ator["proprio"] and escolhido["id"] != ator["id"]:
                raise Problema("Selecione um usuário ativo deste número como responsável.")
            ator["atribuido"] = escolhido
    return ator


def visivel(registro, cliente, ator, *, editar=False):
    if not ator["proprio"]:
        return True
    responsavel_id = registro.get("responsavel_id")
    responsavel = normalizar(registro.get("responsavel"))
    eu = normalizar(ator["nome"])
    meu = responsavel_id == ator["id"] if responsavel_id else responsavel == eu and bool(eu)
    if meu:
        return True
    if editar and (responsavel_id or responsavel):
        return False
    return bool(cliente and eu and normalizar(cliente["responsavel"]) == eu)


def pode_gerir_envio(ator):
    return ator.get("titular") is True and ator["id"] == "dono" and ator["nivel"] >= 2


def tarefa_manual_propria(tarefa, conta):
    return (tarefa["conta_origem"] == conta and tarefa["responsavel_id"] == "dono"
            and not any(tarefa[k] for k in ("cliente_id", "cliente_nome", "conversa_jid",
                                           "mensagem_id", "concluida", "arquivado")))


def notas_enviaveis(tarefa, conta):
    return (tarefa_manual_propria(tarefa, conta) and bool(tarefa["prazo"])
            and bool(HORARIO.fullmatch(tarefa["prazo_hora"]) and tarefa["notas"].strip()))


class Tarefas:
    def __init__(self, crm, conta, caminho_mensagens, normalizar_numero=None, *, canal_proprio=None):
        self.crm = crm
        self.salvar_crm = crm.salvar
        self.conta = conta
        self.mensagens = Path(caminho_mensagens).resolve()
        self.normalizar_numero = normalizar_numero
        self.canal_proprio = canal_proprio or (lambda: ("", False))
        with crm.db() as con:
            con.executescript(TABELAS)

    def abrir_mensagens(self):
        return closing(sqlite3.connect(self.mensagens.as_uri() + "?mode=ro", uri=True, timeout=5))

    def ultima_mensagem(self):
        if not self.mensagens.is_file():
            return 0
        with self.abrir_mensagens() as msgs:
            return msgs.execute("SELECT coalesce(max(rowid),0) FROM messages").fetchone()[0]

    def grupos(self):
        if not self.mensagens.is_file():
            return []
        with self.abrir_mensagens() as msgs:
            return [{"id": jid, "nome": nome or jid} for jid, nome in msgs.execute(
                "SELECT jid,name FROM chats WHERE jid LIKE '%@g.us' ORDER BY name COLLATE NOCASE,jid"
            ) if JID.fullmatch(jid)]

    def configurar(self, dados, agora=None):
        cfg = {}
        for chave in ("ia_ligada", "avisos", "resumo"):
            if type(dados.get(chave)) is not bool:
                raise Problema("Confira os interruptores.")
            cfg[chave] = dados[chave]
        limite = dados.get("limite_diario")
        if type(limite) is not int or not 1 <= limite <= 1000:
            raise Problema("Informe um limite de 1 a 1.000 análises por dia.")
        grupos = dados.get("grupos_excluidos")
        if not isinstance(grupos, list) or len(grupos) > 500 or any(
            not isinstance(jid, str) or not JID.fullmatch(jid) or not jid.endswith("@g.us") for jid in grupos
        ):
            raise Problema("Confira os grupos excluídos.")
        numero = texto(dados.get("numero"), 40, "número do resumo")
        if numero and not re.fullmatch(r"[+0-9 ().-]+", numero):
            raise Problema("Informe o número com código do país e DDD.")
        numero = re.sub(r"[^0-9]", "", numero)
        if (numero or cfg["resumo"]) and not TELEFONE.fullmatch(numero):
            raise Problema("Informe o número com código do país e DDD.")
        if numero and self.normalizar_numero:
            numero = self.normalizar_numero("+" + numero)
            if not numero:
                raise Problema("Informe um número válido com código do país e DDD.")
        horario = texto(dados.get("horario"), 5, "horário")
        if not HORARIO.fullmatch(horario):
            raise Problema("Informe o horário do resumo.")
        zona = dados.get("fuso")
        fuso(zona)
        cfg.update(limite_diario=limite, grupos_excluidos=sorted(set(grupos)),
                   numero=numero, horario=horario, fuso=zona)
        with self.crm.db() as con:
            con.execute("BEGIN IMMEDIATE")
            anterior = ler_preferencias(con)
            novos = set(cfg["grupos_excluidos"]) ^ set(anterior["grupos_excluidos"])
            ativando = cfg["ia_ligada"] and not anterior["ia_ligada"]
            if ativando or novos:
                ultimo = self.ultima_mensagem()
                if ativando:
                    desde = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
                    con.execute("""INSERT INTO tarefas_varredura VALUES(1,?,?)
                        ON CONFLICT(id) DO UPDATE SET cursor=excluded.cursor,desde=excluded.desde""", (ultimo, desde))
                    con.execute("DELETE FROM tarefas_leitura")
                con.executemany("""INSERT INTO tarefas_leitura VALUES(?,?,?) ON CONFLICT(jid)
                    DO UPDATE SET lido=excluded.lido, disponivel=excluded.disponivel""",
                    ((jid, ultimo, ultimo) for jid in novos))
            con.execute("""INSERT INTO tarefas_config VALUES(1,?) ON CONFLICT(id)
                        DO UPDATE SET dados=excluded.dados""", (json.dumps(cfg),))
        return cfg

    def configuracao(self):
        with self.crm.db() as con:
            cfg = ler_preferencias(con)
            agora = datetime.now(fuso(cfg["fuso"]))
            status = con.execute("SELECT chamadas,resumo FROM tarefas_diario WHERE dia=?",
                                 (agora.date().isoformat(),)).fetchone()
        return {"config": cfg, "grupos": self.grupos(), "uso": dict(status) if status else {"chamadas": 0, "resumo": ""}}

    @staticmethod
    def clientes(con):
        return {r["id"]: dict(r) for r in con.execute(
            "SELECT id,nome,empresa,responsavel,telefone,jid FROM clientes WHERE arquivado=0"
        )}

    def apresentar(self, tarefa, cliente, ator, agora, avisos):
        tarefa["situacao"] = "feita" if tarefa["concluida"] else tarefa["situacao"] or "a_fazer"
        tarefa["conta_origem"] = tarefa["conta_origem"] or self.conta
        tarefa["cliente_nome"] = cliente["nome"] if cliente else tarefa["cliente_nome"]
        tarefa["empresa"] = tarefa["empresa"] or (cliente["empresa"] if cliente else "")
        prazo = vencimento(tarefa, agora.tzinfo)
        aberta = not tarefa["concluida"]
        tarefa["urgencia"] = urgencia(tarefa, agora)
        tarefa["pode_editar"] = ator["nivel"] >= 2 and visivel(tarefa, cliente, ator, editar=True)
        tarefa["atrasada"] = bool(aberta and prazo and prazo < agora)
        tarefa["aviso"] = bool(avisos and aberta and prazo and prazo <= agora + timedelta(days=1))
        if not ator["conversas"]:
            tarefa["conversa_jid"] = tarefa["mensagem_id"] = ""
        return tarefa

    def listar(self, ator, somente_avisos=False, agora=None):
        with self.crm.db() as con:
            cfg = ler_preferencias(con)
            zona = fuso(cfg["fuso"])
            agora = agora.astimezone(zona) if agora else datetime.now(zona)
            if somente_avisos and not cfg["avisos"]:
                return {"avisos": 0}
            clientes = self.clientes(con)
            tarefas = {}
            originais = {}
            for linha in con.execute("""SELECT t.*, e.jid AS destino_agendado, coalesce(e.habilitado,0) AS enviar_notas,
                                       coalesce(e.status,'') AS envio_notas_status, coalesce(e.em,'') AS envio_notas_em
                                       FROM tarefas t LEFT JOIN tarefas_envio_notas e ON e.tarefa_id=t.id AND e.conta=?
                                       WHERE t.arquivado=0 ORDER BY t.atualizado DESC,t.id""", (self.conta,)):
                tarefa = dict(linha)
                tarefa["enviar_notas"] = bool(tarefa["enviar_notas"])
                destino = tarefa.pop("destino_agendado")
                if pode_gerir_envio(ator) and tarefa["envio_notas_status"] == "agendado":
                    tarefa["envio_notas_final"] = destino.split("@")[0][-4:]
                cliente = clientes.get(tarefa["cliente_id"])
                if visivel(tarefa, cliente, ator):
                    originais[tarefa["id"]] = dict(tarefa)
                    tarefas[tarefa["id"]] = self.apresentar(tarefa, cliente, ator, agora, cfg["avisos"])
            avisos = sum(t["aviso"] for t in tarefas.values())
            if somente_avisos:
                return {"avisos": avisos}
            sugestoes = []
            if ator["conversas"]:
                for s in con.execute("""SELECT * FROM tarefas_sugestoes WHERE estado='pendente'
                                        ORDER BY atualizado DESC,id"""):
                    dados = json.loads(s["dados"])
                    cliente = clientes.get(dados.get("cliente_id"))
                    if s["tarefa_id"] and s["tarefa_id"] not in tarefas:
                        continue
                    if not s["tarefa_id"] and not visivel({}, cliente, ator):
                        continue
                    dados["cliente_nome"] = cliente["nome"] if cliente else dados.get("cliente_nome", "")
                    if s["acao"] == "atualizar":
                        dados["mudancas"] = mudancas_sugeridas(originais[s["tarefa_id"]], dados)
                    sugestoes.append(dict(dados, id=s["id"], revisao=s["revisao"], acao=s["acao"],
                                           tarefa_id=s["tarefa_id"], conversa_jid=s["conversa_jid"], conta_origem=self.conta,
                                           pode_editar=(tarefas[s["tarefa_id"]]["pode_editar"] if s["tarefa_id"]
                                                        else ator["nivel"] >= 2)))
            opcoes = [{"id": c["id"], "nome": c["nome"], "empresa": c["empresa"]} for c in clientes.values()
                      if visivel({}, c, ator)]
        jid, conectado = self.canal_proprio() if pode_gerir_envio(ator) else ("", False)
        return {"tarefas": list(tarefas.values()), "sugestoes": sugestoes, "clientes": opcoes,
                "hoje": agora.date().isoformat(), "em_sete_dias": (agora.date() + timedelta(days=7)).isoformat(),
                "avisos": avisos, "ia_ligada": cfg["ia_ligada"], "editar": ator["nivel"] >= 2,
                "gerir": ator["gestor"], "usuario_atual": ator["id"], "conversas": ator["conversas"],
                "pode_enviar_notas": bool(conectado), "numero_proprio_final": jid.split("@")[0][-4:] if conectado else "",
                "fuso": cfg["fuso"]}

    def _ajustar_envio_notas(self, con, ident, anterior, pedido, canal, agora):
        if not anterior or not anterior["autor_titular"]:
            if pedido is True:
                raise Problema("Só suas tarefas manuais deste número podem enviar notas.")
            return
        status = anterior["status"]
        if status in ("enviando", "enviado", "falhou", "incerto"):
            if (pedido is True and not anterior["habilitado"]) or (pedido is False and status == "enviando"):
                raise Problema("O envio desta tarefa já foi iniciado.", 409)
            if pedido is False:
                con.execute("UPDATE tarefas_envio_notas SET habilitado=0 WHERE tarefa_id=?", (ident,))
            return
        if pedido is False:
            if status == "agendado":
                con.execute("""UPDATE tarefas_envio_notas SET habilitado=0,status='cancelado',em=?
                               WHERE tarefa_id=?""", (agora.astimezone(timezone.utc).isoformat(), ident))
            return
        tarefa = con.execute("SELECT * FROM tarefas WHERE id=?", (ident,)).fetchone()
        if not notas_enviaveis(tarefa, self.conta):
            if pedido is True and status != "agendado":
                raise Problema("Para enviar notas, informe o texto, a data e a hora em uma tarefa sua sem cliente.")
            return  # A alteração da tarefa já cancela o agendamento pelo gatilho.
        jid = anterior["jid"]
        if status != "agendado":
            jid, conectado = canal
            if not conectado or not JID_PROPRIO.fullmatch(jid):
                raise Problema("Conecte seu WhatsApp para agendar o envio.", 409)
            if vencimento(tarefa, agora.tzinfo).astimezone(timezone.utc) <= agora:
                raise Problema("Escolha uma data e hora futuras para enviar as notas.")
        elif pedido is True and canal[0] and canal[0] != jid:
            raise Problema("O número conectado mudou. Cancele o agendamento antes de marcar de novo.", 409)
        elif tarefa["prazo"] < agora.date().isoformat():
            return
        con.execute("""UPDATE tarefas_envio_notas SET jid=?,habilitado=1,status='agendado',em=''
                       WHERE tarefa_id=?""", (jid, ident))

    def _salvar(self, con, campos, anterior, origem, ator, clientes):
        dados = {**(anterior or {}), **(origem or {})}
        for chave in ("titulo", "tipo", "quem_pediu", "empresa", "pessoa", "cliente_nome",
                      "cliente_id", "prazo", "prazo_hora", "urgencia_manual", "situacao", "notas"):
            if chave in campos:
                dados[chave] = campos[chave]
        titulo = texto(dados.get("titulo", ""), 200, "título", True)
        tipo = dados.get("tipo") or ("me_pediram" if not anterior else "")
        situacao = dados.get("situacao") or ("feita" if dados.get("concluida") else "a_fazer")
        manual = dados.get("urgencia_manual", "")
        if tipo not in (*TIPOS, "") or situacao not in SITUACOES or manual not in (*URGENCIAS, ""):
            raise Problema("Confira o tipo, a situação e a urgência.")
        prazo = texto(dados.get("prazo") or "", 10, "prazo")
        hora = texto(dados.get("prazo_hora") or "", 5, "hora do prazo")
        if prazo:
            try:
                if date.fromisoformat(prazo).isoformat() != prazo:
                    raise ValueError
            except ValueError:
                raise Problema("Informe uma data válida.") from None
        if hora and (not prazo or not HORARIO.fullmatch(hora)):
            raise Problema("Informe uma hora válida junto com a data.")
        cliente_id = texto(dados.get("cliente_id") or "", 100, "cliente")
        cliente = clientes.get(cliente_id)
        if cliente_id and (not cliente or (cliente_id != (anterior or {}).get("cliente_id")
                                          and not visivel({}, cliente, ator))):
            raise Problema("Selecione um cliente disponível.")
        responsavel = ator["atribuido"]
        if responsavel is None and (not anterior or not anterior["responsavel"]):
            responsavel = {"id": ator["id"], "nome": ator["nome"]}
        responsavel_id = responsavel["id"] if responsavel else anterior["responsavel_id"]
        nome = responsavel["nome"] if responsavel else anterior["responsavel"]
        detalhes = {k: texto(dados.get(k, ""), 160, k.replace("_", " ")) for k in
                    ("quem_pediu", "empresa", "pessoa", "cliente_nome")}
        detalhes.update(tipo=tipo, situacao=situacao, conta_origem=self.conta,
                        conversa_jid=dados.get("conversa_jid", ""), mensagem_id=dados.get("mensagem_id", ""),
                        responsavel_id=responsavel_id, prazo_hora=hora, urgencia_manual=manual,
                        cobranca=int(bool(dados.get("cobranca"))))
        agora = datetime.now(fuso(ler_preferencias(con)["fuso"]))
        registro = {"entidade": "tarefas", "titulo": titulo, "cliente_id": cliente_id or None, "prazo": prazo,
                    "notas": texto(dados.get("notas", ""), 10_000, "notas"), "responsavel": nome,
                    "concluida": int(situacao == "feita"), "prioridade": urgencia(dict(detalhes, prazo=prazo), agora)}
        if anterior:
            registro["id"] = anterior["id"]
        salvo = self.salvar_crm(registro, conexao=con)
        con.execute("UPDATE tarefas SET " + ",".join(k + "=?" for k in detalhes) + " WHERE id=?",
                    (*detalhes.values(), salvo["id"]))
        return salvo["id"]

    def alterar(self, pedido, ator, agora=None):
        acao = pedido.get("acao")
        if acao not in ("salvar", "aprovar", "descartar"):
            raise Problema("Ação desconhecida.")
        ident = texto(pedido.get("id", ""), 100, "registro")
        campos = pedido.get("campos", {})
        if not isinstance(campos, dict):
            raise Problema("Confira os dados da tarefa.")
        manual_titular = acao == "salvar" and pode_gerir_envio(ator)
        envio_pedido = campos.get("enviar_notas")
        if "enviar_notas" in campos:
            if type(envio_pedido) is not bool:
                raise Problema("Confira a opção de enviar notas.")
            if not manual_titular:
                raise Problema("Só o titular pode mudar o envio de notas.", 403)
        canal = self.canal_proprio() if envio_pedido is True else ("", False)
        with self.crm.db() as con:
            con.execute("BEGIN IMMEDIATE")
            clientes = self.clientes(con)
            sugestao = None
            origem = None
            if acao != "salvar":
                if not ator["conversas"]:
                    raise Problema("Seu perfil não pode revisar sugestões.", 403)
                sugestao = con.execute("SELECT * FROM tarefas_sugestoes WHERE id=?", (ident,)).fetchone()
                if not sugestao:
                    raise Problema("Sugestão indisponível.", 404)
                origem = json.loads(sugestao["dados"])
                origem["conversa_jid"] = sugestao["conversa_jid"]
                origem["mensagem_id"] = origem.get("mensagem_origem", origem.get("mensagem_id", ""))
                ident = sugestao["tarefa_id"]
                if not ident and not visivel({}, clientes.get(origem.get("cliente_id")), ator):
                    raise Problema("Seu perfil não pode revisar esta sugestão.", 403)
            anterior = envio = None
            if ident:
                linha = con.execute("SELECT * FROM tarefas WHERE id=? AND arquivado=0", (ident,)).fetchone()
                if not linha:
                    raise Problema("Tarefa indisponível.", 404)
                anterior = dict(linha)
                if not visivel(anterior, clientes.get(anterior["cliente_id"]), ator, editar=True):
                    raise Problema("Seu perfil não pode alterar esta tarefa.", 403)
                envio = con.execute("SELECT * FROM tarefas_envio_notas WHERE tarefa_id=? AND conta=?",
                                    (ident, self.conta)).fetchone()
            if sugestao and (sugestao["estado"] != "pendente" or pedido.get("revisao") != sugestao["revisao"]):
                raise Problema("A sugestão mudou. Atualize a lista e tente novamente.", 409)
            if acao == "salvar" and anterior and pedido.get("versao") != anterior["atualizado"]:
                raise Problema("A tarefa mudou. Atualize a lista e tente novamente.", 409)
            if acao != "descartar":
                if sugestao and ident:
                    if sugestao["acao"] == "concluir":
                        campos = {**campos, "situacao": "feita"}
                    else:
                        mudancas = mudancas_sugeridas(anterior, origem)
                        anterior["cobranca"] |= mudancas.pop("cobranca", 0)
                        campos = {**mudancas, **campos}
                    origem = None
                ident = self._salvar(con, campos, anterior, origem, ator, clientes)
                if not envio and (not anterior or envio_pedido is True):
                    # Tarefas antigas não registram o autor. O próprio titular precisa optar de novo,
                    # e o registro anterior à edição já precisa identificar uma tarefa manual dele.
                    origem_manual = manual_titular and (
                        not anterior or (tarefa_manual_propria(anterior, self.conta) and not con.execute(
                            "SELECT 1 FROM tarefas_sugestoes WHERE tarefa_id=? LIMIT 1", (ident,)).fetchone()))
                    con.execute("""INSERT INTO tarefas_envio_notas(tarefa_id,conta,autor_titular) VALUES(?,?,?)
                                   ON CONFLICT(tarefa_id) DO NOTHING""", (ident, self.conta, int(origem_manual)))
                    envio = con.execute("SELECT * FROM tarefas_envio_notas WHERE tarefa_id=? AND conta=?",
                                        (ident, self.conta)).fetchone()
                if manual_titular:
                    if envio_pedido is True or (envio and (envio_pedido is False or envio["status"] == "agendado")):
                        zona = fuso(ler_preferencias(con)["fuso"])
                        momento = agora.astimezone(zona) if agora else datetime.now(zona)
                        self._ajustar_envio_notas(con, ident, envio, envio_pedido, canal, momento)
            if sugestao:
                estado = "descartada" if acao == "descartar" else "aprovada"
                con.execute("UPDATE tarefas_sugestoes SET estado=?, tarefa_id=? WHERE id=?",
                            (estado, ident, sugestao["id"]))
            return {"id": ident}


def instalar(handler, g):
    tarefas = Tarefas(g["_crm_domain"], g["CONTA_ID"], g["MSG_DB"], g["numero_normalizar"],
                      canal_proprio=lambda: g["_tarefas_canal_proprio"]())
    g["_tarefas"] = tarefas
    get_anterior, post_anterior = handler.do_GET, handler.do_POST
    pagina = Path(__file__).with_name("tarefas.tpl")

    def ler_pedido(req):
        tamanho = int(req.headers.get("Content-Length", "0"))
        if not 0 < tamanho <= LIMITE_POST:
            raise Problema("Pedido inválido.")
        bruto = req.rfile.read(tamanho)
        dados = json.loads(bruto)
        if not isinstance(dados, dict):
            raise Problema("Pedido inválido.")
        return dados, bruto

    def responder_erro(req, erro, post=False):
        if post:
            req.close_connection = True
        if isinstance(erro, Problema):
            return req.json({"success": False, "erro": str(erro)}, erro.status)
        if isinstance(erro, (OSError, sqlite3.Error)):
            g["registrar"]("tarefas_erro", repetir=300, erro=type(erro).__name__)
            return req.json({"success": False, "erro": "Tarefas indisponíveis. Tente novamente."}, 503)
        return req.json({"success": False, "erro": "Pedido inválido."}, 400)

    def permissao(req, caminho, pedido=None, *, conta=None):
        conta_destino = conta or tarefas.conta
        quem = getattr(req, "_ac_quem", None)
        repasse = req.headers.get(REPASSE)
        # O gateway só encaminha seu próprio cabeçalho. No worker, o repasse chega por loopback.
        if (repasse and conta is None and not getattr(req, "remoto", True) and not getattr(req, "via_proxy", False)
                and req.client_address[0] in ("127.0.0.1", "::1") and quem and quem["tipo"] == "dono"):
            ator = json.loads(base64.b64decode(repasse, validate=True))
        else:
            ator = ator_da_requisicao(req, g, conta_destino, pedido if caminho == ROTA else None)
        exigido = 2 if pedido is not None else 1
        if (caminho == CONFIG and not ator["gestor"]) or ator["nivel"] < exigido:
            raise Problema("Seu perfil não permite esta ação.", 403)
        return ator

    def get(req):
        url = urlsplit(req.path)
        if url.path not in (PAGINA, ROTA, CONFIG, EQUIPE):
            return get_anterior(req)
        if not req.portaria(False):
            return
        try:
            consulta = parse_qs(url.query)
            if url.path == EQUIPE:
                cabecalho = req.headers.get("X-WhatsApp-Account-ID", "").strip()
                parametro = consulta.get("account_id", [""])[0]
                if cabecalho and parametro and cabecalho != parametro:
                    raise Problema("A conta solicitada não corresponde à conta da aba.", 409)
                conta = cabecalho or parametro or tarefas.conta
                ator = permissao(req, url.path, conta=conta)
                pessoas = pessoas_da_conta(g, conta)
                return req.json({"success": True, "pessoas": [p for p in pessoas
                                if not ator["proprio"] or p["id"] == ator["id"]]})
            ator = permissao(req, url.path)
            if url.path == PAGINA:
                html = pagina.read_text(encoding="utf-8").replace("__WA_ACCOUNT_ID__", tarefas.conta)
                return req.enviar(200, html, "text/html; charset=utf-8",
                                  {"Content-Security-Policy": g["csp_com_scripts"](html), "Cache-Control": "no-store"})
            resultado = tarefas.configuracao() if url.path == CONFIG else tarefas.listar(
                ator, somente_avisos=consulta.get("avisos") == ["1"])
            return req.json({"success": True, **resultado})
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            return responder_erro(req, exc)

    def post(req):
        caminho = urlsplit(req.path).path
        if caminho not in (ROTA, CONFIG, EQUIPE):
            return post_anterior(req)
        if not req.portaria(True):
            return
        if caminho == EQUIPE:
            return responder_erro(req, Problema("Use a consulta de responsáveis.", 405), True)
        try:
            pedido, _ = ler_pedido(req)
            ator = permissao(req, caminho, pedido)
            resultado = {"config": tarefas.configurar(pedido)} if caminho == CONFIG else tarefas.alterar(pedido, ator)
            return req.json({"success": True, **resultado})
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            return responder_erro(req, exc, True)

    def autorizar(req, metodo, caminho, conta):
        if caminho not in (PAGINA, ROTA, CONFIG):
            return True
        try:
            pedido = None
            if metodo == "POST":
                pedido, bruto = ler_pedido(req)
                req.rfile = io.BytesIO(bruto)
            ator = permissao(req, caminho, pedido, conta=conta)
            req._repasse_cabecalhos = {REPASSE: base64.b64encode(json.dumps(ator).encode()).decode()}
            return True
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            responder_erro(req, exc, metodo == "POST")
            return False

    rota_anterior = g.get("_rota_por_conta")
    g["_rota_por_conta"] = lambda caminho: caminho == PAGINA or (rota_anterior and rota_anterior(caminho))
    g.setdefault("_autorizadores_repasse", []).append(autorizar)
    handler.do_GET, handler.do_POST = get, post
    return tarefas
