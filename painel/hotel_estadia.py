"""Pedidos operacionais e eventos de estadia para Automações."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import date, datetime, time as hora, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_G = {}
_HOTEL = None
_LOCK = threading.RLock()
_INSTALADOS = set()
_ATIVO_ANTES = None
_ATIVO_DESDE = 0.0


class EstadiaErro(ValueError):
    pass


def _db():
    return _HOTEL.db()


def _tz():
    try:
        return ZoneInfo(str(_G.get("CAD_TZ") or "America/Sao_Paulo"))
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _id(v, campo):
    try:
        n = int(v)
        if n > 0:
            return n
    except (TypeError, ValueError):
        pass
    raise EstadiaErro("Selecione " + campo + ".")


def pedidos(dados=None, autor=""):
    d = dados if isinstance(dados, dict) else {}
    reserva_id = d.get("reserva_id")
    status = str(d.get("status") or "").strip()
    if status and status not in ("aberto", "fazendo", "feito"):
        raise EstadiaErro("Situação de pedido inválida.")
    where, args = [], []
    if reserva_id:
        where.append("p.reserva_id=?")
        args.append(_id(reserva_id, "uma reserva"))
    if status:
        where.append("p.status=?")
        args.append(status)
    sql = """SELECT p.id,p.reserva_id,p.quarto_id,p.tipo,p.descricao,p.status,p.responsavel,p.criado,p.alterado,
        r.codigo reserva_codigo,q.nome quarto_nome FROM pedidos p
        LEFT JOIN reservas r ON r.id=p.reserva_id LEFT JOIN quartos q ON q.id=p.quarto_id"""
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE p.status WHEN 'aberto' THEN 0 WHEN 'fazendo' THEN 1 ELSE 2 END,p.criado DESC,p.id DESC LIMIT 500"
    with _db() as c:
        rows = [dict(r) for r in c.execute(sql, args)]
    return {"pedidos": rows}


def pedido_salvar(dados, autor=""):
    d = dados if isinstance(dados, dict) else {}
    tipo = str(d.get("tipo") or "outro")
    if tipo not in ("limpeza", "manutencao", "enxoval", "alimentacao", "outro"):
        raise EstadiaErro("Tipo de pedido inválido.")
    descricao = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", str(d.get("descricao") or "")).strip()
    if not descricao or len(descricao) > 500:
        raise EstadiaErro("Descreva o pedido em até 500 caracteres.")
    status = str(d.get("status") or "aberto")
    if status not in ("aberto", "fazendo", "feito"):
        raise EstadiaErro("Situação de pedido inválida.")
    responsavel = re.sub(r"[\x00-\x1f\x7f]", "", str(d.get("responsavel") or "")).strip()[:80]
    rid = _id(d.get("reserva_id"), "uma reserva") if d.get("reserva_id") else None
    quarto = _id(d.get("quarto_id"), "um quarto") if d.get("quarto_id") else None
    pid = d.get("id")
    agora = int(time.time())
    with _db() as c:
        if rid and not c.execute("SELECT 1 FROM reservas WHERE id=?", (rid,)).fetchone():
            raise EstadiaErro("Reserva não encontrada.")
        if quarto and not c.execute("SELECT 1 FROM quartos WHERE id=?", (quarto,)).fetchone():
            raise EstadiaErro("Quarto não encontrado.")
        if pid:
            pid = _id(pid, "um pedido")
            if not c.execute("UPDATE pedidos SET reserva_id=?,quarto_id=?,tipo=?,descricao=?,status=?,responsavel=?,alterado=? WHERE id=?",
                             (rid, quarto, tipo, descricao, status, responsavel, agora, pid)).rowcount:
                raise EstadiaErro("Pedido não encontrado.")
        else:
            cur = c.execute("INSERT INTO pedidos(reserva_id,quarto_id,tipo,descricao,status,responsavel,criado,alterado) VALUES(?,?,?,?,?,?,?,?)",
                            (rid, quarto, tipo, descricao, status, responsavel, agora, agora))
            pid = cur.lastrowid
        row = c.execute("SELECT id,reserva_id,quarto_id,tipo,descricao,status,responsavel,criado,alterado FROM pedidos WHERE id=?", (pid,)).fetchone()
    return {"pedido": dict(row)}


def _estado_path():
    return Path(_G.get("AQUI") or Path(__file__).resolve().parent) / "hotel_estadia_estado.json"


def _estado_ler():
    try:
        d = json.loads(_estado_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _estado_gravar(d):
    path = _estado_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _nome_tipo(evento):
    evento = str(evento or "").lower()
    if "pre_reserva" in evento or "pre-reserva" in evento:
        return "hotel_pre_reserva"
    if "confirm" in evento:
        return "hotel_confirmada"
    aliases = {
        "pre_reserva": "hotel_pre_reserva", "pre_reservar": "hotel_pre_reserva", "pre_reserva_criada": "hotel_pre_reserva",
        "confirmada": "hotel_confirmada", "reserva_confirmada": "hotel_confirmada", "status_confirmada": "hotel_confirmada",
        "hotel_pre_reserva": "hotel_pre_reserva", "hotel_confirmada": "hotel_confirmada",
    }
    return aliases.get(evento)


def _contexto(reserva, evento):
    r = dict(reserva or {})
    cfg = _HOTEL.config() or {}
    rid = str(r.get("id") or "")
    nome = str(r.get("nome") or "")[:100]
    codigo = str(r.get("codigo") or "")[:32]
    entrada = str(r.get("entrada") or "")[:10]
    saida = str(r.get("saida") or "")[:10]
    cent = r.get("total_cent")
    try:
        total = "R$ %s,%02d" % (int(cent) // 100, int(cent) % 100)
    except (TypeError, ValueError):
        total = ""
    ctx = {"jid": str(r.get("jid") or ""), "nome": nome, "evento": "Hotel: " + evento.replace("hotel_", "").replace("_", " "),
           "hotel_codigo": codigo, "hotel_entrada": entrada, "hotel_saida": saida,
           "hotel_checkin": str(cfg.get("checkin") or "14:00")[:5], "hotel_checkout": str(cfg.get("checkout") or "12:00")[:5],
           "hotel_total": total, "hotel_avaliacao_url": str(cfg.get("avaliacao_url") or "")[:500],
           "descricao": "Reserva " + codigo, "valor": total, "gatilho_tipo": evento}
    return rid, ctx


def _carimbar(rid, evento):
    """Registro idempotente no histórico já criado por hotel.py, sob escrita serializada."""
    entidade = "hotel_automacao:" + evento[:80]
    try:
        registro = int(rid)
    except (TypeError, ValueError):
        return False
    with _db() as c:
        if c.execute("SELECT 1 FROM historico WHERE entidade=? AND registro_id=? LIMIT 1", (entidade, registro)).fetchone():
            return False
        c.execute("INSERT INTO historico(entidade,registro_id,evento,autor,em) VALUES(?,?,?,?,?)",
                  (entidade, registro, "tentativa", "Automações", int(time.time())))
    return True


def _disparar(evento, reserva, dias=None):
    if not _HOTEL or not _HOTEL.ativo():
        return 0
    r = dict(reserva or {})
    if r.get("status") in ("cancelada", "expirada", "nao_compareceu"):
        return 0
    rid, ctx = _contexto(r, evento)
    if not rid or not ctx["jid"]:
        return 0
    marcador = evento + (":" + str(dias) if evento == "hotel_pos_saida" and dias is not None else "")
    if not _carimbar(rid, marcador):
        return 0
    dados = _G.get("_fx_dados")
    rodar = _G.get("_fx_rodar")
    if not callable(dados) or not callable(rodar):
        return 0
    total = 0
    chave = "h:hotel:%s:%s" % (rid, marcador)
    for f in dados().get("fluxos") or []:
        if not f.get("ativo"):
            continue
        for gi, gat in enumerate(f.get("gatilhos") or []):
            if gat.get("tipo") == evento and (dias is None or evento != "hotel_pos_saida" or int(gat.get("dias", 1)) == dias):
                total += int(bool(rodar(f, dict(ctx), chave, gi=gi)))
    return total


def ao_mudar(evento, reserva):
    r = dict(reserva or {})
    st = str(r.get("status") or "").lower()
    tipo = _nome_tipo(evento)
    if tipo is None and evento in ("status", "mudar_status", "reserva"):
        tipo = {"pre_reserva": "hotel_pre_reserva", "confirmada": "hotel_confirmada"}.get(st)
    if tipo == "hotel_pre_reserva" and st not in ("pre_reserva", ""):
        return 0
    if tipo == "hotel_confirmada" and st != "confirmada":
        return 0
    return _disparar(tipo, r) if tipo else 0


def _reservas_ativas():
    with _db() as c:
        return [dict(r) for r in c.execute("""SELECT id,codigo,jid,nome,entrada,saida,status,total_cent FROM reservas
            WHERE status IN ('confirmada','hospedado','finalizada') ORDER BY id""")]


def tick(agora=None):
    """Processa somente eventos cuja hora prevista já chegou e não ficou velha."""
    global _ATIVO_ANTES, _ATIVO_DESDE
    if not _HOTEL or not _HOTEL.ativo():
        st = _estado_ler()
        if st.get("ativo"):
            st["ativo"] = False
            st["visto_em"] = time.time()
            _estado_gravar(st)
        _ATIVO_ANTES = False
        return 0
    agora = agora or datetime.now(_tz())
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=_tz())
    else:
        agora = agora.astimezone(_tz())
    with _LOCK:
        st = _estado_ler()
        agora_ts = time.time()
        # Após uma pausa longa, considera a volta como ativação nova para não
        # disparar na retomada eventos cuja janela passou enquanto o painel estava parado.
        reinicio_longo = agora_ts - float(st.get("visto_em") or 0) > 6 * 60 * 60
        if not st.get("ativo") or reinicio_longo or _ATIVO_ANTES is False or _ATIVO_ANTES is None:
            st["ativo_desde"] = agora_ts
        _ATIVO_DESDE = float(st.get("ativo_desde") or agora_ts)
        st.update(ativo=True, visto_em=agora_ts)
        _estado_gravar(st)
        _ATIVO_ANTES = True
        ativo_desde = _ATIVO_DESDE
    cfg = _HOTEL.config() or {}
    try:
        checkin = hora.fromisoformat(str(cfg.get("checkin") or "14:00"))
        checkout = hora.fromisoformat(str(cfg.get("checkout") or "12:00"))
    except ValueError:
        checkin, checkout = hora(14), hora(12)
    n = 0
    for r in _reservas_ativas():
        if not r.get("jid"):
            continue
        try:
            ent = date.fromisoformat(str(r.get("entrada"))[:10])
            sai = date.fromisoformat(str(r.get("saida"))[:10])
        except ValueError:
            continue
        eventos = [("hotel_vespera", datetime.combine(ent - timedelta(days=1), hora(9), _tz()))]
        eventos.append(("hotel_saida", datetime.combine(sai, checkout, _tz())))
        dias_configurados = set()
        for f in (_G.get("_fx_dados")() if callable(_G.get("_fx_dados")) else {}).get("fluxos", []):
            if not f.get("ativo"):
                continue
            for g in f.get("gatilhos") or []:
                if g.get("tipo") == "hotel_pos_saida":
                    try:
                        dias = int(g.get("dias", 1))
                        if 1 <= dias <= 365:
                            dias_configurados.add(dias)
                    except (TypeError, ValueError):
                        continue
        for dias in sorted(dias_configurados):
            eventos.append(("hotel_pos_saida", datetime.combine(sai + timedelta(days=dias), hora(9), _tz()), dias))
        for item in eventos:
            evento, previsto = item[:2]
            dias = item[2] if len(item) > 2 else None
            atraso = (agora - previsto).total_seconds()
            if atraso < 0 or atraso > 24 * 3600 or previsto.timestamp() < ativo_desde:
                continue
            n += _disparar(evento, r, dias=dias)
    return n


def _loop():
    time.sleep(16)
    while True:
        try:
            tick()
        except Exception:
            pass
        time.sleep(60)


def instalar(Handler, g, hotel):
    global _G, _HOTEL
    _G, _HOTEL = g, hotel
    key = (Handler, id(hotel))
    with _LOCK:
        if key in _INSTALADOS:
            return
        _INSTALADOS.add(key)
    try:
        hotel.ao_mudar(ao_mudar)
    except Exception:
        with _LOCK:
            _INSTALADOS.discard(key)
        raise
    if not any(t.name == "hotel-estadia-tick" and t.is_alive() for t in threading.enumerate()):
        threading.Thread(target=_loop, daemon=True, name="hotel-estadia-tick").start()


acoes_get = {"pedidos": (1, pedidos)}
acoes_post = {"pedido_salvar": (2, pedido_salvar)}
