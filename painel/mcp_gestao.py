"""Adaptadores locais de gestão para o MCP.

O chamador autentica o titular e verifica produto, módulo e escopo a cada
execução. Os adaptadores usam os serviços e o armazenamento do painel local.
"""

import json
import math
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import hotel
import prospeccao


_TAMANHO = 30
_PAGINA = {"type": "integer", "minimum": 1, "maximum": 1000, "default": 1}
_ID = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
_EMPRESA = {"type": "string", "pattern": r"^(?:[A-Z0-9]{12}[0-9]{2}|web-[0-9a-f]{32})$"}
_RELATORIO = {"type": "string", "pattern": r"^[0-9a-f]{32}$"}
_CAMPOS_EMPRESA = (*prospeccao.CAMPOS, "fonte", "confirmado", "situacao", "salvo", "bloqueado")
_CAMPOS_RELATORIO = ("id", "titulo", "de", "ate", "modelo")
_METRICAS_ANUNCIOS = ("gasto", "impressoes", "cliques", "leads", "conversas", "conversoes",
                     "resultados", "receita", "ctr", "cpc", "custo_resultado", "roas")


def _texto(maximo, minimo=0):
    return {"type": "string", "minLength": minimo, "maxLength": maximo}


def _opcoes(valores):
    return {"type": "string", "enum": list(valores)}


def _validar(args, campos, obrigatorios):
    if not isinstance(args, dict) or not args.keys() <= campos.keys():
        raise ValueError("Argumentos inválidos para esta ferramenta.")
    if not obrigatorios <= args.keys():
        raise ValueError("Preencha os campos obrigatórios.")
    limpos = {}
    for nome, valor in args.items():
        regra = campos[nome]
        tipo = regra["type"]
        if tipo == "integer":
            valido = type(valor) is int and regra["minimum"] <= valor <= regra["maximum"]
        elif tipo == "boolean":
            valido = type(valor) is bool
        else:
            valido = (isinstance(valor, str) and (not valor or valor.isprintable())
                      and len(valor) <= regra.get("maxLength", 100))
            if valido:
                valido = (len(valor.strip()) >= regra.get("minLength", 0)
                          and ("pattern" not in regra or re.fullmatch(regra["pattern"], valor))
                          and ("enum" not in regra or valor in regra["enum"]))
                valor = valor.strip()
        if not valido:
            raise ValueError(f"Confira o campo {nome}.")
        limpos[nome] = valor
    return limpos


def _ferramenta(area, sufixo, descricao, executar, campos, *, obrigatorios=(), um_de=(), escrita=False):
    requeridos = frozenset(obrigatorios)
    esquema = {"type": "object", "properties": campos, "required": list(obrigatorios), "additionalProperties": False}
    if um_de:
        esquema["anyOf"] = [{"required": [campo]} for campo in um_de]

    def execucao(args):
        limpos = _validar(args, campos, requeridos)
        if um_de and not limpos.keys() & set(um_de):
            raise ValueError(f"Preencha pelo menos um destes campos: {', '.join(um_de)}.")
        try:
            return executar(limpos)
        except FileNotFoundError:
            raise ValueError("Registro não encontrado.") from None
        except PermissionError:
            raise PermissionError("A operação não está disponível para este perfil.") from None
        except (OSError, sqlite3.Error, json.JSONDecodeError, UnicodeError):
            raise RuntimeError("Os dados locais estão indisponíveis. Tente novamente.") from None

    return {
        "name": f"{area}_{sufixo}", "description": descricao, "area": area, "escrita": escrita,
        "inputSchema": esquema,
        "executar": execucao,
    }


def _campos(registro, permitidos):
    return {campo: registro[campo] for campo in permitidos if campo in registro}


