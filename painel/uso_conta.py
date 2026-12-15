"""Consumo comercial. As conversas recebidas não criam um cadastro comercial."""
import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

try:
    import quota_plano
except ModuleNotFoundError:
    from painel import quota_plano


def paineis(painel):
    painel = Path(painel).resolve()
    nome_instalacao = re.compile(r"WhatsApp-Assistente(?:-conta[0-9]+)?")
    if painel.name != "painel":
        return [painel]
    raiz = painel.parent.parent
    diretorios = {painel}
    if nome_instalacao.fullmatch(painel.parent.name):
        diretorios.update(p for p in raiz.glob("WhatsApp-Assistente*/painel")
                          if nome_instalacao.fullmatch(p.parent.name))
    if raiz == quota_plano.ARQUIVO.resolve().parent:
        # Alguns servidores usam o ID do número como diretório dentro do volume do tenant.
        ids = {os.getenv("ACCOUNT_ID", "")}
        for var in ("PAINEL_ACCOUNT_BACKENDS_JSON", "PAINEL_ACCOUNT_NAMES_JSON"):
            ids.update(json.loads(os.getenv(var) or "{}"))
        diretorios.update(raiz / nome / "painel" for nome in ids if re.fullmatch(r"[a-zA-Z0-9_-]+", nome))
        registro = raiz / "uso-comercial.db"
        if registro.is_file():
            with leitura(registro) as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='numeros'").fetchone():
                    diretorios.update(raiz / nome / "painel" for nome, in conn.execute("SELECT nome FROM numeros")
                                      if re.fullmatch(r"[a-zA-Z0-9_-]+", nome))
    return sorted(p for p in diretorios if p.is_dir() and p.resolve() == p)


def leitura(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15))


def trava(db, painel):
    # A trava do banco anexo dura até o commit/rollback do cadastro, inclusive nas conversões.
    if any(r[1] == "cota" for r in db.execute("PRAGMA database_list")):
        return
    pasta = quota_plano.ARQUIVO.parent
    db.execute("ATTACH DATABASE ? AS cota", (str(pasta / "uso-comercial.db"),))
    db.execute("CREATE TABLE IF NOT EXISTS cota.trava (id INTEGER PRIMARY KEY)")
    db.execute("INSERT OR IGNORE INTO cota.trava VALUES (1)")
    painel = Path(painel).resolve()
    if painel.name == "painel" and painel.parent.parent == pasta.resolve():
        db.execute("CREATE TABLE IF NOT EXISTS cota.numeros(nome TEXT PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO cota.numeros VALUES (?)", (painel.parent.name,))


def agenda_uso(db, painel):
    donos = set()
    for pasta in paineis(painel):
        path = pasta / "agendamento.db"
        if not path.exists():
            continue
        with (nullcontext(db) if db is not None and pasta == Path(painel).resolve() else leitura(path)) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='agendas_ativas'").fetchone():
                donos.update(r[0] for r in conn.execute("SELECT owner FROM agendas_ativas"))
            donos.update(r[0] for r in conn.execute("SELECT DISTINCT agenda FROM reunioes WHERE agenda<>''"))
            donos.update(r[0] for r in conn.execute("SELECT owner FROM google_contas WHERE refresh_token<>''"))
    return donos


