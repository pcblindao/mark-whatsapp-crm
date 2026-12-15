"""Ferramentas de atendimento para o MCP do titular, no painel que recebeu a chamada.

O transporte confere autenticação, assinatura, módulos e escopos antes de executar.
Os adaptadores só aceitam os campos publicados e usam os serviços da instância local.
"""

import re
from functools import wraps
from pathlib import Path
from threading import Lock


JID = r"^[0-9A-Za-z][0-9A-Za-z:._-]{0,99}@[a-z][a-z0-9.]{0,31}$"
GRUPO = r"^[0-9]{5,25}(-[0-9]{5,15})?@g\.us$"
HORARIO = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
PERFIL = {
    "nome": 80, "objetivo": 3000, "tom": 300, "base": 60_000, "limites": 4000,
    "transferencia": 1000, "aviso": 600,
}


def _texto(maximo, minimo=1, *, padrao=None):
    regra = {"type": "string", "minLength": minimo, "maxLength": maximo}
    if padrao is not None:
        regra["pattern"] = padrao
    return regra


def _inteiro(minimo, maximo):
    return {"type": "integer", "minimum": minimo, "maximum": maximo}


def _lista(itens, minimo, maximo):
    return {"type": "array", "items": itens, "minItems": minimo, "maxItems": maximo}


def _objeto(propriedades, obrigatorios=()):
    return {"type": "object", "properties": propriedades, "required": list(obrigatorios),
            "additionalProperties": False}


def _validar(valor, regra, campo):
    tipo = regra["type"]
    if tipo == "object" and type(valor) is dict:
        props = regra["properties"]
        if set(valor) <= props.keys() and set(regra["required"]) <= valor.keys():
            for chave, item in valor.items():
                _validar(item, props[chave], chave)
            return
    if tipo == "array" and type(valor) is list and regra["minItems"] <= len(valor) <= regra["maxItems"]:
        for item in valor:
            _validar(item, regra["items"], campo)
        return
    if tipo == "integer" and type(valor) is int and regra["minimum"] <= valor <= regra["maximum"]:
        return
    if tipo == "string" and type(valor) is str and regra["minLength"] <= len(valor) <= regra["maxLength"]:
        if ("\x00" not in valor and (not regra["minLength"] or valor.strip())
                and ("pattern" not in regra or re.fullmatch(regra["pattern"], valor))):
            try:
                valor.encode("utf-8")
            except UnicodeEncodeError:
                pass
            else:
                return
    raise ValueError(f"Campo inválido ou incompleto: {campo}.")


def _campos(item, *nomes):
    return {nome: item[nome] for nome in nomes if nome in item}


def _pagina(itens, args, converter):
    inicio = args.get("inicio", 0)
    fim = inicio + args.get("limite", 30)
    return {"itens": [converter(x) for x in itens[inicio:fim]],
            "proximo_inicio": fim if fim < len(itens) else None}


def _buscar(itens, id_):
    item = next((x for x in itens if x["id"] == id_), None)
    if item is None:
        raise FileNotFoundError("Registro não encontrado nesta conta.")
    return item


def _agente_resumo(item):
    return _campos(item, "id", "nome", "ativo", "revisao", "modo", "canais", "numero_whatsapp")


def _agente_perfil(item):
    return {**_agente_resumo(item), **_campos(item, *PERFIL)}


def _rascunho(item):
    return _campos(item, "id", "jid", "texto", "criado", "editado")


def _automacao(item):
    return {**_campos(item, "id", "nome", "ativo", "atualizado"),
            "gatilhos": [x["tipo"] for x in item.get("gatilhos", []) if "tipo" in x],
            "blocos": len(item.get("nos", []))}


def _campanha_resumo(item):
    return {**_campos(item, "id", "nome", "ativo", "atualizado", "dias", "horarios"),
            "quantidade_grupos": len(item.get("grupos", []))}


