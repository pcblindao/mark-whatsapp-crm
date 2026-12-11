"""Email-required panel login and single-use password recovery."""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import sqlite3
import threading
import time
import contextlib
import base64
from urllib.parse import urlsplit
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import quote
from politica_senha import BASES_COMUNS, verificar
from tenant import empresa

_g = None
_lock = threading.RLock()
_limits = {}
TOKEN_TTL = 30 * 60

class _RecoveryError(ValueError):
    """A validation message safe to display on the login page."""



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
    try:
        public = urlsplit(public_url)
        port_ok = 1 <= int(port_value) <= 65535
        public.port  # Validate an explicit URL port as well.
    except (ValueError, TypeError):
        return False
    user = os.environ.get("PAINEL_SMTP_USER", saved.get("smtp_user", ""))
    password = os.environ.get("PAINEL_SMTP_PASSWORD") or _decrypt_smtp_secret(saved.get("smtp_password_enc", ""))
    return bool(host.strip() and sender.strip() and port_ok
                and public.scheme == "https" and public.hostname and not public.username
                and not public.password and not public.query and not public.fragment
                and (not user or password))


def _smtp_secret_key():
    path = os.path.join(_g["AQUI"], ".smtp-recovery-key")
    if os.path.exists(path):
        with open(path, "rb") as stream: raw = stream.read(64)
        if len(raw) != 32: raise _RecoveryError("Chave local SMTP inválida.")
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
        raise _RecoveryError("Dependência de criptografia ausente. Configure PAINEL_SMTP_PASSWORD no ambiente.") from exc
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


def _tls_context(host, saved):
    """Verifica o certificado. Servidor próprio com autoassinado: confia só no arquivo indicado, para aquele host."""
    ca = saved.get("smtp_ca_file", "")
    if ca and host == saved.get("smtp_ca_host", ""):
        context = ssl.create_default_context(cafile=ca)
        context.check_hostname = False  # o certificado fixado não traz o nome do host
        return context
    return ssl.create_default_context()


def _send(email, token=None):
    saved = _g.get("_cfg_painel", lambda: {})()
    host = os.environ.get("PAINEL_SMTP_HOST", saved.get("smtp_host", "")).strip()
    port = int(os.environ.get("PAINEL_SMTP_PORT", saved.get("smtp_port", "587")))
    sender = os.environ.get("PAINEL_SMTP_FROM", saved.get("smtp_from", "")).strip()
    public = os.environ.get("PAINEL_PUBLIC_URL", saved.get("public_url", "")).rstrip("/")
    msg = EmailMessage()
    msg["Subject"] = "Teste de envio do Mark CRM" if token is None else "Redefinição de senha do Mark CRM"
    sender_name = os.environ.get("PAINEL_SMTP_FROM_NAME", "MarkCloud").strip() or "MarkCloud"
    msg["From"] = formataddr((sender_name, sender))
    msg["To"] = email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    if token is None:
        msg.set_content("O envio de e-mail de recuperação do painel funcionou.")
    else:
        msg.set_content("Use o link em até 30 minutos para redefinir sua senha. Ele vale uma única vez.\n\n"
                        + public + "/login#reset=" + quote(token, safe="") + "\n\nSe você não solicitou, ignore esta mensagem.")
    context = _tls_context(host, saved)
    if port == 465:
        connection = smtplib.SMTP_SSL(host, port, timeout=8, context=context)
    else:
        connection = smtplib.SMTP(host, port, timeout=8)
    with connection as smtp:
        if port != 465:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        user = os.environ.get("PAINEL_SMTP_USER", saved.get("smtp_user", ""))
        password = os.environ.get("PAINEL_SMTP_PASSWORD") or _decrypt_smtp_secret(saved.get("smtp_password_enc", ""))
        if user: smtp.login(user, password)
        smtp.send_message(msg, to_addrs=[email])