def _pagina_local(arquivo, consulta, parametros, pagina, chave):
    # As rotas web de gestão materializam listas completas e podem fazer
    # sincronizações. As consultas fixas do MCP só abrem o banco para leitura.
    linhas = []
    caminho = Path(arquivo).resolve()
    if caminho.is_file():
        with closing(sqlite3.connect(caminho.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            linhas = db.execute(consulta + " LIMIT ? OFFSET ?",
                                (*parametros, _TAMANHO + 1, (pagina - 1) * _TAMANHO)).fetchall()
    return {chave: [dict(linha) for linha in linhas[:_TAMANHO]], "pagina": pagina, "mais": len(linhas) > _TAMANHO}


def _resultado_empresas(resultado):
    return dict(resultado, empresas=[_campos(empresa, _CAMPOS_EMPRESA) for empresa in resultado["empresas"]])


class _HotelLimpeza(hotel.Hotel):
    def _expirar(self, conn):
        # A edição de limpeza reutiliza a validação e a auditoria do Hotel,
        # sem avançar reservas durante essa operação.
        pass


def ferramentas(g):
    """Catálogo de ferramentas para o servidor já inicializado desta conta."""
    raiz = Path(g["AQUI"])
    carteira = prospeccao.Carteira(raiz / "prospeccao.db",
                                  os.getenv("PAINEL_PROSPECCAO_CATALOGO", str(raiz / "catalogo-cnpj.db")))
    hotel_local = g["_hotel"]
    hotel_limpeza_local = _HotelLimpeza(hotel_local.raiz)
    gestao = g["gestao_mod"]
    relatorios = g["_marketing_relatorios"]
    autor = "MCP (titular)"

    def prospeccao_listar(args):
        pagina = args.get("pagina", 1)
        if not Path(carteira.caminho).is_file():
            return {"empresas": [], "pagina": pagina, "mais": False}
        return _resultado_empresas(carteira.lista(pagina))

    def prospeccao_situacao(args):
        cnpj = args["cnpj"]
        if not Path(carteira.caminho).is_file():
            raise ValueError("Empresa não encontrada na carteira.")
        with carteira.abrir() as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM prospeccao WHERE cnpj=? AND salvo=1", (cnpj,)).fetchone():
                raise ValueError("Empresa não encontrada na carteira.")
            item = carteira.info(db, [carteira.item(db, cnpj)])[0]
            return {"empresa": _campos(carteira.atualizar(db, item, "situacao", args, autor), _CAMPOS_EMPRESA)}

    def hotel_reservas(args):
        status = args.get("status", "")
        return _pagina_local(
            hotel_local.arquivo,
            """SELECT id, codigo, quarto_id, entrada, saida, status
               FROM reservas WHERE (?='' OR status=?) ORDER BY entrada, id""",
            (status, status), args.get("pagina", 1), "reservas",
        )

    def hotel_quartos(args):
        return _pagina_local(
            hotel_local.arquivo,
            """SELECT q.id, q.nome, t.nome AS tipo, q.limpeza
               FROM quartos q JOIN tipos t ON t.id=q.tipo_id WHERE q.ativo=1 ORDER BY q.id""",
            (), args.get("pagina", 1), "quartos",
        )

    def hotel_limpeza(args):
        if not hotel_local.arquivo.is_file():
            raise ValueError("Quarto não encontrado.")
        quarto = hotel_limpeza_local.limpeza(args["quarto_id"], args["limpeza"], autor)
        return {"quarto": _campos(quarto, ("id", "nome", "tipo_id", "ativo", "limpeza"))}

    def estoque_listar(args):
        busca = args.get("busca", "")
        return _pagina_local(
            gestao.DB,
            """SELECT id, sku, name AS nome, unit AS unidade, warehouse AS deposito,
                      category AS categoria, balance AS saldo, minimum AS minimo
               FROM products WHERE enabled=1 AND kind='product' AND is_example=0
               AND (?='' OR instr(lower(name), lower(?))>0 OR instr(lower(sku), lower(?))>0)
               ORDER BY name, id""",
            (busca, busca, busca), args.get("pagina", 1), "produtos",
        )

    def estoque_cadastrar(args):
        # A operação local não chama o invólucro que sincroniza o catálogo com o CRM.
        return gestao._inventory(gestao.panel_owner(), {
            "action": "product", "kind": "product", "sku": args["sku"], "name": args["nome"],
            "unit": args["unidade"], "warehouse": args["deposito"], "category": args.get("categoria", ""),
        })

    def financeiro_listar(args):
        tipo, status = args.get("tipo", ""), args.get("status", "")
        return _pagina_local(
            gestao.DB,
            """SELECT id, kind AS tipo, description AS descricao, category AS categoria,
                      due_date AS vencimento, status, amount_cents AS valor_centavos,
                      settled_cents AS baixado_centavos
               FROM finance_entries WHERE is_example=0 AND (?='' OR kind=?) AND (?='' OR status=?)
               ORDER BY due_date, id""",
            (tipo, tipo, status, status), args.get("pagina", 1), "lancamentos",
        )

    def financeiro_editar(args):
        if not Path(gestao.DB).is_file():
            raise ValueError("Lançamento não encontrado.")
        edicao = {"action": "update", "entry_id": args["id"]}
        for campo, nome_interno in (("descricao", "description"), ("categoria", "category")):
            if campo in args:
                edicao[nome_interno] = args[campo]
        return gestao.finance(gestao.panel_owner(), edicao)

    def relatorios_listar(_):
        return {"relatorios": [_campos(item, _CAMPOS_RELATORIO + ("criado",)) for item in relatorios.historico()]}

    def relatorios_obter(args):
        salvo = relatorios.relatorio(args["id"])
        resultado = _campos(salvo, _CAMPOS_RELATORIO)
        anuncios = salvo.get("anuncios")
        if isinstance(anuncios, dict):
            resumo = {}
            for campo in _METRICAS_ANUNCIOS:
                valor = anuncios.get(campo)
                if type(valor) is int or (type(valor) is float and math.isfinite(valor)):
                    resumo[campo] = valor
            moedas = anuncios.get("moedas")
            if isinstance(moedas, list):
                resumo["moedas"] = sorted({m for m in moedas if isinstance(m, str) and re.fullmatch("[A-Z]{3}", m)})[:20]
            resultado["anuncios"] = resumo
        return {"relatorio": resultado}

    return [
        _ferramenta("prospeccao", "listar", "Lista as empresas salvas na carteira da conta.", prospeccao_listar,
                    {"pagina": dict(_PAGINA, maximum=100)}),
        _ferramenta("prospeccao", "buscar", "Busca no catálogo local e usa uma consulta da cota da conta por página.",
                    lambda a: _resultado_empresas(carteira.pesquisa(a)),
                    {"uf": _opcoes(prospeccao.UFS), "cidade": _texto(100), "segmento": _texto(100),
                     "porte": _opcoes(prospeccao.PORTES), "telefone": {"type": "boolean"}, "email": {"type": "boolean"},
                     "pagina": dict(_PAGINA, maximum=100)}, obrigatorios=("uf",)),
        _ferramenta("prospeccao", "atualizar_situacao", "Atualiza apenas a situação de uma empresa já salva.",
                    prospeccao_situacao, {"cnpj": _EMPRESA, "situacao": _opcoes(prospeccao.ESTADOS)},
                    obrigatorios=("cnpj", "situacao"), escrita=True),
        _ferramenta("hotel", "listar_reservas", "Lista o estado gravado das reservas, com datas e quartos.",
                    hotel_reservas, {"pagina": _PAGINA, "status": _opcoes(hotel.STATUS)}),
        _ferramenta("hotel", "listar_quartos", "Lista quartos ativos e seu estado de limpeza.",
                    hotel_quartos, {"pagina": _PAGINA}),
        _ferramenta("hotel", "atualizar_limpeza", "Registra a limpeza de um quarto existente.",
                    hotel_limpeza, {"quarto_id": _ID, "limpeza": _opcoes(("limpo", "sujo", "limpando"))},
                    obrigatorios=("quarto_id", "limpeza"), escrita=True),
        _ferramenta("estoque", "listar", "Lista os produtos ativos do estoque, com seus saldos.",
                    estoque_listar, {"pagina": _PAGINA, "busca": _texto(100)}),
        _ferramenta("estoque", "cadastrar_produto", "Cadastra um produto local com SKU único e saldo zero.",
                    estoque_cadastrar, {"sku": _texto(80, 1), "nome": _texto(160, 1), "unidade": _texto(24, 1),
                                        "deposito": _texto(100, 1), "categoria": _texto(80)},
                    obrigatorios=("sku", "nome", "unidade", "deposito"), escrita=True),
        _ferramenta("financeiro", "listar", "Lista os lançamentos registrados, com valores em centavos.",
                    financeiro_listar, {"pagina": _PAGINA, "tipo": _opcoes(("payable", "receivable")),
                                        "status": _opcoes(("open", "paid", "received", "cancelled"))}),
        _ferramenta("financeiro", "editar_classificacao", "Edita a descrição e a categoria de um lançamento.",
                    financeiro_editar, {"id": _ID, "descricao": _texto(240, 1), "categoria": _texto(80)},
                    obrigatorios=("id",), um_de=("descricao", "categoria"), escrita=True),
        _ferramenta("relatorios", "listar", "Lista o histórico local de até 60 relatórios salvos.",
                    relatorios_listar, {}),
        _ferramenta("relatorios", "obter", "Abre os dados de identificação e os totais de anúncios de um relatório salvo.",
                    relatorios_obter, {"id": _RELATORIO}, obrigatorios=("id",)),
    ]
