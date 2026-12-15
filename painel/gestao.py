"""Company-wide inventory and cash ledger with per-user, per-module RBAC.

This module intentionally does not use WhatsApp account storage. All money values
are integer cents and every posted movement is immutable/audited.
"""
if __package__:
    from . import quota_plano
else:
    import quota_plano
import hashlib
import hmac
import importlib.util
import json
import os
import re
import secrets
import sqlite3
import disco_conta
import threading
import types
import time
import base64
import binascii
import calendar
import unicodedata
from contextlib import contextmanager
from datetime import date, timedelta

DB = os.environ.get("GESTAO_DB", os.path.join(os.path.dirname(__file__), "gestao.db"))
PERMS = {"estoque": {"read", "write", "admin"}, "financeiro": {"read", "write", "admin"}}
_init_lock = threading.Lock()
_initialized_path = None

_fiscal_spec = importlib.util.spec_from_file_location("gestao_fiscal", os.path.join(os.path.dirname(os.path.abspath(__file__)), "gestao_fiscal.py"))
fiscal = importlib.util.module_from_spec(_fiscal_spec)
_fiscal_spec.loader.exec_module(fiscal)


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
            _migrate_phase1(c)
            _migrate_package(c)
            fiscal.migrate(c)
            # Previous partial/full payments remain visible after the migration.
            c.execute("""INSERT INTO finance_settlements(entry_id,amount_cents,paid_on,method,note,actor,created)
                SELECT f.id,f.settled_cents,COALESCE(f.settled_at,''),'Anterior à atualização','',f.actor,f.created
                FROM finance_entries f WHERE f.settled_cents>0 AND NOT EXISTS
                (SELECT 1 FROM finance_settlements s WHERE s.entry_id=f.id)""")
        os.chmod(path, 0o600)
        _initialized_path = path


def _migrate_phase1(c):
    """Corrections of Dec/2026: reversals, interest/fine/discount and example flags."""
    c.execute("BEGIN IMMEDIATE")
    def columns(table): return {row[1] for row in c.execute(f"PRAGMA table_info({table})")}
    def add(table, name, sql_type):
        if name in columns(table): return False
        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
        return True
    add("sessions", "versao_mfa", "INTEGER NOT NULL DEFAULT 0")
    add("stock_moves", "reverses_id", "INTEGER")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_move_reversal ON stock_moves(reverses_id) WHERE reverses_id IS NOT NULL")
    for name in ("interest_cents", "fine_cents", "discount_cents"):
        add("finance_settlements", name, "INTEGER NOT NULL DEFAULT 0")
    add("finance_settlements", "reversed_at", "INTEGER")
    add("finance_settlements", "reversed_by", "INTEGER")
    add("finance_settlements", "reversal_reason", "TEXT NOT NULL DEFAULT ''")
    # Example rows are flagged only once, when the column is created: SQLite may reuse ids later.
    for table, filename, key in (("products", "exemplos_estoque.json", "product_ids"),
                                 ("finance_entries", "exemplos_financeiro.json", "finance_entry_ids")):
        if not add(table, "is_example", "INTEGER NOT NULL DEFAULT 0"): continue
        source = os.path.join(os.path.dirname(os.path.abspath(DB)), filename)
        if not os.path.exists(source): continue
        with open(source, encoding="utf-8") as handle:
            ids = json.load(handle).get(key, [])
        c.executemany(f"UPDATE {table} SET is_example=1 WHERE id=?", [(int(i),) for i in ids])
    c.commit()


def _add_columns(c, table, columns):
    existing = {row[1] for row in c.execute(f"PRAGMA table_info({table})")}
    for name, sql_type in columns:
        if name not in existing: c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")


def _migrate_package(c):
    """Product details, typed stock moves, cash accounts, transfers and recurring entries."""
    c.execute("BEGIN IMMEDIATE")
    text = "TEXT NOT NULL DEFAULT ''"
    _add_columns(c, "products", [("description", text), ("brand", text), ("ncm", text)])
    _add_columns(c, "stock_moves", [("kind", text), ("occurred_on", text), ("unit_value_cents", "INTEGER"),
                                    ("unit_cost_cents", "INTEGER"), ("cost_before_cents", "INTEGER"),
                                    ("party", text), ("document", text)])
    _add_columns(c, "finance_entries", [("stock_move_id", "INTEGER"), ("recurrence_id", "INTEGER"), ("recurrence_date", text)])
    _add_columns(c, "finance_settlements", [("account_id", "INTEGER")])
    c.execute("CREATE TABLE IF NOT EXISTS product_photos(product_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated INTEGER NOT NULL)")
    c.execute("""CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('cash','bank')),
        opening_cents INTEGER NOT NULL DEFAULT 0, opening_date TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
        actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS transfers(id INTEGER PRIMARY KEY, from_id INTEGER NOT NULL REFERENCES accounts(id),
        to_id INTEGER NOT NULL REFERENCES accounts(id), amount_cents INTEGER NOT NULL CHECK(amount_cents>0), moved_on TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL,
        reversed_at INTEGER, reversed_by INTEGER, reversal_reason TEXT NOT NULL DEFAULT '')""")
    c.execute("""CREATE TABLE IF NOT EXISTS recurrences(id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('payable','receivable')),
        description TEXT NOT NULL, party TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '', amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
        frequency TEXT NOT NULL CHECK(frequency IN ('weekly','monthly','yearly')), first_due TEXT NOT NULL, end_date TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1, actor INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL)""")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_recurrence_occurrence ON finance_entries(recurrence_id,recurrence_date) WHERE recurrence_id IS NOT NULL")
    _add_columns(c, "recurrences", [("client_jid", text)])   # [cobranca-cliente] cobrança recorrente ligada à conversa/ficha do cliente
    c.execute("CREATE INDEX IF NOT EXISTS idx_recurrence_client ON recurrences(client_jid)")
    # [servicos 03/12] catálogo único de produtos E serviços: tipo, unidade de cobrança, recorrência e ligação com o catálogo do CRM.
    # Todo item que já existia fica como "product" (valor padrão); nada é apagado.
    _add_columns(c, "products", [("kind", "TEXT NOT NULL DEFAULT 'product'"), ("billing_unit", text),
                                 ("recurring", "INTEGER NOT NULL DEFAULT 0"), ("crm_id", text),
                                 ("deliverables", text)])
    _add_columns(c, "finance_entries", [("product_id", "INTEGER")])
    _add_columns(c, "recurrences", [("product_id", "INTEGER"), ("end_reason", text)])
    c.execute("CREATE INDEX IF NOT EXISTS idx_entries_product ON finance_entries(product_id)")
    c.commit()


def _pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 300000).hex()


def create_user(username, password, grants, replace=False, actor_id=None):
    init()
    username = username.strip().lower()
    if not username or username == "__painel__" or len(username) > 80 or len(password) < 12:
        raise ValueError("Informe o usuário e uma senha com pelo menos 12 caracteres.")
    salt = secrets.token_hex(16)
    with quota_plano.inclusao("usuarios_incluidos") as limite, db() as c:
        ativo = c.execute("SELECT enabled FROM users WHERE username=?", (username,)).fetchone()
        if not ativo or not ativo[0]:
            quota_plano.conferir_usuarios(limite, os.path.join(os.path.dirname(__file__), "acessos.json"), DB)
        c.execute("INSERT INTO users(username,salt,password_hash) VALUES(?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,password_hash=excluded.password_hash,enabled=1", (username, salt, _pw(password, salt)))
        uid = c.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()[0]
        c.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        if replace: c.execute("DELETE FROM grants WHERE user_id=?", (uid,))
        for module, permissions in grants.items():
            if module not in PERMS or not set(permissions) <= PERMS[module]: raise ValueError("Permissão inválida.")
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


def login(username, password, confirmar=None):
    init()
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username=? AND enabled=1", (username.strip().lower(),)).fetchone()
        if not row or not hmac.compare_digest(_pw(password, row["salt"]), row["password_hash"]): return None
        versao = confirmar(row["id"]) if confirmar else 0
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions(token_hash,user_id,expires,versao_mfa) VALUES(?,?,?,?)",
                  (hashlib.sha256(token.encode()).hexdigest(), row["id"], int(time.time())+43200, versao))
        return token


def senha_confere(uid, senha):
    if not isinstance(senha, str) or not 1 <= len(senha) <= 1024:
        return False
    init()
    with db() as c:
        row = c.execute("SELECT salt,password_hash FROM users WHERE id=? AND enabled=1", (uid,)).fetchone()
        return bool(row and hmac.compare_digest(_pw(senha, row["salt"]), row["password_hash"]))


validar_sessao_mfa = None


def user_for_token(token):
    if not token: return None
    init()
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        row = c.execute("SELECT u.id,u.username,s.versao_mfa FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.enabled=1", (digest,int(time.time()))).fetchone()
        if not row or (validar_sessao_mfa and not validar_sessao_mfa(row["id"], row["versao_mfa"])):
            return None
        return {"id": row["id"], "username": row["username"]}


def logout(token):
    if token:
        with db() as c: c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))


def allowed(user, module, permission):
    if not user or module not in PERMS or permission not in PERMS[module]: return False
    import modulos
    if not modulos.ativo(os.path.dirname(__file__), module):
        return False
    accepted = {"read": ("read", "write", "admin"), "write": ("write", "admin"), "admin": ("admin",)}[permission]
    with db() as c:
        return any(c.execute("SELECT 1 FROM grants WHERE user_id=? AND module=? AND permission=?",
                             (user["id"], module, p)).fetchone() for p in accepted)


LABELS = {"delta": "Quantidade", "counted": "Quantidade contada", "minimum": "Mínimo",
          "reorder_qty": "Quantidade de reposição", "cost_cents": "Custo", "price_cents": "Preço",
          "amount_cents": "Valor", "installments": "Parcelas", "entry_id": "Lançamento",
          "product_id": "Produto", "move_id": "Movimento", "settlement_id": "Baixa",
          "interest_cents": "Juros", "fine_cents": "Multa", "discount_cents": "Desconto",
          "unit_value_cents": "Valor unitário", "opening_cents": "Saldo inicial", "opening": "Saldo inicial",
          "account_id": "Conta", "from_id": "Conta de origem", "to_id": "Conta de destino",
          "transfer_id": "Transferência", "recurrence_id": "Recorrência"}


def _whole(value, field):
    """Reject fractional, boolean and non-decimal values before writing ledgers."""
    label = LABELS.get(field, field)
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not re.fullmatch(r"-?\d+", str(value)):
        raise ValueError(f"{label}: informe um número inteiro.")
    if abs(int(value)) > 10**13:
        raise ValueError(f"{label}: número grande demais.")
    return int(value)


