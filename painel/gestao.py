"""Company-wide inventory and cash ledger with per-user, per-module RBAC.

This module intentionally does not use WhatsApp account storage. All money values
are integer cents and every posted movement is immutable/audited.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import calendar
import unicodedata
from contextlib import contextmanager
from datetime import date

DB = os.environ.get("GESTAO_DB", os.path.join(os.path.dirname(__file__), "gestao.db"))
PERMS = {"estoque": {"read", "write", "admin"}, "financeiro": {"read", "write", "admin"}}
_init_lock = threading.Lock()
_initialized_path = None


@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    global _initialized_path
    path = os.path.abspath(DB)
    if _initialized_path == path and os.path.exists(path): return
    with _init_lock:
        if _initialized_path == path and os.path.exists(path): return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with db() as c:
            c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS grants(user_id INTEGER NOT NULL REFERENCES users(id), module TEXT NOT NULL, permission TEXT NOT NULL, PRIMARY KEY(user_id,module,permission));
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, sku TEXT UNIQUE NOT NULL, name TEXT NOT NULL, unit TEXT NOT NULL, warehouse TEXT NOT NULL, balance INTEGER NOT NULL DEFAULT 0, minimum INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS stock_moves(id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id), delta INTEGER NOT NULL CHECK(delta<>0), reason TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS finance_entries(id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('payable','receivable')), description TEXT NOT NULL, party TEXT NOT NULL DEFAULT '', amount_cents INTEGER NOT NULL CHECK(amount_cents>0), due_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','paid','received','cancelled')), settled_cents INTEGER NOT NULL DEFAULT 0, settled_at TEXT, actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS finance_settlements(id INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL REFERENCES finance_entries(id), amount_cents INTEGER NOT NULL CHECK(amount_cents>0), paid_on TEXT NOT NULL, method TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS demo_products(source_id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, source_url TEXT NOT NULL, price_cents INTEGER, captured_on TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS demo_finance_entries(key TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('payable','receivable')), description TEXT NOT NULL, party TEXT NOT NULL, category TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents>0), due_date TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('open','paid','received')));
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER NOT NULL, detail TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_finance_due ON finance_entries(status,due_date);
        CREATE INDEX IF NOT EXISTS idx_settlement_entry ON finance_settlements(entry_id);
            """)
            columns = {row[1] for row in c.execute("PRAGMA table_info(products)")}
            for name, sql_type in {"category":"TEXT NOT NULL DEFAULT ''", "supplier":"TEXT NOT NULL DEFAULT ''",
                                   "barcode":"TEXT NOT NULL DEFAULT ''", "cost_cents":"INTEGER", "price_cents":"INTEGER",
                                   "reorder_qty":"INTEGER NOT NULL DEFAULT 0"}.items():
                if name not in columns: c.execute(f"ALTER TABLE products ADD COLUMN {name} {sql_type}")
            columns = {row[1] for row in c.execute("PRAGMA table_info(finance_entries)")}
            for name, sql_type in {"category":"TEXT NOT NULL DEFAULT ''", "series_id":"TEXT NOT NULL DEFAULT ''"}.items():
                if name not in columns: c.execute(f"ALTER TABLE finance_entries ADD COLUMN {name} {sql_type}")
            # Previous partial/full payments remain visible after the migration.
            c.execute("""INSERT INTO finance_settlements(entry_id,amount_cents,paid_on,method,note,actor,created)
                SELECT f.id,f.settled_cents,COALESCE(f.settled_at,''),'Anterior à atualização','',f.actor,f.created
                FROM finance_entries f WHERE f.settled_cents>0 AND NOT EXISTS
                (SELECT 1 FROM finance_settlements s WHERE s.entry_id=f.id)""")
        os.chmod(path, 0o600)
        _initialized_path = path


def _pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 300000).hex()


