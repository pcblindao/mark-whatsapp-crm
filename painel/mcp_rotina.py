"""Ferramentas locais de rotina. O transporte autoriza o titular, módulo e escopos."""
from copy import deepcopy
from datetime import date, datetime
import re
import sqlite3

if __package__:
    from . import tarefas
else:
    import tarefas


def _texto(tamanho, *, vazio=True, padrao=None):
    campo = {"type": "string", "maxLength": tamanho}
    if not vazio:
        campo["minLength"] = 1
    if padrao is not None:
        campo["pattern"] = padrao
    return campo


def _inteiro(minimo, maximo):
    return {"type": "integer", "minimum": minimo, "maximum": maximo}


def _opcoes(*valores):
    return {"type": "string", "enum": list(valores)}


_ID = _texto(100, vazio=False)
_VERSAO = _texto(64)
_DATA = _texto(10, padrao=r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2})?")
_INSTANTE = _texto(25, vazio=False, padrao=(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
))
_LISTA = {"pagina": dict(_inteiro(1, 10_000), default=1),
          "limite": dict(_inteiro(1, 50), default=25), "id": _ID}
_TAREFA = {
    "titulo": _texto(200, vazio=False), "tipo": _opcoes(*tarefas.TIPOS),
    "situacao": _opcoes(*tarefas.SITUACOES), "prazo": _DATA,
    "prazo_hora": _texto(5, padrao=r"(?:(?:[01][0-9]|2[0-3]):[0-5][0-9])?"),
    "urgencia_manual": _opcoes("", *tarefas.URGENCIAS), "notas": _texto(10_000),
    "cliente_id": _texto(100), "responsavel_id": _ID,
    "quem_pediu": _texto(160), "empresa": _texto(160), "pessoa": _texto(160),
}
_REUNIAO = {
    "titulo": _texto(200, vazio=False), "inicio_iso": _INSTANTE,
    "duracao_min": _inteiro(5, 480), "observacoes": _texto(2000),
}
_TELEFONE = _texto(16, padrao=r"(?:\+?[1-9][0-9]{9,14})?")
_EMAIL = _texto(254, padrao=r"(?:[^\s@]+@[^\s@]+\.[^\s@]+)?")
_CONTATO = {
    "nome": _texto(200, vazio=False), "telefone": _TELEFONE, "email": _EMAIL,
    "empresa": _texto(200), "notas": _texto(3000),
}
_CHAVE_CONTATO = _texto(90, vazio=False, padrao=r"(?:local:[0-9a-f]{32}|wa:[0-9]{1,32}@(s\.whatsapp\.net|lid))")
_CLIENTE = {**_CONTATO, "responsavel": _texto(200), "origem": _texto(160)}
_OPORTUNIDADE = {
    "titulo": _texto(200, vazio=False), "cliente_id": _texto(100), "funil_id": _ID,
    "etapa": _texto(200, vazio=False), "valor_centavos": _inteiro(0, 100_000_000_000),
    "responsavel": _texto(200), "notas": _texto(3000), "previsao": _DATA,
    "motivo_perda": _texto(80),
}


def _validar(args, campos, obrigatorios, minimo):
    if not isinstance(args, dict) or args.keys() - campos.keys():
        raise ValueError("Informe somente os argumentos da ferramenta.")
    if not obrigatorios <= args.keys() or len(args) < minimo:
        raise ValueError("Preencha os campos obrigatórios e informe os dados da alteração.")
    dados = {}
    for chave, valor in args.items():
        regra = campos[chave]
        if regra["type"] == "integer":
            valido = type(valor) is int and regra["minimum"] <= valor <= regra["maximum"]
        elif "enum" in regra:
            valido = isinstance(valor, str) and valor in regra["enum"]
        else:
            valido = (isinstance(valor, str) and len(valor) <= regra["maxLength"]
                      and len(valor.strip()) >= regra.get("minLength", 0)
                      and "\x00" not in valor
                      and not any(0xD800 <= ord(c) <= 0xDFFF for c in valor)
                      and ("pattern" not in regra or re.fullmatch(regra["pattern"], valor)))
            if valido:
                valor = valor.strip()
        if not valido:
            raise ValueError(f"Confira o campo {chave}.")
        dados[chave] = valor
    return dados


def _validar_data(valor, campo):
    if valor:
        try:
            date.fromisoformat(valor)
        except ValueError:
            raise ValueError(f"Informe uma data válida em {campo}.") from None


