"""Registro comercial privado da matriz. Valores monetários em centavos."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

CATALOGO = json.loads(Path(__file__).with_name("saas_catalogo.json").read_text(encoding="utf-8"))
MODULOS = {m["id"]: m for m in CATALOGO["modulos"]}
ITENS = {f["id"] for m in MODULOS.values() for f in m["funcoes"]}
EXTRAS = {e["id"] for e in CATALOGO["extras"]}


def inteiro(valor, limite):
    if type(valor) is not int or not 0 <= valor <= limite:
        raise ValueError("Confira os preços e quantidades.")
    return valor


def valores(obj, permitidos, limite):
    if not isinstance(obj, dict) or obj.keys() - permitidos:
        raise ValueError("Item de catálogo inválido.")
    return {k: inteiro(v, limite) for k, v in obj.items()}


def mensal(plano, precos, extras):
    base = plano["fixo"]
    if base is None:
        excluidas = set(plano.get("excluidas", ()))
        base = sum(precos.get(f["id"], 0) for m in plano["modulos"]
                   for f in MODULOS[m]["funcoes"] if f["id"] not in excluidas)
    return base + sum(q * precos.get(k, 0) for k, q in extras.items())


def ler(db):
    db.execute("CREATE TABLE IF NOT EXISTS registro (id INTEGER PRIMARY KEY, dados TEXT NOT NULL)")
    linha = db.execute("SELECT dados FROM registro WHERE id=1").fetchone()
    return json.loads(linha[0]) if linha else {"revisao": 0, "precos": {}, "planos": {}, "vinculos": {}}


def consultar(arquivo):
    with closing(sqlite3.connect(arquivo)) as db:
        return ler(db)


def vinculo(estado, cliente):
    item = estado["vinculos"].get(cliente["slug"])
    if item and item["criado_em"] == cliente.get("criado_em"):
        return item


def atualizar(arquivo, dados, clientes):
    with closing(sqlite3.connect(arquivo)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        estado = ler(db)
        if dados.get("revisao") != estado["revisao"]:
            raise ValueError("Os planos mudaram em outra sessão. Atualize antes de salvar.")
        acao = dados.get("acao")
        if acao == "precos":
            estado["precos"].update(valores(dados.get("precos"), ITENS | EXTRAS, 99999999))
        elif acao == "plano":
            nome, modulos, fixo = (dados.get(k) for k in ("nome", "modulos", "fixo"))
            if not isinstance(nome, str) or not 1 <= len(nome.strip()) <= 80:
                raise ValueError("Informe um nome de até 80 caracteres.")
            if not isinstance(modulos, list) or not modulos or not all(isinstance(m, str) and m in MODULOS for m in modulos):
                raise ValueError("Escolha pelo menos um módulo válido.")
            chave = dados.get("id")
            if chave is not None and (not isinstance(chave, str) or chave not in estado["planos"]):
                raise ValueError("Plano desconhecido.")
            if any(p["nome"].casefold() == nome.strip().casefold() for k, p in estado["planos"].items() if k != chave):
                raise ValueError("Já existe um plano com esse nome.")
            anterior = estado["planos"].get(chave, {})
            limites = {}
            for campo, rotulo in (("usuarios_incluidos", "usuários"), ("numeros_incluidos", "números de WhatsApp")):
                if campo in dados:
                    valor = dados[campo]
                    if type(valor) is not int or not 1 <= valor <= 999:
                        raise ValueError(f"Informe de 1 a 999 {rotulo}.")
                    limites[campo] = valor
                elif campo in anterior:
                    limites[campo] = anterior[campo]
                elif not chave:
                    limites[campo] = 1
            if "prospeccao" in modulos:
                for campo in ("prospeccao_buscas", "prospeccao_contatos"):
                    valor = dados.get(campo, anterior.get(campo))
                    if valor is not None:
                        if type(valor) is not int or not 1 <= valor <= 999:
                            raise ValueError("Informe de 1 a 999 para a cota mensal de Prospecção.")
                        limites[campo] = valor
            permitidas = {f["id"] for m in modulos for f in MODULOS[m]["funcoes"]}
            excluidas = dados.get("excluidas", [f for f in anterior.get("excluidas", []) if f in permitidas])
            if not isinstance(excluidas, list) or not all(isinstance(f, str) and f in permitidas for f in excluidas):
                raise ValueError("Confira as funções selecionadas.")
            if any(all(f["id"] in excluidas for f in MODULOS[m]["funcoes"]) for m in modulos):
                raise ValueError("Escolha ao menos uma função de cada módulo incluído.")
            estado["planos"][chave or uuid4().hex] = {
                **limites, "arquivado": anterior.get("arquivado", False), "excluidas": sorted(set(excluidas)),
                "nome": nome.strip(), "modulos": list(dict.fromkeys(modulos)),
                "fixo": None if fixo is None else inteiro(fixo, 99999999)}
        elif acao == "arquivar":
            chave, arquivado = dados.get("id"), dados.get("arquivado")
            if not isinstance(chave, str) or chave not in estado["planos"] or type(arquivado) is not bool:
                raise ValueError("Confira o plano selecionado.")
            estado["planos"][chave]["arquivado"] = arquivado
        elif acao == "mcp":
            # Venda avulsa por conta, fora dos modelos de plano e da soma de preços.
            slug = dados.get("slug")
            cliente = next((c for c in clientes if c["slug"] == slug), None)
            if not cliente or slug == "marcos" or not cliente.get("criado_em") or cliente["criado_em"] != dados.get("criado_em"):
                raise ValueError("Atualize a ficha antes de alterar a contratação do MCP.")
            if type(dados.get("contratado")) is not bool:
                raise ValueError("Informe se a conta contratou o MCP.")
            contratos = estado.setdefault("mcp", {})
            if dados["contratado"]:
                contratos[slug] = cliente["criado_em"]
            else:
                contratos.pop(slug, None)
        elif acao == "retencao":
            slug = dados.get("slug")
            cliente = next((c for c in clientes if c["slug"] == slug), None)
            if not cliente or slug == "marcos" or not cliente.get("criado_em") or cliente["criado_em"] != dados.get("criado_em"):
                raise ValueError("Atualize a ficha antes de configurar a retenção.")
            dias = dados.get("dias")
            if type(dias) is not int or dias not in (0, 30, 90, 180):
                raise ValueError("Escolha um prazo de retenção válido.")
            retencoes = estado.setdefault("retencoes", {})
            if dias:
                if dados.get("confirmacao") != slug:
                    raise ValueError("Confirme a exclusão automática digitando o endereço da conta.")
                retencoes[slug] = {"criado_em": cliente["criado_em"], "dias": dias}
            else:
                retencoes.pop(slug, None)
        elif acao == "vinculo":
            cliente = next((c for c in clientes if c["slug"] == dados.get("slug")), None)
            if not cliente or cliente.get("criado_em") != dados.get("criado_em"):
                raise ValueError("Atualize a lista de clientes.")
            plano = dados.get("plano")
            extras = valores(dados.get("extras"), EXTRAS, 99999)
            modelo = "uso" if cliente.get("plano") == "gratis" else "legado"
            if any(extras.get(e["id"]) for e in CATALOGO["extras"] if e.get("modelo", modelo) != modelo):
                raise ValueError("Este adicional pertence a outro modelo de contratação.")
            if plano is None and not any(extras.values()):
                estado["vinculos"].pop(cliente["slug"], None)
            elif plano is None and modelo == "uso":
                estado["vinculos"][cliente["slug"]] = {"plano": None, "extras": extras, "criado_em": cliente["criado_em"]}
            elif isinstance(plano, str) and plano in estado["planos"]:
                atual = vinculo(estado, cliente)
                if estado["planos"][plano].get("arquivado") and (not atual or atual["plano"] != plano):
                    raise ValueError("Este plano está arquivado. Escolha um plano disponível.")
                estado["vinculos"][cliente["slug"]] = {"plano": plano, "extras": extras, "criado_em": cliente.get("criado_em")}
            else:
                raise ValueError("Selecione um plano para registrar adicionais.")
        else:
            raise ValueError("Operação desconhecida.")
        estado["revisao"] += 1
        db.execute("INSERT OR REPLACE INTO registro VALUES (1, ?)", (json.dumps(estado),))
        return estado


def apresentar(estado, clientes):
    planos = {k: dict(p, clientes=0, mensal=mensal(p, estado["precos"], {})) for k, p in estado["planos"].items()}
    vinculos = {}
    for c in clientes:
        v = vinculo(estado, c)
        if v:
            if v["plano"] is None:
                plano = {"nome": "Franquia grátis", "fixo": 0}
            else:
                plano = planos[v["plano"]]
                plano["clientes"] += 1
            vinculos[c["slug"]] = dict(v, nome=plano["nome"], mensal=mensal(plano, estado["precos"], v["extras"]))
    retencoes = {c["slug"]: r["dias"] for c in clientes
                 if (r := estado.get("retencoes", {}).get(c["slug"])) and r["criado_em"] == c.get("criado_em")}
    mcp = {c["slug"]: True for c in clientes if c.get("criado_em") and
           estado.get("mcp", {}).get(c["slug"]) == c["criado_em"]}
    return dict(estado, catalogo=CATALOGO, planos=planos, vinculos=vinculos, retencoes=retencoes, mcp=mcp)


def resposta(arquivo, clientes, cabecalhos=None, entrada=None, *, dados=None):
    try:
        if entrada is None and dados is None:
            estado = consultar(arquivo)
        else:
            if dados is None:
                tamanhos = cabecalhos.get_all("Content-Length") or []
                if (cabecalhos.get_content_type() != "application/json" or cabecalhos.get("Transfer-Encoding")
                        or len(tamanhos) != 1 or not tamanhos[0].isascii() or not tamanhos[0].isdigit()
                        or not 0 < int(tamanhos[0]) <= 32768):
                    raise ValueError("Pedido inválido.")
                dados = json.loads(entrada.read(int(tamanhos[0])))
            if not isinstance(dados, dict):
                raise ValueError("Pedido inválido.")
            estado = atualizar(arquivo, dados, clientes)
        return 200, apresentar(estado, clientes)
    except (ValueError, RecursionError) as erro:
        return 400, {"erro": str(erro)}
    except sqlite3.Error:
        return 503, {"erro": "Não foi possível acessar os planos. Tente novamente."}
