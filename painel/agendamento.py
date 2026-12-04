"""Módulo próprio de Agendamento: reuniões, convites, lembretes e integração Google Agenda."""
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

TZ_BR = timezone(timedelta(hours=-3))
SCOPE_CALENDAR = "https://www.googleapis.com/auth/calendar.events"


class Agendamento:
    def __init__(self, g):
        self.g = g
        self.db_path = os.path.join(g["AQUI"], "agendamento.db")
        self._lock = threading.RLock()
        self._init_db()
        self._start_reminder_loop()

    def _db(self):
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._lock, self._db() as c:
            c.execute(
                """CREATE TABLE IF NOT EXISTS reunioes (
                    id TEXT PRIMARY KEY,
                    titulo TEXT NOT NULL,
                    jid TEXT DEFAULT '',
                    contato_nome TEXT DEFAULT '',
                    email_convidado TEXT DEFAULT '',
                    inicio_iso TEXT NOT NULL,
                    duracao_min INTEGER DEFAULT 30,
                    link_reuniao TEXT DEFAULT '',
                    observacoes TEXT DEFAULT '',
                    status TEXT DEFAULT 'agendada',
                    lembrete_min INTEGER DEFAULT 30,
                    lembrete_enviado INTEGER DEFAULT 0,
                    convite_enviado INTEGER DEFAULT 0,
                    google_event_id TEXT DEFAULT '',
                    criado_em TEXT NOT NULL
                )"""
            )
            c.execute(
                """CREATE TABLE IF NOT EXISTS google_cfg (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    client_id TEXT DEFAULT '',
                    client_secret TEXT DEFAULT '',
                    refresh_token TEXT DEFAULT '',
                    access_token TEXT DEFAULT '',
                    expires_at REAL DEFAULT 0,
                    calendar_id TEXT DEFAULT 'primary',
                    connected_email TEXT DEFAULT ''
                )"""
            )
            c.execute("INSERT OR IGNORE INTO google_cfg (id) VALUES (1)")

    def _get_google_cfg(self):
        with self._lock, self._db() as c:
            row = c.execute("SELECT * FROM google_cfg WHERE id=1").fetchone()
            return dict(row) if row else {}

    def _save_google_cfg(self, **fields):
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values())
        with self._lock, self._db() as c:
            c.execute(f"UPDATE google_cfg SET {cols} WHERE id=1", vals)

    def _refresh_google_token(self, cfg):
        if not cfg.get("refresh_token") or not cfg.get("client_id") or not cfg.get("client_secret"):
            return ""
        if cfg.get("access_token") and time.time() < float(cfg.get("expires_at") or 0) - 60:
            return cfg["access_token"]
        data = urllib.parse.urlencode({
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "refresh_token": cfg["refresh_token"],
            "grant_type": "refresh_token",
        }).encode()
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            tok = json.loads(resp.read().decode())
        at = tok.get("access_token", "")
        exp = time.time() + int(tok.get("expires_in") or 3600)
        if at:
            self._save_google_cfg(access_token=at, expires_at=exp)
        return at

    def _fetch_connected_email(self):
        """Descobre a conta da agenda conectada: o título da agenda principal é o e-mail."""
        cfg = self._get_google_cfg()
        if not cfg.get("refresh_token"):
            return ""
        try:
            token = self._refresh_google_token(cfg)
            if not token:
                return ""
            cal_id = urllib.parse.quote(cfg.get("calendar_id") or "primary")
            req = urllib.request.Request(
                f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?maxResults=1",
                headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                email = str(json.loads(resp.read().decode()).get("summary") or "").strip()
            if email:
                self._save_google_cfg(connected_email=email)
            return email
        except Exception:
            return ""

    def _create_google_event(self, reuniao):
        cfg = self._get_google_cfg()
        if not cfg.get("refresh_token"):
            return "", reuniao.get("link_reuniao", "")
        try:
            token = self._refresh_google_token(cfg)
            if not token:
                return "", reuniao.get("link_reuniao", "")
            start_dt = datetime.fromisoformat(reuniao["inicio_iso"])
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=TZ_BR)
            end_dt = start_dt + timedelta(minutes=int(reuniao.get("duracao_min") or 30))
            body = {
                "summary": reuniao["titulo"],
                "description": reuniao.get("observacoes") or f"Reunião agendada via Mark WhatsApp CRM ({reuniao.get('contato_nome') or reuniao.get('jid')})",
                "start": {"dateTime": start_dt.isoformat(), "timeZone": "America/Sao_Paulo"},
                "end": {"dateTime": end_dt.isoformat(), "timeZone": "America/Sao_Paulo"},
            }
            if reuniao.get("email_convidado"):
                body["attendees"] = [{"email": reuniao["email_convidado"]}]
            if not reuniao.get("link_reuniao"):
                body["conferenceData"] = {
                    "createRequest": {"requestId": reuniao["id"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}
                }
            cal_id = urllib.parse.quote(cfg.get("calendar_id") or "primary")
            url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?conferenceDataVersion=1&sendUpdates=all"
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                ev = json.loads(resp.read().decode())
            meet = ev.get("hangoutLink") or reuniao.get("link_reuniao") or ""
            return ev.get("id", ""), meet
        except Exception:
            return "", reuniao.get("link_reuniao", "")

    def listar(self):
        with self._lock, self._db() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM reunioes ORDER BY inicio_iso ASC")]
        cfg = self._get_google_cfg()
        if cfg.get("refresh_token") and not cfg.get("connected_email"):
            cfg["connected_email"] = self._fetch_connected_email()
        return {
            "success": True,
            "reunioes": rows,
            "google": {
                "connected": bool(cfg.get("refresh_token")),
                "has_credentials": bool(cfg.get("client_id") and cfg.get("client_secret")),
                "email": cfg.get("connected_email") or "",
                "calendar_id": cfg.get("calendar_id") or "primary",
            },
        }

    def _format_invite(self, r, is_reminder=False):
        dt = datetime.fromisoformat(r["inicio_iso"])
        data_br = dt.strftime("%d/%m/%Y às %H:%M")
        prefixo = "⏰ *Lembrete de reunião*" if is_reminder else "📅 *Convite de reunião*"
        linhas = [f"{prefixo}: {r['titulo']}", f"🗓️ {data_br} ({r['duracao_min']} min)"]
        if r.get("link_reuniao"):
            linhas.append(f"🔗 Link: {r['link_reuniao']}")
        if r.get("observacoes"):
            linhas.append(f"📝 {r['observacoes']}")
        return "\n".join(linhas)

    def _send_whatsapp(self, jid, texto):
        if not jid or "@" not in jid:
            return False
        try:
            self.g["enviar_mensagem"]({"jid": jid, "texto": texto, "sem_ler": True})
            return True
        except Exception:
            return False

    def agir(self, d, base_url=""):
        acao = d.get("action") or "criar"
        if acao == "criar":
            titulo = str(d.get("titulo") or "").strip()
            inicio = str(d.get("inicio_iso") or "").strip()
            if not titulo or not inicio:
                raise ValueError("Informe título e data/hora da reunião.")
            rid = uuid.uuid4().hex[:16]
            r = {
                "id": rid,
                "titulo": titulo[:200],
                "jid": str(d.get("jid") or "").strip(),
                "contato_nome": str(d.get("contato_nome") or "").strip()[:160],
                "email_convidado": str(d.get("email_convidado") or "").strip()[:160],
                "inicio_iso": inicio,
                "duracao_min": max(5, min(480, int(d.get("duracao_min") or 30))),
                "link_reuniao": str(d.get("link_reuniao") or "").strip()[:500],
                "observacoes": str(d.get("observacoes") or "").strip()[:2000],
                "status": "agendada",
                "lembrete_min": max(0, min(1440, int(d.get("lembrete_min") if d.get("lembrete_min") is not None else 30))),
                "lembrete_enviado": 0,
                "convite_enviado": 0,
                "google_event_id": "",
                "criado_em": datetime.now(TZ_BR).isoformat(),
            }
            ev_id, meet_link = self._create_google_event(r)
            if ev_id:
                r["google_event_id"] = ev_id
            if meet_link:
                r["link_reuniao"] = meet_link
            if d.get("enviar_convite") and r["jid"]:
                if self._send_whatsapp(r["jid"], self._format_invite(r, is_reminder=False)):
                    r["convite_enviado"] = 1
            with self._lock, self._db() as c:
                c.execute(
                    """INSERT INTO reunioes (id,titulo,jid,contato_nome,email_convidado,inicio_iso,duracao_min,link_reuniao,observacoes,status,lembrete_min,lembrete_enviado,convite_enviado,google_event_id,criado_em)
                       VALUES (:id,:titulo,:jid,:contato_nome,:email_convidado,:inicio_iso,:duracao_min,:link_reuniao,:observacoes,:status,:lembrete_min,:lembrete_enviado,:convite_enviado,:google_event_id,:criado_em)""",
                    r,
                )
            return {"success": True, "reuniao": r}

        if acao == "atualizar":
            rid = str(d.get("id") or "").strip()
            status = str(d.get("status") or "").strip()
            if status not in ("agendada", "concluida", "cancelada"):
                raise ValueError("Status inválido.")
            with self._lock, self._db() as c:
                c.execute("UPDATE reunioes SET status=? WHERE id=?", (status, rid))
            return {"success": True}

        if acao == "enviar_convite":
            rid = str(d.get("id") or "").strip()
            with self._lock, self._db() as c:
                row = c.execute("SELECT * FROM reunioes WHERE id=?", (rid,)).fetchone()
            if not row:
                raise ValueError("Reunião não encontrada.")
            r = dict(row)
            if not self._send_whatsapp(r["jid"], self._format_invite(r, is_reminder=False)):
                raise ValueError("Não foi possível enviar o convite no WhatsApp (verifique o contato).")
            with self._lock, self._db() as c:
                c.execute("UPDATE reunioes SET convite_enviado=1 WHERE id=?", (rid,))
            return {"success": True}

        if acao == "google_config":
            cid = str(d.get("client_id") or "").strip()
            csec = str(d.get("client_secret") or "").strip()
            cal = str(d.get("calendar_id") or "primary").strip() or "primary"
            if not cid and not csec:
                saved = self._get_google_cfg() or {}
                cid = str(saved.get("client_id") or "").strip()
                csec = str(saved.get("client_secret") or "").strip()
            if not cid or not csec:
                raise ValueError("Informe Client ID e Client Secret do Google.")
            if not cid.endswith(".apps.googleusercontent.com"):
                raise ValueError("O Client ID deve terminar com .apps.googleusercontent.com (criado no Google Cloud Console, não é o seu e-mail Gmail).")
            self._save_google_cfg(client_id=cid, client_secret=csec, calendar_id=cal)
            redirect_uri = base_url.rstrip("/") + "/api/agendamento/google/callback"
            auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
                "client_id": cid,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": SCOPE_CALENDAR,
                "access_type": "offline",
                "prompt": "consent",
                "state": self._novo_state(),
            })
            return {"success": True, "auth_url": auth_url, "redirect_uri": redirect_uri}

        if acao == "google_desconectar":
            self._save_google_cfg(refresh_token="", access_token="", expires_at=0, connected_email="")
            return {"success": True}

        raise ValueError("Ação inválida.")

    _states = {}

    def _novo_state(self):
        import secrets
        agora = time.time()
        for k in [k for k, v in self._states.items() if v < agora]:
            self._states.pop(k, None)
        st = secrets.token_urlsafe(24)
        self._states[st] = agora + 900
        return st

    def _state_ok(self, st):
        exp = self._states.pop(st or "", 0)
        return exp > time.time()

    def handle_google_callback(self, code, base_url):
        cfg = self._get_google_cfg()
        if not cfg.get("client_id") or not cfg.get("client_secret"):
            raise ValueError("Credenciais do Google não configuradas.")
        redirect_uri = base_url.rstrip("/") + "/api/agendamento/google/callback"
        data = urllib.parse.urlencode({
            "code": code,
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode()
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            tok = json.loads(resp.read().decode())
        updates = {
            "access_token": tok.get("access_token", ""),
            "expires_at": time.time() + int(tok.get("expires_in") or 3600),
        }
        if tok.get("refresh_token"):
            updates["refresh_token"] = tok["refresh_token"]
        updates["connected_email"] = ""
        self._save_google_cfg(**updates)
        self._fetch_connected_email()

    def _start_reminder_loop(self):
        def loop():
            while True:
                time.sleep(60)
                try:
                    now = datetime.now(TZ_BR)
                    with self._lock, self._db() as c:
                        rows = [dict(r) for r in c.execute("SELECT * FROM reunioes WHERE status='agendada' AND lembrete_enviado=0 AND lembrete_min>0")]
                    for r in rows:
                        try:
                            dt = datetime.fromisoformat(r["inicio_iso"])
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=TZ_BR)
                            diff_min = (dt - now).total_seconds() / 60.0
                            if -5 <= diff_min <= float(r["lembrete_min"]):
                                if r.get("jid"):
                                    self._send_whatsapp(r["jid"], self._format_invite(r, is_reminder=True))
                                with self._lock, self._db() as c:
                                    c.execute("UPDATE reunioes SET lembrete_enviado=1 WHERE id=?", (r["id"],))
                        except Exception:
                            pass
                except Exception:
                    pass
        threading.Thread(target=loop, daemon=True, name="agenda-lembretes").start()


def instalar_agendamento(Handler, g):
    ag = Agendamento(g)
    g["_agendamento_domain"] = ag
    prev_get = Handler.do_GET
    prev_post = Handler.do_POST

    def _base_url(req_handler):
        proto = req_handler.headers.get("X-Forwarded-Proto") or "https"
        host = req_handler.headers.get("X-Forwarded-Host") or req_handler.headers.get("Host") or "localhost"
        return f"{proto}://{host}"

    def get(self):
        u = urlparse(self.path)
        if u.path == "/api/agendamento/google/callback":
            qs = parse_qs(u.query)
            code = (qs.get("code") or [""])[0]
            if not code:
                return self.enviar(400, "Código OAuth ausente.", "text/plain; charset=utf-8")
            if not ag._state_ok((qs.get("state") or [""])[0]):
                return self.enviar(400, "Sessão de conexão expirada. Volte ao painel e clique em Google Agenda novamente.", "text/plain; charset=utf-8")
            try:
                ag.handle_google_callback(code, _base_url(self))
                # página intermediária: redirecionar daqui mantém o cookie de sessão (SameSite=Strict não vai em 302 vindo do Google)
                pag = ("<!doctype html><meta charset='utf-8'><title>Google Agenda conectado</title>"
                       "<body style='font-family:system-ui;padding:40px'>Google Agenda conectado. Voltando ao painel…"
                       "<script>location.replace('/?agenda=google_ok')</script>"
                       "<noscript><a href='/?agenda=google_ok'>Voltar ao painel</a></noscript></body>")
                return self.enviar(200, pag, "text/html; charset=utf-8", {"Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'"})
            except Exception as exc:
                return self.enviar(400, f"Erro ao conectar Google Agenda: {exc}", "text/plain; charset=utf-8")
        if u.path != "/api/agendamento":
            return prev_get(self)
        if not self.portaria(False):
            return
        return self.json(ag.listar())

    def post(self):
        if urlparse(self.path).path != "/api/agendamento":
            return prev_post(self)
        if not self.portaria(True):
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 200_000:
                raise ValueError("Corpo inválido.")
            d = json.loads(self.rfile.read(n))
            if not isinstance(d, dict):
                raise ValueError("Corpo inválido.")
            return self.json(ag.agir(d, _base_url(self)))
        except (ValueError, TypeError) as exc:
            return self.json({"success": False, "erro": str(exc)[:180]}, 400)

    Handler.do_GET = get
    Handler.do_POST = post
