"""Email-required panel login and single-use password recovery."""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
import contextlib
import base64
from urllib.parse import urlsplit
from email.message import EmailMessage
from urllib.parse import quote

_g = None
_lock = threading.RLock()
_limits = {}
TOKEN_TTL = 30 * 60


def _db_path():
    return os.environ.get("PAINEL_RESET_DB") or os.path.join(_g["AQUI"], "password_reset.db")


@contextlib.contextmanager
def _db():
    path = _db_path()
    existed = os.path.exists(path)
    c = sqlite3.connect(path, timeout=10)
    if not existed:
        try: os.chmod(path, 0o600)
        except OSError: pass
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS reset_tokens (token_hash TEXT PRIMARY KEY, expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)")
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _smtp_configured():
    saved = _g.get("_cfg_painel", lambda: {})()
    host = os.environ.get("PAINEL_SMTP_HOST", saved.get("smtp_host", ""))
    sender = os.environ.get("PAINEL_SMTP_FROM", saved.get("smtp_from", ""))
    public_url = os.environ.get("PAINEL_PUBLIC_URL", saved.get("public_url", ""))
    port_value = os.environ.get("PAINEL_SMTP_PORT", saved.get("smtp_port", "587"))
    public = urlsplit(public_url)
    try: port_ok = 1 <= int(port_value) <= 65535
    except ValueError: port_ok = False
    password = os.environ.get("PAINEL_SMTP_PASSWORD") or _decrypt_smtp_secret(saved.get("smtp_password_enc", ""))
    return bool(host.strip() and sender.strip() and port_ok
                and public.scheme == "https" and public.hostname and not public.username
                and not public.password and not public.query and not public.fragment
                and (not saved.get("smtp_user") or password))


def _smtp_secret_key():
    path = os.path.join(_g["AQUI"], ".smtp-recovery-key")
    if os.path.exists(path):
        with open(path, "rb") as stream: raw = stream.read(64)
        if len(raw) != 32: raise RuntimeError("Chave local SMTP invÃ¡lida.")
        return raw
    raw = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream: stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return raw


def _encrypt_smtp_secret(secret):
    if not secret: return ""
    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise RuntimeError("DependÃªncia de criptografia ausente; configure PAINEL_SMTP_PASSWORD no ambiente.") from exc
    key = base64.urlsafe_b64encode(hashlib.sha256(_smtp_secret_key()).digest())
    return Fernet(key).encrypt(secret.encode()).decode()


def _decrypt_smtp_secret(encrypted):
    if not encrypted: return ""
    try:
        from cryptography.fernet import Fernet
        key = base64.urlsafe_b64encode(hashlib.sha256(_smtp_secret_key()).digest())
        return Fernet(key).decrypt(encrypted.encode()).decode()
    except Exception:
        return ""


def _rate_ok(ip, email_hash):
    now = time.time()
    with _lock:
        for key in list(_limits):
            _limits[key] = [t for t in _limits[key] if now - t < 3600]
            if not _limits[key]: _limits.pop(key, None)
        for key, cap in (("ip:" + ip, 8), ("email:" + email_hash, 3)):
            recent = _limits.setdefault(key, [])
            if len(recent) >= cap: return False
        _limits.setdefault("ip:" + ip, []).append(now)
        _limits.setdefault("email:" + email_hash, []).append(now)
    return True