def _brl(cents):
    return "R$ " + f"{cents/100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _iso_date(value, message):
    try: return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError): raise ValueError(message)


def _reason(data):
    reason = str(data.get("reason", "")).strip()[:240]
    if not reason: raise ValueError("Informe o motivo.")
    return reason


def _audit(c, actor, action, entity, entity_id, detail):
    c.execute("INSERT INTO audit(actor,action,entity,entity_id,detail,created) VALUES(?,?,?,?,?,?)", (actor,action,entity,entity_id,json.dumps(detail,ensure_ascii=False,sort_keys=True),int(time.time())))


def _optional_cents(value, field):
    if value is None or value == "": return None
    cents = _whole(value, field)
    if cents < 0: raise ValueError(f"{LABELS.get(field, field)} não pode ser negativo.")
    return cents


ITEM_KINDS = ("product", "service")
BILLING_UNITS = {"month": "mês", "hour": "hora", "project": "projeto", "once": "único", "year": "ano", "week": "semana"}


def _product_fields(data, old=None):
    kind = str(data.get("kind") or (old["kind"] if old else "product")).strip()
    if kind not in ITEM_KINDS: raise ValueError("Escolha se o item é Produto ou Serviço.")
    fields = {key: str(data.get(key, "")).strip()[:limit] for key, limit in
              (("name", 160), ("unit", 24), ("warehouse", 100),
               ("category", 80), ("supplier", 160), ("barcode", 80))}
    fields["kind"] = kind
    if kind == "service":
        # Serviço não tem saldo, mínimo, reposição, depósito nem código de barras.
        unit = str(data.get("billing_unit") or (old["billing_unit"] if old else "") or "month").strip()
        if unit not in BILLING_UNITS: raise ValueError("Escolha a unidade de cobrança: mês, hora, projeto, único, ano ou semana.")
        if not fields["name"]: raise ValueError("Preencha o nome do serviço.")
        recurring = data.get("recurring", old["recurring"] if old else 0)
        fields.update(unit=BILLING_UNITS[unit], warehouse="", barcode="", minimum=0, reorder_qty=0, billing_unit=unit,
                      recurring=1 if str(recurring).lower() in ("1", "true", "sim", "yes") else 0)
        fields["cost_cents"] = _optional_cents(data.get("cost_cents"), "cost_cents")
        fields["price_cents"] = _optional_cents(data.get("price_cents"), "price_cents")
        return fields
    fields.update(billing_unit="", recurring=0)
    if not all(fields[key] for key in ("name", "unit", "warehouse")):
        raise ValueError("Preencha o nome do produto, a unidade e o depósito.")
    fields["minimum"] = _whole(data.get("minimum", 0), "minimum")
    fields["reorder_qty"] = _whole(data.get("reorder_qty", 0), "reorder_qty")
    fields["cost_cents"] = _optional_cents(data.get("cost_cents"), "cost_cents")
    fields["price_cents"] = _optional_cents(data.get("price_cents"), "price_cents")
    if fields["minimum"] < 0 or fields["reorder_qty"] < 0:
        raise ValueError("Mínimo e quantidade de reposição não podem ser negativos.")
    return fields


PRODUCT_COLUMNS = ("name","unit","warehouse","minimum","category","supplier","barcode","cost_cents","price_cents",
                   "reorder_qty","description","brand","ncm","kind","billing_unit","recurring","deliverables")


def _detail_fields(data, old=None):
    """Newer product fields keep their value when a caller does not send them."""
    result = {}
    for key, limit in (("description", 2000), ("brand", 80), ("ncm", 20)):
        result[key] = str(data[key]).strip()[:limit] if key in data else (old[key] if old else "")
    if "ncm" in data:
        result["ncm"] = re.sub(r"[.\s-]", "", result["ncm"])
        if result["ncm"] and not re.fullmatch(r"\d{8}", result["ncm"]):
            raise ValueError("NCM deve ter 8 números.")
    return result


def _next_sku(c, prefix="P"):
    numbers = [int(m.group(1)) for (sku,) in c.execute("SELECT sku FROM products")
               if (m := re.fullmatch(prefix + r"(\d{1,9})", sku.strip(), re.I))]
    return f"{prefix}{max(numbers, default=0)+1:06d}"


def _all_fields(data, old=None):
    """Campos do catálogo, incluindo os entregáveis usados no cadastro de serviços."""
    fields = {**_product_fields(data, old), **_detail_fields(data, old)}
    fields["deliverables"] = old["deliverables"] if old else ""
    if fields["kind"] == "service":
        fields["ncm"] = ""
        if "deliverables" in data:
            raw = data["deliverables"]
            if not isinstance(raw, str) or len(raw) > 2000:
                raise ValueError("Informe os entregáveis como texto de até 2.000 caracteres.")
            fields["deliverables"] = "\n".join(line for line in map(str.strip, raw.splitlines()) if line)
    return fields


def _create_product(c, user, data):
    fields = _all_fields(data)
    sku = str(data.get("sku", "")).strip()[:80] or _next_sku(c, "S" if fields["kind"] == "service" else "P")
    _check_unique(c, sku=sku, barcode=fields["barcode"])
    cur = c.execute("INSERT INTO products(sku," + ",".join(PRODUCT_COLUMNS) + ") VALUES(" + ",".join("?" * (len(PRODUCT_COLUMNS)+1)) + ")",
                    [sku] + [fields[k] for k in PRODUCT_COLUMNS])
    _audit(c, user["id"], "product_created", "product", cur.lastrowid, {"sku": sku, "name": fields["name"]})
    return cur.lastrowid, sku


def _import_products(user, data):
    rows = data.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500 or any(not isinstance(r, dict) for r in rows):
        raise ValueError("Envie de 1 a 500 produtos por vez.")
    dry = data.get("dry_run") is not False
    created, updated, errors, seen = 0, 0, [], set()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        known = {row["sku"].strip().casefold(): dict(row) for row in c.execute("SELECT * FROM products")}
        for index, raw in enumerate(rows):
            line = raw.get("line", index + 2)
            row = {k: v for k, v in raw.items() if v not in ("", None) and k != "line"}
            sku = str(row.get("sku", "")).strip()[:80]
            try:
                if sku and sku.casefold() in seen: raise ValueError("SKU repetido no arquivo.")
                seen.add(sku.casefold())
                old = known.get(sku.casefold()) if sku else None
                opening = _whole(row.pop("opening", 0), "opening")
                if opening < 0: raise ValueError("Saldo inicial não pode ser negativo.")
                if old:
                    if not old["enabled"]: raise ValueError("O produto deste SKU está desativado.")
                    if opening: raise ValueError("Saldo inicial só vale para produto novo; use um movimento.")
                    merged = {**old, **row}
                    fields = _all_fields(merged, old)
                    if fields["kind"] != old["kind"]: raise ValueError("A planilha não muda o tipo (Produto/Serviço) de um item que já existe.")
                    if fields["warehouse"] != old["warehouse"] and old["balance"]:
                        raise ValueError("O depósito não pode mudar enquanto o produto tem saldo.")
                    if fields["barcode"] != old["barcode"]: _check_unique(c, barcode=fields["barcode"], ignore_id=old["id"])
                    if any(fields[k] != old[k] for k in PRODUCT_COLUMNS):
                        c.execute("UPDATE products SET " + ",".join(k+"=?" for k in PRODUCT_COLUMNS) + " WHERE id=?",
                                  [fields[k] for k in PRODUCT_COLUMNS] + [old["id"]])
                        _audit(c, user["id"], "product_imported", "product", old["id"], {"before": old, "after": fields})
                        updated += 1
                else:
                    if opening and str(row.get("kind", "")) == "service": raise ValueError("Serviço não tem saldo inicial.")
                    pid, _ = _create_product(c, user, {"unit": "un", "warehouse": "Depósito principal", **row})
                    if opening:
                        c.execute("UPDATE products SET balance=? WHERE id=?", (opening, pid))
                        cost = c.execute("SELECT cost_cents FROM products WHERE id=?", (pid,)).fetchone()[0]
                        c.execute("""INSERT INTO stock_moves(product_id,delta,reason,actor,created,kind,occurred_on,unit_cost_cents,cost_before_cents)
                                     VALUES(?,?,?,?,?,?,?,?,?)""",
                                  (pid, opening, "Saldo inicial (planilha)", user["id"], int(time.time()), "opening", date.today().isoformat(), cost, cost))
                    created += 1
            except ValueError as exc:
                errors.append({"line": line, "sku": sku, "error": str(exc)})
        applied = not dry and not errors
        if not applied: c.rollback()
    return {"created": created, "updated": updated, "errors": errors[:100], "error_count": len(errors), "applied": applied}


def _photo(user, data, action):
    pid = _whole(data.get("product_id", 0), "product_id")
    with db() as c:
        if not c.execute("SELECT 1 FROM products WHERE id=?", (pid,)).fetchone(): raise ValueError("Produto não encontrado.")
        if action == "photo_get":
            row = c.execute("SELECT data FROM product_photos WHERE product_id=?", (pid,)).fetchone()
            return {"data": row["data"] if row else ""}
        if action == "photo_remove":
            c.execute("DELETE FROM product_photos WHERE product_id=?", (pid,))
        else:
            value = str(data.get("data", ""))
            prefix = "data:image/jpeg;base64,"
            try: raw = base64.b64decode(value[len(prefix):], validate=True) if value.startswith(prefix) else b""
            except (ValueError, binascii.Error): raw = b""
            if not raw.startswith(b"\xff\xd8\xff") or len(value) > 400_000:
                raise ValueError("Foto inválida ou grande demais.")
            with disco_conta.reservar(len(value)):
                c.execute("INSERT INTO product_photos VALUES(?,?,?) ON CONFLICT(product_id) DO UPDATE SET data=excluded.data,updated=excluded.updated",
                          (pid, value, int(time.time())))
        _audit(c, user["id"], action, "product", pid, {})
    return {"product_id": pid}


def _check_unique(c, sku=None, barcode=None, ignore_id=0):
    """SKU ignores letter case; a non-empty barcode belongs to one product only."""
    wanted_sku = sku.casefold() if sku else None
    for row in c.execute("SELECT sku,barcode,enabled FROM products WHERE id<>?", (ignore_id,)):
        where = f"no produto {row['sku']}" + ("" if row["enabled"] else " (desativado)")
        if wanted_sku and row["sku"].strip().casefold() == wanted_sku:
            raise ValueError(f"SKU já usado {where}.")
        if barcode and row["barcode"].strip().casefold() == barcode.casefold():
            raise ValueError(f"Código de barras já usado {where}.")


