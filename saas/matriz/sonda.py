"""Sonda enviada pelo host a um único contêiner, sem instalar rota no painel."""
import http.client
import json
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    BRASILIA = timezone(timedelta(hours=-3))


def ler_json(arquivo):
    try:
        with arquivo.open(encoding="utf-8") as entrada:
            dados = json.load(entrada)
        if isinstance(dados, dict):
            return dados
    except (OSError, ValueError):
        pass
    return {}


def sql(caminho, consulta, *args):
    try:
        with closing(sqlite3.connect(caminho.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA query_only = ON")
            db.execute("PRAGMA trusted_schema = OFF")
            return db.execute(consulta, args).fetchall()
    except sqlite3.Error:
        return None


def atividade(stores, agora, arquivo_agenda=None):
    hoje = agora.astimezone(BRASILIA).date()
    dias = [hoje - timedelta(days=i) for i in range(29, -1, -1)]
    inicio = datetime.combine(dias[0], time.min, BRASILIA).astimezone(timezone.utc)
    limite = (inicio - timedelta(days=1)).strftime("%Y-%m-%d")
    por_dia = Counter()
    contatos = set()
    algum_banco = algum_contato = False
    for store in stores:
        registros = sql(store / "messages.db", """
            SELECT date(timestamp, '-3 hours'), count(*) FROM messages
            WHERE timestamp >= ? AND chat_jid NOT LIKE '%@broadcast'
            AND chat_jid NOT LIKE '%@newsletter' GROUP BY 1
        """, limite)
        if registros is not None:
            algum_banco = True
            for dia, total in registros:
                por_dia[dia] += total
        registros = sql(store / "whatsapp.db", "SELECT DISTINCT their_jid FROM whatsmeow_contacts")
        if registros is not None:
            algum_contato = True
            contatos.update(chave for (jid,) in registros if (chave := contato_jid(jid)))
    if arquivo_agenda:
        registros = sql(arquivo_agenda, "SELECT id, jid, telefone FROM agenda_contatos")
        if registros is not None:
            algum_contato = True
            for codigo, jid, telefone in registros:
                chave = contato_jid(jid)
                if not chave and isinstance(telefone, str) and re.fullmatch(r"[0-9]{5,25}", telefone):
                    chave = telefone + "@s.whatsapp.net"
                contatos.add(chave or ("agenda", codigo))
    serie = [{"data": d.isoformat(), "total": por_dia[d.isoformat()]} for d in dias] if algum_banco else None
    return serie, len(contatos) if algum_contato else None


def contato_jid(jid):
    parte = re.fullmatch(r"([0-9]+)(?::[0-9]+)?@(s\.whatsapp\.net|lid)", str(jid or ""))
    return f"{parte[1]}@{parte[2]}" if parte else None


def conexoes(portas):
    conectados = 0
    for porta in portas:
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", porta, timeout=1)) as canal:
                canal.request("GET", "/api/pair/status")
                resposta = canal.getresponse()
                dados = json.loads(resposta.read(16_384))
            if resposta.status != 200 or not isinstance(dados, dict) or "conn_state" not in dados:
                return None
            conectados += dados.get("conn_state") == "connected" and dados.get("logged_in") is True
        except (OSError, ValueError, http.client.HTTPException):
            return None
    return conectados


def ultimo_login(painel, pessoas):
    ultimo = max((p["ultimo_acesso"] for p in pessoas if type(p.get("ultimo_acesso")) is int), default=0)
    for arquivo in (painel / "painel_log.txt", painel / "painel_log.txt.1"):
        try:
            with arquivo.open(encoding="utf-8", errors="replace") as log:
                for linha in log:
                    if linha[20:].split(" ", 1)[0].rstrip() == "login_ok":
                        acesso = datetime.fromisoformat(linha[:19]).replace(tzinfo=BRASILIA)
                        ultimo = max(ultimo, int(acesso.timestamp()))
        except (OSError, ValueError):
            continue
    return ultimo or None


def coletar(raiz, agora, principal=None, portas=None, canais_env=None):
    painel = raiz / "WhatsApp-Assistente" / "painel"
    principal = principal or raiz / "store"
    stores = {principal}
    portas = set(portas or (8080,))
    canais = ler_json(painel / "canais.json").get("contas") or {}
    if not isinstance(canais, dict):
        canais = {}
    for chave, canal in canais.items():
        if chave == os.environ.get("ACCOUNT_ID", "principal") or not isinstance(canal, dict):
            continue
        store = canal.get("store")
        if not isinstance(store, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", chave):
            store = str(raiz / ("whatsapp-bridge-" + chave) / "store")
        if isinstance(store, str) and Path(store).is_absolute() and Path(store).is_relative_to(raiz):
            stores.add(Path(store))
        ponte = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([0-9]{2,5})", str(canal.get("ponte") or ""))
        if ponte and 0 < int(ponte[1]) < 65536:
            portas.add(int(ponte[1]))
    for chave, backend in (canais_env or {}).items():
        ponte = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([0-9]{2,5})/?", str(backend))
        if chave != os.environ.get("ACCOUNT_ID", "principal") and ponte and 1024 < int(ponte[1]) - 700 < 65536:
            portas.add(int(ponte[1]) - 700)

    pessoas = ler_json(painel / "acessos.json").get("pessoas") or []
    pessoas = [p for p in pessoas if isinstance(p, dict)] if isinstance(pessoas, list) else []
    serie, contatos = atividade(stores, agora, painel / "crm.db")
    return {"usuarios": 1 + sum(p.get("ativo") is True for p in pessoas),
            "ultimo_acesso": ultimo_login(painel, pessoas), "mensagens_por_dia": serie,
            "contatos": contatos, "whatsapp_conectados": conexoes(sorted(portas))}


if __name__ == "__main__":
    try:
        backends = json.loads(os.environ.get("PAINEL_ACCOUNT_BACKENDS_JSON", "{}"))
    except ValueError:
        backends = {}
    print(json.dumps(coletar(Path("/data"), datetime.now(timezone.utc),
          Path(os.environ.get("BRIDGE_STORE", "/data/store")),
          (int(os.environ.get("BRIDGE_PORT", "8080")),), backends if isinstance(backends, dict) else {})))