def create_user(username, password, grants, replace=False, actor_id=None):
    init()
    username = username.strip().lower()
    if not username or username == "__painel__" or len(username) > 80 or len(password) < 12:
        raise ValueError("username required; password must be at least 12 characters")
    salt = secrets.token_hex(16)
    with db() as c:
        c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,password_hash=excluded.password_hash,enabled=1", (username, salt, _pw(password, salt)))
        uid = c.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()[0]
        c.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        if replace: c.execute("DELETE FROM grants WHERE user_id=?", (uid,))
        for module, permissions in grants.items():
            if module not in PERMS or not set(permissions) <= PERMS[module]: raise ValueError("invalid grant")
            c.executemany("INSERT OR IGNORE INTO grants VALUES(?,?,?)", [(uid,module,p) for p in permissions])
        c.execute("INSERT INTO audit(actor,action,entity,entity_id,detail,created) VALUES(?,?,?,?,?,?)", (actor_id or uid,"user_configured","user",uid,json.dumps({"grants":grants}),int(time.time())))
    return uid


def panel_owner():
    """Existing panel login is the administrator; no second password is required."""
    init()
    with db() as c:
        row = c.execute("SELECT id FROM users WHERE username='__painel__'").fetchone()
        if row:
            uid = row["id"]
        else:
            salt = secrets.token_hex(16)
            cur = c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?)",
                            ("__painel__", salt, _pw(secrets.token_urlsafe(48), salt)))
            uid = cur.lastrowid
        c.executemany("INSERT OR IGNORE INTO grants VALUES(?,?,?)",
                      [(uid, m, "admin") for m in PERMS])
    return {"id": uid, "username": "Administrador do painel"}


def login(username, password):
    init()
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username=? AND enabled=1", (username.strip().lower(),)).fetchone()
        if not row or not hmac.compare_digest(_pw(password, row["salt"]), row["password_hash"]): return None
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), row["id"], int(time.time())+43200))
        return token


def user_for_token(token):
    if not token: return None
    init()
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        row = c.execute("SELECT u.id,u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.enabled=1", (digest,int(time.time()))).fetchone()
        return dict(row) if row else None


def logout(token):
    if token:
        with db() as c: c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))


def allowed(user, module, permission):
    if not user or module not in PERMS or permission not in PERMS[module]: return False
    accepted = {"read": ("read", "write", "admin"), "write": ("write", "admin"), "admin": ("admin",)}[permission]
    with db() as c:
        return any(c.execute("SELECT 1 FROM grants WHERE user_id=? AND module=? AND permission=?",
                             (user["id"], module, p)).fetchone() for p in accepted)


def _whole(value, field):
    """Reject fractional, boolean and non-decimal values before writing ledgers."""
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not re.fullmatch(r"-?\d+", str(value)):
        raise ValueError(f"{field} must be a whole number")
    return int(value)


def _audit(c, actor, action, entity, entity_id, detail):
    c.execute("INSERT INTO audit(actor,action,entity,entity_id,detail,created) VALUES(?,?,?,?,?,?)", (actor,action,entity,entity_id,json.dumps(detail,ensure_ascii=False,sort_keys=True),int(time.time())))


def _optional_cents(value, field):
    if value is None or value == "": return None
    cents = _whole(value, field)
    if cents < 0: raise ValueError(f"{field} must be nonnegative")
    return cents


def _product_fields(data):
    fields = {key: str(data.get(key, "")).strip()[:limit] for key, limit in
              (("name", 160), ("unit", 24), ("warehouse", 100),
               ("category", 80), ("supplier", 160), ("barcode", 80))}
    if not all(fields[key] for key in ("name", "unit", "warehouse")):
        raise ValueError("name, unit and warehouse required")
    fields["minimum"] = _whole(data.get("minimum", 0), "minimum")
    fields["reorder_qty"] = _whole(data.get("reorder_qty", 0), "reorder_qty")
    fields["cost_cents"] = _optional_cents(data.get("cost_cents"), "cost_cents")
    fields["price_cents"] = _optional_cents(data.get("price_cents"), "price_cents")
    if fields["minimum"] < 0 or fields["reorder_qty"] < 0:
        raise ValueError("minimum and reorder_qty must be nonnegative")
    return fields