def _test_email():
    email = _g["normalizar_email_login"](_g["_cfg_painel"]().get("email_login"))
    if not email or not _g["_EMAIL_LOGIN"].fullmatch(email):
        raise _RecoveryError("Cadastre um e-mail de acesso válido no painel antes do teste.")
    if not _smtp_configured():
        raise _RecoveryError("Complete e salve as configurações de envio antes do teste.")
    try:
        _send(email)
    except smtplib.SMTPAuthenticationError:
        raise _RecoveryError("Autenticação SMTP recusada. Confira o usuário e a senha.") from None
    except ssl.SSLCertVerificationError:
        raise _RecoveryError("O certificado TLS do servidor SMTP não pôde ser verificado.") from None
    except (smtplib.SMTPException, OSError, ValueError):
        raise _RecoveryError("Falha no envio de teste. Confira servidor, porta, TLS e remetente.") from None
    return {"success": True, "message": "E-mail de teste enviado ao e-mail de acesso do painel."}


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
                "message": "O envio de links está indisponível. Peça ao administrador do painel para configurar o envio de recuperação."}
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
        raise _RecoveryError("Link inválido ou expirado.")
    erro = verificar(password, email, empresa())
    if erro:
        raise _RecoveryError(erro)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        with _db() as c:
            row = c.execute("SELECT expires,used FROM reset_tokens WHERE token_hash=?", (digest,)).fetchone()
            if not row or row["used"] or row["expires"] < int(time.time()):
                raise _RecoveryError("Link inválido ou expirado.")
            cfg = _g["_cfg_painel"]()
            if not email or not _g["_email_login_confere"](email, cfg):
                raise _RecoveryError("Link inválido ou expirado.")
            with _g["_acesso_lock"]:
                with _g["_editar_config_painel"]() as current:
                    if not _g["_email_login_confere"](email, current):
                        raise _RecoveryError("Link inválido ou expirado.")
                    if _g["senha_confere"](password, current):
                        raise _RecoveryError("Escolha uma senha diferente da atual.")
                    current["senha_hash"] = _g["_hash_senha"](password)
                _g["_sessoes"].clear()
                _g["_sessoes_gravar"]()
            c.execute("UPDATE reset_tokens SET used=1")
    _g.get("registrar", lambda *a, **k: None)("password_reset_completed")
    return {"success": True}


_RECOVERY_STYLE = """
[hidden]{display:none!important}
body{flex-direction:column}
form{margin:auto;flex-shrink:0}
form a{color:var(--t);text-underline-offset:3px}
.recovery-nav{display:grid;gap:10px;margin-top:16px;text-align:center}
.secondary{margin:0 0 12px;background:transparent;border:1px solid var(--s);color:var(--t)}
button:disabled{opacity:.6;cursor:wait}
.status:not(:empty){margin:12px 0 0}
#reset-regras{margin:5px 0 8px;padding-left:18px;font-size:13px}
#reset-regras [data-ok=true]{color:#6fdbac}
.olho-reset{margin:3px 0 8px}
.olho-reset svg{width:18px;height:18px;vertical-align:middle}
"""

_OLHO = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">'
         '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/>'
         '<circle cx="12" cy="12" r="2.5"/></svg>')

_RECOVERY_FORMS = """
<nav class="recovery-nav"><a href="#forgot">Esqueci a senha</a>
<a id="smtp-link" href="#smtp" hidden>Configurar envio de recuperação</a></nav>
<p id="login-status" class="status" role="status"></p></form>
<form id="forgot" method="post" hidden>
<h1>Recuperar senha</h1><p>Informe seu e-mail de acesso para solicitar o link.</p>
<label>E-mail de acesso<input name="email" type="email" autocomplete="username" required maxlength="254"></label>
<button>Enviar link</button></form>
<form id="new-password" method="post" hidden>
<h1>Nova senha</h1><p id="password-rule">Use pelo menos 10 caracteres com uma letra e um número. Evite senhas comuns e dados da conta.</p>
<label>E-mail de acesso<input name="email" type="email" autocomplete="username" required maxlength="254"></label>
<label>Nova senha<input name="password" type="password" autocomplete="new-password" required
 minlength="10" maxlength="200" aria-describedby="password-rule reset-regras"></label>
<button class="secondary olho-reset" id="show-password" type="button" aria-label="Mostrar senha" aria-pressed="false">__OLHO__</button>
<ul id="reset-regras"><li>Pelo menos 10 caracteres</li><li>Uma letra e um número</li>
<li>Evite senhas comuns</li><li>Diferente do e-mail e do nome da empresa</li></ul>
<p id="reset-forca" role="status"></p>
<label>Confirme a nova senha<input name="repeat" type="password" autocomplete="new-password" required
 minlength="10" maxlength="200" aria-describedby="reset-confere"></label>
<button class="secondary olho-reset" id="show-repeat" type="button" aria-label="Mostrar confirmação da senha" aria-pressed="false">__OLHO__</button>
<p id="reset-confere" role="status"></p>
<button>Redefinir senha</button></form>
<form id="smtp" method="post" hidden>
<h1>Configurar envio de recuperação</h1><p>Salve os dados antes de enviar um teste ao e-mail de acesso.</p>
<label>Servidor SMTP<input name="smtp_host" required maxlength="253"></label>
<label>Porta (465 para TLS direto, 587 para STARTTLS)<input name="smtp_port" type="number" min="1" max="65535" required></label>
<label>Remetente<input name="smtp_from" type="email" required maxlength="254"></label>
<label>Usuário SMTP (opcional)<input name="smtp_user" maxlength="254"></label>
<label>Senha SMTP (deixe em branco para manter)<input name="smtp_password" type="password" autocomplete="new-password" maxlength="512"></label>
<label>URL pública HTTPS<input name="public_url" type="url" required maxlength="2048"></label>
<button>Salvar configuração</button>
<button class="secondary" id="test-email" type="button">Enviar e-mail de teste</button></form>
""".replace("__OLHO__", _OLHO)