def _purge_examples(user, module):
    """Delete only flagged example rows, after saving a full copy of the database."""
    folder = os.path.join(os.path.dirname(os.path.abspath(DB)), "backups")
    os.makedirs(folder, exist_ok=True)
    name = f"antes-apagar-exemplos-{module}-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}.sqlite3"
    target = os.path.join(folder, name)
    source, copy = sqlite3.connect(DB, timeout=10), sqlite3.connect(target)
    try: source.backup(copy)
    finally:
        copy.close(); source.close()
    os.chmod(target, 0o600)
    parent, child, column, table = (("products", "stock_moves", "product_id", "products") if module == "estoque"
                                    else ("finance_entries", "finance_settlements", "entry_id", "finance_entries"))
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if module == "estoque":
            c.execute("""UPDATE finance_entries SET stock_move_id=NULL WHERE stock_move_id IN
                (SELECT m.id FROM stock_moves m JOIN products p ON p.id=m.product_id WHERE p.is_example=1)""")
            c.execute("DELETE FROM product_photos WHERE product_id IN (SELECT id FROM products WHERE is_example=1)")
            c.execute("DELETE FROM fiscal_products WHERE product_id IN (SELECT id FROM products WHERE is_example=1)")
            c.execute("""DELETE FROM fiscal_document_moves WHERE move_id IN
                (SELECT m.id FROM stock_moves m JOIN products p ON p.id=m.product_id WHERE p.is_example=1)""")
        c.execute(f"DELETE FROM {child} WHERE {column} IN (SELECT id FROM {parent} WHERE is_example=1)")
        removed = c.execute(f"DELETE FROM {table} WHERE is_example=1").rowcount
        _audit(c, user["id"], "examples_purged", module, 0, {"removed": removed, "backup": name})
    return {"removed": removed, "backup": name}


def _due_month(first, offset):
    month = first.month - 1 + offset
    year = first.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(first.day, calendar.monthrange(year, month)[1])).isoformat()


# direction of each movement type
MOVE_KINDS = {"purchase": (1, "Compra"), "sale": (-1, "Venda"), "return_in": (1, "Devolução de cliente"),
              "return_out": (-1, "Devolução ao fornecedor"), "loss": (-1, "Perda ou quebra"),
              "adjust_in": (1, "Ajuste de entrada"), "adjust_out": (-1, "Ajuste de saída")}


def _stock_move(c, user, data, finance_request):
    pid = _whole(data.get("product_id", 0), "product_id"); delta = _whole(data.get("delta", 0), "delta")
    kind = str(data.get("kind", ""))
    if kind and kind not in MOVE_KINDS: raise ValueError("Tipo de movimento inválido.")
    reason = str(data.get("reason", "")).strip()[:240] or (MOVE_KINDS[kind][1] if kind else "")
    p = c.execute("SELECT * FROM products WHERE id=? AND enabled=1", (pid,)).fetchone()
    if not p: raise ValueError("Produto não encontrado.")
    if p["kind"] == "service": raise ValueError("Serviço não tem estoque. Para cobrar, lance no Financeiro.")
    if delta == 0 or not reason: raise ValueError("Informe uma quantidade diferente de zero e o motivo.")
    if kind and (delta > 0) != (MOVE_KINDS[kind][0] > 0): raise ValueError("A quantidade não combina com o tipo do movimento.")
    occurred = _iso_date(data.get("occurred_on") or date.today().isoformat(), "Informe uma data válida.")
    if occurred > date.today().isoformat(): raise ValueError("A data do movimento não pode ser no futuro.")
    value = _optional_cents(data.get("unit_value_cents"), "unit_value_cents")
    party = str(data.get("party", "")).strip()[:160]; document = str(data.get("document", "")).strip()[:60]
    # Guard in the UPDATE predicate so simultaneous withdrawals cannot oversell a stale balance.
    changed = c.execute("UPDATE products SET balance=balance+? WHERE id=? AND enabled=1 AND balance+?>=0", (delta, pid, delta)).rowcount
    if not changed: raise ValueError(f"Saldo insuficiente: há {p['balance']} {p['unit']} em estoque.")
    cost_before = p["cost_cents"]; unit_cost = cost_before
    if kind == "purchase" and value is not None:
        unit_cost = value
        average = value
        if cost_before is not None and p["balance"] > 0:
            total = p["balance"] + delta
            average = ((p["balance"] * cost_before + delta * value) * 2 + total) // (total * 2)
        c.execute("UPDATE products SET cost_cents=? WHERE id=?", (average, pid))
    cur = c.execute("""INSERT INTO stock_moves(product_id,delta,reason,actor,created,kind,occurred_on,unit_value_cents,unit_cost_cents,cost_before_cents,party,document)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (pid, delta, reason, user["id"], int(time.time()), kind, occurred, value, unit_cost, cost_before, party, document))
    move_id = cur.lastrowid
    _audit(c, user["id"], "stock_movement", "stock_move", move_id, {"product_id": pid, "delta": delta, "reason": reason, "kind": kind})
    entry_ids = []
    if finance_request:
        if not isinstance(finance_request, dict) or kind not in ("purchase", "sale"):
            raise ValueError("Só compra ou venda gera lançamento financeiro.")
        if not value: raise ValueError("Informe o valor unitário para gerar o lançamento.")
        installments = _whole(finance_request.get("installments", 1), "installments")
        amount = abs(delta) * value
        description = f"{MOVE_KINDS[kind][1]}: {p['sku']} {p['name']} ({abs(delta)} {p['unit']})"
        if document: description += f", doc. {document}"
        entry_ids = _create_entries(c, user, "payable" if kind == "purchase" else "receivable", description[:225], party,
                                    str(finance_request.get("category") or MOVE_KINDS[kind][1] + "s").strip()[:80], amount,
                                    finance_request.get("first_due") or occurred, installments,
                                    stock_move_id=move_id, is_example=p["is_example"])
        if finance_request.get("paid_now"):
            if installments != 1: raise ValueError("Pagamento à vista usa uma parcela só.")
            _settle(c, user, {"entry_id": entry_ids[0], "amount_cents": amount, "paid_on": occurred,
                              "method": finance_request.get("method"), "account_id": finance_request.get("account_id")})
    balance = c.execute("SELECT balance FROM products WHERE id=?", (pid,)).fetchone()[0]
    return {"id": move_id, "balance": balance, "entry_ids": entry_ids}


def _create_entries(c, user, kind, desc, party, category, amount, due, installments, stock_move_id=None, is_example=0, product_id=None):
    first_due = date.fromisoformat(_iso_date(due, "Informe um vencimento válido."))
    if kind not in ("payable", "receivable"): raise ValueError("Escolha conta a pagar ou a receber.")
    if not desc or amount <= 0: raise ValueError("Preencha a descrição e um valor maior que zero.")
    if not 1 <= installments <= 24 or amount < installments: raise ValueError("Use de 1 a 24 parcelas, com pelo menos 1 centavo cada.")
    series = secrets.token_hex(12) if installments > 1 else ""
    ids = []
    for n in range(installments):
        part = amount // installments + (1 if n < amount % installments else 0)
        part_due = _due_month(first_due, n)
        part_desc = desc + (f" ({n+1}/{installments})" if installments > 1 else "")
        cur = c.execute("""INSERT INTO finance_entries(kind,description,party,amount_cents,due_date,category,series_id,actor,created,stock_move_id,is_example,product_id)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (kind, part_desc, party, part, part_due, category, series, user["id"], int(time.time()), stock_move_id, is_example, product_id))
        _audit(c, user["id"], "finance_entry_created", "finance_entry", cur.lastrowid,
               {"kind": kind, "amount_cents": part, "due_date": part_due, "series_id": series, "stock_move_id": stock_move_id})
        ids.append(cur.lastrowid)
    return ids


def _catalog_ref(c, data):
    """[servicos 03/12] Item do catálogo (produto ou serviço) escolhido num lançamento ou cobrança. Devolve a linha ou None."""
    raw = data.get("product_id")
    if raw in (None, "", 0, "0"): return None
    row = c.execute("SELECT * FROM products WHERE id=? AND enabled=1", (_whole(raw, "product_id"),)).fetchone()
    if not row: raise ValueError("Item do catálogo não encontrado.")
    return row


def _account(c, account_id, on_date=None):
    """Active account usable on a given date."""
    row = c.execute("SELECT * FROM accounts WHERE id=? AND enabled=1", (_whole(account_id, "account_id"),)).fetchone()
    if not row: raise ValueError("Conta de caixa ou banco não encontrada.")
    if on_date and on_date < row["opening_date"]:
        shown = "/".join(reversed(row["opening_date"].split("-")))
        raise ValueError(f"A data é anterior ao saldo inicial da conta {row['name']} ({shown}).")
    return row


