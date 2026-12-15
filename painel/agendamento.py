"""Módulo próprio de Agendamento: reuniões, convites, lembretes e integração Google Agenda."""
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

TZ_BR = timezone(timedelta(hours=-3))
_EMAIL = re.compile(r"[^\s@,;]{1,64}@[^\s@,;]{1,190}\.[^\s@,;]{2,}")


def lista_emails(valor, limite=10):
    """Convidados: aceita um e-mail ou vários separados por vírgula, ponto e vírgula ou espaço. Sem repetidos, só válidos."""
    itens = re.split(r"[,;\s]+", str(valor or "").strip())
    saida = []
    for e in itens:
        if e and _EMAIL.fullmatch(e) and e.casefold() not in {x.casefold() for x in saida}:
            saida.append(e)
    return saida[:limite]
LEMBRETE_ANTECEDENCIAS = (15, 30, 60, 1440)
REUNIAO_LOCAL_CAMPOS = ("titulo", "inicio_iso", "duracao_min", "observacoes", "status")
LEMBRETE_TEXTO = ("⏰ *Lembrete de reunião*: {titulo}\n🗓️ {data} às {hora} ({duracao} min)\n"
                  "🔗 Link: {link}\n📝 {observacoes}")
SCOPE_CALENDAR = "https://www.googleapis.com/auth/calendar.events"


try:
    import quota_plano
    import uso_conta
except ModuleNotFoundError:
    from painel import quota_plano, uso_conta