def _instante(valor):
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).isoformat()
    except ValueError:
        raise ValueError("Informe uma data e hora em ISO 8601 com fuso.") from None


def _pagina(d):
    pagina, limite = d.get("pagina", 1), d.get("limite", 25)
    return pagina, limite, (pagina - 1) * limite


def _resultado(linhas, pagina, limite):
    proxima = pagina + 1 if len(linhas) > limite and pagina < 10_000 else None
    return {"itens": linhas[:limite], "pagina": pagina, "proxima_pagina": proxima}


def _campos(registro, nomes):
    return {k: registro[k] for k in nomes}


def _buscar(con, tabela, colunas, filtros, d):
    """Use apenas tabelas, colunas e expressões fixadas pelo adaptador."""
    _, limite, offset = _pagina(d)
    clausulas, valores = ["arquivado=0"], []
    for expressao, valor in filtros:
        if valor is not None:
            clausulas.append(expressao)
            valores.append(valor)
    return con.execute(
        f"SELECT {colunas} FROM {tabela} WHERE " + " AND ".join(clausulas)
        + " ORDER BY atualizado DESC,id LIMIT ? OFFSET ?", (*valores, limite + 1, offset))


def ferramentas(g):
    """Descreve as operações MCP. Chame executar só no worker autorizado da conta."""
    ferramentas_locais = []

    def adicionar(area, nome, descricao, campos, funcao, *, escrita=False, requer=(), minimo=0):
        obrigatorios = frozenset(requer)
        esquema = {"type": "object", "properties": deepcopy(campos), "additionalProperties": False}
        if requer:
            esquema["required"] = list(requer)
        if minimo:
            esquema["minProperties"] = minimo

        def executar(args):
            dados = _validar(args, campos, obrigatorios, minimo)
            try:
                return funcao(dados)
            except (OSError, sqlite3.Error, KeyError):
                raise RuntimeError(f"O serviço de {area} está indisponível neste momento.") from None

        ferramentas_locais.append({"name": f"{area}_{nome}", "description": descricao,
                                  "inputSchema": esquema, "area": area, "escrita": escrita,
                                  "executar": executar})

    def tarefas_locais():
        modulo = g["_tarefas"]
        if modulo.conta != g["CONTA_ID"] or modulo.crm is not g["_crm_domain"]:
            raise RuntimeError("Tarefas indisponíveis para esta conta.")
        return modulo

    def ator_tarefa(d):
        pessoas = tarefas.pessoas_da_conta(g, g["CONTA_ID"])
        atribuido = None
        if "responsavel_id" in d:
            atribuido = next((p for p in pessoas if p["id"] == d["responsavel_id"]), None)
            if atribuido is None:
                raise ValueError("Selecione um responsável ativo deste número.")
        return dict(pessoas[0], nivel=3, gestor=True, proprio=False, conversas=False, atribuido=atribuido)

    def listar_tarefas(d):
        modulo = tarefas_locais()
        pagina, limite, _ = _pagina(d)
        campos = ("id", "atualizado", "titulo", "tipo", "situacao", "prazo", "prazo_hora",
                  "urgencia", "urgencia_manual", "notas", "cliente_id", "responsavel", "responsavel_id",
                  "quem_pediu", "empresa", "pessoa", "atrasada")
        with modulo.crm.db() as con:
            cfg = tarefas.ler_preferencias(con)
            agora = datetime.now(tarefas.fuso(cfg["fuso"]))
            ator = {"proprio": False, "nivel": 1, "conversas": False}
            situacao = "CASE WHEN concluida THEN 'feita' ELSE coalesce(nullif(situacao,''),'a_fazer') END"
            linhas = _buscar(con, "tarefas", "*", (
                ("coalesce(conta_origem,'') IN ('',?)", modulo.conta),
                ("id=?", d.get("id")), (situacao + "=?", d.get("situacao")),
                ("cliente_id=?", d.get("cliente_id")),
            ), d)
            itens = [_campos(modulo.apresentar(dict(r), None, ator, agora, False), campos) for r in linhas]
        return _resultado(itens, pagina, limite)

    def salvar_tarefa(d):
        modulo = tarefas_locais()
        ident, versao = d.pop("id", ""), d.pop("versao", "")
        if ident:
            with modulo.crm.db() as con:
                if not con.execute("""SELECT 1 FROM tarefas WHERE id=? AND arquivado=0
                                      AND coalesce(conta_origem,'') IN ('',?)""", (ident, modulo.conta)).fetchone():
                    raise ValueError("Tarefa indisponível.")
        _validar_data(d.get("prazo"), "prazo")
        if d.get("prazo") == "":
            d.setdefault("prazo_hora", "")
        return modulo.alterar({"acao": "salvar", "id": ident, "versao": versao, "campos": d}, ator_tarefa(d))

    adicionar("tarefas", "listar", "Liste tarefas ativas por ID, situação ou cliente. Atualizado é a versão para editar.",
              {**_LISTA, "situacao": _TAREFA["situacao"], "cliente_id": _ID}, listar_tarefas)
    adicionar("tarefas", "criar", "Crie uma tarefa no módulo, com prazo opcional (AAAA-MM-DD).",
              _TAREFA, salvar_tarefa, escrita=True, requer=("titulo",))
    adicionar("tarefas", "editar", "Edite uma tarefa pelo ID e pela versão retornada em atualizado.",
              {"id": _ID, "versao": _VERSAO, **_TAREFA}, salvar_tarefa, escrita=True,
              requer=("id", "versao"), minimo=3)

    def listar_agenda(d):
        agenda = g["_agendamento_domain"]
        pagina, limite, offset = _pagina(d)
        inicio = _instante(d["inicio"]) if "inicio" in d else None
        fim = _instante(d["fim"]) if "fim" in d else None
        if inicio and fim and datetime.fromisoformat(inicio) >= datetime.fromisoformat(fim):
            raise ValueError("O fim do período precisa ser depois do início.")
        itens = agenda.reunioes_locais(limite=limite + 1, offset=offset, inicio=inicio, fim=fim, ident=d.get("id"))
        return _resultado(itens, pagina, limite)

    def salvar_reuniao(d):
        agenda = g["_agendamento_domain"]
        ident = d.pop("id", None)
        if "inicio_iso" in d:
            d["inicio_iso"] = _instante(d["inicio_iso"])
        if ident:
            return agenda.editar_reuniao_local(ident, d)
        r = agenda.agir(d, quem={"tipo": "dono"}, somente_local=True)
        return {"id": r["reuniao"]["id"]}

    adicionar("agenda", "listar", "Liste reuniões da agenda do titular por ID ou período (início incluso e fim exclusivo, com fuso).",
              {**_LISTA, "inicio": _INSTANTE, "fim": _INSTANTE}, listar_agenda)
    adicionar("agenda", "criar", "Crie uma reunião local do titular. Informe início em ISO 8601 com fuso.",
              _REUNIAO, salvar_reuniao, escrita=True, requer=("titulo", "inicio_iso"))
    adicionar("agenda", "editar", "Edite dados de uma reunião local. Reuniões do Google ou com lembrete pendente são editadas no painel.",
              {"id": _ID, **_REUNIAO, "status": _opcoes("agendada", "concluida")},
              salvar_reuniao, escrita=True, requer=("id",), minimo=2)

    def listar_contatos(d):
        pagina = d.get("pagina", 1)
        agenda = g["_agenda_domain"]
        dados = agenda.listar(d.get("busca", ""), pagina=pagina, incluir_crm=False)
        campos = ("chave", "nome", "telefone", "email", "empresa", "notas")
        return {"itens": [_campos(item, campos) for item in dados["contatos"]], "pagina": pagina,
                "proxima_pagina": pagina + 1 if pagina * dados["limite"] < dados["total"] and pagina < 10_000 else None}

    def normalizar_telefone(d):
        if d.get("telefone"):
            d["telefone"] = g["numero_normalizar"]("+" + d["telefone"].lstrip("+"))
            if not d["telefone"]:
                raise ValueError("Informe um telefone com código do país e DDD.")

    def salvar_contato(d):
        normalizar_telefone(d)
        resultado = g["_agenda_domain"].salvar({"acao": "salvar", **d}, somente_contatos=True)
        if g.get("_nomes_cache"):
            g["_nomes_cache"]["t"] = 0
        return {"chave": resultado["chave"]}

    adicionar("contatos", "listar", "Busque contatos salvos no painel ou no WhatsApp. Até 50 por página.",
              {"busca": _texto(150), "pagina": _LISTA["pagina"]}, listar_contatos)
    adicionar("contatos", "criar", "Salve um contato no painel. Use telefone com código do país e DDD.",
              {**_CONTATO, "telefone": _texto(16, vazio=False, padrao=r"\+?[1-9][0-9]{9,14}")},
              salvar_contato, escrita=True, requer=("nome", "telefone"))
    adicionar("contatos", "editar", "Edite um contato pela chave retornada na lista. Números do WhatsApp são mantidos.",
              {"chave": _CHAVE_CONTATO, **_CONTATO}, salvar_contato, escrita=True, requer=("chave",), minimo=2)

    def listar_crm(d, entidade, campos, busca, filtros=()):
        pagina, limite, _ = _pagina(d)
        busca_expr = " || ' ' || ".join(f"coalesce({coluna},'')" for coluna in busca)
        with g["_crm_domain"].db() as con:
            con.create_function("mcp_normalizar", 1, tarefas.normalizar)
            linhas = _buscar(con, entidade, ",".join(campos), (
                ("id=?", d.get("id")),
                (f"instr(mcp_normalizar({busca_expr}),?)>0", tarefas.normalizar(d["busca"]) if "busca" in d else None),
                *filtros,
            ), d)
            return _resultado(list(map(dict, linhas)), pagina, limite)

    def salvar_crm(d, entidade):
        normalizar_telefone(d)
        if d.get("responsavel") and d["responsavel"] not in g["usuarios_do_painel"]():
            raise ValueError("Selecione um responsável ativo deste número.")
        _validar_data(d.get("previsao"), "previsão")
        crm = g["_crm_domain"]
        pedido = dict(d, entidade=entidade)
        if d.get("versao") == "":
            # Registros antigos podem ter versão vazia, que o CRM trata como ausência de versão.
            with crm.db() as con:
                con.execute("BEGIN IMMEDIATE")
                r = con.execute(f"SELECT atualizado FROM {entidade} WHERE id=? AND arquivado=0", (d["id"],)).fetchone()
                if not r or r["atualizado"] != "":
                    raise ValueError("O registro está indisponível ou foi alterado. Consulte novamente.")
                return {"id": crm.salvar(pedido, conexao=con)["id"]}
        return {"id": crm.salvar(pedido)["id"]}

    def listar_funis(_):
        crm = g["_crm_domain"]
        with crm.db() as con:
            cfg = crm.config(con)
        return {"funil_padrao": cfg["funil_padrao"], "itens": [
            {"id": funil["id"], "nome": funil["nome"], "etapas": [
                _campos(etapa, ("nome", "tipo")) for etapa in funil["etapas"]
            ]} for funil in cfg["funis"]
        ]}

    def listar_clientes(d):
        return listar_crm(d, "clientes", ("id", "atualizado", *_CLIENTE), ("nome", "empresa", "email", "telefone"))

    def listar_oportunidades(d):
        return listar_crm(d, "oportunidades", ("id", "atualizado", *_OPORTUNIDADE), ("titulo",), (
            ("cliente_id=?", d.get("cliente_id")),
            ("funil_id=?", d.get("funil_id")),
            ("etapa=?", d.get("etapa")),
        ))

    adicionar("crm", "listar_funis", "Consulte o ID dos funis e os nomes das etapas do CRM.", {}, listar_funis)
    for entidade, campos, listar, chave, extras in (
        ("clientes", _CLIENTE, listar_clientes, "nome", {}),
        ("oportunidades", _OPORTUNIDADE, listar_oportunidades, "titulo",
         {"cliente_id": _ID, "funil_id": _ID, "etapa": _OPORTUNIDADE["etapa"]}),
    ):
        singular = "cliente" if entidade == "clientes" else "oportunidade"
        adicionar("crm", f"listar_{entidade}", f"Consulte {entidade} do CRM. Atualizado é a versão para editar.",
                  {**_LISTA, "busca": _texto(150), **extras}, listar)
        adicionar("crm", f"criar_{singular}", f"Crie um registro de {singular} no CRM.",
                  campos, lambda d, entidade=entidade: salvar_crm(d, entidade), escrita=True, requer=(chave,))
        adicionar("crm", f"editar_{singular}", f"Edite um registro de {singular} pelo ID e pela versão em atualizado.",
                  {"id": _ID, "versao": _VERSAO, **campos}, lambda d, entidade=entidade: salvar_crm(d, entidade),
                  escrita=True, requer=("id", "versao"), minimo=3)

    return ferramentas_locais