def _due_month(first, offset):
    month = first.month - 1 + offset
    year = first.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(first.day, calendar.monthrange(year, month)[1])).isoformat()


def inventory(user, data):
    init(); action=data.get("action","list")
    if action == "list":
        if not allowed(user,"estoque","read"): raise PermissionError("estoque read")
        with db() as c:
            products = [dict(x) for x in c.execute("SELECT * FROM products WHERE enabled=1 ORDER BY name")]
            demo_products = [dict(x) for x in c.execute("SELECT * FROM demo_products ORDER BY name")]
            low = [p for p in products if p["balance"] <= p["minimum"]]
            return {"products":products,"demo_products":demo_products,"low_stock":low,
                    "stock_value_cents":sum(p["balance"]*p["cost_cents"] for p in products if p["cost_cents"] is not None),
                    "unpriced_count":sum(p["cost_cents"] is None for p in products),
                    "reorder":[{"id":p["id"],"sku":p["sku"],"name":p["name"],"balance":p["balance"],
                                "minimum":p["minimum"],"suggested":max(p["reorder_qty"], p["minimum"]-p["balance"]+1)} for p in low],
                    "history":[dict(x) for x in c.execute("SELECT m.*,p.sku,p.name,u.username actor_name FROM stock_moves m JOIN products p ON p.id=m.product_id JOIN users u ON u.id=m.actor ORDER BY m.id DESC LIMIT 100")]}
    if not allowed(user,"estoque","write"): raise PermissionError("estoque write")
    with db() as c:
        if action == "product":
            sku=str(data.get("sku","")).strip()[:80]
            if not sku: raise ValueError("sku required")
            fields = _product_fields(data)
            columns = ["name","unit","warehouse","minimum","category","supplier","barcode","cost_cents","price_cents","reorder_qty"]
            cur=c.execute("INSERT INTO products(sku,"+",".join(columns)+") VALUES("+",".join("?" for _ in range(len(columns)+1))+")",
                          [sku]+[fields[k] for k in columns])
            _audit(c,user["id"],"product_created","product",cur.lastrowid,{"sku":sku,"name":fields["name"]})
            return {"id":cur.lastrowid}
        if action == "product_update":
            pid=_whole(data.get("product_id",0),"product_id")
            old=c.execute("SELECT * FROM products WHERE id=? AND enabled=1",(pid,)).fetchone()
            if not old: raise ValueError("product not found")
            fields=_product_fields(data)
            if old["balance"] and fields["warehouse"] != old["warehouse"]:
                raise ValueError("warehouse cannot change while product has stock")
            columns=list(fields)
            c.execute("UPDATE products SET "+",".join(k+"=?" for k in columns)+" WHERE id=?",
                      [fields[k] for k in columns]+[pid])
            _audit(c,user["id"],"product_updated","product",pid,{"before":dict(old),"after":fields})
            return {"id":pid}
        if action == "adjust":
            pid=_whole(data.get("product_id",0),"product_id")
            counted=_whole(data.get("counted",-1),"counted")
            reason=str(data.get("reason","")).strip()[:240]
            if counted < 0 or not reason: raise ValueError("counted quantity and reason required")
            c.execute("BEGIN IMMEDIATE")
            old=c.execute("SELECT balance FROM products WHERE id=? AND enabled=1",(pid,)).fetchone()
            if not old: raise ValueError("product not found")
            delta=counted-old["balance"]
            if not delta: return {"id":None,"balance":counted,"unchanged":True}
            c.execute("UPDATE products SET balance=? WHERE id=?",(counted,pid))
            cur=c.execute("INSERT INTO stock_moves(product_id,delta,reason,actor,created) VALUES(?,?,?,?,?)",
                          (pid,delta,"Contagem física: "+reason,user["id"],int(time.time())))
            _audit(c,user["id"],"stock_count","stock_move",cur.lastrowid,
                   {"product_id":pid,"before":old["balance"],"counted":counted,"reason":reason})
            return {"id":cur.lastrowid,"balance":counted,"delta":delta}
        if action == "move":
            pid=_whole(data.get("product_id",0),"product_id"); delta=_whole(data.get("delta",0),"delta"); reason=str(data.get("reason","")).strip()[:240]
            p=c.execute("SELECT id FROM products WHERE id=? AND enabled=1",(pid,)).fetchone()
            if not p or delta == 0 or not reason: raise ValueError("invalid movement or insufficient stock")
            # Guard in the UPDATE predicate so simultaneous withdrawals cannot oversell a stale balance.
            changed=c.execute("UPDATE products SET balance=balance+? WHERE id=? AND enabled=1 AND balance+?>=0",(delta,pid,delta)).rowcount
            if not changed: raise ValueError("invalid movement or insufficient stock")
            cur=c.execute("INSERT INTO stock_moves(product_id,delta,reason,actor,created) VALUES(?,?,?,?,?)",(pid,delta,reason,user["id"],int(time.time())))
            balance=c.execute("SELECT balance FROM products WHERE id=?",(pid,)).fetchone()[0]
            _audit(c,user["id"],"stock_movement","stock_move",cur.lastrowid,{"product_id":pid,"delta":delta,"reason":reason})
            return {"id":cur.lastrowid,"balance":balance}
    raise ValueError("unknown inventory action")