class Agendamento:
    def __init__(self, g):
        self.g = g
        self.db_path = os.path.join(g["AQUI"], "agendamento.db")
        self._lock = threading.RLock()
        self._init_db()
        self._start_reminder_loop()

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.db_path, timeout=15)) as conn, conn:
            conn.row_factory = sqlite3.Row
            yield conn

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
            c.execute("CREATE TABLE IF NOT EXISTS lembrete_cfg (id INTEGER PRIMARY KEY CHECK (id = 1), "
                      "ativo INTEGER DEFAULT 1, padrao_min INTEGER DEFAULT 30, texto TEXT DEFAULT '')")
            c.execute("INSERT OR IGNORE INTO lembrete_cfg (id) VALUES (1)")
            # [multiagenda] cada pessoa tem sua agenda; conta Google por dono de agenda
            cols = {r[1] for r in c.execute("PRAGMA table_info(reunioes)")}
            if "agenda" not in cols:
                c.execute("ALTER TABLE reunioes ADD COLUMN agenda TEXT DEFAULT 'dono'")
            if "criado_por" not in cols:
                c.execute("ALTER TABLE reunioes ADD COLUMN criado_por TEXT DEFAULT ''")
            c.execute(
                """CREATE TABLE IF NOT EXISTS google_contas (
                    owner TEXT PRIMARY KEY,
                    refresh_token TEXT DEFAULT '',
                    access_token TEXT DEFAULT '',
                    expires_at REAL DEFAULT 0,
                    calendar_id TEXT DEFAULT 'primary',
                    connected_email TEXT DEFAULT ''
                )"""
            )
            c.execute(
                """CREATE TABLE IF NOT EXISTS agenda_acessos (
                    owner TEXT NOT NULL,
                    viewer TEXT NOT NULL,
                    nivel TEXT NOT NULL DEFAULT 'ver',
                    PRIMARY KEY (owner, viewer)
                )"""
            )
            antigo = c.execute("SELECT refresh_token, access_token, expires_at, calendar_id, connected_email FROM google_cfg WHERE id=1").fetchone()
            if antigo and antigo[0] and not c.execute("SELECT 1 FROM google_contas WHERE owner='dono'").fetchone():
                c.execute("INSERT INTO google_contas (owner, refresh_token, access_token, expires_at, calendar_id, connected_email) VALUES ('dono',?,?,?,?,?)",
                          (antigo[0], antigo[1] or "", antigo[2] or 0, antigo[3] or "primary", antigo[4] or ""))
                c.execute("UPDATE google_cfg SET refresh_token='', access_token='', expires_at=0, connected_email='' WHERE id=1")

            c.execute("CREATE TABLE IF NOT EXISTS agendas_ativas(owner TEXT PRIMARY KEY)")
            c.execute("INSERT OR IGNORE INTO agendas_ativas SELECT DISTINCT agenda FROM reunioes WHERE agenda<>''")
            c.execute("INSERT OR IGNORE INTO agendas_ativas SELECT owner FROM google_contas WHERE refresh_token<>''")

    def ativar(self, owner):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            self._ativar(db, owner)

    def _ativar(self, db, owner):
        if db.execute("SELECT 1 FROM agendas_ativas WHERE owner=?", (owner,)).fetchone():
            return
        teto = quota_plano.limite("agendas_incluidas")
        if teto is not None:
            uso_conta.trava(db, self.g["AQUI"])
            ativas = uso_conta.agenda_uso(db, self.g["AQUI"])
            if owner not in ativas:
                quota_plano.validar(teto, len(ativas), "agenda", "agendas")
        db.execute("INSERT INTO agendas_ativas VALUES (?)", (owner,))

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

    # ---- pessoas / permissões ----
    def _acessos(self):
        return self.g.get("_acessos_mod")

    @staticmethod
    def owner_de(quem):
        if not quem or quem.get("tipo") == "dono":
            return "dono"
        return "p:" + str(quem["pessoa"]["id"])

    @staticmethod
    def eh_admin(quem):
        return (not quem) or quem.get("tipo") == "dono" or bool(quem.get("gestor"))

    def _pessoas(self):
        """[{id, nome}] de todas as agendas possíveis: dono + pessoas ativas."""
        out = [{"id": "dono", "nome": "Dono do painel"}]
        mod = self._acessos()
        if mod:
            try:
                for p in mod._ler().get("pessoas", []):
                    if p.get("ativo"):
                        out.append({"id": "p:" + str(p["id"]), "nome": str(p.get("nome") or "Membro")})
            except Exception:
                pass
        return out

    def _compartilhamentos(self):
        with self._lock, self._db() as c:
            return [dict(r) for r in c.execute("SELECT owner, viewer, nivel FROM agenda_acessos")]

    def _permissoes(self, quem):
        """{owner: 'editar'|'ver'} das agendas que essa pessoa enxerga."""
        eu = self.owner_de(quem)
        if self.eh_admin(quem):
            return {p["id"]: "editar" for p in self._pessoas()}
        perm = {eu: "editar"}
        for x in self._compartilhamentos():
            if x["viewer"] == eu and x["owner"] not in perm:
                perm[x["owner"]] = "editar" if x["nivel"] == "editar" else "ver"
        return perm

    def _pode_editar(self, quem, owner):
        return self._permissoes(quem).get(owner) == "editar"

    # ---- conta Google por agenda ----
    def _conta(self, owner):
        with self._lock, self._db() as c:
            row = c.execute("SELECT * FROM google_contas WHERE owner=?", (owner,)).fetchone()
            return dict(row) if row else {}

    def _salvar_conta(self, owner, **fields):
        with self._lock, self._db() as c:
            c.execute("INSERT OR IGNORE INTO google_contas (owner) VALUES (?)", (owner,))
            if fields:
                cols = ", ".join(f"{k}=?" for k in fields)
                c.execute(f"UPDATE google_contas SET {cols} WHERE owner=?", list(fields.values()) + [owner])

    def _token(self, owner):
        app = self._get_google_cfg()
        conta = self._conta(owner)
        if not conta.get("refresh_token") or not app.get("client_id") or not app.get("client_secret"):
            return ""
        if conta.get("access_token") and time.time() < float(conta.get("expires_at") or 0) - 60:
            return conta["access_token"]
        data = urllib.parse.urlencode({
            "client_id": app["client_id"],
            "client_secret": app["client_secret"],
            "refresh_token": conta["refresh_token"],
            "grant_type": "refresh_token",
        }).encode()
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            tok = json.loads(resp.read().decode())
        at = tok.get("access_token", "")
        if at:
            self._salvar_conta(owner, access_token=at, expires_at=time.time() + int(tok.get("expires_in") or 3600))
        return at

    def _fetch_connected_email(self, owner):
        """Descobre a conta da agenda conectada: o título da agenda principal é o endereço da conta."""
        try:
            token = self._token(owner)
            if not token:
                return ""
            cal_id = urllib.parse.quote(self._conta(owner).get("calendar_id") or "primary")
            req = urllib.request.Request(
                f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?maxResults=1",
                headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                conta_nome = str(json.loads(resp.read().decode()).get("summary") or "").strip()
            if conta_nome:
                self._salvar_conta(owner, connected_email=conta_nome)
            return conta_nome
        except Exception:
            return ""

    def _create_google_event(self, reuniao):
        owner = reuniao.get("agenda") or "dono"
        conta = self._conta(owner)
        if not conta.get("refresh_token"):
            return "", reuniao.get("link_reuniao", "")
        try:
            token = self._token(owner)
            if not token:
                return "", reuniao.get("link_reuniao", "")
            start_dt = datetime.fromisoformat(reuniao["inicio_iso"])
            if start_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=TZ_BR)
            end_dt = start_dt + timedelta(minutes=int(reuniao.get("duracao_min") or 30))
            body = {
                "summary": reuniao["titulo"],
                "description": reuniao.get("observacoes") or f"Reunião agendada via Mark CRM ({reuniao.get('contato_nome') or reuniao.get('jid')})",
                "start": {"dateTime": start_dt.isoformat(), "timeZone": "America/Sao_Paulo"},
                "end": {"dateTime": end_dt.isoformat(), "timeZone": "America/Sao_Paulo"},
            }
            if reuniao.get("email_convidado"):
                body["attendees"] = [{"email": e} for e in lista_emails(reuniao["email_convidado"])]
            if not reuniao.get("link_reuniao"):
                body["conferenceData"] = {
                    "createRequest": {"requestId": reuniao["id"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}
                }
            cal_id = urllib.parse.quote(conta.get("calendar_id") or "primary")
            url =f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events?conferenceDataVersion=1&sendUpdates=all"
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

    def _atualizar_convidados_google(self, reuniao):
        """Troca os convidados do evento no Google Agenda e avisa os novos por e-mail. True se o Google aceitou."""
        owner = reuniao.get("agenda") or "dono"
        try:
            token = self._token(owner)
            if not token:
                return False
            cal_id = urllib.parse.quote(self._conta(owner).get("calendar_id") or "primary")
            ev_id = urllib.parse.quote(reuniao["google_event_id"], safe="")
            req = urllib.request.Request(
                f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events/{ev_id}?sendUpdates=all",
                data=json.dumps({"attendees": [{"email": e} for e in lista_emails(reuniao.get("email_convidado"))]}).encode("utf-8"),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                method="PATCH",
            )
            with urllib.request.urlopen(req, timeout=15):
                return True
        except Exception:
            return False

    def listar(self, quem=None):
        perm = self._permissoes(quem)
        eu = self.owner_de(quem)
        admin = self.eh_admin(quem)
        nomes = {p["id"]: p["nome"] for p in self._pessoas()}
        ativas = uso_conta.agenda_uso(None, self.g["AQUI"])
        agendas = []
        for owner in sorted(perm, key=lambda o: (o != eu, nomes.get(o, o).casefold())):
            conta = self._conta(owner)
            conta_nome = conta.get("connected_email") or ""
            if conta.get("refresh_token") and not conta_nome:
                conta_nome = self._fetch_connected_email(owner)
            agendas.append({"id": owner, "nome": nomes.get(owner, "Agenda removida"), "minha": owner == eu, "ativa": owner in ativas,
                            "nivel": perm[owner], "conectado": bool(conta.get("refresh_token")), "email": conta_nome})
        with self._lock, self._db() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM reunioes ORDER BY inicio_iso ASC")]
        rows = [dict(r, agenda=r.get("agenda") or "dono") for r in rows]
        rows = [dict(r, agenda_nome=nomes.get(r["agenda"], "Agenda removida"), pode_editar=perm.get(r["agenda"]) == "editar")
                for r in rows if r["agenda"] in perm]
        app = self._get_google_cfg()
        minha = next((a for a in agendas if a["minha"]), {})
        out = {
            "success": True,
            "eu": eu,
            "admin": admin,
            "agendas": agendas,
            "reunioes": rows,
            "lembretes": self.lembrete_cfg(),
            "google": {  # estado da MINHA agenda
                "connected": bool(minha.get("conectado")),
                "has_credentials": bool(app.get("client_id") and app.get("client_secret")),
                "email": minha.get("email", ""),
            },
        }
        if admin:
            out["pessoas"] = self._pessoas()
            out["compartilhamentos"] = self._compartilhamentos()
        return out

    def lembrete_cfg(self):
        with self._lock, self._db() as c:
            r = dict(c.execute("SELECT ativo, padrao_min, texto FROM lembrete_cfg WHERE id=1").fetchone())
        return {"ativo": bool(r["ativo"]), "padrao_min": r["padrao_min"], "texto": r["texto"] or "", "texto_padrao": LEMBRETE_TEXTO}

    def _texto_lembrete(self, r, modelo):
        dt = datetime.fromisoformat(r["inicio_iso"])
        valores = {"titulo": r.get("titulo"), "nome": r.get("contato_nome"), "data": dt.strftime("%d/%m/%Y"),
                   "hora": dt.strftime("%H:%M"), "duracao": r.get("duracao_min"), "link": r.get("link_reuniao"),
                   "observacoes": r.get("observacoes")}
        linhas = []
        for linha in modelo.splitlines():
            usadas = re.findall(r"\{(\w+)\}", linha)
            # linha que depende de um dado vazio (ex.: sem link) não entra
            if any(k in valores and not valores[k] for k in usadas):
                continue
            linhas.append(re.sub(r"\{(\w+)\}", lambda m: str(valores[m[1]]) if m[1] in valores else m[0], linha))
        return "\n".join(linhas).strip()

    def _format_invite(self, r, is_reminder=False):
        if is_reminder:
            modelo = self.lembrete_cfg()["texto"]
            if modelo:
                return self._texto_lembrete(r, modelo)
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

    def _reuniao_editavel(self, quem, rid):
        with self._lock, self._db() as c:
            row = c.execute("SELECT * FROM reunioes WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("Reunião não encontrada.")
        r = dict(row)
        if not self._pode_editar(quem, r.get("agenda") or "dono"):
            raise ValueError("Você não tem permissão para alterar reuniões desta agenda.")
        return r

    def reunioes_locais(self, *, limite, offset, inicio=None, fim=None, ident=None):
        """Somente a agenda do titular, sem consultar integrações nem dados de convidados."""
        # Datas antigas e a interface do painel podem gravar sem fuso (horário de Brasília).
        instante = """julianday(CASE WHEN substr(inicio_iso,-1)='Z'
                     OR substr(inicio_iso,-6,1) IN ('+','-') THEN inicio_iso
                     ELSE inicio_iso||'-03:00' END)"""
        filtros, valores = ["coalesce(nullif(agenda,''),'dono')='dono'"], []
        for valor, condicao in ((ident, "id=?"), (inicio, f"{instante}>=julianday(?)"),
                                (fim, f"{instante}<julianday(?)")):
            if valor is not None:
                filtros.append(condicao)
                valores.append(valor)
        campos = ",".join(("id", *REUNIAO_LOCAL_CAMPOS))
        with self._lock, self._db() as c:
            return [dict(r) for r in c.execute(
                f"SELECT {campos} FROM reunioes WHERE " + " AND ".join(filtros)
                + f" ORDER BY {instante},id LIMIT ? OFFSET ?", (*valores, limite, offset))]

    def editar_reuniao_local(self, ident, campos):
        """Edite dados locais sem alterar eventos sincronizados ou lembretes pendentes."""
        if not campos or campos.keys() - set(REUNIAO_LOCAL_CAMPOS):
            raise ValueError("Confira os campos da reunião.")
        with self._lock, self._db() as c:
            c.execute("BEGIN IMMEDIATE")
            r = c.execute("""SELECT google_event_id,jid,lembrete_min,lembrete_enviado
                             FROM reunioes WHERE id=? AND coalesce(nullif(agenda,''),'dono')='dono'""",
                          (ident,)).fetchone()
            if not r:
                raise ValueError("Reunião não encontrada.")
            if r["google_event_id"] or (r["jid"] and r["lembrete_min"] and not r["lembrete_enviado"]):
                raise ValueError("Edite reuniões sincronizadas ou com lembrete pendente no painel.")
            atribuicoes = ",".join(f"{campo}=?" for campo in campos)
            c.execute(f"UPDATE reunioes SET {atribuicoes} WHERE id=?", (*campos.values(), ident))
        return {"id": ident}

    def agir(self, d, base_url="", quem=None, *, somente_local=False):
        acao = d.get("action") or "criar"
        eu = self.owner_de(quem)
        if somente_local and (acao != "criar" or eu != "dono" or d.get("agenda", "dono") != "dono"):
            raise ValueError("Ação indisponível na agenda local do titular.")
        if acao == "ativar":
            owner = str(d.get("agenda") or eu)
            if not self._pode_editar(quem, owner):
                raise ValueError("Sem permissão para ativar esta agenda.")
            self.ativar(owner)
            return {"success": True}
        if acao == "criar":
            agenda = str(d.get("agenda") or eu).strip() or eu
            if not self._pode_editar(quem, agenda):
                raise ValueError("Você não tem permissão para agendar nesta agenda.")
            titulo = str(d.get("titulo") or "").strip()
            inicio = str(d.get("inicio_iso") or "").strip()
            if not titulo or not inicio:
                raise ValueError("Informe título e data/hora da reunião.")
            try:
                if len(inicio) < 16:
                    raise ValueError
                inicio = datetime.fromisoformat(inicio).isoformat()
            except ValueError:
                raise ValueError("Confira a data e o horário da reunião.") from None
            link = str(d.get("link_reuniao") or "").strip()
            if link:
                parsed = urlparse(link)
                if len(link) > 500 or parsed.scheme not in ("http", "https") or not parsed.hostname or any(ch.isspace() for ch in link):
                    raise ValueError("Informe um link de reunião válido começando com http:// ou https://.")
            jid = "" if somente_local else str(d.get("jid") or "").strip()
            rid = uuid.uuid4().hex[:16]
            r = {
                "id": rid,
                "titulo": titulo[:200],
                "jid": jid,
                "contato_nome": str(d.get("contato_nome") or "").strip()[:160],
                "email_convidado": "" if somente_local else ", ".join(lista_emails(d.get("email_convidado"))),
                "inicio_iso": inicio,
                "duracao_min": max(5, min(480, int(d.get("duracao_min") or 30))),
                "link_reuniao": link,
                "observacoes": str(d.get("observacoes") or "").strip()[:2000],
                "status": "agendada",
                "lembrete_min": max(0, min(1440, int(d.get("lembrete_min") if d.get("lembrete_min") is not None
                                                     else self.lembrete_cfg()["padrao_min"]))) if jid else 0,
                "lembrete_enviado": 0,
                "convite_enviado": 0,
                "google_event_id": "",
                "criado_em": datetime.now(TZ_BR).isoformat(),
                "agenda": agenda,
                "criado_por": eu,
            }
            if not somente_local:
                self.ativar(agenda)
                ev_id, meet_link = self._create_google_event(r)
                if ev_id:
                    r["google_event_id"] = ev_id
                if meet_link:
                    r["link_reuniao"] = meet_link
                if d.get("enviar_convite") and r["jid"]:
                    if self._send_whatsapp(r["jid"], self._format_invite(r, is_reminder=False)):
                        r["convite_enviado"] = 1
            with self._lock, self._db() as c:
                if somente_local:
                    c.execute("BEGIN IMMEDIATE")
                    self._ativar(c, agenda)
                c.execute(
                    """INSERT INTO reunioes (id,titulo,jid,contato_nome,email_convidado,inicio_iso,duracao_min,link_reuniao,observacoes,status,lembrete_min,lembrete_enviado,convite_enviado,google_event_id,criado_em,agenda,criado_por)
                       VALUES (:id,:titulo,:jid,:contato_nome,:email_convidado,:inicio_iso,:duracao_min,:link_reuniao,:observacoes,:status,:lembrete_min,:lembrete_enviado,:convite_enviado,:google_event_id,:criado_em,:agenda,:criado_por)""",
                    r,
                )
            return {"success": True, "reuniao": r}

        if acao == "lembrete_config":
            if not self.eh_admin(quem):
                raise ValueError("Só o dono ou um gestor altera os lembretes.")
            padrao = int(d.get("padrao_min") or 0)
            if padrao not in LEMBRETE_ANTECEDENCIAS:
                raise ValueError("Escolha uma antecedência da lista.")
            texto = str(d.get("texto") or "").replace("\r\n", "\n").strip()
            if len(texto) > 1000:
                raise ValueError("A mensagem pode ter até 1000 caracteres.")
            if texto == LEMBRETE_TEXTO:
                texto = ""
            with self._lock, self._db() as c:
                c.execute("UPDATE lembrete_cfg SET ativo=?, padrao_min=?, texto=? WHERE id=1",
                          (1 if d.get("ativo") else 0, padrao, texto))
            return {"success": True, "lembretes": self.lembrete_cfg()}

        if acao == "lembrete_reuniao":
            rid = str(d.get("id") or "").strip()
            r = self._reuniao_editavel(quem, rid)
            minutos = int(d.get("lembrete_min") or 0)
            if minutos and minutos not in LEMBRETE_ANTECEDENCIAS:
                raise ValueError("Escolha uma antecedência da lista.")
            if not r["jid"]:
                raise ValueError("Esta reunião não tem contato de WhatsApp.")
            if r["lembrete_enviado"]:
                raise ValueError("O lembrete desta reunião já foi enviado.")
            with self._lock, self._db() as c:
                c.execute("UPDATE reunioes SET lembrete_min=? WHERE id=? AND lembrete_enviado=0", (minutos, rid))
            return {"success": True}

        if acao == "atualizar":
            rid = str(d.get("id") or "").strip()
            status = str(d.get("status") or "").strip()
            if status not in ("agendada", "concluida", "cancelada"):
                raise ValueError("Status inválido.")
            self._reuniao_editavel(quem, rid)
            with self._lock, self._db() as c:
                c.execute("UPDATE reunioes SET status=? WHERE id=?", (status, rid))
            return {"success": True}

        if acao == "convidados":
            rid = str(d.get("id") or "").strip()
            r = self._reuniao_editavel(quem, rid)
            emails = lista_emails(d.get("email_convidado"))
            if d.get("adicionar"):
                emails = lista_emails(", ".join([*lista_emails(r.get("email_convidado")), *emails]))
            with self._lock, self._db() as c:
                c.execute("UPDATE reunioes SET email_convidado=? WHERE id=?", (", ".join(emails), rid))
            google = self._atualizar_convidados_google({**r, "email_convidado": ", ".join(emails)}) if r.get("google_event_id") else None
            return {"success": True, "email_convidado": ", ".join(emails), "google": google}

        if acao == "enviar_convite":
            rid = str(d.get("id") or "").strip()
            r = self._reuniao_editavel(quem, rid)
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
            elif not self.eh_admin(quem):
                raise ValueError("Só o administrador configura o aplicativo Google.")
            if not cid or not csec:
                raise ValueError("Informe Client ID e Client Secret do Google." if self.eh_admin(quem)
                                 else "O administrador ainda não configurou a integração com o Google.")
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
                "state": self._novo_state(eu),
            })
            return {"success": True, "auth_url": auth_url, "redirect_uri": redirect_uri}

        if acao == "google_desconectar":
            alvo = str(d.get("agenda") or eu).strip() or eu
            if alvo != eu and not self.eh_admin(quem):
                raise ValueError("Você só pode desconectar a sua própria agenda.")
            self._salvar_conta(alvo, refresh_token="", access_token="", expires_at=0, connected_email="")
            return {"success": True}

        if acao == "compartilhar":
            if not self.eh_admin(quem):
                raise ValueError("Só o administrador libera agendas para outras pessoas.")
            owner = str(d.get("owner") or "").strip()
            viewer = str(d.get("viewer") or "").strip()
            nivel = str(d.get("nivel") or "").strip()
            ids = {p["id"] for p in self._pessoas()}
            if owner not in ids or viewer not in ids or owner == viewer:
                raise ValueError("Escolha a agenda e a pessoa.")
            with self._lock, self._db() as c:
                if nivel in ("ver", "editar"):
                    c.execute("INSERT INTO agenda_acessos (owner, viewer, nivel) VALUES (?,?,?) "
                              "ON CONFLICT(owner, viewer) DO UPDATE SET nivel=excluded.nivel", (owner, viewer, nivel))
                else:
                    c.execute("DELETE FROM agenda_acessos WHERE owner=? AND viewer=?", (owner, viewer))
            return {"success": True}

        raise ValueError("Ação inválida.")

    _states = {}

    def _novo_state(self, owner):
        import secrets
        agora = time.time()
        for k in [k for k, v in self._states.items() if v[0] < agora]:
            self._states.pop(k, None)
        st = secrets.token_urlsafe(24)
        self._states[st] = (agora + 900, owner)
        return st

    def _state_ok(self, st):
        """Dono da agenda que pediu a conexão, ou '' se o state for inválido/vencido."""
        exp, owner = self._states.pop(st or "", (0, ""))
        return owner if exp > time.time() else ""

    def handle_google_callback(self, code, base_url, owner="dono"):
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
            "connected_email": "",
        }
        if tok.get("refresh_token"):
            updates["refresh_token"] = tok["refresh_token"]
        self.ativar(owner)
        self._salvar_conta(owner, **updates)
        self._fetch_connected_email(owner)

    def _enviar_lembretes_pendentes(self, agora):
        if not self.lembrete_cfg()["ativo"]:
            return
        with self._lock, self._db() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM reunioes WHERE status='agendada' AND lembrete_enviado=0 AND lembrete_min>0 AND jid<>''")]
        for r in rows:
            try:
                dt = datetime.fromisoformat(r["inicio_iso"])
            except (TypeError, ValueError):
                continue
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ_BR)
            diff_min = (dt - agora).total_seconds() / 60.0
            if -5 <= diff_min <= r["lembrete_min"] and self._send_whatsapp(r["jid"], self._format_invite(r, is_reminder=True)):
                with self._lock, self._db() as c:
                    c.execute("UPDATE reunioes SET lembrete_enviado=1 WHERE id=?", (r["id"],))

    def _start_reminder_loop(self):
        def loop():
            while True:
                time.sleep(60)
                try:
                    self._enviar_lembretes_pendentes(datetime.now(TZ_BR))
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
            import modulos
            if not modulos.ativo(g["AQUI"], "agenda"):
                return self.enviar(403, "Agenda indisponível.", "text/plain; charset=utf-8")
            qs = parse_qs(u.query)
            code = (qs.get("code") or [""])[0]
            if not code:
                return self.enviar(400, "Código OAuth ausente.", "text/plain; charset=utf-8")
            owner = ag._state_ok((qs.get("state") or [""])[0])
            if not owner:
                return self.enviar(400, "Sessão de conexão expirada. Volte ao painel e clique em Google Agenda novamente.", "text/plain; charset=utf-8")
            try:
                ag.handle_google_callback(code, _base_url(self), owner)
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
        return self.json(ag.listar(getattr(self, "_ac_quem", None)))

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
            return self.json(ag.agir(d, _base_url(self), getattr(self, "_ac_quem", None)))
        except (ValueError, TypeError) as exc:
            return self.json({"success": False, "erro": str(exc)[:180]}, 400)

    Handler.do_GET = get
    Handler.do_POST = post