def _campanha_detalhe(item):
    return {**_campanha_resumo(item), **_campos(item, "grupos", "variacoes", "modo_variacao",
                                               "inicio", "fim", "horarios_grupo", "silencio"),
            "tem_midia": bool(item.get("midia"))}


def _mensagem(item):
    out = _campos(item, "id", "hora", "quando", "eu", "remetente", "midia", "status", "apagada")
    for campo in ("texto", "transcricao"):
        if isinstance(item.get(campo), str):
            out[campo] = "" if item.get("apagada") else item[campo][:4000]
    return out


def ferramentas(g):
    lista = []
    paginacao = {"inicio": _inteiro(0, 100_000), "limite": _inteiro(1, 50)}
    jid = _texto(120, padrao=JID)
    uuid = _texto(32, padrao=r"^[0-9a-f]{32}$")
    id_rascunho = _texto(12, padrao=r"^[0-9a-f]{12}$")
    texto = _texto(4000)
    campos_perfil = {k: _texto(n, 1 if k in ("nome", "objetivo") else 0) for k, n in PERFIL.items()}

    def publicar(area, nome, descricao, campos, obrigatorios=(), *, escrita=False):
        schema = _objeto(campos, obrigatorios)

        def registrar(funcao):
            @wraps(funcao)
            def executar(args):
                _validar(args, schema, "argumentos")
                return funcao(args)

            lista.append({"name": nome, "description": descricao, "inputSchema": schema,
                          "area": area, "escrita": escrita, "executar": executar})
            return funcao
        return registrar

    def conversas_visiveis():
        return [item for item in g["api_chats"]() if not item.get("oculto")]

    def exigir_conversa(jid_):
        if not any(x["jid"] == jid_ for x in conversas_visiveis()) or not g["jid_conhecido"](jid_):
            raise FileNotFoundError("Conversa não encontrada nesta conta. Use conversas_listar.")

    @publicar("conversas", "conversas_listar", "Lista conversas visíveis do WhatsApp deste painel.",
              {**paginacao, "busca": _texto(100)})
    def conversas_listar(args):
        busca = args.get("busca", "").strip().casefold()
        chats = [x for x in conversas_visiveis() if busca in x["jid"].casefold()
                 or busca in x.get("nome", "").casefold()]
        return _pagina(chats, args, lambda x: _campos(x, "jid", "nome", "tipo", "hora", "naolidas", "arquivado"))

    @publicar("conversas", "conversas_mensagens", "Lê até 50 mensagens de uma conversa visível. "
              "Para ler mensagens anteriores, use o ID da mensagem mais antiga da página como antes.",
              {"jid": jid, "limite": _inteiro(1, 50), "antes": _texto(120)}, ("jid",))
    def conversas_mensagens(args):
        jid_ = args["jid"]
        exigir_conversa(jid_)
        limite = args.get("limite", 30)
        # Serviço de mensagens anterior à junção de ligações gravadas.
        dados = g["_lg_am0"](jid_, limite, "", args.get("antes", ""))
        itens = [m for m in dados["mensagens"] if not m.get("ligacao")][-limite:]
        return {"jid": jid_, "mensagens": [_mensagem(m) for m in itens],
                "mais": dados.get("mais", dados["total"] > len(itens)) and bool(itens)}

    @publicar("conversas", "conversas_rascunhos_listar", "Lista os rascunhos da fila de aprovação.",
              {**paginacao, "jid": jid})
    def rascunhos_listar(args):
        jid_ = args.get("jid")
        visiveis = {x["jid"] for x in conversas_visiveis()}
        itens = [x for x in g["rascunhos_listar"]()["rascunhos"]
                 if x["jid"] in visiveis and (jid_ is None or x["jid"] == jid_)]
        return _pagina(itens, args, _rascunho)

    @publicar("conversas", "conversas_rascunho_criar", "Cria texto na fila de aprovação de uma conversa visível.",
              {"jid": jid, "texto": texto}, ("jid", "texto"), escrita=True)
    def rascunho_criar(args):
        exigir_conversa(args["jid"])
        out = g["rascunhos_salvar"]({**args, "acao": "criar", "origem": "mcp"})
        return {"rascunho": _rascunho(out["rascunho"]), "novo": out["novo"]}

    @publicar("conversas", "conversas_rascunho_editar", "Atualiza o texto de um rascunho da fila de aprovação.",
              {"id": id_rascunho, "texto": texto}, ("id", "texto"), escrita=True)
    def rascunho_editar(args):
        anterior = _buscar(g["rascunhos_listar"]()["rascunhos"], args["id"])
        exigir_conversa(anterior["jid"])
        out = g["rascunhos_salvar"]({**args, "acao": "editar"})
        return {"rascunho": _rascunho(out["rascunho"])}

    caminho_agentes = Path(g["AQUI"]) / "agentes.db"
    lock_lojas = Lock()
    lojas = {}

    def agentes_loja():
        with lock_lojas:
            if "agentes" not in lojas:
                lojas["agentes"] = g["_agentes_mod"].Agentes(caminho_agentes)
            return lojas["agentes"]

    def agentes_locais():
        return agentes_loja().listar() if caminho_agentes.is_file() else []

    @publicar("agentes", "agentes_listar", "Lista agentes e suas revisões neste painel.", paginacao)
    def agentes_listar(args):
        return _pagina(agentes_locais(), args, _agente_resumo)

    @publicar("agentes", "agentes_perfil", "Lê o perfil e os textos cadastrados de um agente local.",
              {"id": uuid}, ("id",))
    def agentes_perfil(args):
        return {"agente": _agente_perfil(_buscar(agentes_locais(), args["id"]))}

    @publicar("agentes", "agentes_rascunho_criar", "Cria um agente inativo em modo revisão.",
              campos_perfil, ("nome", "objetivo"), escrita=True)
    def agentes_criar(args):
        cfg = g["_agentes_mod"].validar({**args, "modo": "revisao"}, [], rascunho=True)
        return {"agente": _agente_perfil(agentes_loja().salvar(cfg, "", 0))}

    @publicar("agentes", "agentes_rascunho_editar", "Atualiza os textos do perfil de um agente inativo.",
              {"id": uuid, "revisao": _inteiro(1, 2**31), "perfil": _objeto(campos_perfil)},
              ("id", "revisao", "perfil"), escrita=True)
    def agentes_editar(args):
        if not args["perfil"]:
            raise ValueError("Informe pelo menos um campo do perfil.")
        atual = _buscar(agentes_locais(), args["id"])
        if atual["ativo"] or atual["revisao"] != args["revisao"]:
            raise ValueError("O agente está ativo ou mudou. Consulte a revisão atual no painel.")
        # A edição textual preserva o modelo já salvo, mesmo desconectado.
        modelo = {"provedor": atual.get("provedor", ""), "modelo": atual.get("modelo", "")}
        cfg = g["_agentes_mod"].validar({**atual, **args["perfil"]}, [modelo], rascunho=True)
        item = agentes_loja().salvar(cfg, args["id"], args["revisao"])
        return {"agente": _agente_perfil(item)}

    @publicar("ia", "ia_status", "Mostra os provedores locais de IA e o estado da conexão.", {})
    def ia_status(_):
        config = g["ia_config_publica"]()
        return {**_campos(config, "provedor", "reserva", "ativa"),
                "opcoes": [_campos(x, "id", "nome", "conectada") for x in config.get("opcoes", [])]}

    @publicar("automacoes", "automacoes_listar", "Lista fluxos, estado e tipos de gatilho.", paginacao)
    def automacoes_listar(args):
        return _pagina(g["_fx_dados"]()["fluxos"], args, _automacao)

    @publicar("automacoes", "automacoes_rascunho_criar", "Cria um fluxo desligado para revisão no painel. "
              "O desenho usa palavras-chave em mensagens recebidas e uma ação de rascunho.",
              {"nome": _texto(80), "palavras": _lista(_texto(40), 1, 40), "texto": texto},
              ("nome", "palavras", "texto"), escrita=True)
    def automacoes_criar(args):
        fluxo = {"nome": args["nome"], "ativo": False, "envio": {"permitido": False},
                 "gatilho": {"tipo": "mensagem", "palavras": args["palavras"]},
                 "acoes": [{"tipo": "rascunho", "para": "cliente", "texto": args["texto"]}]}
        return {"fluxo": _automacao(g["fx_post"]({"acao": "salvar", "fluxo": fluxo})["fluxo"])}

    @publicar("campanhas", "campanhas_listar", "Lista as campanhas locais e seus horários.", paginacao)
    def campanhas_listar(args):
        return _pagina(g["_camp_ro"]()["lista"], args, _campanha_resumo)

    @publicar("campanhas", "campanhas_detalhar", "Lê os grupos, horários e textos de uma campanha local.",
              {"id": _texto(12, padrao=r"^[0-9a-f]{12}$")}, ("id",))
    def campanhas_detalhar(args):
        return {"campanha": _campanha_detalhe(_buscar(g["_camp_ro"]()["lista"], args["id"]))}

    @publicar("campanhas", "campanhas_rascunho_criar", "Cria uma campanha de texto pausada. "
              "Use identificadores de grupos locais e horários em HH:MM.",
              {"nome": _texto(60), "variacoes": _lista(texto, 1, 10),
               "grupos": _lista(_texto(46, padrao=GRUPO), 1, 20),
               "horarios": _lista(_texto(5, padrao=HORARIO), 1, 24),
               "dias": _lista(_inteiro(0, 6), 1, 7)},
              ("nome", "variacoes", "grupos", "horarios"), escrita=True)
    def campanhas_criar(args):
        out = g["campanhas_post"]({**args, "acao": "criar", "ativo": False})
        return {"campanha": _campanha_detalhe(out["campanha"])}

    @publicar("oficial", "oficial_numeros_listar", "Lista os canais de WhatsApp oficial cadastrados localmente.",
              paginacao)
    def oficiais_listar(args):
        return _pagina(g["_whatsapp_oficial"].numeros_conversas(), args, lambda x: _campos(x, "id", "nome"))

    @publicar("oficial", "oficial_conversas_listar", "Lista as conversas gravadas localmente de um número oficial.",
              {**paginacao, "numero_id": uuid}, ("numero_id",))
    def oficiais_conversas(args):
        oficial = g["_whatsapp_oficial"]
        id_ = args["numero_id"]
        _buscar(oficial.numeros_conversas(), id_)
        return _pagina(oficial.conversas([id_]), args,
                       lambda x: _campos(x, "numero_id", "canal", "telefone", "nome", "quando"))

    @publicar("oficial", "oficial_mensagens", "Lê mensagens gravadas localmente de uma conversa oficial.",
              {"numero_id": uuid, "telefone": _texto(20, padrao=r"^[0-9]{5,20}$"),
               "limite": _inteiro(1, 50), "antes": _inteiro(1, 2**63 - 1)}, ("numero_id", "telefone"))
    def oficiais_mensagens(args):
        limite = args.get("limite", 30)
        dados = g["_whatsapp_oficial"].mensagens(args["numero_id"], args["telefone"], limite, args.get("antes"))
        return {"mensagens": [_mensagem(x) for x in dados["mensagens"][-limite:]], "mais": dados["mais"]}

    @publicar("sociais", "sociais_canais_listar", "Lista as conexões sociais do titular gravadas neste painel.",
              paginacao)
    def sociais_listar(args):
        with lock_lojas:
            if "sociais" not in lojas:
                lojas["sociais"] = g["_social_mod"].CanaisSociais(Path(g["AQUI"]))
            sociais = lojas["sociais"]
        estado = sociais.estado("dono")
        return {**_pagina(estado["contas"], args, lambda x: _campos(x, "id", "canal", "nome", "expira")),
                "canais": [_campos(x, "id", "nome", "configurado") for x in estado["canais"]]}

    return lista