def finance(user, data):
    init(); action=data.get("action","summary")
    if action == "summary":
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        with db() as c:
            rows=[dict(r) for r in c.execute("SELECT * FROM finance_entries ORDER BY due_date,id")]
            demo_rows=[dict(r) for r in c.execute("SELECT * FROM demo_finance_entries ORDER BY due_date,key")]
            all_settlements=[dict(r) for r in c.execute("""SELECT s.*,f.description,f.kind,u.username actor_name
                FROM finance_settlements s JOIN finance_entries f ON f.id=s.entry_id JOIN users u ON u.id=s.actor
                ORDER BY s.id DESC""")]
            settlements=all_settlements[:100]
        today=time.strftime("%Y-%m-%d")
        open_rows=[r for r in rows if r["status"]=="open"]
        def total(items, pred): return sum(r["amount_cents"]-r["settled_cents"] for r in items if pred(r))
        months={_due_month(date.today().replace(day=1), i)[:7]:{"month":_due_month(date.today().replace(day=1), i)[:7],
                "forecast_in_cents":0,"forecast_out_cents":0,"realized_in_cents":0,"realized_out_cents":0}
                for i in range(-3, 9)}
        for r in open_rows:
            month=months.get(r["due_date"][:7])
            if month: month["forecast_in_cents" if r["kind"]=="receivable" else "forecast_out_cents"] += r["amount_cents"]-r["settled_cents"]
        for s in all_settlements:
            month=months.get(s["paid_on"][:7])
            if month: month["realized_in_cents" if s["kind"]=="receivable" else "realized_out_cents"] += s["amount_cents"]
        demo_open=[r for r in demo_rows if r["status"]=="open"]
        demo_stats={
            "payable_open_cents":sum(r["amount_cents"] for r in demo_open if r["kind"]=="payable"),
            "receivable_open_cents":sum(r["amount_cents"] for r in demo_open if r["kind"]=="receivable"),
            "overdue_cents":sum(r["amount_cents"] for r in demo_open if r["due_date"]<today),
            "due_7_days_cents":sum(r["amount_cents"] for r in demo_open if today<=r["due_date"]<=date.fromordinal(date.today().toordinal()+7).isoformat()),
            "cash_realized_cents":sum(r["amount_cents"]*(1 if r["kind"]=="receivable" else -1) for r in demo_rows if r["status"]!="open"),
            "cash_forecast_cents":sum(r["amount_cents"]*(1 if r["kind"]=="receivable" else -1) for r in demo_open),
        }
        demo_months={key:{**value,"forecast_in_cents":0,"forecast_out_cents":0,"realized_in_cents":0,"realized_out_cents":0} for key,value in months.items()}
        for r in demo_rows:
            month=demo_months.get(r["due_date"][:7])
            if month:
                field=("forecast_in_cents" if r["kind"]=="receivable" else "forecast_out_cents") if r["status"]=="open" else ("realized_in_cents" if r["kind"]=="receivable" else "realized_out_cents")
                month[field]+=r["amount_cents"]
        return {"entries":rows,"demo_entries":demo_rows,"demo_summary":demo_stats,"demo_monthly":list(demo_months.values()),"settlements":settlements,"monthly":list(months.values()),
                "payable_open_cents":total(open_rows,lambda r:r["kind"]=="payable"),
                "receivable_open_cents":total(open_rows,lambda r:r["kind"]=="receivable"),
                "overdue_cents":total(open_rows,lambda r:r["due_date"]<today),
                "due_7_days_cents":total(open_rows,lambda r:today<=r["due_date"]<=date.fromordinal(date.today().toordinal()+7).isoformat()),
                "cash_realized_cents":sum(r["settled_cents"]*(1 if r["kind"]=="receivable" else -1) for r in rows if r["status"]!="cancelled"),
                "cash_forecast_cents":sum((r["amount_cents"]-r["settled_cents"])*(1 if r["kind"]=="receivable" else -1) for r in open_rows)}
    if not allowed(user,"financeiro","write"): raise PermissionError("financeiro write")
    with db() as c:
        if action == "entry":
            kind=str(data.get("kind","")); desc=str(data.get("description","")).strip()[:240]; due=str(data.get("due_date","")); party=str(data.get("party",""))[:160]; amount=_whole(data.get("amount_cents",0),"amount_cents")
            category=str(data.get("category","")).strip()[:80]
            installments=_whole(data.get("installments",1),"installments")
            try: first_due=date.fromisoformat(due)
            except (TypeError,ValueError): raise ValueError("due_date must be a valid ISO date")
            if kind not in ("payable","receivable") or not desc or amount<=0 or not 1<=installments<=24 or amount<installments:
                raise ValueError("kind, description, positive total and 1 to 24 installments required")
            series=secrets.token_hex(12) if installments>1 else ""
            ids=[]
            for n in range(installments):
                part=amount//installments+(1 if n<amount%installments else 0)
                part_due=_due_month(first_due,n)
                part_desc=desc+(f" ({n+1}/{installments})" if installments>1 else "")
                cur=c.execute("INSERT INTO finance_entries(kind,description,party,amount_cents,due_date,category,series_id,actor,created) VALUES(?,?,?,?,?,?,?,?,?)",
                              (kind,part_desc,party,part,part_due,category,series,user["id"],int(time.time())))
                _audit(c,user["id"],"finance_entry_created","finance_entry",cur.lastrowid,
                       {"kind":kind,"amount_cents":part,"due_date":part_due,"series_id":series})
                ids.append(cur.lastrowid)
            return {"id":ids[0],"ids":ids}
        if action == "settle":
            eid=_whole(data.get("entry_id",0),"entry_id"); amount=_whole(data.get("amount_cents",0),"amount_cents")
            paid_on=str(data.get("paid_on") or date.today().isoformat())
            method=str(data.get("method") or "Não informado").strip()[:40]
            note=str(data.get("note") or "").strip()[:240]
            try: paid_date=date.fromisoformat(paid_on)
            except ValueError: raise ValueError("paid_on must be a valid ISO date")
            if paid_date>date.today() or not method: raise ValueError("payment date cannot be in the future")
            row=c.execute("SELECT * FROM finance_entries WHERE id=? AND status='open'",(eid,)).fetchone()
            if not row or amount<=0 or row["settled_cents"]+amount>row["amount_cents"]: raise ValueError("invalid settlement")
            final_status="paid" if row["kind"]=="payable" else "received"
            changed=c.execute("UPDATE finance_entries SET settled_cents=settled_cents+?,status=CASE WHEN settled_cents+?=amount_cents THEN ? ELSE 'open' END,settled_at=? WHERE id=? AND status='open' AND settled_cents+?<=amount_cents",(amount,amount,final_status,paid_on,eid,amount)).rowcount
            if not changed: raise ValueError("invalid settlement")
            c.execute("INSERT INTO finance_settlements(entry_id,amount_cents,paid_on,method,note,actor,created) VALUES(?,?,?,?,?,?,?)",
                      (eid,amount,paid_on,method,note,user["id"],int(time.time())))
            result=c.execute("SELECT settled_cents,status FROM finance_entries WHERE id=?",(eid,)).fetchone()
            settled,status=result["settled_cents"],result["status"]
            _audit(c,user["id"],"finance_settlement","finance_entry",eid,{"amount_cents":amount,"status":status,"paid_on":paid_on,"method":method})
            return {"id":eid,"settled_cents":settled,"status":status}
        if action == "cancel":
            if not allowed(user,"financeiro","admin"): raise PermissionError("financeiro admin")
            eid=_whole(data.get("entry_id",0),"entry_id")
            changed=c.execute("UPDATE finance_entries SET status='cancelled' WHERE id=? AND status='open' AND settled_cents=0",(eid,)).rowcount
            if not changed: raise ValueError("only an unpaid open entry can be cancelled")
            _audit(c,user["id"],"finance_cancelled","finance_entry",eid,{})
            return {"id":eid,"status":"cancelled"}
    raise ValueError("unknown finance action")


