"""Prontidão por processo do painel. Horários em segundos Unix, filas em segundos."""
import hmac
import os
import re
import shutil
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


_observacoes = {}
_trava = threading.Lock()


def observar(conta, estado, desde, agora):
    with _trava:
        anterior = _observacoes.get(conta)
        inicio = desde if desde and desde <= agora else agora
        if not desde and anterior and anterior[0] == estado:
            inicio = anterior[1]
        _observacoes[conta] = estado, inicio
        return inicio


def leitura(arquivo):
    return sqlite3.connect(Path(arquivo).resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)


def numero_qr(g, conta, agora):
    codigo, corpo = g["_cn_req"](conta, "GET", "/api/me", timeout=0.8)
    me = g["_cn_json"](corpo) if codigo == 200 else {}
    ident = g["_cn_identidade"](conta, me)
    estado = "indisponivel"
    if me.get("success") is True and isinstance(me.get("connected"), bool):
        estado = "conectado" if ident["conectado"] else "desconectado"
    atividade = me.get("last_activity_at") or None
    fonte = "evento" if atividade else None
    if not atividade:
        # Mesmo em pontes anteriores, a última inserção requer só a extremidade do índice rowid.
        try:
            with closing(leitura(Path(g["_cn_store"](conta)) / "messages.db")) as db:
                linha = db.execute("SELECT strftime('%s',timestamp) FROM messages ORDER BY rowid DESC LIMIT 1").fetchone()
                if linha and linha[0]:
                    atividade, fonte = int(linha[0]), "ultima_mensagem_gravada"
        except sqlite3.Error:
            fonte = "histórico indisponível"
    pendente = me.get("oldest_pending_at")
    idade = None
    if pendente is not None:
        idade = max(0, agora - pendente) if pendente else 0
    return {"id": conta, "canal": "qr", "final": ident["numero"][-4:], "estado": estado,
            "desde": observar(conta, estado, ident["desde"], agora), "ultimo_evento": atividade, "fonte": fonte,
            "fila_bridge_s": idade}


def numeros_oficiais(pasta):
    with closing(leitura(Path(pasta) / "whatsapp_oficial.db")) as db:
        return [{"id": id_, "canal": "oficial", "estado": status if status in ("ok", "erro") else "nova",
                 "ultimo_evento": ultimo or None} for id_, status, ultimo in
                db.execute("SELECT id,status,ultimo_evento FROM numeros")]


def coletar(g):
    agora = int(time.time())
    falhas = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        tarefas = [(conta, pool.submit(numero_qr, g, conta, agora)) for conta in g["ACCOUNT_IDS_TODOS"]]
        numeros = []
        for conta, tarefa in tarefas:
            try:
                numero = tarefa.result()
                numeros.append(numero)
                if numero["fonte"] == "histórico indisponível":
                    falhas.append("histórico QR indisponível")
            except (OSError, sqlite3.Error, TypeError, ValueError):
                numeros.append({"id": conta, "canal": "qr", "estado": "indisponivel",
                                "desde": observar(conta, "indisponivel", None, agora),
                                "ultimo_evento": None, "fila_bridge_s": None})
    try:
        numeros.extend(numeros_oficiais(g["AQUI"]))
    except sqlite3.Error:
        falhas.append("cadastro oficial indisponível")
    filas = {"campanhas": None, "webhooks": None}
    try:
        try:
            estado = g["_json_arq"](g["ESTADO"], ttl=float("inf"))
        except FileNotFoundError:
            estado = {}
        fila = estado.get("campanhas", {}).get("fila", [])
        vencimento = min((j["quando"] for j in fila), default=None)
        filas["campanhas"] = max(0, agora - int(g["_camp_dt"](vencimento).timestamp())) if vencimento else 0
    except (KeyError, AttributeError, TypeError, ValueError, OSError):
        falhas.append("fila de campanhas indisponível")
    try:
        # Filas persistentes de webhooks (entrada das automações e saída das integrações).
        idades = g["_webhooks_fila"].filas_idade()
        filas["webhooks"] = max(int(v) for v in idades.values()) if idades else 0
    except (KeyError, AttributeError, TypeError, ValueError, OSError, sqlite3.Error):
        falhas.append("fila de webhooks indisponível")
    try:
        disco = shutil.disk_usage(g["STORE"])
        uso = round(100 * (disco.total - disco.free) / disco.total, 1)
    except OSError:
        uso = None
        falhas.append("disco indisponível")
    return {"versao": 1, "medido_em": agora, "numeros": numeros, "filas_s": filas,
            "disco_percentual": uso, "falhas": falhas}


