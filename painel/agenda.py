"""Agenda local e diretório recebido do WhatsApp."""
from contextlib import closing, contextmanager
try:
    import uso_conta
except ModuleNotFoundError:
    from painel import uso_conta
import os
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime, timezone
from uuid import uuid4


_JID = re.compile(r"([0-9]{1,32})(?::[0-9]+)?@(s\.whatsapp\.net|lid)")


def _jid(valor):
    m = _JID.fullmatch(valor or "")
    return f"{m[1]}@{m[2]}" if m else ""


def _normalizar(valor):
    return "".join(c for c in unicodedata.normalize("NFD", valor.casefold())
                   if not unicodedata.combining(c))


def _epoch(valor):
    try:
        d = datetime.fromisoformat(str(valor or "").replace("Z", "+00:00")[:32])
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    except ValueError:
        return 0


FILTROS_VALIDOS = {
    "vinculo": ("todos", "sim", "nao"), "whatsapp": ("todos", "salvo", "nao_salvo"), "local": ("todos", "sim", "nao"),
    "email": ("todos", "com", "sem"), "empresa": ("todos", "com", "sem"), "pais": ("todos", "br", "exterior"),
    "conversa": ("todos", "com", "sem"), "atividade": ("todos", "7", "30", "90", "mais90", "nunca"),
    "ordem": ("nome", "nome_desc", "recentes", "antigos"),
}


def _filtros_limpos(bruto):
    """Só aceita valores conhecidos; qualquer outro vira o padrão. Assim o filtro nunca depende de texto livre."""
    bruto = bruto if isinstance(bruto, dict) else {}
    saida = {k: (bruto.get(k) if bruto.get(k) in v else v[0]) for k, v in FILTROS_VALIDOS.items()}
    ddd = str(bruto.get("ddd") or "")
    saida["ddd"] = ddd if re.fullmatch(r"[0-9]{2}", ddd) else ""
    saida["etiqueta"] = re.sub(r"\s+", " ", str(bruto.get("etiqueta") or "")).strip()[:24]
    return saida


def _ddd(item):
    t = item.get("telefone") or ""
    return t[2:4] if t.startswith("55") and len(t) >= 12 else ""


def _texto(dados, campo, limite):
    texto = dados.get(campo, "")
    if not isinstance(texto, str) or len(texto) > limite:
        raise ValueError(f"{campo.capitalize()} inválido.")
    return texto.strip()