def ask(user, question):
    """Answer from authorized aggregates only; no LLM dependency or invented figures."""
    q=unicodedata.normalize("NFKD",str(question).strip().lower()).encode("ascii","ignore").decode()
    if not q or len(q)>1000: raise ValueError("question required; max 1000 characters")
    brl=lambda cents: "R$ "+f"{cents/100:,.2f}".replace(",","X").replace(".",",").replace("X",".")
    if any(w in q for w in ("estoque","produto","sku","reposi","repor")):
        if not allowed(user,"estoque","read"): raise PermissionError("estoque read")
        d=inventory(user,{"action":"list"})
        if any(w in q for w in ("reposi","repor","minimo","baixo")):
            items=d["reorder"][:10]
            answer=("Repor: "+"; ".join(f"{p['sku']} ({p['balance']} em estoque; sugestão {p['suggested']})" for p in items)) if items else "Nenhum produto está no mínimo ou abaixo."
        elif any(w in q for w in ("valor","custo")):
            answer=f"Valor estimado a custo informado: {brl(d['stock_value_cents'])}. Produtos sem custo: {d['unpriced_count']}."
        else:
            answer=f"Há {len(d['products'])} produtos cadastrados; {len(d['low_stock'])} estão no mínimo ou abaixo."
        return {"answer":answer,"source":"cadastro e movimentos do estoque"}
    if any(w in q for w in ("financeiro","caixa","pagar","receber","vencid","vencem","fluxo","parcela")):
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        d=finance(user,{"action":"summary"})
        if "7 dias" in q or "semana" in q:
            answer=f"Vencem nos próximos 7 dias {brl(d['due_7_days_cents'])} em títulos a pagar e receber, somados."
        elif "fluxo" in q or "mes" in q:
            month=date.today().isoformat()[:7]
            m=next((x for x in d["monthly"] if x["month"]==month),None)
            answer=(f"Em {month}: previsto a receber {brl(m['forecast_in_cents'])}, previsto a pagar {brl(m['forecast_out_cents'])}; recebido {brl(m['realized_in_cents'])}, pago {brl(m['realized_out_cents'])}." if m else "Sem fluxo neste mês.")
        else:
            answer=f"A pagar: {brl(d['payable_open_cents'])}; a receber: {brl(d['receivable_open_cents'])}; vencido: {brl(d['overdue_cents'])}; líquido previsto dos títulos abertos: {brl(d['cash_forecast_cents'])}."
        return {"answer":answer,"source":"lançamentos e baixas registrados"}
    return {"answer":"Posso consultar estoque/produtos ou contas a pagar, receber e caixa. Faça uma pergunta dentro desses temas.","source":"sem consulta aos dados"}