def _send(email, token):
    saved = _g.get("_cfg_painel", lambda: {})()
    host = os.environ.get("PAINEL_SMTP_HOST", saved.get("smtp_host", "")).strip()
    port = int(os.environ.get("PAINEL_SMTP_PORT", saved.get("smtp_port", "587")))
    sender = os.environ.get("PAINEL_SMTP_FROM", saved.get("smtp_from", "")).strip()
    public = os.environ.get("PAINEL_PUBLIC_URL", saved.get("public_url", "")).rstrip("/")
    msg = EmailMessage()
    msg["Subject"] = "Redefinição de senha do painel WhatsApp"
    msg["From"] = sender
    msg["To"] = email
    msg.set_content("Foi solicitada uma redefinição de senha. O link expira em 30 minutos e só pode ser usado uma vez.\n\n"
                    + public + "/login?reset=" + quote(token, safe="") + "\n\nSe você não solicitou, ignore esta mensagem.")
    with smtplib.SMTP(host, port, timeout=8) as smtp:
        smtp.ehlo()
        smtp.starttls(); smtp.ehlo()
        user = os.environ.get("PAINEL_SMTP_USER", saved.get("smtp_user", ""))
        password = os.environ.get("PAINEL_SMTP_PASSWORD") or _decrypt_smtp_secret(saved.get("smtp_password_enc", ""))
        if user: smtp.login(user, password)
        smtp.send_message(msg)


def request_reset(email, ip):
    """Always returns the same user-facing result; does not reveal if email exists."""
    started = time.monotonic()
    email = _g["normalizar_email_login"](email)
    cfg = _g["_cfg_painel"]()
    exists = bool(email and _g["_EMAIL_LOGIN"].fullmatch(email)
                  and _g["_email_login_confere"](email, cfg))
    # Use a keyed digest derived from the stored password hash; no raw email is persisted.
    email_hash = hmac.new(str(cfg.get("senha_hash", "")).encode(), email.encode(), hashlib.sha256).hexdigest()
    rate_ok = _rate_ok(ip[:64], email_hash)
    if not _smtp_configured():
        time.sleep(max(0, 0.08 - (time.monotonic() - started)))
        return {"success": False, "unavailable": True,
                "message": "A recupera\u00e7\u00e3o por e-mail ainda n\u00e3o est\u00e1 habilitada. O administrador pode configurar o envio em Configura\u00e7\u00f5es."}
    if not rate_ok or not exists:
        time.sleep(max(0, 0.08 - (time.monotonic() - started)))
        return {"success": True, "message": "Se o e-mail estiver cadastrado, enviaremos instru\u00e7\u00f5es de recupera\u00e7\u00e3o."}
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    try:
        with _db() as c:
            c.execute("DELETE FROM reset_tokens WHERE expires<?", (int(time.time()),))
            c.execute("UPDATE reset_tokens SET used=1 WHERE used=0")
            c.execute("INSERT INTO reset_tokens(token_hash,expires,used) VALUES(?,?,0)", (digest, int(time.time()) + TOKEN_TTL))
        # SMTP latency and errors do not affect the anti-enumeration response.
        threading.Thread(target=_deliver_reset, args=(email, token, digest), daemon=True).start()
    except Exception:
        _g.get("registrar", lambda *a, **k: None)("password_reset_prepare_failed", repetir=60)
    time.sleep(max(0, 0.08 - (time.monotonic() - started)))
    return {"success": True, "message": "Se o e-mail estiver cadastrado, enviaremos instruções de recuperação."}


def _deliver_reset(email, token, digest):
    try: _send(email, token)
    except Exception:
        try:
            with _db() as c: c.execute("UPDATE reset_tokens SET used=1 WHERE token_hash=?", (digest,))
        except Exception: pass
        _g.get("registrar", lambda *a, **k: None)("password_reset_delivery_failed", repetir=60)


def confirm_reset(token, email, password):
    email = _g["normalizar_email_login"](email)
    if not isinstance(token, str) or not 20 <= len(token) <= 200:
        raise ValueError("Link inválido ou expirado.")
    if not isinstance(password, str) or not 12 <= len(password) <= 200 or not password.isprintable():
        raise ValueError("A senha deve ter de 12 a 200 caracteres imprimíveis.")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        with _db() as c:
            row = c.execute("SELECT expires,used FROM reset_tokens WHERE token_hash=?", (digest,)).fetchone()
            if not row or row["used"] or row["expires"] < int(time.time()):
                raise ValueError("Link inválido ou expirado.")
            cfg = _g["_cfg_painel"]()
            if not email or not _g["_email_login_confere"](email, cfg):
                raise ValueError("Link inválido ou expirado.")
            with _g["_acesso_lock"]:
                with _g["_editar_config_painel"]() as current:
                    if not _g["_email_login_confere"](email, current):
                        raise ValueError("Link inválido ou expirado.")
                    if _g["senha_confere"](password, current):
                        raise ValueError("Escolha uma senha diferente da atual.")
                    current["senha_hash"] = _g["_hash_senha"](password)
                _g["_sessoes"].clear()
                _g["_sessoes_gravar"]()
            c.execute("UPDATE reset_tokens SET used=1")
    _g.get("registrar", lambda *a, **k: None)("password_reset_completed")
    return {"success": True}