_RECOVERY_SCRIPT = """
<script>
(() => {
  const byId = id => document.getElementById(id);
  const login = byId("f"), forgot = byId("forgot"), confirm = byId("new-password"), smtp = byId("smtp");
  const forms = [login, forgot, confirm, smtp];
  const base = "/api/password-reset/";
  const politica = __POLITICA_SENHA__;
  let token = null;
  function takeToken() {  // lê o token do link e tira da barra de endereço
    const url = new URL(location.href);
    const fragment = new URLSearchParams(url.hash.slice(1));
    if (!fragment.has("reset") && !url.searchParams.has("reset")) return;
    token = fragment.get("reset") || url.searchParams.get("reset");
    url.searchParams.delete("reset");
    url.hash = "";
    history.replaceState(history.state, "", url);
  }
  takeToken();

  for (const form of forms.slice(1)) {
    form.insertAdjacentHTML("beforeend", '<p class="status" role="status"></p><nav class="recovery-nav"><a href="/login">Voltar ao login</a></nav>');
  }
  function show(form) {
    for (const item of forms) item.hidden = item !== form;
    if (form !== login) form.querySelector("input").focus();
  }
  let settingsDenied = false;
  function route() {
    takeToken();
    if (token) show(confirm);
    else if (location.hash === "#forgot") show(forgot);
    else if (location.hash === "#smtp" && !byId("smtp-link").hidden) show(smtp);
    else if (location.hash === "#smtp" && settingsDenied) loginMessage("Entre com uma sessão administrativa para configurar o envio.");
    else show(login);
  }
  function loginMessage(message) {
    const clean = new URL(location.href);
    clean.hash = "";
    history.replaceState(history.state, "", clean);
    show(login);
    byId("login-status").textContent = message;
    byId("email").focus();
  }
  window.addEventListener("hashchange", () => { if (location.hash === "#forgot") token = null; route(); });
  route();
  async function settings() {
    try {
      const r = await fetch(base + "settings", {cache:"no-store", redirect:"error"});
      if (r.status !== 200) throw new Error();
      const cfg = await r.json();
      for (const key of ["smtp_host","smtp_port","smtp_from","smtp_user","public_url"])
        smtp.elements[key].value = cfg[key] ?? "";
      byId("smtp-link").hidden = false;
      if (location.hash === "#smtp") route();
    } catch {
      settingsDenied = true;
      if (location.hash === "#smtp") route();
    }
  }
  settings();

  for (const [id, campo, rotulo] of [["show-password", "password", "senha"],
      ["show-repeat", "repeat", "confirmação da senha"]]) {
    const toggle = byId(id);
    toggle.onclick = () => {
      const visible = confirm.elements[campo].type === "password";
      confirm.elements[campo].type = visible ? "text" : "password";
      toggle.setAttribute("aria-label", (visible ? "Ocultar " : "Mostrar ") + rotulo);
      toggle.setAttribute("aria-pressed", String(visible));
    };
  }
  function requisitosSenha() {
    const senha = confirm.elements.password.value;
    const normalizar = texto => texto.normalize("NFKC").trim().replace(/\\s+/g, " ").toLocaleLowerCase("pt-BR");
    const valor = normalizar(senha);
    const comum = politica.bases.some(base => valor.startsWith(base) && /^[0-9!@#$%._-]*$/.test(valor.slice(base.length)));
    return [Array.from(senha).length >= 10, /\\p{L}/u.test(senha) && /[0-9]/.test(senha),
      !comum, ![confirm.elements.email.value, politica.empresa].map(normalizar).includes(valor)];
  }
  confirm.addEventListener("input", () => {
    const {password, repeat} = confirm.elements;
    const verifica = requisitosSenha();
    verifica.forEach((ok, indice) => byId("reset-regras").children[indice].dataset.ok = String(Boolean(password.value) && ok));
    const forca = !verifica.every(Boolean) ? "fraca" : password.value.length >= 14 ? "forte" : "boa";
    byId("reset-forca").textContent = password.value ? "Força da senha: " + forca : "";
    byId("reset-confere").textContent = repeat.value && repeat.value !== password.value ? "As senhas precisam coincidir." : "";
  });

  async function send(form, action, data, onSuccess) {
    const buttons = Array.from(form.querySelectorAll("button"));
    if (buttons.some(button => button.disabled)) return;
    buttons.forEach(button => button.disabled = true);
    const status = form.querySelector(".status");
    status.textContent = "Enviando…";
    try {
      const r = await fetch(base + action, {method:"POST", redirect:"error",
        headers:{"Content-Type":"application/json", "X-Painel":"1"}, body:JSON.stringify(data)});
      const j = await r.json();
      if (!r.ok || !j.success) status.textContent = j.erro || j.message || "Não foi possível concluir.";
      else onSuccess(j, status);
    } catch {
      status.textContent = "Não foi possível comunicar com o painel.";
    } finally {
      buttons.forEach(button => button.disabled = false);
    }
  }
  forgot.onsubmit = event => {
    event.preventDefault();
    send(forgot, "request", {email:forgot.elements.email.value}, (j, status) => status.textContent = j.message);
  };
  confirm.onsubmit = event => {
    event.preventDefault();
    const {email, password, repeat} = confirm.elements;
    if (!requisitosSenha().every(Boolean)) {
      confirm.querySelector(".status").textContent = "Confira os requisitos da senha.";
      password.focus();
      return;
    }
    if (password.value !== repeat.value) {
      confirm.querySelector(".status").textContent = "As senhas precisam ser iguais.";
      repeat.focus();
      return;
    }
    send(confirm, "confirm", {email:email.value, password:password.value, token}, () => {
      byId("email").value = email.value;
      confirm.reset();
      token = null;
      loginMessage("Senha redefinida. Entre com a nova senha.");
    });
  };
  smtp.onsubmit = event => {
    event.preventDefault();
    send(smtp, "settings", Object.fromEntries(new FormData(smtp)), (j, status) => {
      smtp.elements.smtp_password.value = "";
      status.textContent = j.configured ? "Configuração salva. Envie um e-mail de teste." : "Envio incompleto. Confira os dados e a URL HTTPS.";
    });
  };
  byId("test-email").onclick = () => send(smtp, "test", {}, (j, status) => status.textContent = j.message);
})();
</script>
"""