def contatos_uso(db, painel, normalizar=None, wa_db=None):
    pais = {}
    telefones_por_email = defaultdict(set)
    aliases = {}

    def raiz(chave):
        pais.setdefault(chave, chave)
        while chave != pais[chave]:
            pais[chave] = pais[pais[chave]]
            chave = pais[chave]
        return chave

    def unir(chaves):
        primeiro = raiz(chaves[0])
        for chave in chaves[1:]:
            pais[raiz(chave)] = primeiro

    def chaves(jid, tel, email):
        jid = re.sub(r":\d+@", "@", jid or "")
        itens = []
        if jid.endswith("@s.whatsapp.net"):
            numero = jid.split("@")[0]
            itens.append("t:" + ((normalizar("+" + numero) if normalizar else None) or numero))
        elif jid.endswith("@lid"):
            itens.append("lid:" + jid)
        if tel:
            numero = (normalizar(tel) if normalizar else None) or re.sub(r"\D", "", tel)
            if numero:
                itens.append("t:" + numero)
        if email and email.strip():
            chave_email = "e:" + email.strip().casefold()
            if itens:
                telefones_por_email[chave_email].add(itens[0])
            else:
                itens.append(chave_email)
        return itens

    for pasta in paineis(painel):
        prefixo = str(pasta)
        sufixo = pasta.parent.name.removeprefix("WhatsApp-Assistente")
        caminho_wa = (Path(wa_db) if wa_db and pasta == Path(painel).resolve()
                      else pasta.parent.parent / "whatsapp-mcp" / ("whatsapp-bridge" + sufixo) / "store/whatsapp.db")
        if caminho_wa.is_file():
            with leitura(caminho_wa) as wa:
                aliases.update({f"{lid}@lid": f"{pn}@s.whatsapp.net" for lid, pn in wa.execute(
                    "SELECT lid,pn FROM whatsmeow_lid_map")})
                proprios = {aliases.get(j, j) for j, in wa.execute("SELECT DISTINCT our_jid FROM whatsmeow_contacts")}
                for jid, in wa.execute("SELECT DISTINCT their_jid FROM whatsmeow_contacts "
                                       "WHERE trim(first_name)<>'' OR trim(full_name)<>''"):
                    if aliases.get(jid, jid) not in proprios:
                        itens = chaves(jid, "", "")
                        if itens:
                            unir(itens)
        path = pasta / "crm.db"
        if not path.exists():
            continue
        with (nullcontext(db) if db is not None and pasta == Path(painel).resolve() else leitura(path)) as conn:
            for ident, jid, tel, email in conn.execute("SELECT id,jid,telefone,email FROM clientes WHERE arquivado=0"):
                if not (jid or "").endswith("@g.us"):
                    unir([prefixo + ":crm:" + ident, *chaves(jid, tel, email)])
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='agenda_contatos'").fetchone():
                for ident, jid, tel, email, cid in conn.execute("SELECT id,jid,telefone,email,crm_id FROM agenda_contatos"):
                    if not (jid or "").endswith("@g.us"):
                        itens = [prefixo + ":local:" + ident, *chaves(jid, tel, email)]
                        if cid:
                            itens.append(prefixo + ":crm:" + cid)
                        unir(itens)
    # Um mapa de LIDs pode estar em outra ponte. Uma entrada de mapa, por si só, não é um contato.
    for lid, jid in aliases.items():
        if "lid:" + lid in pais:
            unir(["lid:" + lid, *chaves(jid, "", "")])
    for email, telefones in telefones_por_email.items():
        if email in pais:
            identidades = {raiz(t) for t in telefones}
            if len(identidades) == 1:
                unir([email, *identidades])
    return len({raiz(k) for k in pais})


@contextmanager
def conferir_contatos(crm, db):
    teto = quota_plano.limite("contatos_incluidos")
    if teto is None:
        yield
        return
    pasta = Path(crm.path).parent
    trava(db, pasta)
    args = (db, pasta, getattr(crm, "normalizar", None), getattr(crm, "wa_db", None))
    antes = contatos_uso(*args)
    db.execute("SAVEPOINT salvar_contato")
    try:
        yield
        if contatos_uso(*args) > max(antes, teto):
            raise ValueError(f"Sua conta inclui {teto} contatos. Amplie o limite para salvar um novo contato. Você pode continuar atendendo.")
    except BaseException:
        db.execute("ROLLBACK TO salvar_contato")
        raise
    finally:
        db.execute("RELEASE salvar_contato")


def resumo(g):
    import disco_conta
    pasta = Path(g["AQUI"])
    def numeros():
        usados = len(g["_whatsapp_oficial"].numeros_conversas())
        for aid in g["ACCOUNT_IDS_TODOS"]:
            st = g["_situacao_numero"](aid)
            if any(type(st.get(k)) is not bool for k in ("active", "logged_in")):
                raise ValueError("Número indisponível")
            usados += int(st["active"] or st["logged_in"])
        return usados

    medicoes = (("Usuários", "usuarios_incluidos", lambda: quota_plano.usuarios_usados(
                    pasta / "acessos.json", os.environ.get("GESTAO_DB", pasta / "gestao.db"))),
                ("Contatos", "contatos_incluidos", lambda: contatos_uso(None, pasta, g["numero_normalizar"], g["WA_DB"])),
                ("Agendas", "agendas_incluidas", lambda: len(agenda_uso(None, pasta))),
                ("Números", "numeros_incluidos", numeros),
                ("Disco", "disco_limite_bytes", lambda: disco_conta.estado()["usado_bytes"]))
    itens = []
    for nome, campo, medir in medicoes:
        teto = quota_plano.limite(campo)
        try:
            usado = medir()
        except (OSError, sqlite3.Error, ValueError, disco_conta.Recusa):
            usado = None
        itens.append(dict(nome=nome, usado=usado, contratado=teto))
    return {"itens": itens}