def avaliar(d):
    if d["versao"] != 1 or not d["numeros"]:
        raise ValueError("resposta incompleta")
    eventos = []
    agora = d["medido_em"]
    for n in d["numeros"]:
        estado = n["estado"]
        id_ = str(n["id"])
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", id_):
            raise ValueError("id inválido")
        final = n.get("final", "")
        rotulo = "número ..." + final if re.fullmatch(r"[0-9]{4}", final) else "número " + id_
        if n["canal"] == "qr":
            if estado != "conectado":
                idade = max(0, agora - n["desde"]) if n["desde"] else None
                if estado == "indisponivel" or idade is None or idade >= 300:
                    motivo = "indisponível" if estado == "indisponivel" else "desconectado"
                    duracao = f" há {idade // 60} min" if idade is not None else ""
                    eventos.append((2 if idade is not None and idade >= 900 else 1, f"{rotulo} {motivo}{duracao}"))
            fila = n["fila_bridge_s"]
            if fila is not None and fila >= 300:
                eventos.append((2 if fila >= 900 else 1, f"fila da bridge de {rotulo} há {fila // 60} min"))
        elif n["canal"] == "oficial":
            if estado != "ok" or not n["ultimo_evento"]:
                eventos.append((1, f"{rotulo} oficial sem evento confirmado" if not n["ultimo_evento"] else
                                f"{rotulo} oficial requer verificação"))
        else:
            raise ValueError("canal inválido")
    for nome in ("webhooks", "campanhas"):
        idade = d["filas_s"][nome]
        if idade is not None and idade >= 300:
            eventos.append((2 if idade >= 900 else 1, f"fila de {nome} atrasada há {idade // 60} min"))
    disco = d["disco_percentual"]
    if disco is not None and disco >= 85:
        eventos.append((2 if disco >= 95 else 1, f"disco {disco:g}%"))
    if d["falhas"]:
        eventos.extend((1, falha) for falha in d["falhas"])
    return max((g for g, _ in eventos), default=0), [m for _, m in eventos]


def instalar(handler, g):
    anterior = handler.do_GET

    def get(self):
        if urlsplit(self.path).path != "/api/prontidao":
            return anterior(self)
        cab = {"Cache-Control": "no-store"}
        host_local = re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?", self.headers.get("Host", ""))
        # Em socket IPv6 com pilha dupla, o IPv4 local chega como ::ffff:127.0.0.1.
        local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1") and host_local and not any(
            h.lower() == "forwarded" or h.lower().startswith("x-forwarded-") or h.lower() == "x-real-ip"
            for h in self.headers)
        chave = os.environ.get("MARK_SAUDE_CHAVE", "")
        fornecida = self.headers.get("X-Mark-Saude", "")
        if not local and not (chave and hmac.compare_digest(chave.encode(), fornecida.encode())):
            return self.json({"erro": "acesso negado"}, code=403, extra=cab)
        try:
            dados = coletar(g)
            grau, motivos = avaliar(dados)
            dados.update(estado=("ok", "atenção", "problema")[grau], motivos=motivos)
        except Exception:
            return self.json({"erro": "coleta indisponível"}, code=503, extra=cab)
        return self.json(dados, code=503 if grau == 2 else 200, extra=cab)

    handler.do_GET = get
