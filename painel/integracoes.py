"""API keys and signed webhook registry for the WhatsApp panel.

API credentials are stored as SHA-256 digests. Webhook signing keys are derived
from a deployment secret (PANEL_WEBHOOK_MASTER_KEY), never persisted in clear.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import sqlite3
import ssl
import threading
import time
import urllib.parse
import http.client
from contextlib import contextmanager
from webhooks_fila import RETENCAO, SAIDA_DB

DB = SAIDA_DB
MODULES = ("conversas", "crm", "estoque", "financeiro")
PERMS = ("read", "write")
MAX_BODY = 256 * 1024
_lock = threading.RLock()
_g = None
_api_hits = {}
_api_send_hits = {}
_bad_bearer_hits = {}
_delivery_event = threading.Event()
_retry_delays = (60, 300, 1800, 7200, 21600)
_delivery_lease = 300
INVALID_BEARER_LIMIT = (30, 600)
SEND_LIMIT = (30, 60)


@contextmanager
def _db():
    os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript("""
      CREATE TABLE IF NOT EXISTS api_keys(id TEXT PRIMARY KEY,label TEXT NOT NULL,token_hash TEXT NOT NULL UNIQUE,
        scopes TEXT NOT NULL,owner_uid INTEGER,created INTEGER NOT NULL,expires INTEGER,revoked INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS webhooks(id TEXT PRIMARY KEY,label TEXT NOT NULL,url TEXT NOT NULL,events TEXT NOT NULL,
        owner_uid INTEGER,created INTEGER NOT NULL,enabled INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE IF NOT EXISTS webhook_deliveries(id INTEGER PRIMARY KEY,hook_id TEXT NOT NULL,event TEXT NOT NULL,
        status INTEGER NOT NULL,created INTEGER NOT NULL,detail TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS idx_webhook_delivery_time ON webhook_deliveries(created);
      CREATE TABLE IF NOT EXISTS webhook_fila(
        id INTEGER PRIMARY KEY AUTOINCREMENT, hook_id TEXT NOT NULL REFERENCES webhooks(id) ON DELETE CASCADE,
        event_id TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL,
        due REAL NOT NULL, updated REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        attempts INTEGER NOT NULL DEFAULT 0, cycle_attempts INTEGER NOT NULL DEFAULT 0,
        UNIQUE(hook_id,event_id));
      CREATE INDEX IF NOT EXISTS webhook_fila_due ON webhook_fila(state,due);
      CREATE INDEX IF NOT EXISTS webhook_fila_hook ON webhook_fila(hook_id,id);
      CREATE TABLE IF NOT EXISTS webhook_tentativas(
        job_id INTEGER NOT NULL REFERENCES webhook_fila(id) ON DELETE CASCADE,
        number INTEGER NOT NULL, created REAL NOT NULL, finished REAL, status INTEGER, detail TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(job_id,number));
    """)
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _json(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _bearer(handler):
    value = handler.headers.get("Authorization", "")
    if not value.startswith("Bearer "):
        return None
    return value[7:].strip()


def authenticate(handler):
    token = _bearer(handler)
    if not token or len(token) > 160:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _db() as c:
        row = c.execute("SELECT * FROM api_keys WHERE token_hash=? AND revoked=0", (digest,)).fetchone()
    if not row or (row["expires"] and row["expires"] < int(time.time())):
        return None
    try:
        scopes = json.loads(row["scopes"])
    except Exception:
        return None
    return {"id": row["id"], "label": row["label"], "scopes": scopes, "owner_uid": row["owner_uid"]}


def _has(key, module, permission):
    return permission in (key or {}).get("scopes", {}).get(module, [])


def _rate_ok(key_id):
    now = time.monotonic()
    with _lock:
        recent = [t for t in _api_hits.get(key_id, []) if now - t < 60]
        if len(recent) >= 120:
            _api_hits[key_id] = recent
            return False
        recent.append(now); _api_hits[key_id] = recent
        if len(_api_hits) > 1000: _api_hits.clear()
    return True


def _rate_bucket(store, key, limit, window):
    now = time.monotonic()
    with _lock:
        recent = [t for t in store.get(key, []) if now - t < window]
        if len(recent) >= limit:
            store[key] = recent
            return False
        recent.append(now)
        store[key] = recent
        if len(store) > 5000:
            for k, values in list(store.items()):
                filtered = [t for t in values if now - t < window]
                if filtered: store[k] = filtered
                else: store.pop(k, None)
    return True


def _reject_bearer(handler, *, limited=False, reason="invalid_or_revoked"):
    handler.close_connection = True
    ip = str(getattr(handler, "client_address", ("unknown",))[0])[:64]
    if _g:
        _g.get("registrar", lambda *a, **k: None)("api_bearer_rejected", ip, repetir=60,
                                                    reason=reason, rota=urllib.parse.urlsplit(handler.path).path)
    message = "Muitas tentativas de API invÃ¡lidas." if limited else "API key invÃ¡lida ou revogada."
    code = 429 if limited else 401
    return handler.json({"success": False, "erro": message}, code, {"Connection": "close", **({"Retry-After": "600"} if limited else {})})


def _close_json(handler, payload, status):
    handler.close_connection = True
    return handler.json(payload, status, {"Connection": "close"})


def _integration_error(handler, payload, status):
    return _close_json(handler, payload, status) if status in (401, 403, 413) else handler.json(payload, status)


def _framing_length(handler):
    """Reject ambiguous or invalid request framing before reading any body bytes."""
    if handler.headers.get_all("Transfer-Encoding"):
        raise ValueError("transfer-encoding")
    lengths = handler.headers.get_all("Content-Length") or []
    if len(lengths) != 1 or not lengths[0].strip().isdigit():
        raise ValueError("content-length")
    size = int(lengths[0].strip())
    if size > MAX_BODY:
        raise OverflowError("body-too-large")
    return size


def _bad_bearer_limited(handler):
    ip = str(getattr(handler, "client_address", ("unknown",))[0])[:64]
    return not _rate_bucket(_bad_bearer_hits, ip, *INVALID_BEARER_LIMIT)


def _can_revoke(user, modules):
    return all(_admin_module(user, module) for module in modules)


def _owner(key):
    uid = (key or {}).get("owner_uid")
    if not uid or not _g or not _g.get("gestao_mod"):
        return None
    gm = _g["gestao_mod"]
    gm.init()
    with gm.db() as c:
        row = c.execute("SELECT id,username FROM users WHERE id=? AND enabled=1", (uid,)).fetchone()
    return dict(row) if row else None


def _create_actor(key_id, scopes):
    """Create an uninteractive per-key actor for audited stock/finance writes."""
    gm = _g.get("gestao_mod") if _g else None
    if not gm or not any(m in scopes for m in ("estoque", "financeiro")):
        return None
    gm.init()
    username = "api_" + key_id[:16]
    salt = secrets.token_hex(16)
    with gm.db() as c:
        uid = c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?)", (username, salt, gm._pw(secrets.token_urlsafe(40), salt))).lastrowid
        for module in ("estoque", "financeiro"):
            perms = scopes.get(module, [])
            if perms:
                c.executemany("INSERT INTO grants(user_id,module,permission) VALUES(?,?,?)", [(uid, module, p) for p in perms])
        gm._audit(c, uid, "api_actor_created", "api_key", 0, {"key_id": key_id, "modules": sorted(scopes)})
    return uid


def _scope_schema(scopes):
    if not isinstance(scopes, dict) or set(scopes) - set(MODULES):
        raise ValueError("Escopos de módulo inválidos.")
    out = {}
    for module, values in scopes.items():
        if not isinstance(values, list) or any(v not in PERMS for v in values):
            raise ValueError("Escopo deve ser read ou write.")
        if "write" in values and "read" not in values:
            values = [*values, "read"]
        out[module] = sorted(set(values))
    if not any(out.values()):
        raise ValueError("Selecione ao menos um escopo.")
    return out


def _validate_webhook_url(url):
    p = urllib.parse.urlsplit(url if isinstance(url, str) else "")
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.fragment or p.query:
        raise ValueError("Webhook precisa usar HTTPS e não pode conter credenciais ou fragmento.")
    if len(url) > 2048 or p.port not in (None, 443):
        raise ValueError("URL de webhook inválida; somente HTTPS na porta 443 é aceito.")
    host = p.hostname.rstrip(".").lower()
    if host in ("localhost",) or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise ValueError("Destino local ou reservado bloqueado.")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Endereço privado/reservado bloqueado.")
        addresses = [str(ip)]
    except ValueError as exc:
        if "bloqueado" in str(exc):
            raise
        try:
            addresses = sorted({x[4][0] for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
        except OSError as e:
            raise ValueError("O domínio do webhook não resolve.") from e
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ValueError("Destino com DNS privado/reservado bloqueado.")
    return p, addresses


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Connect to a previously checked public IP while retaining TLS SNI/hostname checks."""
    def __init__(self, hostname, address, timeout):
        super().__init__(hostname, 443, timeout=timeout, context=ssl.create_default_context())
        self._pinned_address = address

    def connect(self):
        raw = socket.create_connection((self._pinned_address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _derive_hook_secret(hook_id):
    master = os.environ.get("PANEL_WEBHOOK_MASTER_KEY", "")
    if len(master) < 32:
        raise RuntimeError("Configure PANEL_WEBHOOK_MASTER_KEY com pelo menos 32 caracteres no ambiente.")
    return hmac.new(master.encode(), ("wa-hook:" + hook_id).encode(), hashlib.sha256).digest()


def _post_webhook(hook, event, payload, event_id):
    p, ips = _validate_webhook_url(hook["url"])
    secret = _derive_hook_secret(hook["id"])
    sig = hmac.new(secret, payload, hashlib.sha256).hexdigest()
    for address in ips[:3]:
        conn = None
        try:
            conn = _PinnedHTTPS(p.hostname, address, 5)
            conn.connect()
        except (OSError, ValueError):
            if conn:
                conn.close()
            continue
        try:
            path = urllib.parse.urlunsplit(("", "", p.path or "/", p.query, ""))
            conn.request("POST", path, payload, {"Content-Type": "application/json", "X-Webhook-Signature": "sha256=" + sig,
                          "X-Webhook-Event": event, "X-Webhook-Event-Id": event_id, "User-Agent": "MarkWhatsApp-Webhook/1"})
            status = conn.getresponse().status
            return status, "Entregue" if 200 <= status < 300 else "O destino recusou o aviso."
        finally:
            conn.close()
    return 0, "Não foi possível conectar ao destino."


def emit(event, data):
    """Grava o aviso para todas as assinaturas interessadas numa única transação."""
    import modulos
    if not modulos.ativo((_g or {}).get("AQUI", os.path.dirname(__file__)), "integracao"):
        return False
    # Conversation webhooks are event-only. Never disclose a JID or message text.
    if event == "conversas.sent":
        data = {}
    agora, event_id = time.time(), secrets.token_hex(12)
    body = _json({"id": event_id, "event": event, "created_at": int(agora), "data": data})
    try:
        with _db() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute("SELECT id,events FROM webhooks WHERE enabled=1").fetchall()
            c.executemany("""INSERT INTO webhook_fila(hook_id,event_id,event,body,created,due,updated)
                             VALUES(?,?,?,?,?,?,?)""",
                          [(r["id"], event_id, event, body, agora, agora, agora)
                           for r in rows if event in json.loads(r["events"])])
    except Exception as exc:
        if _g: _g.get("registrar", lambda *a, **k: None)("webhook_emit_failed", repetir=60, erro=type(exc).__name__)
        return False
    if rows:
        _delivery_event.set()
    return True


def _concluir_tentativa(c, job, status, detail, agora, inicio_espera):
    c.execute("""UPDATE webhook_tentativas SET status=?, detail=?, finished=?
                 WHERE job_id=? AND number=?""", (status, detail, agora, job["id"], job["attempts"]))
    if 200 <= status < 300:
        state, due = "delivered", agora
        c.execute("UPDATE webhook_fila SET body='' WHERE id=?", (job["id"],))
    elif job["cycle_attempts"] > len(_retry_delays):
        state, due = "failed", agora
    else:
        state, due = "pending", inicio_espera + _retry_delays[job["cycle_attempts"] - 1]
    c.execute("UPDATE webhook_fila SET state=?, due=?, updated=? WHERE id=?", (state, due, agora, job["id"]))


def _reservar_tentativa(agora):
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        interrompidos = c.execute("SELECT * FROM webhook_fila WHERE state='sending' AND due<=?", (agora,)).fetchall()
        for job in interrompidos:
            _concluir_tentativa(c, job, 0, "Envio interrompido. O destino pode ter recebido o aviso.", agora, job["updated"])
        job = c.execute("""SELECT f.*, w.url FROM webhook_fila f JOIN webhooks w ON w.id=f.hook_id
                           WHERE f.state='pending' AND f.due<=? AND w.enabled=1
                           ORDER BY f.due,f.id LIMIT 1""", (agora,)).fetchone()
        if not job:
            return None
        job = dict(job)
        job["attempts"] += 1
        job["cycle_attempts"] += 1
        c.execute("""UPDATE webhook_fila SET state='sending', updated=?, due=?, attempts=?, cycle_attempts=?
                     WHERE id=?""", (agora, agora + _delivery_lease, job["attempts"], job["cycle_attempts"], job["id"]))
        c.execute("INSERT INTO webhook_tentativas(job_id,number,created) VALUES(?,?,?)", (job["id"], job["attempts"], agora))
    return job


def processar_webhook():
    import modulos
    if not modulos.ativo((_g or {}).get("AQUI", os.path.dirname(__file__)), "integracao"):
        return False
    job = _reservar_tentativa(time.time())
    if not job:
        return False
    try:
        status, detail = _post_webhook({"id": job["hook_id"], "url": job["url"]}, job["event"],
                                       job["body"].encode(), job["event_id"])
    except (ValueError, RuntimeError):
        status, detail = 0, "Confira o endereço do destino e a configuração de assinatura."
    except (OSError, http.client.HTTPException):
        status, detail = 0, "O destino não confirmou o recebimento."
    agora = time.time()
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM webhook_fila WHERE id=? AND state='sending' AND attempts=?",
                     (job["id"], job["attempts"])).fetchone():
            _concluir_tentativa(c, job, status, detail, agora, agora)
    return True


def trabalhar_webhooks():
    limpar_em = 0
    while True:
        try:
            agora = time.time()
            if agora >= limpar_em:
                with _db() as c:
                    c.execute("DELETE FROM webhook_fila WHERE state='delivered' AND updated < ?", (agora - RETENCAO,))
                limpar_em = agora + 3600
            if processar_webhook():
                continue
        except Exception as e:
            _g.get("registrar", lambda *a, **k: None)("webhook_worker_erro", repetir=60, erro=type(e).__name__)
        _delivery_event.wait(2)
        _delivery_event.clear()


def _manager_user(handler):
    gm = _g.get("gestao_mod") if _g else None
    if not gm:
        return None
    cookie = getattr(handler, "_cookie", lambda _name: "")("gestao_sessao")
    return gm.user_for_token(cookie) if cookie else None


def _main_owner(handler):
    """Main panel session remains the full integration administrator."""
    if not _g or not _g.get("_pa_autorizado") or not _g["_pa_autorizado"](handler):
        return None
    token = getattr(handler, "_token", lambda: "")()
    return _g.get("gestao_mod").panel_owner() if token and _g.get("sessao_valida", lambda _t: False)(token) else None


def _admin_module(user, module):
    gm = _g.get("gestao_mod") if _g else None
    if not gm or not user:
        return False
    if module in ("estoque", "financeiro"):
        return gm.allowed(user, module, "admin")
    # GestÃ£o has no separate CRM/conversation grants. These scopes require a
    # company-wide manager with admin on both existing management modules.
    if module in ("conversas", "crm"):
        return all(gm.allowed(user, m, "admin") for m in ("estoque", "financeiro"))
    return False


def _require_module_admin(user, modules):
    missing = sorted(m for m in set(modules) if not _admin_module(user, m))
    if missing:
        raise PermissionError("Gestor precisa de admin para: " + ", ".join(missing))


def _audit_manager(user, action, entity, entity_id, detail):
    gm = _g.get("gestao_mod") if _g else None
    if not gm or not user:
        return
    try:
        gm.init()
        try:
            numeric_id = int(entity_id)
        except (TypeError, ValueError):
            numeric_id = 0
            detail = {**detail, "external_id": str(entity_id)[:80]}
        with gm.db() as c:
            gm._audit(c, user["id"], "integration_" + action, entity, numeric_id, detail)
    except Exception as exc:
        if _g: _g.get("registrar", lambda *a, **k: None)("integration_audit_failed", repetir=60, action=action, erro=type(exc).__name__)


def _hook_modules(events):
    mapping = {"conversas.sent":"conversas", "crm.updated":"crm",
               "estoque.created":"estoque", "estoque.movement":"estoque",
               "financeiro.created":"financeiro", "financeiro.settled":"financeiro"}
    return {mapping[event] for event in events if event in mapping}


def _visible_to_manager(user, modules):
    return bool(modules) and all(_admin_module(user, m) for m in modules)


def manage(handler, method, path, body=None):
    """Cookie-authenticated management endpoints used by Settings."""
    if not getattr(handler, "_integration_authorized", False) and not handler.portaria(post=(method == "POST")):
        return True
    if not _g or not _g.get("_pa_autorizado") or not _g["_pa_autorizado"](handler):
        return True
    manager = getattr(handler, "_integration_manager", None) or _manager_user(handler) or _main_owner(handler)
    if not manager:
        return _close_json(handler, {"success": False, "erro": "Entre com um usuario individual de gestao."}, 403)
    full_admin = bool(getattr(handler, "_integration_full_admin", False))
    if method == "GET" and path == "/api/integrations":
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path).query)
        antes = (query.get("falhas_antes") or [""])[0]
        if antes and (not antes.isascii() or not antes.isdecimal() or len(antes) > 18):
            return handler.json({"success": False, "erro": "Página inválida."}, 400)
        with _db() as c:
            keys = [dict(r) for r in c.execute("SELECT id,label,scopes,created,expires,revoked FROM api_keys ORDER BY created DESC")]
            hooks = [dict(r) for r in c.execute("SELECT id,label,url,events,created,enabled FROM webhooks ORDER BY created DESC")]
            hooks = [x for x in hooks if full_admin or _visible_to_manager(manager, _hook_modules(json.loads(x["events"])))]
            deliveries, falhas = _historico_webhooks(c, [x["id"] for x in hooks], int(antes) if antes else None)
        admin_modules = [m for m in MODULES if full_admin or _admin_module(manager, m)]
        keys = [x for x in keys if full_admin or _visible_to_manager(manager, json.loads(x["scopes"]).keys())]
        for x in keys: x["scopes"] = json.loads(x["scopes"])
        for x in hooks: x["events"] = json.loads(x["events"])
        return handler.json({"keys": keys, "webhooks": hooks, "deliveries": deliveries,
                             "falhas": falhas[:20], "falhas_antes": falhas[19]["id"] if len(falhas) > 20 else None,
                             "master_key_configured": len(os.environ.get("PANEL_WEBHOOK_MASTER_KEY", "")) >= 32,
                             "admin_modules": admin_modules})
    if method != "POST":
        return handler.json({"success": False, "erro": "Método não permitido."}, 405)
    if not isinstance(body, dict):
        return handler.json({"success": False, "erro": "JSON inválido."}, 400)
    action = body.get("action")
    try:
        if action == "create_key":
            label = str(body.get("label", "")).strip()[:80]
            if not label: raise ValueError("Informe um nome para a chave.")
            scopes = _scope_schema(body.get("scopes"))
            if not getattr(handler, "_integration_full_admin", False): _require_module_admin(manager, scopes.keys())
            with _db() as c:
                if c.execute("SELECT COUNT(*) FROM api_keys WHERE revoked=0").fetchone()[0] >= 100:
                    raise ValueError("Limite de 100 chaves ativas atingido.")
            token = "wa_live_" + secrets.token_urlsafe(36)
            kid = secrets.token_hex(12)
            expires = int(time.time()) + 90 * 86400
            owner_uid = _create_actor(kid, scopes)
            with _db() as c:
                c.execute("INSERT INTO api_keys(id,label,token_hash,scopes,owner_uid,created,expires) VALUES(?,?,?,?,?,?,?)",
                          (kid, label, hashlib.sha256(token.encode()).hexdigest(), _json(scopes), owner_uid, int(time.time()), expires))
            _audit_manager(manager, "key_created", "api_key", kid, {"label": label, "modules": sorted(scopes), "expires": expires})
            return handler.json({"success": True, "id": kid, "token": token, "expires": expires, "warning": "Copie agora; o segredo não poderá ser exibido novamente. A chave expira em 90 dias."})
        if action == "revoke_key":
            kid = str(body.get("id", ""))
            with _db() as c:
                row = c.execute("SELECT owner_uid,scopes FROM api_keys WHERE id=?", (kid,)).fetchone()
                if row and not getattr(handler, "_integration_full_admin", False):
                    _require_module_admin(manager, json.loads(row["scopes"]).keys())
                changed = c.execute("UPDATE api_keys SET revoked=1 WHERE id=?", (kid,)).rowcount
            if changed and row and row["owner_uid"] and _g and _g.get("gestao_mod"):
                with _g["gestao_mod"].db() as c: c.execute("UPDATE users SET enabled=0 WHERE id=?", (row["owner_uid"],))
            if changed: _audit_manager(manager, "key_revoked", "api_key", kid, {})
            return handler.json({"success": bool(changed)})
        if action == "create_webhook":
            label = str(body.get("label", "")).strip()[:80]
            p, ips = _validate_webhook_url(body.get("url", ""))
            events = body.get("events")
            allowed_events = {"conversas.sent", "crm.updated", "estoque.created", "estoque.movement", "financeiro.created", "financeiro.settled"}
            if not label or not isinstance(events, list) or not events or len(events) > 30 or any(not isinstance(x, str) for x in events) or not set(events) <= allowed_events:
                raise ValueError("Informe nome e eventos suportados.")
            if not getattr(handler, "_integration_full_admin", False): _require_module_admin(manager, _hook_modules(events))
            if not len(os.environ.get("PANEL_WEBHOOK_MASTER_KEY", "")) >= 32:
                raise RuntimeError("Configure PANEL_WEBHOOK_MASTER_KEY com pelo menos 32 caracteres no ambiente.")
            hid = secrets.token_hex(12)
            with _db() as c:
                if c.execute("SELECT COUNT(*) FROM webhooks WHERE enabled=1").fetchone()[0] >= 20:
                    raise ValueError("Limite de 20 webhooks ativos atingido.")
                c.execute("INSERT INTO webhooks(id,label,url,events,created) VALUES(?,?,?,?,?)",
                          (hid, label, body["url"], _json(sorted(set(events))), int(time.time())))
            secret = _derive_hook_secret(hid)
            _audit_manager(manager, "webhook_created", "webhook", hid, {"label": label, "events": sorted(set(events)), "host": p.hostname})
            import base64
            return handler.json({"success": True, "id": hid, "signing_secret": base64.urlsafe_b64encode(secret).decode().rstrip("="),
                                 "warning": "Copie agora; o segredo não será mostrado novamente."})
        if action == "delete_webhook":
            hid = str(body.get("id", ""))
            with _db() as c:
                row = c.execute("SELECT events FROM webhooks WHERE id=?", (hid,)).fetchone()
                if row and not getattr(handler, "_integration_full_admin", False): _require_module_admin(manager, _hook_modules(json.loads(row["events"])))
                c.execute("DELETE FROM webhook_deliveries WHERE hook_id=?", (hid,))
                changed = c.execute("DELETE FROM webhooks WHERE id=?", (hid,)).rowcount
            if changed: _audit_manager(manager, "webhook_deleted", "webhook", hid, {})
            return handler.json({"success": bool(changed)})
        if action == "retry_webhook":
            return _reenviar_webhook(handler, manager, full_admin, body.get("id"))
        raise ValueError("Ação desconhecida.")
    except PermissionError as e:
        return handler.json({"success": False, "erro": str(e)}, 403)
    except (ValueError, RuntimeError) as e:
        return handler.json({"success": False, "erro": str(e)}, 400)
    except sqlite3.IntegrityError:
        return handler.json({"success": False, "erro": "Registro duplicado."}, 409)


def _historico_webhooks(c, hooks, antes):
    if not hooks:
        return [], []
    param = ",".join("?" for _ in hooks)
    tentativas = [dict(r) for r in c.execute(f"""
        SELECT f.hook_id, f.event, a.status, a.created, a.detail, a.number AS tentativa
        FROM webhook_tentativas a JOIN webhook_fila f ON f.id=a.job_id WHERE f.hook_id IN ({param})
        UNION ALL
        SELECT hook_id, event, status, created, detail, NULL FROM webhook_deliveries WHERE hook_id IN ({param})
        ORDER BY created DESC LIMIT 20""", (*hooks, *hooks))]
    pagina = "" if antes is None else "AND f.id<?"
    falhas = [dict(r) for r in c.execute(f"""
        SELECT f.id, f.event, f.updated, f.attempts, w.label, w.enabled, a.status, a.detail
        FROM webhook_fila f JOIN webhooks w ON w.id=f.hook_id
        JOIN webhook_tentativas a ON a.job_id=f.id AND a.number=f.attempts
        WHERE f.state='failed' AND f.hook_id IN ({param}) {pagina} ORDER BY f.id DESC LIMIT 21""",
        hooks if antes is None else [*hooks, antes])]
    return tentativas, falhas


def _reenviar_webhook(handler, manager, full_admin, id_):
    if type(id_) is not int or not 0 < id_ < 2**63:
        raise ValueError("Identificador do aviso inválido.")
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("""SELECT f.state, f.hook_id, w.events, w.enabled FROM webhook_fila f
                           JOIN webhooks w ON w.id=f.hook_id WHERE f.id=?""", (id_,)).fetchone()
        if not row:
            return handler.json({"success": False, "erro": "Aviso não encontrado."}, 404)
        if not full_admin:
            _require_module_admin(manager, _hook_modules(json.loads(row["events"])))
        if row["state"] != "failed" or not row["enabled"]:
            return handler.json({"success": False, "erro": "Este aviso não está disponível para reenvio."}, 409)
        agora = time.time()
        c.execute("UPDATE webhook_fila SET state='pending', cycle_attempts=0, due=?, updated=? WHERE id=?",
                  (agora, agora, id_))
    _delivery_event.set()
    _audit_manager(manager, "webhook_retried", "webhook", row["hook_id"], {"delivery": id_})
    return handler.json({"success": True})


def api(handler, method, path, query, body, key):
    """Versioned API adapter over live panel/domain functions; all routes are explicit."""
    if not key:
        return _close_json(handler, {"success": False, "erro": "API key inválida ou revogada."}, 401)
    if not _rate_ok(key["id"]):
        return handler.json({"success": False, "erro": "Limite por chave excedido; tente novamente em um minuto."}, 429, {"Retry-After": "60"})
    parts = path.strip("/").split("/")
    if len(parts) < 3 or parts[:2] != ["api", "v1"]:
        return handler.json({"success": False, "erro": "Rota inexistente."}, 404)
    module = parts[2]
    if module == "ligacoes":   # POST /api/v1/ligacoes usa a chave de conversas (escrita)
        module, parts = "conversas", ["api", "v1", "conversas", "ligacoes"]
    permission = "read" if method == "GET" else "write"
    import modulos
    aqui = (_g or {}).get("AQUI", os.path.dirname(__file__))
    if not modulos.ativo(aqui, "integracao") or (module in modulos.IDS and not modulos.ativo(aqui, module)):
        return _close_json(handler, {"success": False, "erro": "Módulo indisponível nesta conta."}, 403)
    if module not in MODULES or not _has(key, module, permission):
        return _close_json(handler, {"success": False, "erro": "Escopo insuficiente."}, 403)
    try:
        if module == "conversas" and method == "GET":
            if len(parts) == 3:
                return handler.json(_g["api_chats"]())
            if len(parts) == 4 and parts[3] == "mensagens":
                jid = (query.get("jid") or [""])[0]
                if not jid or not _g["jid_conhecido"](jid): return handler.json({"success": False, "erro": "Conversa desconhecida."}, 404)
                lim = max(1, min(int((query.get("limit") or ["200"])[0]), 5000))
                return handler.json(_g["api_mensagens"](jid, lim, "", (query.get("before") or [""])[0][:80]))
        if module == "conversas" and method == "POST" and len(parts) == 4 and parts[3] == "ligacoes":
            result = _g["ligacao_registrar"](body)
            _g.get("registrar", lambda *a, **k: None)("api_call_transcript", key["id"], repetir=1, key_id=key["id"])
            return handler.json(result)
        if module == "conversas" and method == "POST" and len(parts) == 3:
            if not isinstance(body, dict) or set(body) - {"jid", "texto"}:
                raise ValueError("Envie somente jid e texto.")
            jid, texto = body.get("jid"), body.get("texto")
            if not isinstance(jid, str) or len(jid) > 160 or not _g["jid_conhecido"](jid):
                raise ValueError("Conversa desconhecida.")
            if not isinstance(texto, str) or not texto.strip() or len(texto) > 10000:
                raise ValueError("Texto obrigatório, até 10000 caracteres.")
            if not _rate_bucket(_api_send_hits, key["id"], *SEND_LIMIT):
                return handler.json({"success": False, "erro": "Limite de envio excedido."}, 429, {"Retry-After": "60"})
            payload = {"jid": jid, "texto": texto}
            result = _g["enviar_mensagem"](payload)
            if result.get("success"):
                try: emit("conversas.sent", {"jid": jid})
                except Exception: pass
                _g.get("registrar", lambda *a, **k: None)("api_conversation_sent", key["id"], repetir=1,
                    key_id=key["id"], target_hash=hashlib.sha256(jid.encode()).hexdigest()[:16])
            return handler.json(result)
        if module == "crm":
            crm = _g.get("_crm_domain")
            if not crm: return handler.json({"success": False, "erro": "CRM indisponível."}, 503)
            if method == "GET" and len(parts) == 3: return handler.json(crm.listar())
            if method == "POST" and len(parts) == 3:
                result = crm.salvar(body)
                if result.get("success"):
                    try: emit("crm.updated", {"id": result.get("id")})
                    except Exception: pass
                return handler.json(result)
        if module in ("estoque", "financeiro"):
            gm = _g.get("gestao_mod")
            user = _owner(key)
            if not gm or not user: return _close_json(handler, {"success": False, "erro": "Conta de gestão associada indisponível."}, 403)
            data = body if method == "POST" else {"action": "list" if module == "estoque" else "summary"}
            result = gm.inventory(user, data) if module == "estoque" else gm.finance(user, data)
            if method == "POST" and result.get("id"):
                event = ("estoque.created" if data.get("action") == "product" else "estoque.movement") if module == "estoque" else ("financeiro.settled" if data.get("action") == "settle" else "financeiro.created")
                try: emit(event, {"id": result["id"]})
                except Exception: pass
            return handler.json(result)
    except PermissionError:
        return _close_json(handler, {"success": False, "erro": "Permissão de gestão insuficiente."}, 403)
    except (ValueError, TypeError, sqlite3.IntegrityError) as e:
        return handler.json({"success": False, "erro": str(e)[:200]}, 400)
    except Exception as e:
        if _g: _g.get("registrar", lambda *a, **k: None)("api_integrations_error", repetir=60, modulo=module, erro=type(e).__name__)
        return handler.json({"success": False, "erro": "Falha ao consultar o módulo."}, 500)
    return handler.json({"success": False, "erro": "Rota inexistente."}, 404)


def install(Handler, g):
    global _g
    _g = g
    old_get, old_post, old_portaria = Handler.do_GET, Handler.do_POST, Handler.portaria

    def is_api(self):
        return urllib.parse.urlparse(self.path).path.startswith("/api/v1/") and authenticate(self) is not None

    def portaria(self, post):
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith("/api/v1/"):
            return old_portaria(self, post)
        key = authenticate(self)
        if not key:
            limited = _bad_bearer_limited(self)
            _reject_bearer(self, limited=limited)
            return False
        peer = getattr(self, "_peer", self.client_address[0])
        self._peer = peer
        if not g["ip_cliente_ok"](peer):
            _close_json(self, {"success": False, "erro": "A API aceita somente rede privada/VPN ou proxy configurado."}, 403); return False
        if not g["host_ok"](self.headers.get("Host", "")):
            _close_json(self, {"success": False, "erro": "Host inválido."}, 403); return False
        if post and (self.headers.get("Origin") != ("https://" if self.headers.get("X-Forwarded-Proto") == "https" else "http://") + self.headers.get("Host", "")
                     or self.headers.get("X-Painel") != "1"):
            _close_json(self, {"success": False, "erro": "Origem inválida."}, 403); return False
        self._pa_via_proxy = bool(g["_pa_estrito"](self))
        self.via_proxy = self._pa_via_proxy
        self.remoto = not g["ip_local"](peer)
        self.https = (self.connection.__class__.__name__ == "SSLSocket" or self.headers.get("X-Forwarded-Proto") == "https")
        if (self.remoto or self._pa_via_proxy) and (not self.https or (self._pa_via_proxy and not g["_pa_confiavel"]())):
            _close_json(self, {"success": False, "erro": "API remota requer HTTPS e proxy confiável configurado."}, 403); return False
        return True

    def read_body(self):
        try:
            n = _framing_length(self)
        except OverflowError:
            return _close_json(self, {"success": False, "erro": "Corpo grande demais."}, 413), None
        except ValueError:
            return _close_json(self, {"success": False, "erro": "Enquadramento HTTP inválido."}, 400), None
        raw = self.rfile.read(n)
        if len(raw) != n:
            return _close_json(self, {"success": False, "erro": "Corpo incompleto."}, 400), None
        try:
            return None, json.loads(raw or b"{}")
        except Exception:
            return _close_json(self, {"success": False, "erro": "JSON inválido."}, 400), None

    def manage_authenticated(self, method, path, body=None):
        return manage(self, method, path, body)

    def has_manager(self):
        gm = g.get("gestao_mod")
        cookie = self._cookie("gestao_sessao") if hasattr(self, "_cookie") else ""
        manager = gm.user_for_token(cookie) if gm and cookie else _main_owner(self)
        if not manager:
            _close_json(self, {"success": False, "erro": "Entre com um usuario individual de gestao."}, 403)
            return False
        self._integration_manager = manager
        self._integration_full_admin = not bool(cookie)
        return True

    def has_admin_for(self, modules):
        if not self.has_manager(): return False
        if not self._integration_full_admin and not all(_admin_module(self._integration_manager, m) for m in modules):
            _close_json(self, {"success": False, "erro": "Gestor sem permissao administrativa nos modulos solicitados."}, 403)
            return False
        return True

    def get(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/integrations":
            if not self.portaria(False): return
            if not self.has_manager(): return
            return self.manage_authenticated("GET", path)
        if path.startswith("/api/v1/"):
            if not self.portaria(False): return
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            return api(self, "GET", path, q, None, authenticate(self))
        return old_get(self)

    def post(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/api/integrations"):
            if not self.portaria(True): self.close_connection = True; return
            response, body = self.read_body()
            if response is not None: return response
            if not isinstance(body, dict): return _close_json(self, {"success": False, "erro": "JSON invalido."}, 400)
            action = body.get("action")
            modules = []
            try:
                if action == "create_key": modules = list(_scope_schema(body.get("scopes")))
                elif action == "create_webhook": modules = list(_hook_modules(body.get("events", [])))
                elif action == "revoke_key":
                    with _db() as c: row = c.execute("SELECT scopes FROM api_keys WHERE id=?", (str(body.get("id", "")),)).fetchone()
                    modules = list(json.loads(row["scopes"]).keys()) if row else []
                elif action == "delete_webhook":
                    with _db() as c: row = c.execute("SELECT events FROM webhooks WHERE id=?", (str(body.get("id", "")),)).fetchone()
                    modules = list(_hook_modules(json.loads(row["events"]))) if row else []
            except (ValueError, TypeError):
                return _close_json(self, {"success": False, "erro": "Escopo invalido."}, 400)
            if action in ("revoke_key", "delete_webhook") and not modules:
                return _close_json(self, {"success": False}, 404)
            if not self.has_admin_for(modules): return
            return self.manage_authenticated("POST", path, body)
        if path.startswith("/api/v1/"):
            if not self.portaria(True): self.close_connection = True; return
            response, body = self.read_body()
            if response is not None: return response
            return api(self, "POST", path, {}, body, authenticate(self))
        return old_post(self)

    Handler.portaria = portaria
    Handler.read_body = read_body
    Handler.manage_authenticated = manage_authenticated
    Handler.has_manager = has_manager
    Handler.has_admin_for = has_admin_for
    Handler.do_GET = get
    Handler.do_POST = post