def _settle(c, user, data):
    eid=_whole(data.get("entry_id",0),"entry_id"); amount=_whole(data.get("amount_cents",0),"amount_cents")
    extra={}
    for key in ("interest_cents","fine_cents","discount_cents"):
        extra[key]=_optional_cents(data.get(key),key) or 0
    method=str(data.get("method") or "Não informado").strip()[:40]
    note=str(data.get("note") or "").strip()[:240]
    paid_on=_iso_date(data.get("paid_on") or date.today().isoformat(),"Informe uma data de pagamento válida.")
    if paid_on>date.today().isoformat(): raise ValueError("A data do pagamento não pode ser no futuro.")
    if not method: raise ValueError("Informe o meio de pagamento.")
    account_id=None
    if data.get("account_id") not in (None,""): account_id=_account(c,data["account_id"],paid_on)["id"]
    row=c.execute("SELECT * FROM finance_entries WHERE id=? AND status='open'",(eid,)).fetchone()
    if not row: raise ValueError("Lançamento não encontrado ou já encerrado.")
    remaining=row["amount_cents"]-row["settled_cents"]
    if amount<=0: raise ValueError("Informe um valor maior que zero.")
    if amount>remaining:
        raise ValueError(f"O valor quitado passa do que está em aberto ({_brl(remaining)}). Para acréscimos, use Juros ou Multa.")
    if extra["discount_cents"]>amount+extra["interest_cents"]+extra["fine_cents"]:
        raise ValueError("O desconto não pode ser maior que o total.")
    final_status="paid" if row["kind"]=="payable" else "received"
    status=final_status if amount==remaining else "open"
    c.execute("UPDATE finance_entries SET settled_cents=settled_cents+?,status=?,settled_at=? WHERE id=?",(amount,status,paid_on,eid))
    cur=c.execute("""INSERT INTO finance_settlements(entry_id,amount_cents,paid_on,method,note,actor,created,interest_cents,fine_cents,discount_cents,account_id)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(eid,amount,paid_on,method,note,user["id"],int(time.time()),
              extra["interest_cents"],extra["fine_cents"],extra["discount_cents"],account_id))
    _audit(c,user["id"],"finance_settlement","finance_entry",eid,{"amount_cents":amount,**extra,"status":status,"paid_on":paid_on,"method":method,"account_id":account_id})
    return {"id":eid,"settlement_id":cur.lastrowid,"settled_cents":row["settled_cents"]+amount,"status":status}


def _account_rows(c):
    """Balance = opening balance + settlements and transfers dated from the opening date on."""
    rows = [dict(r) for r in c.execute("SELECT * FROM accounts ORDER BY enabled DESC,name")]
    for a in rows:
        paid = c.execute("""SELECT COALESCE(SUM((s.amount_cents+s.interest_cents+s.fine_cents-s.discount_cents)*
            CASE f.kind WHEN 'receivable' THEN 1 ELSE -1 END),0) FROM finance_settlements s JOIN finance_entries f ON f.id=s.entry_id
            WHERE s.account_id=? AND s.reversed_at IS NULL AND s.paid_on>=?""", (a["id"], a["opening_date"])).fetchone()[0]
        moved = c.execute("""SELECT COALESCE(SUM(CASE WHEN to_id=? THEN amount_cents ELSE -amount_cents END),0) FROM transfers
            WHERE (to_id=? OR from_id=?) AND reversed_at IS NULL""", (a["id"],) * 3).fetchone()[0]
        a["balance_cents"] = a["opening_cents"] + paid + moved
    return rows


def _occurrence(first, frequency, n):
    if frequency == "weekly": return (first + timedelta(days=7 * n)).isoformat()
    return _due_month(first, n if frequency == "monthly" else 12 * n)


def _horizon():
    """Last day of the second month after the current one."""
    start = date.fromisoformat(_due_month(date.today().replace(day=1), 3))
    return (start - timedelta(days=1)).isoformat()


_CLIENT_JID = re.compile(r"^[0-9A-Za-z._:@\-]{1,120}$")


def _client_charges(data):
    """[cobranca-cliente] Cobranças recorrentes ligadas a uma conversa: próxima cobrança, pagas e últimos títulos."""
    jid = str(data.get("jid", "")).strip()[:120]
    if not _CLIENT_JID.match(jid): raise ValueError("Informe a conversa do cliente.")
    today = date.today().isoformat(); out = []
    with db() as c:
        for r in c.execute("SELECT * FROM recurrences WHERE client_jid=? ORDER BY enabled DESC,id DESC", (jid,)).fetchall():
            rows = [dict(x) for x in c.execute("""SELECT id,due_date,amount_cents,settled_cents,status,settled_at FROM finance_entries
                WHERE recurrence_id=? AND status!='cancelled' ORDER BY due_date""", (r["id"],))]
            done = [x for x in rows if x["status"] in ("paid", "received")]
            opened = [x for x in rows if x["status"] == "open"]
            nxt = opened[0] if opened else None
            out.append({"id": r["id"], "product_id": r["product_id"], "kind": r["kind"], "description": r["description"], "party": r["party"], "category": r["category"],
                        "amount_cents": r["amount_cents"], "frequency": r["frequency"], "first_due": r["first_due"], "end_date": r["end_date"],
                        "enabled": bool(r["enabled"]),
                        "next": {"due_date": nxt["due_date"], "amount_cents": nxt["amount_cents"] - nxt["settled_cents"], "overdue": nxt["due_date"] < today} if nxt else None,
                        "overdue_count": sum(1 for x in opened if x["due_date"] < today),
                        "paid_count": len(done), "paid_cents": sum(x["settled_cents"] for x in done),
                        "last_paid_on": max((x["settled_at"] or "" for x in done), default=""),
                        "entries": [{"due_date": x["due_date"], "amount_cents": x["amount_cents"], "status": x["status"],
                                     "overdue": x["status"] == "open" and x["due_date"] < today} for x in rows[-6:]]})
    return {"charges": out}


def _generate_recurrences():
    """Create the missing titles of active recurrences up to the horizon (safe to repeat)."""
    limit = _horizon()
    with db() as c:
        pending = []
        for r in c.execute("SELECT * FROM recurrences WHERE enabled=1"):
            done = {x[0] for x in c.execute("SELECT recurrence_date FROM finance_entries WHERE recurrence_id=?", (r["id"],))}
            first = date.fromisoformat(r["first_due"])
            for n in range(200):
                day = _occurrence(first, r["frequency"], n)
                if day > limit or (r["end_date"] and day > r["end_date"]): break
                if day not in done: pending.append((dict(r), day))
        if not pending: return
        for r, day in pending:
            cur = c.execute("""INSERT OR IGNORE INTO finance_entries(kind,description,party,amount_cents,due_date,category,series_id,actor,created,recurrence_id,recurrence_date,product_id)
                SELECT kind,description,party,amount_cents,?,category,'',actor,?,id,?,product_id FROM recurrences WHERE id=? AND enabled=1""",
                            (day, int(time.time()), day, r["id"]))
            if cur.rowcount:
                _audit(c, r["actor"], "finance_entry_recurring", "finance_entry", cur.lastrowid, {"recurrence_id": r["id"], "due_date": day})


def _report(data):
    start = _iso_date(data.get("from"), "Informe a data inicial.")
    end = _iso_date(data.get("to"), "Informe a data final.")
    if start > end: raise ValueError("A data inicial é depois da final.")
    basis = data.get("basis", "due")
    if basis not in ("due", "cash"): raise ValueError("Escolha por vencimento ou por pagamento.")
    with db() as c:
        if basis == "due":
            lines = [dict(r) for r in c.execute("""SELECT due_date day,kind,description,party,category,amount_cents value_cents,status
                FROM finance_entries WHERE status<>'cancelled' AND due_date BETWEEN ? AND ? ORDER BY due_date,id""", (start, end))]
        else:
            lines = [dict(r) for r in c.execute("""SELECT s.paid_on day,f.kind,f.description,f.party,f.category,
                s.amount_cents+s.interest_cents+s.fine_cents-s.discount_cents value_cents,f.status
                FROM finance_settlements s JOIN finance_entries f ON f.id=s.entry_id
                WHERE s.reversed_at IS NULL AND s.paid_on BETWEEN ? AND ? ORDER BY s.paid_on,s.id""", (start, end))]
    groups = {}
    for line in lines:
        name = line["category"].strip() or "Sem categoria"
        group = groups.setdefault(name.casefold(), {"category": name, "in_cents": 0, "out_cents": 0})
        group["in_cents" if line["kind"] == "receivable" else "out_cents"] += line["value_cents"]
    categories = sorted(groups.values(), key=lambda g: -(g["in_cents"] + g["out_cents"]))
    return {"from": start, "to": end, "basis": basis, "categories": categories, "lines": lines,
            "in_cents": sum(g["in_cents"] for g in categories), "out_cents": sum(g["out_cents"] for g in categories)}


def _cash_action(c, user, data, action):
    """Accounts, transfers and recurrences. Answers never use "id", so no finance webhook fires."""
    if action == "account":
        aid = data.get("account_id")
        name = str(data.get("name", "")).strip()[:80]; kind = str(data.get("kind", "bank"))
        opening = _whole(data.get("opening_cents", 0), "opening_cents")
        day = _iso_date(data.get("opening_date"), "Informe a data do saldo inicial.")
        if not name or kind not in ("cash", "bank"): raise ValueError("Informe o nome e o tipo da conta.")
        if day > date.today().isoformat(): raise ValueError("A data do saldo inicial não pode ser no futuro.")
        aid = _whole(aid, "account_id") if aid else 0
        if any(r["name"].casefold() == name.casefold() for r in c.execute("SELECT name FROM accounts WHERE id<>?", (aid,))):
            raise ValueError("Já existe uma conta com esse nome.")
        if aid:
            old = c.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
            if not old: raise ValueError("Conta de caixa ou banco não encontrada.")
            earliest = c.execute("""SELECT MIN(d) FROM (SELECT paid_on d FROM finance_settlements WHERE account_id=? AND reversed_at IS NULL
                UNION ALL SELECT moved_on FROM transfers WHERE (from_id=? OR to_id=?) AND reversed_at IS NULL)""", (aid,) * 3).fetchone()[0]
            if earliest and earliest < day:
                raise ValueError("Há pagamentos ou transferências nesta conta antes dessa data.")
            c.execute("UPDATE accounts SET name=?,kind=?,opening_cents=?,opening_date=? WHERE id=?", (name, kind, opening, day, aid))
            _audit(c, user["id"], "account_updated", "account", aid, {"before": dict(old), "name": name, "opening_cents": opening, "opening_date": day})
        else:
            aid = c.execute("INSERT INTO accounts(name,kind,opening_cents,opening_date,actor,created) VALUES(?,?,?,?,?,?)",
                            (name, kind, opening, day, user["id"], int(time.time()))).lastrowid
            _audit(c, user["id"], "account_created", "account", aid, {"name": name, "opening_cents": opening, "opening_date": day})
        return {"account_id": aid}
    if action in ("account_disable", "account_enable"):
        aid = _whole(data.get("account_id", 0), "account_id")
        row = next((a for a in _account_rows(c) if a["id"] == aid), None)
        if not row: raise ValueError("Conta de caixa ou banco não encontrada.")
        enable = action == "account_enable"
        if not enable and row["balance_cents"]: raise ValueError(f"Transfira o saldo antes de desativar ({_brl(row['balance_cents'])}).")
        c.execute("UPDATE accounts SET enabled=? WHERE id=?", (int(enable), aid))
        _audit(c, user["id"], action, "account", aid, {})
        return {"account_id": aid, "enabled": enable}
    if action == "transfer":
        amount = _whole(data.get("amount_cents", 0), "amount_cents")
        day = _iso_date(data.get("moved_on") or date.today().isoformat(), "Informe uma data válida.")
        if day > date.today().isoformat(): raise ValueError("A transferência não pode ter data futura.")
        source = _account(c, data.get("from_id", 0), day); target = _account(c, data.get("to_id", 0), day)
        if source["id"] == target["id"]: raise ValueError("Escolha duas contas diferentes.")
        if amount <= 0: raise ValueError("Informe um valor maior que zero.")
        tid = c.execute("INSERT INTO transfers(from_id,to_id,amount_cents,moved_on,note,actor,created) VALUES(?,?,?,?,?,?,?)",
                        (source["id"], target["id"], amount, day, str(data.get("note", "")).strip()[:240], user["id"], int(time.time()))).lastrowid
        _audit(c, user["id"], "transfer_created", "transfer", tid, {"from": source["id"], "to": target["id"], "amount_cents": amount, "date": day})
        return {"transfer_id": tid}
    if action == "reverse_transfer":
        tid = _whole(data.get("transfer_id", 0), "transfer_id"); reason = _reason(data)
        changed = c.execute("UPDATE transfers SET reversed_at=?,reversed_by=?,reversal_reason=? WHERE id=? AND reversed_at IS NULL",
                            (int(time.time()), user["id"], reason, tid)).rowcount
        if not changed: raise ValueError("Transferência não encontrada ou já estornada.")
        _audit(c, user["id"], "transfer_reversed", "transfer", tid, {"reason": reason})
        return {"transfer_id": tid}
    if action == "settlement_account":
        sid = _whole(data.get("settlement_id", 0), "settlement_id")
        s = c.execute("SELECT * FROM finance_settlements WHERE id=? AND reversed_at IS NULL", (sid,)).fetchone()
        if not s: raise ValueError("Baixa não encontrada ou estornada.")
        account_id = None if data.get("account_id") in (None, "") else _account(c, data["account_id"], s["paid_on"])["id"]
        c.execute("UPDATE finance_settlements SET account_id=? WHERE id=?", (account_id, sid))
        _audit(c, user["id"], "settlement_account", "finance_entry", s["entry_id"], {"settlement_id": sid, "before": s["account_id"], "after": account_id})
        return {"settlement_id": sid}
    if action == "recurrence":
        rid = data.get("recurrence_id")
        desc = str(data.get("description", "")).strip()[:240]; party = str(data.get("party", "")).strip()[:160]
        category = str(data.get("category", "")).strip()[:80]; amount = _whole(data.get("amount_cents", 0), "amount_cents")
        client_jid = str(data.get("client_jid", "")).strip()[:120]
        if client_jid and not _CLIENT_JID.match(client_jid): raise ValueError("Conversa do cliente inválida.")
        item = _catalog_ref(c, data)
        end = _iso_date(data["end_date"], "Informe uma data final válida.") if data.get("end_date") else ""
        if not desc or amount <= 0: raise ValueError("Preencha a descrição e um valor maior que zero.")
        if rid:
            rid = _whole(rid, "recurrence_id")
            old = c.execute("SELECT * FROM recurrences WHERE id=? AND enabled=1", (rid,)).fetchone()
            if not old: raise ValueError("Recorrência não encontrada ou encerrada.")
            if end and end < old["first_due"]: raise ValueError("A data final é antes do primeiro vencimento.")
            today = date.today().isoformat()
            c.execute("UPDATE recurrences SET description=?,party=?,category=?,amount_cents=?,end_date=? WHERE id=?",
                      (desc, party, category, amount, end, rid))
            if "client_jid" in data: c.execute("UPDATE recurrences SET client_jid=? WHERE id=?", (client_jid, rid))
            if "product_id" in data:
                c.execute("UPDATE recurrences SET product_id=? WHERE id=?", (item["id"] if item else None, rid))
                c.execute("UPDATE finance_entries SET product_id=? WHERE recurrence_id=? AND status='open' AND settled_cents=0", (item["id"] if item else None, rid))
            c.execute("""UPDATE finance_entries SET description=?,party=?,category=?,amount_cents=?
                WHERE recurrence_id=? AND status='open' AND settled_cents=0 AND due_date>=?""", (desc, party, category, amount, rid, today))
            if end:
                c.execute("UPDATE finance_entries SET status='cancelled' WHERE recurrence_id=? AND status='open' AND settled_cents=0 AND recurrence_date>?", (rid, end))
            _audit(c, user["id"], "recurrence_updated", "recurrence", rid, {"before": dict(old), "amount_cents": amount, "end_date": end})
        else:
            kind = str(data.get("kind", "")); frequency = str(data.get("frequency", "monthly"))
            first = _iso_date(data.get("first_due"), "Informe o primeiro vencimento.")
            if kind not in ("payable", "receivable"): raise ValueError("Escolha conta a pagar ou a receber.")
            if frequency not in ("weekly", "monthly", "yearly"): raise ValueError("Escolha a frequência.")
            if first < (date.today() - timedelta(days=400)).isoformat(): raise ValueError("O primeiro vencimento é antigo demais.")
            if end and end < first: raise ValueError("A data final é antes do primeiro vencimento.")
            rid = c.execute("""INSERT INTO recurrences(kind,description,party,category,amount_cents,frequency,first_due,end_date,actor,created,client_jid,product_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (kind, desc, party, category, amount, frequency, first, end, user["id"], int(time.time()), client_jid, item["id"] if item else None)).lastrowid
            _audit(c, user["id"], "recurrence_created", "recurrence", rid, {"kind": kind, "amount_cents": amount, "frequency": frequency, "first_due": first, "client_jid": client_jid})
        return {"recurrence_id": rid}
    if action == "recurrence_stop":
        rid = _whole(data.get("recurrence_id", 0), "recurrence_id")
        reason = str(data.get("reason", "")).strip()[:80]   # motivo do cancelamento: lista definida pelo cliente nas Configurações do CRM (opcional)
        if not c.execute("UPDATE recurrences SET enabled=0,end_reason=? WHERE id=? AND enabled=1", (reason, rid)).rowcount:
            raise ValueError("Recorrência não encontrada ou já encerrada.")
        cancelled = c.execute("UPDATE finance_entries SET status='cancelled' WHERE recurrence_id=? AND status='open' AND settled_cents=0 AND due_date>?",
                              (rid, date.today().isoformat())).rowcount
        _audit(c, user["id"], "recurrence_stopped", "recurrence", rid, {"cancelled": cancelled, "reason": reason})
        return {"recurrence_id": rid, "cancelled": cancelled}
    raise ValueError("Ação financeira desconhecida.")


CASH_ADMIN = ("account", "account_disable", "account_enable", "reverse_transfer", "recurrence_stop")
CASH_ACTIONS = CASH_ADMIN + ("transfer", "settlement_account", "recurrence")


def inventory(user, data):
    result = _inventory(user, data)
    action = data.get("action", "list")
    try:   # [servicos 03/12] o catálogo é um só: o que muda aqui vai para o catálogo do CRM
        if action == "list": sync_catalog()
        elif action == "import": push_to_crm(None)
        elif action in ("product", "product_update", "product_disable", "product_enable"):
            push_to_crm([result.get("id") or result.get("product_id")])
    except Exception:
        pass
    return result


def _inventory(user, data):
    init(); action=data.get("action","list")
    if action == "list":
        if not allowed(user,"estoque","read"): raise PermissionError("estoque read")
        with db() as c:
            query = ("SELECT p.*,EXISTS(SELECT 1 FROM stock_moves m WHERE m.product_id=p.id) has_moves,"
                     "EXISTS(SELECT 1 FROM product_photos f WHERE f.product_id=p.id) has_photo FROM products p ORDER BY p.name")
            everything = [dict(x) for x in c.execute(query)]
            products = [p for p in everything if p["enabled"]]
            demo_products = [dict(x) for x in c.execute("SELECT * FROM demo_products ORDER BY name")]
            low = [p for p in products if p["kind"] == "product" and p["balance"] <= p["minimum"]]
            return {"products":products,"product_count":sum(p["kind"]=="product" for p in products),
                    "service_count":sum(p["kind"]=="service" for p in products),"demo_products":demo_products,"low_stock":low,
                    "inactive_products":[p for p in everything if not p["enabled"]],
                    "example_count":sum(p["is_example"] for p in everything),
                    "stock_value_cents":sum(p["balance"]*p["cost_cents"] for p in products if p["cost_cents"] is not None),
                    "unpriced_count":sum(p["cost_cents"] is None for p in products if p["kind"]=="product"),
                    "reorder":[{"id":p["id"],"sku":p["sku"],"name":p["name"],"balance":p["balance"],
                                "minimum":p["minimum"],"suggested":max(p["reorder_qty"], p["minimum"]-p["balance"]+1)} for p in low],
                    "history":[dict(x) for x in c.execute("""SELECT m.*,p.sku,p.name,p.enabled product_enabled,u.username actor_name,
                        r.id reversed_by_move FROM stock_moves m JOIN products p ON p.id=m.product_id JOIN users u ON u.id=m.actor
                        LEFT JOIN stock_moves r ON r.reverses_id=m.id ORDER BY m.id DESC LIMIT 100""")]}
    if action in ("product_history","photo_get"):
        if not allowed(user,"estoque","read"): raise PermissionError("estoque read")
        if action == "photo_get": return _photo(user,data,action)
        pid=_whole(data.get("product_id",0),"product_id")
        with db() as c:
            product=c.execute("SELECT * FROM products WHERE id=?",(pid,)).fetchone()
            if not product: raise ValueError("Produto não encontrado.")
            moves=[dict(x) for x in c.execute("""SELECT m.*,u.username actor_name,r.id reversed_by_move FROM stock_moves m
                JOIN users u ON u.id=m.actor LEFT JOIN stock_moves r ON r.reverses_id=m.id WHERE m.product_id=? ORDER BY m.id""",(pid,))]
            photo=c.execute("SELECT data FROM product_photos WHERE product_id=?",(pid,)).fetchone()
        # Balance after each move, rebuilt backwards from the stored balance.
        running=product["balance"]
        for move in reversed(moves):
            move["balance_after"]=running; running-=move["delta"]
        return {"product":dict(product),"moves":moves,"opening_balance":running,"photo":photo["data"] if photo else ""}
    if not allowed(user,"estoque","write"): raise PermissionError("estoque write")
    if action == "import": return _import_products(user,data)
    if action in ("photo_set","photo_remove"): return _photo(user,data,action)
    finance_request = data.get("finance") if action == "move" else None
    if finance_request and not allowed(user,"financeiro","write"):
        raise ValueError("Seu usuário não pode lançar no financeiro. Registre sem o lançamento ou peça acesso.")
    finance_admin = allowed(user,"financeiro","admin")
    if action in ("product_disable","product_enable","product_delete","purge_examples"):
        if not allowed(user,"estoque","admin"): raise PermissionError("estoque admin")
    if action == "purge_examples":
        if data.get("confirm") != "APAGAR": raise ValueError("Confirme a exclusão dos dados de exemplo.")
        return _purge_examples(user,"estoque")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if action == "product":
            pid, sku = _create_product(c, user, data)
            return {"id": pid, "sku": sku}
        if action == "product_update":
            pid=_whole(data.get("product_id",0),"product_id")
            old=c.execute("SELECT * FROM products WHERE id=? AND enabled=1",(pid,)).fetchone()
            if not old: raise ValueError("Produto não encontrado.")
            fields=_all_fields(data, old)
            if fields["kind"] != old["kind"]:
                if c.execute("SELECT 1 FROM stock_moves WHERE product_id=?",(pid,)).fetchone() or old["balance"]:
                    raise ValueError("Este item já teve movimento de estoque; o tipo (Produto/Serviço) não muda mais.")
            if old["balance"] and fields["warehouse"] != old["warehouse"]:
                raise ValueError("O depósito não pode mudar enquanto o produto tem saldo.")
            if fields["barcode"] != old["barcode"]:
                _check_unique(c, barcode=fields["barcode"], ignore_id=pid)
            columns=list(fields)
            c.execute("UPDATE products SET "+",".join(k+"=?" for k in columns)+" WHERE id=?",
                      [fields[k] for k in columns]+[pid])
            _audit(c,user["id"],"product_updated","product",pid,{"before":dict(old),"after":fields})
            return {"id":pid}
        # The three actions below answer without "id" so integrations do not report a stock movement.
        if action in ("product_disable","product_enable","product_delete"):
            pid=_whole(data.get("product_id",0),"product_id")
            old=c.execute("SELECT * FROM products WHERE id=?",(pid,)).fetchone()
            if not old: raise ValueError("Produto não encontrado.")
            if action == "product_delete":
                if c.execute("SELECT 1 FROM stock_moves WHERE product_id=?",(pid,)).fetchone():
                    raise ValueError("Este produto já tem movimentos. Desative em vez de excluir.")
                c.execute("DELETE FROM product_photos WHERE product_id=?",(pid,))
                c.execute("DELETE FROM fiscal_products WHERE product_id=?",(pid,))
                c.execute("DELETE FROM products WHERE id=?",(pid,))
                _audit(c,user["id"],"product_deleted","product",pid,{"before":dict(old)})
                return {"product_id":pid,"deleted":True}
            enable = action == "product_enable"
            if bool(old["enabled"]) == enable:
                raise ValueError("O produto já está ativo." if enable else "O produto já está desativado.")
            if not enable and old["balance"]:
                raise ValueError("Zere o saldo antes de desativar (use Saída ou Conferir contagem).")
            c.execute("UPDATE products SET enabled=? WHERE id=?",(int(enable),pid))
            _audit(c,user["id"],"product_enabled" if enable else "product_disabled","product",pid,{"sku":old["sku"]})
            return {"product_id":pid,"enabled":enable}
        if action == "adjust":
            pid=_whole(data.get("product_id",0),"product_id")
            counted=_whole(data.get("counted",-1),"counted")
            reason=str(data.get("reason","")).strip()[:240]
            if counted < 0 or not reason: raise ValueError("Informe a quantidade contada (zero ou mais) e o motivo.")
            old=c.execute("SELECT balance,kind FROM products WHERE id=? AND enabled=1",(pid,)).fetchone()
            if not old: raise ValueError("Produto não encontrado.")
            if old["kind"]=="service": raise ValueError("Serviço não tem estoque para conferir.")
            delta=counted-old["balance"]
            if not delta: return {"id":None,"balance":counted,"unchanged":True}
            c.execute("UPDATE products SET balance=? WHERE id=?",(counted,pid))
            cur=c.execute("""INSERT INTO stock_moves(product_id,delta,reason,actor,created,kind,occurred_on,unit_cost_cents,cost_before_cents)
                          SELECT id,?,?,?,?,'count',?,cost_cents,cost_cents FROM products WHERE id=?""",
                          (delta,"Contagem física: "+reason,user["id"],int(time.time()),date.today().isoformat(),pid))
            _audit(c,user["id"],"stock_count","stock_move",cur.lastrowid,
                   {"product_id":pid,"before":old["balance"],"counted":counted,"reason":reason})
            return {"id":cur.lastrowid,"balance":counted,"delta":delta}
        if action == "move":
            return _stock_move(c, user, data, finance_request)
        if action == "reverse_move":
            mid=_whole(data.get("move_id",0),"move_id"); reason=_reason(data)
            move=c.execute("SELECT * FROM stock_moves WHERE id=?",(mid,)).fetchone()
            if not move: raise ValueError("Movimento não encontrado.")
            if move["reverses_id"] is not None: raise ValueError("Um estorno não pode ser estornado. Registre um novo movimento.")
            if c.execute("SELECT 1 FROM stock_moves WHERE reverses_id=?",(mid,)).fetchone():
                raise ValueError("Este movimento já foi estornado.")
            p=c.execute("SELECT enabled,balance,unit FROM products WHERE id=?",(move["product_id"],)).fetchone()
            if not p["enabled"]: raise ValueError("Reative o produto antes de estornar.")
            delta=-move["delta"]
            if p["balance"]+delta < 0:
                raise ValueError(f"Não dá para estornar: há só {p['balance']} {p['unit']} em estoque, parte dessa quantidade já saiu.")
            invoice=fiscal.locked_move(c,mid)
            if invoice:
                raise ValueError(f"Exclua o rascunho de nota {invoice['id']} antes de estornar." if invoice["status"]=="draft"
                                 else f"Há nota registrada para esta venda (nº interno {invoice['id']}): registre o cancelamento antes.")
            linked=c.execute("SELECT id,settled_cents FROM finance_entries WHERE stock_move_id=? AND status<>'cancelled'",(mid,)).fetchall()
            if any(entry["settled_cents"] for entry in linked):
                raise ValueError("Há baixa no lançamento ligado a este movimento. Estorne a baixa no financeiro antes.")
            if linked and not finance_admin:
                raise ValueError("Este movimento tem lançamento no financeiro: só um administrador do financeiro pode estornar.")
            for entry in linked:
                c.execute("UPDATE finance_entries SET status='cancelled' WHERE id=?",(entry["id"],))
                _audit(c,user["id"],"finance_cancelled","finance_entry",entry["id"],{"stock_move_reversed":mid})
            if move["kind"]=="purchase" and move["unit_value_cents"] is not None:
                cost=c.execute("SELECT cost_cents FROM products WHERE id=?",(move["product_id"],)).fetchone()[0]
                remaining=p["balance"]+delta
                value=(p["balance"]*cost+delta*move["unit_value_cents"]) if cost is not None else -1
                restored=(value*2+remaining)//(remaining*2) if remaining>0 and value>=0 else move["cost_before_cents"]
                c.execute("UPDATE products SET cost_cents=? WHERE id=?",(restored,move["product_id"]))
            c.execute("UPDATE products SET balance=balance+? WHERE id=?",(delta,move["product_id"]))
            cur=c.execute("""INSERT INTO stock_moves(product_id,delta,reason,actor,created,reverses_id,kind,occurred_on,unit_cost_cents,party,document)
                          VALUES(?,?,?,?,?,?,'reversal',?,?,?,?)""",
                          (move["product_id"],delta,f"Estorno do movimento {mid}: {reason}"[:240],user["id"],int(time.time()),mid,
                           date.today().isoformat(),move["unit_cost_cents"],move["party"],move["document"]))
            _audit(c,user["id"],"stock_reversal","stock_move",cur.lastrowid,{"reverses":mid,"delta":delta,"reason":reason})
            return {"id":cur.lastrowid,"balance":p["balance"]+delta,"delta":delta}
    raise ValueError("Ação de estoque desconhecida.")


def _cash(s):
    """Money that actually changed hands in one settlement."""
    return s["amount_cents"]+s["interest_cents"]+s["fine_cents"]-s["discount_cents"]


def _service_metrics(rows, recurrences, settlements):
    """[servicos 03/12] Receita recorrente mensal (MRR), clientes ativos, cancelamentos de 30 dias, receita por serviço e inadimplência por cliente."""
    today = date.today().isoformat(); factor = {"monthly": 1.0, "weekly": 52 / 12, "yearly": 1 / 12}
    live = [r for r in recurrences if r["kind"] == "receivable" and r["enabled"] and (not r["end_date"] or r["end_date"] >= today)]
    mrr = int(round(sum(r["amount_cents"] * factor.get(r["frequency"], 1.0) for r in live)))
    clients = {(r.get("client_jid") or r["party"] or "#" + str(r["id"])) for r in live}
    names = {}
    with db() as c:
        names = {x["id"]: x["name"] for x in c.execute("SELECT id,name FROM products")}
        since = int(time.time()) - 30 * 86400
        stops = [x["detail"] for x in c.execute("SELECT detail FROM audit WHERE action='recurrence_stopped' AND created>=?", (since,))]
        churn = len(stops); reasons = {}
        for raw in stops:
            try: why = (json.loads(raw).get("reason") or "").strip()
            except ValueError: why = ""
            reasons[why or "Sem motivo informado"] = reasons.get(why or "Sem motivo informado", 0) + 1
    by_item = {}
    for s in settlements:
        if s["reversed_at"] is None and s["kind"] == "receivable":
            e = next((r for r in rows if r["id"] == s["entry_id"]), None)
            if e and e.get("product_id"):
                by_item[e["product_id"]] = by_item.get(e["product_id"], 0) + s["cash_cents"]
    overdue = {}
    for r in rows:
        if r["status"] == "open" and r["kind"] == "receivable" and r["due_date"] < today:
            k = r["party"] or "(sem cliente)"
            o = overdue.setdefault(k, {"party": k, "cents": 0, "count": 0, "oldest": r["due_date"]})
            o["cents"] += r["amount_cents"] - r["settled_cents"]; o["count"] += 1; o["oldest"] = min(o["oldest"], r["due_date"])
    return {"mrr_cents": mrr, "recurring_clients": len(clients), "churn_30d": churn, "churn_reasons": sorted(({"reason": k, "count": v} for k, v in reasons.items()), key=lambda x: -x["count"]),
            "revenue_by_item": sorted([{"product_id": k, "name": names.get(k, "(removido)"), "received_cents": v} for k, v in by_item.items()], key=lambda x: -x["received_cents"])[:10],
            "overdue_by_client": sorted(overdue.values(), key=lambda x: -x["cents"])[:10]}


def finance(user, data):
    init(); action=data.get("action","summary")
    if str(action).startswith("fiscal_"):
        shared=types.SimpleNamespace(db=db,allowed=allowed,_whole=_whole,_audit=_audit,_iso_date=_iso_date,
                                     _optional_cents=_optional_cents,_reason=_reason,_detail_fields=_detail_fields)
        return fiscal.handle(shared,user,data)
    if action == "summary":
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        _generate_recurrences()
        with db() as c:
            accounts=_account_rows(c)
            transfers=[dict(r) for r in c.execute("""SELECT t.*,a.name from_name,b.name to_name,u.username actor_name FROM transfers t
                JOIN accounts a ON a.id=t.from_id JOIN accounts b ON b.id=t.to_id JOIN users u ON u.id=t.actor ORDER BY t.id DESC LIMIT 200""")]
            recurrences=[dict(r) for r in c.execute("SELECT * FROM recurrences ORDER BY enabled DESC,description")]
            rows=[dict(r) for r in c.execute("SELECT * FROM finance_entries ORDER BY due_date,id")]
            demo_rows=[dict(r) for r in c.execute("SELECT * FROM demo_finance_entries ORDER BY due_date,key")]
            settlements=[dict(r) for r in c.execute("""SELECT s.*,f.description,f.kind,u.username actor_name
                FROM finance_settlements s JOIN finance_entries f ON f.id=s.entry_id JOIN users u ON u.id=s.actor
                ORDER BY s.id DESC""")]
        for s in settlements: s["cash_cents"]=_cash(s)
        active=[s for s in settlements if s["reversed_at"] is None]
        today=time.strftime("%Y-%m-%d")
        week=date.fromordinal(date.today().toordinal()+7).isoformat()
        open_rows=[r for r in rows if r["status"]=="open"]
        def total(items, pred): return sum(r["amount_cents"]-r["settled_cents"] for r in items if pred(r))
        empty={"forecast_in_cents":0,"forecast_out_cents":0,"realized_in_cents":0,"realized_out_cents":0}
        keys=[_due_month(date.today().replace(day=1), i)[:7] for i in range(-3, 9)]
        months={key:{"month":key,**empty} for key in keys}
        # Anything outside the 12-month window is still totalled, so no open title disappears.
        before, after = dict(empty), dict(empty)
        def bucket(month): return months.get(month) or (before if month < keys[0] else after)
        for r in open_rows:
            bucket(r["due_date"][:7])["forecast_in_cents" if r["kind"]=="receivable" else "forecast_out_cents"] += r["amount_cents"]-r["settled_cents"]
        for s in active:
            if s["paid_on"]:
                bucket(s["paid_on"][:7])["realized_in_cents" if s["kind"]=="receivable" else "realized_out_cents"] += s["cash_cents"]
        demo_open=[r for r in demo_rows if r["status"]=="open"]
        demo_stats={
            "payable_open_cents":sum(r["amount_cents"] for r in demo_open if r["kind"]=="payable"),
            "receivable_open_cents":sum(r["amount_cents"] for r in demo_open if r["kind"]=="receivable"),
            "overdue_cents":sum(r["amount_cents"] for r in demo_open if r["due_date"]<today),
            "due_7_days_cents":sum(r["amount_cents"] for r in demo_open if today<=r["due_date"]<=week),
            "cash_realized_cents":sum(r["amount_cents"]*(1 if r["kind"]=="receivable" else -1) for r in demo_rows if r["status"]!="open"),
            "cash_forecast_cents":sum(r["amount_cents"]*(1 if r["kind"]=="receivable" else -1) for r in demo_open),
        }
        demo_months={key:{"month":key,**empty} for key in keys}
        for r in demo_rows:
            month=demo_months.get(r["due_date"][:7])
            if month:
                field=("forecast_in_cents" if r["kind"]=="receivable" else "forecast_out_cents") if r["status"]=="open" else ("realized_in_cents" if r["kind"]=="receivable" else "realized_out_cents")
                month[field]+=r["amount_cents"]
        split={}
        for kind in ("payable","receivable"):
            split[f"overdue_{kind}_cents"]=total(open_rows,lambda r:r["kind"]==kind and r["due_date"]<today)
            split[f"due_7_days_{kind}_cents"]=total(open_rows,lambda r:r["kind"]==kind and today<=r["due_date"]<=week)
        return {"service_metrics":_service_metrics(rows,recurrences,settlements),
                "entries":rows,"demo_entries":demo_rows,"demo_summary":demo_stats,"demo_monthly":list(demo_months.values()),
                "settlements":settlements,"monthly":list(months.values()),"flow_before":before,"flow_after":after,
                "accounts":accounts,"transfers":transfers,"recurrences":recurrences,
                "balance_cents":sum(a["balance_cents"] for a in accounts if a["enabled"]),
                "unassigned_settlements":sum(s["account_id"] is None for s in active),
                "categories":sorted({r["category"] for r in rows if r["category"]}, key=str.casefold),
                "example_count":sum(r["is_example"] for r in rows),**split,
                "payable_open_cents":total(open_rows,lambda r:r["kind"]=="payable"),
                "receivable_open_cents":total(open_rows,lambda r:r["kind"]=="receivable"),
                # Kept for existing API consumers; both add payable and receivable together.
                "overdue_cents":split["overdue_payable_cents"]+split["overdue_receivable_cents"],
                "due_7_days_cents":split["due_7_days_payable_cents"]+split["due_7_days_receivable_cents"],
                "cash_realized_cents":sum(s["cash_cents"]*(1 if s["kind"]=="receivable" else -1) for s in active),
                "cash_forecast_cents":sum((r["amount_cents"]-r["settled_cents"])*(1 if r["kind"]=="receivable" else -1) for r in open_rows)}
    if action == "client_charges":
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        _generate_recurrences()
        return _client_charges(data)
    if action == "report":
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        _generate_recurrences()
        return _report(data)
    if not allowed(user,"financeiro","write"): raise PermissionError("financeiro write")
    if action in ("cancel","reverse_settlement","purge_examples")+CASH_ADMIN:
        if not allowed(user,"financeiro","admin"): raise PermissionError("financeiro admin")
    if action == "purge_examples":
        if data.get("confirm") != "APAGAR": raise ValueError("Confirme a exclusão dos dados de exemplo.")
        return _purge_examples(user,"financeiro")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if action in CASH_ACTIONS:
            result=_cash_action(c,user,data,action)
        elif action == "entry":
            item=_catalog_ref(c,data)
            ids=_create_entries(c,user,str(data.get("kind","")),(str(data.get("description","")).strip() or (item["name"] if item else ""))[:240],str(data.get("party",""))[:160],
                                (str(data.get("category","")).strip() or (item["category"] if item else ""))[:80],_whole(data.get("amount_cents",0),"amount_cents"),
                                data.get("due_date"),_whole(data.get("installments",1),"installments"),product_id=item["id"] if item else None)
            return {"id":ids[0],"ids":ids}
        if action == "update":
            eid=_whole(data.get("entry_id",0),"entry_id")
            old=c.execute("SELECT * FROM finance_entries WHERE id=?",(eid,)).fetchone()
            if not old: raise ValueError("Lançamento não encontrado.")
            if old["status"]=="cancelled": raise ValueError("Lançamento cancelado não pode ser editado.")
            new={key:old[key] for key in ("kind","description","party","category","amount_cents","due_date")}
            for key, limit in (("description",240),("party",160),("category",80)):
                if key in data: new[key]=str(data[key]).strip()[:limit]
            if "kind" in data: new["kind"]=str(data["kind"])
            if "amount_cents" in data: new["amount_cents"]=_whole(data["amount_cents"],"amount_cents")
            if "due_date" in data: new["due_date"]=_iso_date(data["due_date"],"Informe um vencimento válido.")
            if new["kind"] not in ("payable","receivable"): raise ValueError("Escolha conta a pagar ou a receber.")
            if not new["description"] or new["amount_cents"]<=0: raise ValueError("Preencha a descrição e um valor maior que zero.")
            money_changed=any(new[key]!=old[key] for key in ("kind","amount_cents","due_date"))
            if old["status"]!="open" and money_changed:
                raise ValueError("Lançamento quitado: estorne a baixa para mudar tipo, valor ou vencimento.")
            if old["settled_cents"]:
                if new["kind"]!=old["kind"]: raise ValueError("Estorne as baixas antes de trocar o tipo.")
                if old["status"]=="open" and new["amount_cents"]<=old["settled_cents"]:
                    raise ValueError(f"O valor precisa ser maior que o já baixado ({_brl(old['settled_cents'])}).")
            columns=list(new)
            c.execute("UPDATE finance_entries SET "+",".join(k+"=?" for k in columns)+" WHERE id=?",[new[k] for k in columns]+[eid])
            _audit(c,user["id"],"finance_entry_updated","finance_entry",eid,{"before":dict(old),"after":new})
            return {"entry_id":eid}
        if action == "settle":
            return _settle(c,user,data)
        if action == "reverse_settlement":
            sid=_whole(data.get("settlement_id",0),"settlement_id"); reason=_reason(data)
            s=c.execute("SELECT * FROM finance_settlements WHERE id=?",(sid,)).fetchone()
            if not s: raise ValueError("Baixa não encontrada.")
            if s["reversed_at"] is not None: raise ValueError("Esta baixa já foi estornada.")
            eid=s["entry_id"]
            c.execute("UPDATE finance_settlements SET reversed_at=?,reversed_by=?,reversal_reason=? WHERE id=?",(int(time.time()),user["id"],reason,sid))
            previous=c.execute("SELECT MAX(paid_on) FROM finance_settlements WHERE entry_id=? AND reversed_at IS NULL",(eid,)).fetchone()[0]
            c.execute("UPDATE finance_entries SET settled_cents=settled_cents-?,status='open',settled_at=? WHERE id=?",(s["amount_cents"],previous,eid))
            _audit(c,user["id"],"finance_settlement_reversed","finance_entry",eid,{"settlement_id":sid,"amount_cents":s["amount_cents"],"reason":reason})
            return {"entry_id":eid,"settlement_id":sid,"status":"open"}
        if action == "cancel":
            eid=_whole(data.get("entry_id",0),"entry_id")
            changed=c.execute("UPDATE finance_entries SET status='cancelled' WHERE id=? AND status='open' AND settled_cents=0",(eid,)).rowcount
            if not changed: raise ValueError("Só dá para cancelar um lançamento em aberto e sem baixa. Estorne as baixas antes.")
            _audit(c,user["id"],"finance_cancelled","finance_entry",eid,{})
            return {"id":eid,"status":"cancelled"}
    if action in CASH_ACTIONS:
        if action == "recurrence": _generate_recurrences()
        return result
    raise ValueError("Ação financeira desconhecida.")


# ---------------------------------------------------------------- catálogo único (Gestão <-> CRM)
# [servicos 03/12] O catálogo de verdade é o desta Gestão (tabela products, campo kind = Produto ou Serviço).
# O CRM mostra um espelho (tabela produtos do crm.db, ligado por products.crm_id) para montar propostas.
# Salvar de um lado copia nome, descrição, preço, tipo, unidade e recorrência para o outro. Nada é apagado: arquivar vira "desativado".
CRM_DB = os.environ.get("CRM_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "crm.db"))
_sync_lock = threading.Lock()
_sync_last = [0.0]


def _crm_conn():
    if not os.path.exists(CRM_DB): return None
    k = sqlite3.connect(CRM_DB, timeout=10); k.row_factory = sqlite3.Row
    cols = {r[1] for r in k.execute("PRAGMA table_info(produtos)")}
    if not {"tipo_item", "unidade", "recorrente"} <= cols: k.close(); return None
    return k


def _now_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _crm_write(k, crm_id, p):
    now = _now_iso(); vals = (p["name"][:200], p["description"] or "", p["price_cents"] or 0, p["kind"], p["billing_unit"] or "",
                              "1" if p["recurring"] else "", int(not p["enabled"]))
    if k.execute("SELECT 1 FROM produtos WHERE id=?", (crm_id,)).fetchone():
        k.execute("UPDATE produtos SET nome=?,descricao=?,valor_centavos=?,tipo_item=?,unidade=?,recorrente=?,arquivado=?,atualizado=? WHERE id=?", vals + (now, crm_id))
    else:
        k.execute("INSERT INTO produtos(id,criado,nome,descricao,valor_centavos,tipo_item,unidade,recorrente,arquivado,atualizado) VALUES(?,?,?,?,?,?,?,?,?,?)", (crm_id, now) + vals + (now,))
        k.execute("INSERT INTO historico(entidade,registro_id,evento,em) VALUES('produtos',?,?,?)", (crm_id, "Criado pelo catálogo da Gestão: " + p["name"], now))


def push_to_crm(pids):
    """Copia itens da Gestão para o catálogo do CRM (pids=None: todos)."""
    init(); k = _crm_conn()
    if not k: return
    try:
        with db() as c, k:
            q = "SELECT * FROM products" + ("" if pids is None else " WHERE id IN (%s)" % ",".join("?" * len(pids)))
            for p in c.execute(q, [] if pids is None else [int(x) for x in pids]).fetchall():
                crm_id = p["crm_id"] or "g" + secrets.token_hex(8)
                _crm_write(k, crm_id, p)
                if not p["crm_id"]: c.execute("UPDATE products SET crm_id=? WHERE id=?", (crm_id, p["id"]))
    finally:
        k.close()


def sync_from_crm(crm_id=None):
    """Traz itens do CRM para a Gestão: cria o que não existe e, se crm_id for dado, atualiza o item ligado a ele."""
    init(); k = _crm_conn()
    if not k: return
    actor = panel_owner()["id"]
    try:
        with db() as c, k:
            c.execute("BEGIN IMMEDIATE")
            rows = k.execute("SELECT * FROM produtos" + (" WHERE id=?" if crm_id else ""), (crm_id,) if crm_id else ()).fetchall()
            for r in rows:
                kind = r["tipo_item"] if r["tipo_item"] in ITEM_KINDS else "product"
                unit = r["unidade"] if r["unidade"] in BILLING_UNITS else "month"
                data = {"name": r["nome"], "description": r["descricao"] or "", "price_cents": r["valor_centavos"] or 0, "kind": kind,
                        "billing_unit": unit, "recurring": 1 if r["recorrente"] in ("1", "sim", "true") else 0,
                        "unit": "un", "warehouse": "Depósito principal"}
                p = c.execute("SELECT * FROM products WHERE crm_id=?", (r["id"],)).fetchone()
                if not p and not crm_id:   # primeira vez: ligar por nome a item igual que ainda não tem ligação (evita duplicar)
                    p = c.execute("SELECT * FROM products WHERE crm_id='' AND lower(name)=lower(?) ORDER BY id LIMIT 1", (r["nome"].strip(),)).fetchone()
                    if p: c.execute("UPDATE products SET crm_id=? WHERE id=?", (r["id"], p["id"])); continue
                if p:
                    if not crm_id: continue          # reconciliação geral só cria; quem sobrescreve é o salvar de um dos lados
                    hist = c.execute("SELECT 1 FROM stock_moves WHERE product_id=?", (p["id"],)).fetchone()
                    if hist or p["balance"]: data["kind"] = p["kind"]; data["billing_unit"] = p["billing_unit"]
                    if data["kind"] == "product": data.update(unit=p["unit"], warehouse=p["warehouse"], minimum=p["minimum"], reorder_qty=p["reorder_qty"], cost_cents=p["cost_cents"])
                    else: data["cost_cents"] = p["cost_cents"]
                    try: fields = _all_fields({**data, "category": p["category"], "supplier": p["supplier"], "barcode": p["barcode"], "brand": p["brand"], "ncm": p["ncm"]}, p)
                    except ValueError: continue
                    c.execute("UPDATE products SET " + ",".join(k_ + "=?" for k_ in PRODUCT_COLUMNS) + " WHERE id=?", [fields[x] for x in PRODUCT_COLUMNS] + [p["id"]])
                    want = int(not r["arquivado"])
                    if want != p["enabled"] and (want or not p["balance"]): c.execute("UPDATE products SET enabled=? WHERE id=?", (want, p["id"]))
                elif not r["arquivado"]:
                    try: fields = _all_fields(data)
                    except ValueError: continue
                    sku = _next_sku(c, "S" if kind == "service" else "P")
                    cur = c.execute("INSERT INTO products(sku," + ",".join(PRODUCT_COLUMNS) + ",crm_id) VALUES(?" + ",?" * (len(PRODUCT_COLUMNS) + 1) + ")",
                                    [sku] + [fields[x] for x in PRODUCT_COLUMNS] + [r["id"]])
                    _audit(c, actor, "product_created", "product", cur.lastrowid, {"sku": sku, "name": fields["name"], "origem": "crm"})
    finally:
        k.close()


def sync_catalog():
    """Reconciliação leve (no máximo a cada 30 s): cria no CRM o que só existe aqui e aqui o que só existe no CRM."""
    now = time.time()
    if now - _sync_last[0] < 30 or not _sync_lock.acquire(False): return
    try:
        _sync_last[0] = now
        init(); sync_from_crm(None)
        with db() as c: pend = [r["id"] for r in c.execute("SELECT id FROM products WHERE crm_id=''")]
        if pend: push_to_crm(pend)
    finally:
        _sync_lock.release()


def ask(user, question):
    """Answer from authorized aggregates only; no LLM dependency or invented figures."""
    q=unicodedata.normalize("NFKD",str(question).strip().lower()).encode("ascii","ignore").decode()
    if not q or len(q)>1000: raise ValueError("Escreva uma pergunta de até 1000 caracteres.")
    brl=_brl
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
    if any(w in q for w in ("financeiro","caixa","pagar","receber","vencid","vencem","fluxo","parcela","saldo","banco")):
        if not allowed(user,"financeiro","read"): raise PermissionError("financeiro read")
        d=finance(user,{"action":"summary"})
        if "saldo" in q or "conta bancaria" in q or "banco" in q:
            ativas=[a for a in d["accounts"] if a["enabled"]]
            answer=("Saldo nas contas: "+"; ".join(f"{a['name']} {brl(a['balance_cents'])}" for a in ativas)+f". Total {brl(d['balance_cents'])}.") if ativas else "Nenhuma conta de caixa ou banco cadastrada."
        elif "7 dias" in q or "semana" in q:
            answer=f"Nos próximos 7 dias: a pagar {brl(d['due_7_days_payable_cents'])}; a receber {brl(d['due_7_days_receivable_cents'])}."
        elif "fluxo" in q or "mes" in q:
            month=date.today().isoformat()[:7]
            m=next((x for x in d["monthly"] if x["month"]==month),None)
            answer=(f"Em {month}: previsto a receber {brl(m['forecast_in_cents'])}, previsto a pagar {brl(m['forecast_out_cents'])}; recebido {brl(m['realized_in_cents'])}, pago {brl(m['realized_out_cents'])}." if m else "Sem fluxo neste mês.")
        else:
            answer=f"A pagar: {brl(d['payable_open_cents'])}; a receber: {brl(d['receivable_open_cents'])}; vencido a pagar: {brl(d['overdue_payable_cents'])}; vencido a receber: {brl(d['overdue_receivable_cents'])}; líquido previsto dos títulos abertos: {brl(d['cash_forecast_cents'])}."
        return {"answer":answer,"source":"lançamentos e baixas registrados"}
    return {"answer":"Posso consultar estoque/produtos ou contas a pagar, receber e caixa. Faça uma pergunta dentro desses temas.","source":"sem consulta aos dados"}


def manage_users(user, data):
    """Manage accounts without allowing a module admin to take over a wider account."""
    init()
    if not isinstance(data, dict):
        raise ValueError("Pedido inválido.")
    action = data.get("action", "create" if "username" in data else "list")
    managed = {m for m in PERMS if allowed(user, m, "admin")}
    if not managed:
        raise PermissionError("module admin")

    def validate_grants(grants):
        if not isinstance(grants, dict) or not grants:
            raise ValueError("Escolha pelo menos um acesso.")
        for module, permissions in grants.items():
            if module not in PERMS:
                raise ValueError("Módulo inválido.")
            if module not in managed:
                raise PermissionError("cannot administer this module")
            if (not isinstance(permissions, list)
                    or any(not isinstance(p, str) for p in permissions)
                    or not set(permissions) <= PERMS[module]):
                raise ValueError("Permissão inválida.")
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
            raise ValueError("Informe o usuário e uma senha com pelo menos 12 caracteres.")
        salt = secrets.token_hex(16)
        with quota_plano.inclusao("usuarios_incluidos") as limite, db() as c:
            if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                raise ValueError("Já existe um usuário com esse nome.")
            quota_plano.conferir_usuarios(limite, os.path.join(os.path.dirname(__file__), "acessos.json"), DB)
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
        raise ValueError("Escolha o usuário.")

    if action == "set_grants":
        grants = validate_grants(data.get("grants"))
        with db() as c:
            if not c.execute("SELECT 1 FROM users WHERE id=? AND username!='__painel__'", (target,)).fetchone():
                raise ValueError("Usuário não encontrado.")
            for module, permissions in grants.items():
                c.execute("DELETE FROM grants WHERE user_id=? AND module=?", (target, module))
                c.executemany("INSERT INTO grants VALUES(?,?,?)",
                              [(target, module, permission) for permission in permissions])
            _audit(c, user["id"], "user_grants_changed", "user", target, {"grants": grants})
        return {"id": target, "updated_modules": sorted(grants)}

    if action == "reset_password":
        password = str(data.get("password", ""))
        if len(password) < 12:
            raise ValueError("A senha precisa ter pelo menos 12 caracteres.")
        salt = secrets.token_hex(16)
        with db() as c:
            if not c.execute("SELECT 1 FROM users WHERE id=? AND username!='__painel__'", (target,)).fetchone():
                raise ValueError("Usuário não encontrado.")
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

    raise ValueError("Ação de usuários desconhecida.")