def install(Handler, g):
    global _g
    _g = g
    old_get, old_post, old_portaria = Handler.do_GET, Handler.do_POST, Handler.portaria
    page = g["PAGINA_LOGIN"]
    page = re.sub(r"<p>Entre com a senha\..*?</p>", "<p>Entre com seu e-mail cadastrado e senha.</p>", page, count=1)
    page = page.replace("E-mail (opcional)", "E-mail")
    page = page.replace('autocomplete="username" maxlength="254">', 'autocomplete="username" maxlength="254" required>')
    extras = '<a id="forgot" href="#reset">Esqueci a senha</a><form id="reset-request" hidden><label for="reset-email">E-mail de acesso</label><input id="reset-email" type="email" required maxlength="254"><button type="submit">Enviar instruções</button><p id="reset-result" role="status"></p></form><form id="reset-confirm" hidden><input id="reset-token" type="hidden"><label for="reset-confirm-email">E-mail</label><input id="reset-confirm-email" type="email" required maxlength="254"><label for="reset-password">Nova senha</label><input id="reset-password" type="password" minlength="12" maxlength="200" required><button type="submit">Redefinir senha</button><p id="reset-confirm-result" role="status"></p></form><p id="smtp-admin-link"><a href="/login#smtp">Configurar envio de recuperação</a></p><form id="smtp-settings" hidden><h2>Configuração de envio</h2><label>Servidor SMTP<input id="smtp-host" required maxlength="253"></label><label>Porta STARTTLS<input id="smtp-port" type="number" min="1" max="65535" value="587" required></label><label>Remetente<input id="smtp-from" type="email" required maxlength="254"></label><label>Usuário SMTP (opcional)<input id="smtp-user" maxlength="254"></label><label>Senha SMTP (deixe vazio para manter)<input id="smtp-password" type="password" maxlength="512" autocomplete="new-password"></label><label>URL pública HTTPS<input id="smtp-public" type="url" required maxlength="2048"></label><button type="submit">Salvar configuração</button><p id="smtp-result" role="status"></p></form>'
    page = page.replace('</form>\n<script>', '</form>' + extras + '\n<script>')
    page = page.replace('document.getElementById("f").onsubmit = async e =>', '''const resetRequest=document.getElementById("reset-request"),resetConfirm=document.getElementById("reset-confirm"),params=new URLSearchParams(location.search),resetToken=params.get("reset");
if(resetToken){document.getElementById("f").hidden=true;document.getElementById("forgot").hidden=true;resetConfirm.hidden=false;document.getElementById("reset-token").value=resetToken;}
document.getElementById("forgot").onclick=e=>{e.preventDefault();resetRequest.hidden=!resetRequest.hidden;};
const smtpForm=document.getElementById("smtp-settings");
if(location.hash==="#smtp"){document.getElementById("f").hidden=true;document.getElementById("forgot").hidden=true;resetRequest.hidden=true;smtpForm.hidden=false;}
if(location.hash==="#smtp"){fetch("/api/password-reset/settings",{cache:"no-store"}).then(r=>r.json()).then(c=>{if(!c.success){for(const [id,key] of [["smtp-host","smtp_host"],["smtp-port","smtp_port"],["smtp-from","smtp_from"],["smtp-user","smtp_user"],["smtp-public","public_url"]])document.getElementById(id).value=c[key]||"";document.getElementById("smtp-result").textContent=c.smtp_password_saved?"Senha já salva; deixe vazio para manter.":"Senha SMTP ainda não configurada.";}}).catch(()=>{});}
smtpForm.onsubmit=async e=>{e.preventDefault();try{const r=await fetch("/api/password-reset/settings",{method:"POST",headers:{"Content-Type":"application/json","X-Painel":"1"},body:JSON.stringify({smtp_host:document.getElementById("smtp-host").value,smtp_port:document.getElementById("smtp-port").value,smtp_from:document.getElementById("smtp-from").value,smtp_user:document.getElementById("smtp-user").value,smtp_password:document.getElementById("smtp-password").value,public_url:document.getElementById("smtp-public").value})});const j=await r.json();if(!r.ok)throw new Error(j.erro||"Não foi possível salvar.");document.getElementById("smtp-password").value="";document.getElementById("smtp-result").textContent=j.configured?"Configuração salva; valide com envio de teste.":"Configuração incompleta.";}catch(err){document.getElementById("smtp-result").textContent=err.message;}};
resetRequest.onsubmit=async e=>{e.preventDefault();try{const r=await fetch("/api/password-reset/request",{method:"POST",headers:{"Content-Type":"application/json","X-Painel":"1"},body:JSON.stringify({email:document.getElementById("reset-email").value})});const j=await r.json();document.getElementById("reset-result").textContent=j.message||"Se o e-mail estiver cadastrado, enviaremos instruções de recuperação.";}catch(_){document.getElementById("reset-result").textContent="Não foi possível processar agora.";}};
resetConfirm.onsubmit=async e=>{e.preventDefault();try{const r=await fetch("/api/password-reset/confirm",{method:"POST",headers:{"Content-Type":"application/json","X-Painel":"1"},body:JSON.stringify({email:document.getElementById("reset-confirm-email").value,token:document.getElementById("reset-token").value,password:document.getElementById("reset-password").value})});const j=await r.json();if(!r.ok)throw new Error(j.erro||"Link inválido ou expirado.");document.getElementById("reset-confirm-result").textContent="Senha redefinida. Entre com a nova senha.";}catch(err){document.getElementById("reset-confirm-result").textContent=err.message;}};
document.getElementById("f").onsubmit = async e =>''')
    g["PAGINA_LOGIN"] = page
    if "csp_com_scripts" in g: g["CSP_LOGIN"] = g["csp_com_scripts"](page)

    def portaria(self, post):
        path = __import__("urllib.parse").parse.urlsplit(self.path).path
        if path in ("/api/password-reset/request", "/api/password-reset/confirm", "/api/password-reset/settings"):
            original = self.path
            self.path = "/api/login"
            try: return old_portaria(self, post)
            finally: self.path = original
        return old_portaria(self, post)

    def get(self):
        path = __import__("urllib.parse").parse.urlsplit(self.path).path
        if path != "/api/password-reset/settings": return old_get(self)
        if not self.portaria(False): return
        gm = _g.get("gestao_mod")
        cookie = self._cookie("gestao_sessao") if hasattr(self, "_cookie") else ""
        user = gm.user_for_token(cookie) if gm and cookie else None
        main = bool(_g.get("sessao_valida", lambda _t: False)(self._token()))
        if not main and (not user or not gm or not all(gm.allowed(user, m, "admin") for m in ("estoque", "financeiro"))):
            return self.json({"success": False, "erro": "Permissão administrativa necessária."}, 403)
        cfg = _g["_cfg_painel"]()
        return self.json({"smtp_host": cfg.get("smtp_host", ""), "smtp_port": cfg.get("smtp_port", 587),
                          "smtp_from": cfg.get("smtp_from", ""), "smtp_user": cfg.get("smtp_user", ""),
                          "public_url": cfg.get("public_url", ""), "smtp_password_saved": bool(cfg.get("smtp_password_enc") or os.environ.get("PAINEL_SMTP_PASSWORD")),
                          "configured": _smtp_configured()}, extra={"Cache-Control": "no-store"})

    def post(self):
        path = __import__("urllib.parse").parse.urlsplit(self.path).path
        if path not in ("/api/password-reset/request", "/api/password-reset/confirm", "/api/password-reset/settings"):
            return old_post(self)
        try:
            lengths = self.headers.get_all("Content-Length") or []
            if self.headers.get_all("Transfer-Encoding") or len(lengths) != 1 or not lengths[0].strip().isdigit():
                self.close_connection = True
                return self.json({"success": False, "erro": "Requisição inválida."}, 400, {"Connection": "close", "Cache-Control": "no-store"})
            size = int(lengths[0].strip())
            if size > 4096:
                self.close_connection = True
                return self.json({"success": False, "erro": "Requisição inválida."}, 413, {"Connection": "close", "Cache-Control": "no-store"})
            raw_body = self.rfile.read(size)
            # Login recovery is intentionally public; private SMTP settings still
            # enforce the panel and module-admin checks below.
            body = json.loads(raw_body or b"{}")
            if not isinstance(body, dict): raise ValueError("Requisição inválida.")
            if path.endswith("/settings"):
                if not _g.get("_pa_autorizado", lambda _h: False)(self):
                    return self.json({"success": False, "erro": "Acesso negado."}, 403)
                user = _g.get("_gestao_user", lambda: None)()
                gm = _g.get("gestao_mod")
                main = bool(_g.get("sessao_valida", lambda _t: False)(self._token()))
                if not main and (not user or not gm or not all(gm.allowed(user, m, "admin") for m in ("estoque", "financeiro"))):
                    return self.json({"success": False, "erro": "Permissão administrativa necessária."}, 403)
                smtp_user = str(body.get("smtp_user", "")).strip()[:254]
                smtp_password = body.get("smtp_password")
                with _g["_editar_config_painel"]() as cfg:
                    cfg.pop("smtp_password", None)
                    for key, limit in (("smtp_host", 253), ("smtp_from", 254), ("public_url", 2048)):
                        value = str(body.get(key, "")).strip()
                        if not value or len(value) > limit: raise ValueError("Host, remetente e URL HTTPS são obrigatórios.")
                        cfg[key] = value
                    port = int(body.get("smtp_port", 587))
                    if not 1 <= port <= 65535: raise ValueError("Porta SMTP inválida.")
                    cfg["smtp_port"] = port
                    cfg["smtp_user"] = smtp_user
                    if smtp_password:
                        if not isinstance(smtp_password, str) or len(smtp_password) > 512: raise ValueError("Senha SMTP inválida.")
                        cfg["smtp_password_enc"] = _encrypt_smtp_secret(smtp_password)
                    elif body.get("clear_password"):
                        cfg.pop("smtp_password_enc", None)
                configured = _smtp_configured()
                _g.get("registrar", lambda *a, **k: None)("password_reset_smtp_settings_saved", smtp_host=str(body.get("smtp_host", ""))[:253], configured=configured)
                return self.json({"success": True, "configured": configured, "smtp_password_saved": bool(_g["_cfg_painel"]().get("smtp_password_enc"))}, extra={"Cache-Control": "no-store"})
            if path.endswith("/request"):
                result = request_reset(body.get("email", ""), self.client_address[0])
                status = 503 if result.pop("unavailable", False) else 200
                return self.json(result, status, extra={"Cache-Control": "no-store"})
            result = confirm_reset(body.get("token", ""), body.get("email", ""), body.get("password", ""))
            return self.json(result, extra={"Cache-Control": "no-store"})
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            self.close_connection = True
            return self.json({"success": False, "erro": str(e)[:180]}, 400, {"Connection": "close", "Cache-Control": "no-store"})
        except Exception:
            _g.get("registrar", lambda *a, **k: None)("password_reset_error", repetir=60)
            return self.json({"success": True, "message": "Se o e-mail estiver cadastrado, enviaremos instruções de recuperação."}, extra={"Cache-Control": "no-store"})

    Handler.portaria = portaria
    Handler.do_GET = get
    Handler.do_POST = post