class Agenda:
    def __init__(self, crm, g):
        self.crm = crm
        crm.normalizar = g.get("numero_normalizar")
        crm.wa_db = g.get("WA_DB")
        self.g = g
        self._lock = threading.Lock()
        self._cache = None
        with self.crm.db() as c:
            c.execute("""create table if not exists agenda_contatos(
                id text primary key, jid text not null, telefone text not null,
                nome text not null, email text not null, empresa text not null,
                notas text not null, crm_id text not null)""")
            c.execute("create unique index if not exists agenda_jid on agenda_contatos(jid) where jid<>''")
            c.execute("create unique index if not exists agenda_telefone on agenda_contatos(telefone) where telefone<>''")

    def _banco(self, nome):
        path = self.g[nome]
        return closing(self.g["ro"](path)) if os.path.isfile(path) else None

    def _whatsapp(self, atualizar=False):
        marca = (self.g["_marca_wa_db"](), self.g["_marca_db"]())
        with self._lock:
            if self._cache and not atualizar and self._cache[0] == marca:
                return self._cache[1]
            pessoas, aliases, proprios = {}, {}, set()
            disponivel = False
            wa = self._banco("WA_DB")
            if wa:
                with wa as db:
                    aliases = {f"{l}@lid": f"{p}@s.whatsapp.net"
                               for l, p in db.execute("select lid,pn from whatsmeow_lid_map")}
                    rows = db.execute("""select our_jid,their_jid,first_name,full_name,push_name,business_name
                                         from whatsmeow_contacts""").fetchall()
                disponivel = True
                proprios = {aliases.get(j, j) for j in (_jid(r[0]) for r in rows)}
                for _, bruto, primeiro, completo, publico, empresa in rows:
                    jid = _jid(bruto)
                    chave = aliases.get(jid, jid)
                    if not chave or chave in proprios:
                        continue
                    salvo = (completo or "").strip() or (primeiro or "").strip()
                    nome = salvo or (publico or "").strip() or (empresa or "").strip()
                    item = pessoas.setdefault(chave, {"jid": jid, "nome_whatsapp": "", "salvo_whatsapp": False,
                                                     "chat_jid": "", "telefone": ""})
                    if not item["nome_whatsapp"] or (salvo and not item["salvo_whatsapp"]):
                        item.update(nome_whatsapp=nome, salvo_whatsapp=bool(salvo), jid=jid)
            msg = self._banco("MSG_DB")
            if msg:
                with msg as db:
                    for bruto, nome, hora in db.execute("""select jid,name,last_message_time from chats
                                                            order by last_message_time"""):
                        jid = _jid(bruto)
                        chave = aliases.get(jid, jid)
                        if not chave or chave in proprios:
                            continue
                        item = pessoas.setdefault(chave, {"jid": jid, "nome_whatsapp": "", "salvo_whatsapp": False,
                                                         "chat_jid": "", "telefone": ""})
                        item["chat_jid"] = jid
                        item["ultima"] = max(item.get("ultima", 0), _epoch(hora))
                        if not item["nome_whatsapp"] and nome and not nome.isdigit():
                            item["nome_whatsapp"] = nome
            for chave, item in pessoas.items():
                if chave.endswith("@s.whatsapp.net"):
                    item["telefone"] = chave.split("@")[0]
            dados = (pessoas, aliases, disponivel, int(time.time()))
            self._cache = (marca, dados)
            return dados

    def _catalogo(self, c, whatsapp, aliases):
        clientes = {r["id"]: dict(r) for r in c.execute(
            "select id,jid,nome,telefone,email,empresa from clientes where arquivado=0")}
        return self._montar_catalogo(c, whatsapp, aliases, clientes)

    def _montar_catalogo(self, c, whatsapp, aliases, clientes):
        resultado = {}
        usados = set()
        vinculados = set()
        por_jid, por_tel = {}, {}
        for item in clientes.values():
            j = _jid(item["jid"])
            t = self.g["numero_normalizar"](item["telefone"] or "")
            if j:
                por_jid.setdefault(aliases.get(j, j), []).append(item)
            if t:
                por_tel.setdefault(t, []).append(item)

        def incluir(chave, wa=None, local=None, cliente=None, identidade=""):
            wa, local = wa or {}, local or {}
            tel = wa.get("telefone") or local.get("telefone") or ""
            if cliente is None:
                pelo_jid = por_jid.get(identidade, [])
                pelo_tel = [i for i in por_tel.get(tel, [])
                            if not i["jid"] or aliases.get(_jid(i["jid"]), _jid(i["jid"])) == identidade]
                candidatos = pelo_jid or pelo_tel
                if len(candidatos) == 1:
                    cliente = candidatos[0]
            cliente = cliente or {}
            if cliente:
                vinculados.add(cliente["id"])
            campos = {
                "chave": chave, "local_id": local.get("id", ""), "wa_jid": wa.get("jid") or local.get("jid", ""),
                "chat_jid": wa.get("chat_jid", ""), "ultima": wa.get("ultima", 0), "telefone": tel or self.g["numero_normalizar"](cliente.get("telefone") or "") or "",
                "nome_whatsapp": wa.get("nome_whatsapp", ""), "salvo_whatsapp": wa.get("salvo_whatsapp", False),
                "crm_id": cliente.get("id", ""), "nome_crm": cliente.get("nome", ""),
                "email": local["email"] if local else cliente.get("email") or "",
                "empresa": local["empresa"] if local else cliente.get("empresa") or "", "notas": local.get("notas", ""),
            }
            campos["nome"] = local.get("nome") or campos["nome_whatsapp"] or campos["nome_crm"] or (
                "+" + campos["telefone"] if campos["telefone"] else "Contato do WhatsApp")
            resultado[chave] = campos

        for local in map(dict, c.execute("select * from agenda_contatos order by rowid")):
            jid = _jid(local["jid"])
            chave = aliases.get(jid, jid) or (local["telefone"] + "@s.whatsapp.net" if local["telefone"] else "")
            wa = whatsapp.get(chave) if chave not in usados else None
            if wa:
                usados.add(chave)
            incluir("local:" + local["id"], wa, local, clientes.get(local["crm_id"]), chave)
        for chave, wa in whatsapp.items():
            if chave not in usados:
                incluir("wa:" + chave, wa, identidade=chave)
        for ident, cliente in clientes.items():
            if ident not in vinculados:
                incluir("crm:" + ident, cliente=cliente)
        return resultado

    def _etiquetas_por_contato(self):
        try:
            e = self.g["estado_ler_cache"]() or {}
        except Exception:
            return {}
        saida = {}
        for fonte in ("etiquetas", "etiquetas_auto"):
            for jid, tags in (e.get(fonte) or {}).items():
                if isinstance(tags, list):
                    saida.setdefault(jid, [])
                    saida[jid] += [t for t in tags if isinstance(t, str) and t not in saida[jid]]
        return saida

    def listar(self, busca="", origem="agenda", pagina=1, atualizar=False, filtros=None, *, incluir_crm=True):
        whatsapp, aliases, disponivel, lido = self._whatsapp(atualizar)
        with self.crm.db() as c:
            catalogo = self._catalogo(c, whatsapp, aliases) if incluir_crm else self._montar_catalogo(c, whatsapp, aliases, {})
            contatos = list(catalogo.values())
        f = _filtros_limpos(filtros)
        tags = self._etiquetas_por_contato()
        for item in contatos:
            chaves = {item.get("chat_jid"), item.get("wa_jid"), item.get("telefone") and item["telefone"] + "@s.whatsapp.net"}
            item["etiquetas"] = list(dict.fromkeys(t for k in chaves if k for t in tags.get(k, [])))
        busca = _normalizar(busca.strip()[:150])
        numero = re.sub(r"\D", "", busca) if not any(c.isalpha() for c in busca) else ""
        def na_lista(item):
            if origem == "crm" and not item["crm_id"]:
                return False
            if origem == "agenda" and not (item["local_id"] or item["crm_id"] or item["salvo_whatsapp"]):
                return False
            texto = _normalizar(" ".join(item[x] for x in ("nome", "nome_whatsapp", "nome_crm", "empresa", "email", "notas")))
            return not busca or busca in texto or bool(numero and numero in item["telefone"])
        agora = time.time()
        def passa(item):
            tel, ult = item["telefone"], item.get("ultima", 0)
            tem = lambda v, campo: bool(item[campo]) == (v == "com")
            return all((
                f["vinculo"] == "todos" or bool(item["crm_id"]) == (f["vinculo"] == "sim"),
                f["whatsapp"] == "todos" or bool(item["salvo_whatsapp"]) == (f["whatsapp"] == "salvo"),
                f["local"] == "todos" or bool(item["local_id"]) == (f["local"] == "sim"),
                f["email"] == "todos" or tem(f["email"], "email"),
                f["empresa"] == "todos" or tem(f["empresa"], "empresa"),
                f["pais"] == "todos" or (tel.startswith("55") == (f["pais"] == "br") and bool(tel)),
                not f["ddd"] or _ddd(item) == f["ddd"],
                f["conversa"] == "todos" or bool(item["chat_jid"]) == (f["conversa"] == "com"),
                f["atividade"] == "todos"
                or (f["atividade"] == "nunca" and not ult)
                or (f["atividade"] == "mais90" and ult and agora - ult > 90 * 86400)
                or (f["atividade"] in ("7", "30", "90") and ult and agora - ult <= int(f["atividade"]) * 86400),
                not f["etiqueta"] or f["etiqueta"] in item["etiquetas"],
            ))
        base = [i for i in contatos if na_lista(i)]
        itens = [i for i in base if passa(i)]
        nome = lambda i: (_normalizar(i["nome"]), i["chave"])
        if f["ordem"] == "nome_desc":
            itens.sort(key=nome, reverse=True)
        elif f["ordem"] in ("recentes", "antigos"):
            com, sem = [i for i in itens if i.get("ultima")], [i for i in itens if not i.get("ultima")]
            com.sort(key=lambda i: (i["ultima"], nome(i)), reverse=f["ordem"] == "recentes")
            sem.sort(key=nome)
            itens = com + sem
        else:
            itens.sort(key=nome)
        ddds, etqs = {}, {}
        for i in base:
            if _ddd(i):
                ddds[_ddd(i)] = ddds.get(_ddd(i), 0) + 1
            for t in i["etiquetas"]:
                etqs[t] = etqs.get(t, 0) + 1
        limite = 50
        ini = (max(pagina, 1) - 1) * limite
        return {"success": True, "contatos": itens[ini:ini + limite], "total": len(itens), "total_base": len(base),
                "pagina": max(pagina, 1), "limite": limite, "agenda_disponivel": disponivel, "lido_em": lido,
                "filtros": f,
                "opcoes": {"ddds": [{"ddd": d, "n": n} for d, n in sorted(ddds.items(), key=lambda x: (-x[1], x[0]))[:40]],
                           "etiquetas": [{"nome": t, "n": n} for t, n in sorted(etqs.items(), key=lambda x: (-x[1], x[0].casefold()))[:40]]}}

    def nomes_locais(self):
        """{número ou lid: nome} escolhidos no painel; valem por cima do nome que vem do WhatsApp."""
        nomes = {}
        with self.crm.db() as c:
            for jid, telefone, nome in c.execute("select jid,telefone,nome from agenda_contatos where nome<>''"):
                for chave in (_jid(jid).split("@")[0], telefone):
                    if chave:
                        nomes[chave] = nome
        return nomes

    @contextmanager
    def _gravacao(self):
        with self.crm.db() as c:
            c.execute("BEGIN IMMEDIATE")
            with uso_conta.conferir_contatos(self.crm, c):
                yield c

    def renomear(self, dados):
        """Troca só o nome que o painel mostra. Nome vazio volta ao do WhatsApp. Nada é alterado no celular."""
        jid, nome = _jid(_texto(dados, "jid", 90)), " ".join(_texto(dados, "nome", 200).split())
        if not jid:
            raise ValueError("Só dá para renomear contato individual.")
        whatsapp, aliases, _, _ = self._whatsapp()
        alvo = aliases.get(jid, jid)
        telefone = alvo.split("@")[0] if alvo.endswith("@s.whatsapp.net") else ""
        with self._gravacao() as c:
            atual = next((r for r in map(dict, c.execute("select * from agenda_contatos"))
                          if (r["jid"] and aliases.get(_jid(r["jid"]), _jid(r["jid"])) == alvo)
                          or (telefone and r["telefone"] == telefone)), None)
            if not nome:
                if atual and not (atual["email"] or atual["empresa"] or atual["notas"] or atual["crm_id"]):
                    c.execute("delete from agenda_contatos where id=?", (atual["id"],))
                elif atual:
                    c.execute("update agenda_contatos set nome='' where id=?", (atual["id"],))
            elif atual:
                c.execute("update agenda_contatos set nome=? where id=?", (nome, atual["id"]))
            else:
                c.execute("""insert into agenda_contatos(id,jid,telefone,nome,email,empresa,notas,crm_id)
                             values(?,?,?,?,'','','','')""", (uuid4().hex, jid, telefone, nome))
        return {"success": True, "nome": nome}

    def salvar(self, dados, *, somente_contatos=False):
        if dados.get("acao") == "renomear" and not somente_contatos:
            return self.renomear(dados)
        acao, chave = dados.get("acao"), _texto(dados, "chave", 90)
        if acao != "salvar" and (somente_contatos or acao != "vincular"):
            raise ValueError("Ação desconhecida.")
        whatsapp, aliases, _, _ = self._whatsapp()
        with self._gravacao() as c:
            catalogo = (self._montar_catalogo(c, whatsapp, aliases, {}) if somente_contatos
                        else self._catalogo(c, whatsapp, aliases))
            item = catalogo.get(chave) if chave else None
            if not item and chave.startswith("wa:"):
                anterior = _jid(chave[3:])
                alvo = aliases.get(anterior, anterior)
                if alvo:
                    item = next((i for i in catalogo.values()
                                 if aliases.get(i["wa_jid"], i["wa_jid"]) == alvo), None)
            if not item and chave.startswith("crm:"):
                resultados = [i for i in catalogo.values() if i["crm_id"] == chave[4:]]
                item = resultados[0] if len(resultados) == 1 else None
            if (chave or acao == "vincular") and not item:
                raise ValueError("Contato indisponível. Atualize a lista.")
            if somente_contatos and item:
                if not (item["local_id"] or item["salvo_whatsapp"]):
                    raise ValueError("Contato indisponível. Atualize a lista.")
                # Atualize apenas os campos informados, na mesma transação da leitura.
                alterando_telefone = "telefone" in dados
                dados = {**item, **dados}
            if acao == "vincular" and item["crm_id"]:
                return {"success": True, "chave": item["chave"], "crm_id": item["crm_id"]}
            if acao == "vincular":
                nome, telefone, email, empresa, notas = (item[k] for k in ("nome", "telefone", "email", "empresa", "notas"))
            else:
                nome = _texto(dados, "nome", 200)
                email, empresa, notas = (_texto(dados, k, n) for k, n in (("email", 254), ("empresa", 200), ("notas", 3000)))
                informado = _texto(dados, "telefone", 45)
                telefone = item["telefone"] if item and item["wa_jid"] else self.g["numero_normalizar"](informado) or ""
                if somente_contatos and item and item["wa_jid"] and alterando_telefone and informado != telefone:
                    antigo = self.g["numero_normalizar"]("+" + telefone) if telefone else ""
                    if not informado or informado != antigo:
                        raise ValueError("O telefone de um contato do WhatsApp só pode ser alterado no WhatsApp.")
                if not nome or (informado and not telefone) or (not telefone and not chave):
                    raise ValueError("Informe nome e telefone válido.")
                if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                    raise ValueError("Informe um e-mail válido.")
                if not item and telefone:
                    item = next((i for i in catalogo.values() if i["telefone"] == telefone and not i["local_id"]), None)
            item = item or {}
            jid = item.get("wa_jid", "")
            ident = item.get("local_id") or uuid4().hex
            crm_id = item.get("crm_id", "")
            if somente_contatos and item.get("local_id"):
                crm_id = c.execute("SELECT crm_id FROM agenda_contatos WHERE id=?", (ident,)).fetchone()[0]
            if acao == "vincular":
                jid_crm = item.get("chat_jid") or jid
                crm_id = self.crm.salvar({"entidade": "clientes", "nome": nome, "telefone": telefone,
                                          "email": email, "empresa": empresa, "notas": notas,
                                          "jid": jid_crm if re.fullmatch(r"[0-9]{5,25}@(s\.whatsapp\.net|lid)", jid_crm) else "",
                                          "origem": "Agenda de contatos"}, conexao=c)["id"]
            try:
                c.execute("""insert into agenda_contatos(id,jid,telefone,nome,email,empresa,notas,crm_id)
                             values(?,?,?,?,?,?,?,?) on conflict(id) do update set
                             jid=excluded.jid,telefone=excluded.telefone,nome=excluded.nome,email=excluded.email,
                             empresa=excluded.empresa,notas=excluded.notas,crm_id=excluded.crm_id""",
                          (ident, jid, telefone, nome, email, empresa, notas, crm_id))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Já existe um cadastro local com esse número ou contato.") from exc
        return {"success": True, "chave": "local:" + ident, "crm_id": crm_id}