def manage_users(user, data):
    """Manage accounts without allowing a module admin to take over a wider account."""
    init()
    if not isinstance(data, dict):
        raise ValueError("request must be an object")
    action = data.get("action", "create" if "username" in data else "list")
    managed = {m for m in PERMS if allowed(user, m, "admin")}
    if not managed:
        raise PermissionError("module admin")

    def validate_grants(grants):
        if not isinstance(grants, dict) or not grants:
            raise ValueError("module grants required")
        for module, permissions in grants.items():
            if module not in PERMS:
                raise ValueError("invalid module")
            if module not in managed:
                raise PermissionError("cannot administer this module")
            if (not isinstance(permissions, list)
                    or any(not isinstance(p, str) for p in permissions)
                    or not set(permissions) <= PERMS[module]):
                raise ValueError("invalid grant")
        return grants

    if action == "list":
        with db() as c:
            result = []
            for row in c.execute("SELECT id,username,enabled FROM users WHERE username!='__painel__' ORDER BY username"):
                grants = {m: [r[0] for r in c.execute(
                    "SELECT permission FROM grants WHERE user_id=? AND module=? ORDER BY permission",
                    (row["id"], m))] for m in sorted(managed)}
                result.append({**dict(row), "grants": grants})
            return result

    if action == "create":
        grants = validate_grants(data.get("grants"))
        username = str(data.get("username", "")).strip().lower()
        password = str(data.get("password", ""))
        if not username or username == "__painel__" or len(username) > 80 or len(password) < 12:
            raise ValueError("username required; password must be at least 12 characters")
        salt = secrets.token_hex(16)
        with db() as c:
            cur = c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?)",
                            (username, salt, _pw(password, salt)))
            uid = cur.lastrowid
            c.executemany("INSERT INTO grants VALUES(?,?,?)",
                          [(uid, module, permission) for module, perms in grants.items() for permission in perms])
            _audit(c, user["id"], "user_created", "user", uid, {"grants": grants})
        return {"id": uid}

    target = data.get("user_id")
    username = str(data.get("username", "")).strip().lower()
    if target is None and username:
        with db() as c:
            row = c.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        target = row["id"] if row else None
    try:
        target = int(target)
    except (TypeError, ValueError):
        target = 0
    if target <= 0:
        raise ValueError("target user required")

    if action == "set_grants":
        grants = validate_grants(data.get("grants"))
        with db() as c:
            if not c.execute("SELECT 1 FROM users WHERE id=? AND username!='__painel__'", (target,)).fetchone():
                raise ValueError("target user not found")
            for module, permissions in grants.items():
                c.execute("DELETE FROM grants WHERE user_id=? AND module=?", (target, module))
                c.executemany("INSERT INTO grants VALUES(?,?,?)",
                              [(target, module, permission) for permission in permissions])
            _audit(c, user["id"], "user_grants_changed", "user", target, {"grants": grants})
        return {"id": target, "updated_modules": sorted(grants)}

    if action == "reset_password":
        password = str(data.get("password", ""))
        if len(password) < 12:
            raise ValueError("password must be at least 12 characters")
        salt = secrets.token_hex(16)
        with db() as c:
            if not c.execute("SELECT 1 FROM users WHERE id=? AND username!='__painel__'", (target,)).fetchone():
                raise ValueError("target user not found")
            target_modules = {r[0] for r in c.execute(
                "SELECT DISTINCT module FROM grants WHERE user_id=?", (target,))}
            if not target_modules <= managed:
                raise PermissionError("cannot reset credentials for a user with unmanaged module access")
            c.execute("UPDATE users SET salt=?,password_hash=? WHERE id=?",
                      (salt, _pw(password, salt), target))
            c.execute("DELETE FROM sessions WHERE user_id=?", (target,))
            _audit(c, user["id"], "user_password_reset", "user", target,
                   {"managed_modules": sorted(target_modules)})
        return {"id": target, "sessions_revoked": True}

    raise ValueError("unknown user management action")
