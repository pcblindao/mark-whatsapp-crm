"""Edição incremental dos mapas do titular. Nenhuma operação publica ou apaga mapas."""
from pathlib import Path


def _posicao(nos, pai):
    x = max(-50000, min(50000, pai["x"] + (-270 if pai["x"] < 0 else 270)))
    for i in range(2 * len(nos) + 2):
        y = pai["y"] + (1 if i % 2 else -1) * ((i + 1) // 2) * 115
        if abs(y) <= 50000 and all(abs(n["x"] - x) >= 190 or abs(n["y"] - y) >= 90 for n in nos):
            return x, y
    raise ValueError("Sem espaço para o tópico.")


def _aplicar(mapa, acoes):
    nos = {n["id"]: n for n in mapa["nos"]}
    for a in acoes:
        tipo = a["tipo"]
        if tipo == "renomear_mapa":
            mapa["titulo"] = a["titulo"]
        elif tipo == "conectar":
            for l in mapa["ligacoes"]:
                if {l["a"], l["b"]} == {a["a"], a["b"]}:
                    l["rotulo"] = a["rotulo"]
                    break
            else:
                mapa["ligacoes"].append({k: a[k] for k in ("a", "b", "rotulo")})
        elif tipo == "criar_topico":
            pai = nos[a["pai"]]
            x, y = _posicao(mapa["nos"], pai)
            pai["fechado"] = False
            novo = {k: a[k] for k in ("id", "pai", "titulo", "nota")}
            novo.update(x=x, y=y, cor=pai["cor"])
            mapa["nos"].append(novo)
            nos[a["id"]] = novo
        elif tipo in ("editar_topico", "mover_topico"):
            alvo = nos[a["id"]]
            if alvo.get("travado"):
                raise ValueError("Tópico travado.")
            if tipo == "mover_topico":
                alvo["pai"] = a["pai"]
                nos[a["pai"]]["fechado"] = False
            else:
                for campo in ("titulo", "nota"):
                    if campo in a:
                        alvo[campo] = a[campo]
                if "nota" in a:
                    alvo["nota_formatada"] = []
        else:
            raise ValueError("Ação não suportada.")


def ferramentas(g):
    dominio = g["_mapas_mod"]

    def banco():
        return dominio.MapasMentais(Path(g["AQUI"]) / "mapas_mentais.db")

    def obter(args):
        mapa = banco().obter("dono", args["id"])
        if mapa["lixeira"]:
            raise FileNotFoundError
        return mapa

    def ler(args):
        mapa = obter(args)
        # Não entregar imagens, link de partilha, dados do CRM ou histórico de chat.
        campos = ("id", "pai", "titulo", "nota", "x", "y", "situacao", "travado", "alt")
        nos = [{k: n[k] for k in campos if k in n} for n in mapa["nos"]]
        return dict(id=mapa["id"], titulo=mapa["titulo"], revisao=mapa["revisao"],
                    nos=nos, ligacoes=mapa["ligacoes"])

    def criar(args):
        nome = args["titulo"]
        raiz = dict(id="centro", pai=None, titulo=nome, x=0, y=0)
        nos = [raiz]
        ramos = args.get("ramos", [])
        if not isinstance(ramos, list) or len(ramos) > 30:
            raise ValueError
        for i, titulo in enumerate(ramos):
            if not isinstance(titulo, str) or not titulo.strip() or len(titulo) > 160:
                raise ValueError
            nos.append(dict(id=f"ramo-{i+1}", pai="centro", titulo=titulo, x=270,
                            y=110 * i - 55 * (len(ramos) - 1), cor=dominio.CORES[i % len(dominio.CORES)]))
        return banco().alterar("dono", dict(acao="salvar", mapa=dict(titulo=nome, nos=nos)))

    def editar(args):
        mapa = obter(args)
        if mapa["revisao"] != args["revisao"]:
            raise dominio.Conflito("Releia o mapa.")
        acoes = dominio.validar_acoes_chat(mapa, args["acoes"])
        if not acoes:
            raise ValueError
        _aplicar(mapa, acoes)
        return banco().alterar("dono", dict(acao="salvar", id=args["id"],
                                            revisao=args["revisao"], mapa=mapa))

    def ferramenta(nome, descricao, executar, props, obrigatorios, escrita=False):
        return dict(area="mapas", name="mapas_" + nome, description=descricao, escrita=escrita,
                    inputSchema=dict(type="object", properties=props, required=obrigatorios,
                                     additionalProperties=False), executar=executar)

    ident = dict(type="string", minLength=1, maxLength=64)
    titulo = dict(type="string", minLength=1, maxLength=160)
    acao = dict(type="object", required=["tipo"], additionalProperties=False, properties=dict(
        tipo=dict(type="string", enum=["criar_topico", "editar_topico", "mover_topico",
                                       "renomear_mapa", "conectar"]),
        id=ident, pai=ident, a=ident, b=ident, titulo=titulo,
        nota=dict(type="string", maxLength=3000), rotulo=dict(type="string", maxLength=80)))
    return [
        ferramenta("listar", "Lista os mapas ativos do titular e suas revisões.",
                   lambda _: banco().listar("dono"), {}, []),
        ferramenta("ler", "Lê tópicos, notas, conexões e revisão de um mapa mental.",
                   ler, dict(id=ident), ["id"]),
        ferramenta("criar", "Cria um mapa mental privado com título central e ramos opcionais.",
                   criar, dict(titulo=dict(type="string", maxLength=120, minLength=1),
                               ramos=dict(type="array", items=titulo, maxItems=30)), ["titulo"], True),
        ferramenta("editar", "Releia antes de editar. Use criar_topico (id novo, pai, titulo, nota opcional), "
                   "editar_topico (id, titulo ou nota em texto simples), mover_topico (id, pai), "
                   "renomear_mapa (titulo) ou conectar (a, b, rotulo opcional). "
                   "O id novo é temporário e só vale neste pedido. Alterações de mapas compartilhados "
                   "ficam visíveis a quem já tem o link.",
                   editar, dict(id=ident, revisao=dict(type="integer", minimum=1),
                                acoes=dict(type="array", minItems=1, maxItems=16, items=acao)),
                   ["id", "revisao", "acoes"], True),
    ]