def install(Handler, g):
    global _g
    _g = g
    old_get, old_post, old_portaria = Handler.do_GET, Handler.do_POST, Handler.portaria
    page = g["PAGINA_LOGIN"]
    page = re.sub(r"<p>Entre com a senha\..*?</p>", "<p>Entre com seu e-mail cadastrado e senha.</p>", page, count=1)
    page = page.replace("E-mail (opcional)", "E-mail")
    page = page.replace('autocomplete="username" maxlength="254">', 'autocomplete="username" maxlength="254" required>')
    page = page.replace("</style>", _RECOVERY_STYLE + "</style>", 1)
    page = page.replace("</form>", _RECOVERY_FORMS, 1)
    politica = json.dumps({"bases": BASES_COMUNS, "empresa": empresa()}).replace("<", "\\u003c")
    page = page.replace("</body>", _RECOVERY_SCRIPT.replace("__POLITICA_SENHA__", politica) + "</body>", 1)
    g["PAGINA_LOGIN"] = page
    if "csp_com_scripts" in g: g["CSP_LOGIN"] = g["csp_com_scripts"](page)

    settings_path = "/api/password-reset/settings"
    test_path = "/api/password-reset/test"
    post_paths = {settings_path, test_path, "/api/password-reset/request", "/api/password-reset/confirm"}

    def login_gate(self, post):
        # These exact routes concern panel credentials, independent of the active
        # WhatsApp account. Reuse the login gate for peer, Host, Origin and X-Painel.
        original = self.path
        self.path = "/api/login" if post else "/login"
        try:
            return old_portaria(self, post)
        finally:
            self.path = original

    def admin_session(self):
        gm = _g.get("gestao_mod")
        cookie = self._cookie("gestao_sessao") if hasattr(self, "_cookie") else ""
        user = gm.user_for_token(cookie) if gm and cookie else None
        main = bool(_g.get("sessao_valida", lambda _t: False)(self._token()))
        return main or bool(user and gm and all(gm.allowed(user, m, "admin") for m in ("estoque", "financeiro")))

    def get(self):
        if urlsplit(self.path).path != settings_path: return old_get(self)
        if not login_gate(self, False): return
        if not admin_session(self):
            return self.json({"success": False, "erro": "Permissão administrativa necessária."}, 403,
                             extra={"Cache-Control": "no-store"})
        cfg = _g["_cfg_painel"]()
        return self.json({"smtp_host": cfg.get("smtp_host", ""), "smtp_port": cfg.get("smtp_port", 587),
                          "smtp_from": cfg.get("smtp_from", ""), "smtp_user": cfg.get("smtp_user", ""),
                          "public_url": cfg.get("public_url", ""), "smtp_password_saved": bool(cfg.get("smtp_password_enc") or os.environ.get("PAINEL_SMTP_PASSWORD")),
                          "configured": _smtp_configured()}, extra={"Cache-Control": "no-store"})

    def post(self):
        path = urlsplit(self.path).path
        if path not in post_paths:
            return old_post(self)
        if not login_gate(self, True): return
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
            if path in (settings_path, test_path):  # corpo já lido: a recusa chega inteira ao navegador
                if not _g.get("_pa_autorizado", lambda _h: False)(self): return
                if not admin_session(self):
                    return self.json({"success": False, "erro": "Permissão administrativa necessária."}, 403,
                                     extra={"Cache-Control": "no-store"})
            body = json.loads(raw_body or b"{}")
            if not isinstance(body, dict): raise _RecoveryError("Requisição inválida.")
            if path == test_path:
                return self.json(_test_email(), extra={"Cache-Control": "no-store"})
            if path == settings_path:
                smtp_user = str(body.get("smtp_user", "")).strip()[:254]
                smtp_password = body.get("smtp_password")
                with _g["_editar_config_painel"]() as cfg:
                    cfg.pop("smtp_password", None)
                    for key, limit in (("smtp_host", 253), ("smtp_from", 254), ("public_url", 2048)):
                        value = str(body.get(key, "")).strip()
                        if not value or len(value) > limit: raise _RecoveryError("Host, remetente e URL HTTPS são obrigatórios.")
                        cfg[key] = value
                    port = int(body.get("smtp_port", 587))
                    if not 1 <= port <= 65535: raise _RecoveryError("Porta SMTP inválida.")
                    cfg["smtp_port"] = port
                    cfg["smtp_user"] = smtp_user
                    if smtp_password:
                        if not isinstance(smtp_password, str) or len(smtp_password) > 512: raise _RecoveryError("Senha SMTP inválida.")
                        cfg["smtp_password_enc"] = _encrypt_smtp_secret(smtp_password)
                    elif body.get("clear_password"):
                        cfg.pop("smtp_password_enc", None)
                configured = _smtp_configured()
                _g.get("registrar", lambda *a, **k: None)("password_reset_smtp_settings_saved", smtp_host=str(body.get("smtp_host", ""))[:253], configured=configured)
                return self.json({"success": True, "configured": configured, "smtp_password_saved": bool(_g["_cfg_painel"]().get("smtp_password_enc"))}, extra={"Cache-Control": "no-store"})
            if path.endswith("/request"):
                # portaria preserves the socket peer and validates the proxy hop on each request.
                ip = self.client_address[0] if self.via_proxy else self._peer
                result = request_reset(body.get("email", ""), ip)
                status = 503 if result.pop("unavailable", False) else 200
                return self.json(result, status, extra={"Cache-Control": "no-store"})
            result = confirm_reset(body.get("token", ""), body.get("email", ""), body.get("password", ""))
            return self.json(result, extra={"Cache-Control": "no-store"})
        except _RecoveryError as e:
            self.close_connection = True
            return self.json({"success": False, "erro": str(e)[:180]}, 400, {"Connection": "close", "Cache-Control": "no-store"})
        except (ValueError, TypeError):
            self.close_connection = True
            return self.json({"success": False, "erro": "Dados da requisição inválidos."}, 400,
                             {"Connection": "close", "Cache-Control": "no-store"})
        except Exception:
            _g.get("registrar", lambda *a, **k: None)("password_reset_error", repetir=60)
            if path.endswith("/request"):
                return self.json({"success": True, "message": "Se o e-mail estiver cadastrado, enviaremos instruções de recuperação."},
                                 extra={"Cache-Control": "no-store"})
            return self.json({"success": False, "erro": "Não foi possível concluir a operação."}, 500,
                             extra={"Cache-Control": "no-store"})

    Handler.do_GET = get
    Handler.do_POST = post
