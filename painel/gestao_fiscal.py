"""Nota fiscal pronta para conectar: cadastros, rascunhos a partir de vendas, registro e guarda de XML/PDF.

Nada aqui assina nem transmite documento fiscal. A transmissao entra por um conector (classe Connector);
hoje o unico em uso e o "manual": a nota e emitida no emissor escolhido e registrada aqui.
Certificado digital, CSC, senhas e chaves de API nao sao guardados por este modulo.
Todas as acoes chegam por gestao.finance() com prefixo "fiscal_" e usam a permissao do Financeiro.
Nenhuma resposta usa a chave "id", para nao disparar o webhook financeiro.
"""
import base64
import binascii
import hashlib
import json
import re
import time
import disco_conta
from datetime import date

TYPES = {"nfe": "NF-e (produto)", "nfce": "NFC-e (consumidor)", "nfse": "NFS-e (serviço)"}
STATUS = {"draft": "Rascunho", "registered": "Emitida (registrada)", "cancelled": "Cancelada"}
UFS = ("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO").split()
ADDRESS = (("street", 160), ("number", 20), ("complement", 80), ("district", 80), ("city", 80),
           ("city_code", 7), ("uf", 2), ("zip", 9))
COMPANY = (("legal_name", 160), ("trade_name", 120), ("cnpj", 20), ("ie", 20), ("im", 20), ("regime", 20), ("cnae", 10),
           ("email", 120), ("phone", 30)) + ADDRESS + (("environment", 12), ("series_nfe", 3), ("series_nfce", 3), ("series_nfse", 5))
CUSTOMER = (("name", 160), ("doc", 20), ("ie", 20), ("ie_indicator", 1), ("email", 120), ("phone", 30)) + ADDRESS
PRODUCT = (("cfop", 4), ("origin", 1), ("csosn", 4), ("cest", 7), ("ibs_cbs_cst", 3), ("ibs_cbs_class", 6))
ADMIN_ACTIONS = ("fiscal_company", "fiscal_cancel")
FILE_LIMITS = {"xml": 500_000, "pdf": 700_000}


class Connector:
    """Contrato de um conector de emissao. Um conector novo implementa os tres metodos e entra em CONNECTORS.

    emit(company, document) -> {"number","series","access_key","protocol","xml": bytes,"pdf": bytes}
    query(company, document) -> {"status": "registered" | "cancelled" | "rejected", "detail": str}
    cancel(company, document, reason) -> {"protocol": str, "xml": bytes}
    A credencial (certificado A1, CSC, chave de API) e lida pelo proprio conector, de arquivo ou
    variavel de ambiente no servidor, nunca recebida pela tela da gestao.
    """

    def emit(self, company, document): raise ValueError("Conector ainda não instalado.")
    def query(self, company, document): raise ValueError("Conector ainda não instalado.")
    def cancel(self, company, document, reason): raise ValueError("Conector ainda não instalado.")


CONNECTORS = (
    {"key": "manual", "name": "Emitir fora e registrar aqui", "types": ["nfe", "nfce", "nfse"], "ready": True,
     "cost": "Sem mensalidade", "needs": "Emissor à sua escolha. Para NFS-e de MEI, o Emissor Nacional na web aceita acesso sem certificado."},
    {"key": "emissor_nacional", "name": "NFS-e pela API do Emissor Nacional", "types": ["nfse"], "ready": False,
     "cost": "Sem mensalidade", "needs": "Certificado digital ICP-Brasil do CNPJ (pago) e o conector programado e testado em produção restrita."},
    {"key": "sefaz_direto", "name": "NF-e e NFC-e direto na SEFAZ (biblioteca aberta)", "types": ["nfe", "nfce"], "ready": False,
     "cost": "Sem mensalidade", "needs": "Certificado A1 (pago), inscrição estadual, credenciamento na SEFAZ, CSC para NFC-e e o conector programado e homologado."},
    {"key": "api_paga", "name": "Serviço de emissão pago (opcional)", "types": ["nfe", "nfce", "nfse"], "ready": False,
     "cost": "Mensalidade ou por nota", "needs": "Contrato com o serviço, certificado A1 e o conector programado."},
)


def migrate(c):
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_company(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL, updated INTEGER NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_customers(id INTEGER PRIMARY KEY, data TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1)")
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_products(product_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_services(id INTEGER PRIMARY KEY, data TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1)")
    c.execute("""CREATE TABLE IF NOT EXISTS fiscal_documents(id INTEGER PRIMARY KEY, type TEXT NOT NULL CHECK(type IN ('nfe','nfce','nfse')),
        status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','registered','cancelled')), environment TEXT NOT NULL,
        customer TEXT NOT NULL DEFAULT '', customer_id INTEGER, items TEXT NOT NULL, total_cents INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '',
        number TEXT NOT NULL DEFAULT '', series TEXT NOT NULL DEFAULT '', access_key TEXT NOT NULL DEFAULT '', protocol TEXT NOT NULL DEFAULT '',
        issued_on TEXT NOT NULL DEFAULT '', cancel_reason TEXT NOT NULL DEFAULT '', actor INTEGER NOT NULL, created INTEGER NOT NULL)""")
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_document_moves(document_id INTEGER NOT NULL, move_id INTEGER NOT NULL, PRIMARY KEY(document_id,move_id))")
    c.execute("""CREATE TABLE IF NOT EXISTS fiscal_files(id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('xml','pdf')),
        name TEXT NOT NULL, data BLOB NOT NULL, sha256 TEXT NOT NULL, actor INTEGER NOT NULL, created INTEGER NOT NULL)""")
    c.execute("CREATE TABLE IF NOT EXISTS fiscal_events(id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', actor INTEGER NOT NULL, created INTEGER NOT NULL)")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_fiscal_key ON fiscal_documents(access_key) WHERE access_key<>'' AND status<>'cancelled'")


def locked_move(c, move_id):
    """Document that keeps a stock move from being reversed, or None."""
    return c.execute("""SELECT d.id,d.status FROM fiscal_document_moves m JOIN fiscal_documents d ON d.id=m.document_id
        WHERE m.move_id=? AND d.status<>'cancelled'""", (move_id,)).fetchone()


# ------------------------------------------------------------------ validacao
def _mod11(text, weights):
    rest = sum((ord(ch) - 48) * w for ch, w in zip(text, weights)) % 11
    return 0 if rest < 2 else 11 - rest


def valid_cnpj(value):
    """Numeric and alphanumeric CNPJ share the same check digit rule (ASCII code minus 48)."""
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", value) or len(set(value)) == 1: return False
    weights = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return _mod11(value[:12], weights[1:]) == int(value[12]) and _mod11(value[:13], weights) == int(value[13])


def valid_cpf(value):
    if not re.fullmatch(r"\d{11}", value) or len(set(value)) == 1: return False
    return all(_mod11(value[:n], range(n + 1, 1, -1)) == int(value[n]) for n in (9, 10))


def valid_key(value):
    """44-character NF-e/NFC-e access key with its check digit."""
    if not re.fullmatch(r"[0-9A-Z]{43}\d", value): return False
    weights = [2 + (i % 8) for i in range(43)]
    return _mod11(value[:43][::-1], weights) == int(value[43])


def _clean(data, fields):
    return {key: str(data.get(key, "") or "").strip()[:limit] for key, limit in fields}


def _digits(values, key, sizes, label):
    values[key] = re.sub(r"[.\-/\s]", "", values[key])
    if values[key] and not (values[key].isdigit() and len(values[key]) in sizes):
        raise ValueError(f"{label} inválido.")


def _address(values):
    _digits(values, "zip", (8,), "CEP"); _digits(values, "city_code", (7,), "Código IBGE do município (7 números)")
    values["uf"] = values["uf"].upper()
    if values["uf"] and values["uf"] not in UFS: raise ValueError("UF inválida.")


def _address_missing(values, who):
    names = {"street": "rua", "number": "número", "district": "bairro", "city": "município", "city_code": "código IBGE", "uf": "UF", "zip": "CEP"}
    return [f"{who}: {label}" for key, label in names.items() if not values.get(key)]


def pending(kind, company, customer, items, products, status="draft"):
    """What is still missing before this document could be issued."""
    if status != "draft": return []
    missing = [f"Empresa: {label}" for key, label in (("legal_name", "razão social"), ("cnpj", "CNPJ"), ("regime", "regime tributário"))
               if not company.get(key)]
    missing += _address_missing(company, "Empresa")
    if kind in ("nfe", "nfce") and not company.get("ie"): missing.append("Empresa: inscrição estadual")
    if kind in ("nfe", "nfse"):
        if not customer: missing.append("Cliente: escolha o destinatário")
        else:
            if not customer.get("doc"): missing.append("Cliente: CPF ou CNPJ")
            if kind == "nfe": missing += _address_missing(customer, "Cliente")
    for item in items:
        name = item["description"][:50]
        if item["value_cents"] <= 0: missing.append(f"{name}: valor unitário")
        if kind == "nfse":
            if not item.get("service_code"): missing.append(f"{name}: código de tributação nacional")
            continue
        fiscal = products.get(item.get("product_id"), {})
        current = {**item, **{k: v for k, v in fiscal.items() if v}}
        for key, label in (("ncm", "NCM"), ("unit", "unidade"), ("cfop", "CFOP"), ("origin", "origem")):
            if current.get(key) in (None, ""): missing.append(f"{name}: {label}")
        if company.get("regime") in ("simples", "mei") and not current.get("csosn"): missing.append(f"{name}: CSOSN")
    return missing


# ------------------------------------------------------------------ acoes
def _json_rows(c, table):
    return [{**json.loads(r["data"]), "key": r["id"], "enabled": r["enabled"]} for r in c.execute(f"SELECT * FROM {table}")]


def _company(c):
    row = c.execute("SELECT data FROM fiscal_company WHERE id=1").fetchone()
    return json.loads(row["data"]) if row else {}


def _products(c):
    ncm = {r["id"]: r["ncm"] for r in c.execute("SELECT id,ncm FROM products")}
    result = {pid: {"ncm": value} for pid, value in ncm.items()}
    for r in c.execute("SELECT * FROM fiscal_products"):
        result.setdefault(r["product_id"], {}).update(json.loads(r["data"]))
    return result


def _event(c, user, document_id, event, detail=""):
    c.execute("INSERT INTO fiscal_events(document_id,event,detail,actor,created) VALUES(?,?,?,?,?)",
              (document_id, event, detail[:300], user["id"], int(time.time())))


def _document(c, value, status=None):
    row = c.execute("SELECT * FROM fiscal_documents WHERE id=?", (value,)).fetchone()
    if not row: raise ValueError("Nota não encontrada.")
    if status and row["status"] != status: raise ValueError(f"Ação válida só para nota com situação: {STATUS[status]}.")
    return row


def _overview(c):
    company, products = _company(c), _products(c)
    customers = _json_rows(c, "fiscal_customers")
    by_key = {x["key"]: x for x in customers}
    files, events = {}, {}
    for r in c.execute("SELECT id,document_id,kind,name,length(data) size,sha256,created FROM fiscal_files ORDER BY id"):
        files.setdefault(r["document_id"], []).append(dict(r))
    for r in c.execute("SELECT e.*,u.username actor_name FROM fiscal_events e JOIN users u ON u.id=e.actor ORDER BY e.id"):
        events.setdefault(r["document_id"], []).append(dict(r))
    documents = []
    for r in c.execute("SELECT * FROM fiscal_documents ORDER BY id DESC LIMIT 300"):
        doc = dict(r); doc["items"] = json.loads(doc["items"])
        # A draft is checked against the current registrations; an issued one keeps its snapshot.
        customer = by_key.get(doc["customer_id"]) if doc["status"] == "draft" else None
        doc["pending"] = pending(doc["type"], company, customer, doc["items"], products, doc["status"])
        doc["files"] = files.get(doc["id"], []); doc["events"] = events.get(doc["id"], [])
        documents.append(doc)
    sales = [dict(r) for r in c.execute("""SELECT m.id move_id,m.occurred_on,m.party,m.document,-m.delta quantity,m.unit_value_cents,p.sku,p.name
        FROM stock_moves m JOIN products p ON p.id=m.product_id
        WHERE m.kind='sale' AND NOT EXISTS(SELECT 1 FROM stock_moves r WHERE r.reverses_id=m.id)
          AND NOT EXISTS(SELECT 1 FROM fiscal_document_moves l JOIN fiscal_documents d ON d.id=l.document_id WHERE l.move_id=m.id AND d.status<>'cancelled')
        ORDER BY m.id DESC LIMIT 100""")]
    catalog = [{"product_id": r["id"], "sku": r["sku"], "name": r["name"], "unit": r["unit"], **products.get(r["id"], {})}
               for r in c.execute("SELECT id,sku,name,unit FROM products WHERE enabled=1 AND kind='product' ORDER BY name")]
    return {"company": company, "customers": customers, "services": _json_rows(c, "fiscal_services"), "products": catalog,
            "documents": documents, "sales": sales, "connectors": list(CONNECTORS), "types": TYPES, "statuses": STATUS}


def handle(g, user, data):
    """g is the gestao module (database, permissions, audit and shared validators)."""
    action = data.get("action")
    level = "read" if action in ("fiscal_list", "fiscal_file_get") else "admin" if action in ADMIN_ACTIONS else "write"
    if not g.allowed(user, "financeiro", level): raise PermissionError("financeiro " + level)
    whole = lambda key: g._whole(data.get(key, 0), key)
    with g.db() as c:
        if action == "fiscal_list": return _overview(c)
        if action == "fiscal_file_get":
            row = c.execute("SELECT * FROM fiscal_files WHERE id=?", (whole("file_id"),)).fetchone()
            if not row: raise ValueError("Arquivo não encontrado.")
            return {"name": row["name"], "kind": row["kind"], "data": base64.b64encode(row["data"]).decode("ascii")}
        c.execute("BEGIN IMMEDIATE")
        if action == "fiscal_company":
            values = _clean(data, COMPANY); _address(values)
            values["cnpj"] = re.sub(r"[.\-/\s]", "", values["cnpj"]).upper()
            if values["cnpj"] and not valid_cnpj(values["cnpj"]): raise ValueError("CNPJ inválido.")
            if values["regime"] not in ("", "mei", "simples", "presumido", "real"): raise ValueError("Regime tributário inválido.")
            values["environment"] = values["environment"] or "homologacao"
            if values["environment"] not in ("homologacao", "producao"): raise ValueError("Ambiente inválido.")
            c.execute("INSERT INTO fiscal_company VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,updated=excluded.updated",
                      (json.dumps(values, ensure_ascii=False), int(time.time())))
            g._audit(c, user["id"], "fiscal_company", "fiscal", 1, {"cnpj_informed": bool(values["cnpj"])})
            return {"saved": True}
        if action == "fiscal_customer":
            values = _clean(data, CUSTOMER); _address(values)
            if not values["name"]: raise ValueError("Informe o nome do cliente.")
            values["doc"] = re.sub(r"[.\-/\s]", "", values["doc"]).upper()
            if values["doc"] and not (valid_cpf(values["doc"]) or valid_cnpj(values["doc"])): raise ValueError("CPF ou CNPJ inválido.")
            if values["ie_indicator"] not in ("", "1", "2", "9"): raise ValueError("Indicador de inscrição estadual inválido.")
            key = whole("key") if data.get("key") else 0
            if values["doc"] and any(x["doc"] == values["doc"] and x["key"] != key for x in _json_rows(c, "fiscal_customers")):
                raise ValueError("Já existe um cliente com esse CPF ou CNPJ.")
            return {"key": _save_row(c, g, user, "fiscal_customers", key, values)}
        if action == "fiscal_service":
            values = _clean(data, (("description", 300), ("service_code", 8), ("nbs", 12), ("municipal_code", 20), ("ibs_cbs_cst", 3), ("ibs_cbs_class", 6)))
            _digits(values, "service_code", (6,), "Código de tributação nacional (6 números)")
            _digits(values, "nbs", (9,), "Código NBS (9 números)")
            if not values["description"]: raise ValueError("Informe a descrição do serviço.")
            values["value_cents"] = g._optional_cents(data.get("value_cents"), "price_cents") or 0
            values["iss_basis_points"] = g._optional_cents(data.get("iss_basis_points"), "Alíquota do ISS") or 0
            if values["iss_basis_points"] > 10000: raise ValueError("Alíquota do ISS inválida.")
            return {"key": _save_row(c, g, user, "fiscal_services", whole("key") if data.get("key") else 0, values)}
        if action == "fiscal_product":
            pid = whole("product_id")
            if not c.execute("SELECT 1 FROM products WHERE id=?", (pid,)).fetchone(): raise ValueError("Produto não encontrado.")
            values = _clean(data, PRODUCT)
            for key, sizes, label in (("cfop", (4,), "CFOP (4 números)"), ("origin", (1,), "Origem"), ("csosn", (3,), "CSOSN (3 números)"),
                                      ("cest", (7,), "CEST (7 números)"), ("ibs_cbs_cst", (3,), "CST do IBS/CBS (3 números)"), ("ibs_cbs_class", (6,), "Classificação do IBS/CBS (6 números)")):
                _digits(values, key, sizes, label)
            if values["origin"] and values["origin"] not in "012345678": raise ValueError("Origem inválida.")
            if "ncm" in data:
                c.execute("UPDATE products SET ncm=? WHERE id=?", (g._detail_fields({"ncm": data["ncm"]})["ncm"], pid))
            c.execute("INSERT INTO fiscal_products VALUES(?,?) ON CONFLICT(product_id) DO UPDATE SET data=excluded.data", (pid, json.dumps(values)))
            g._audit(c, user["id"], "fiscal_product", "product", pid, values)
            return {"product_id": pid}
        if action == "fiscal_draft":
            return _draft(c, g, user, data)
        did = whole("document_id")
        if action == "fiscal_delete":
            _document(c, did, "draft")
            if c.execute("SELECT 1 FROM fiscal_files WHERE document_id=?", (did,)).fetchone():
                raise ValueError("Este rascunho tem arquivo anexado. Registre a nota em vez de excluir.")
            for table in ("fiscal_document_moves", "fiscal_events"):
                c.execute(f"DELETE FROM {table} WHERE document_id=?", (did,))
            c.execute("DELETE FROM fiscal_documents WHERE id=?", (did,))
            g._audit(c, user["id"], "fiscal_draft_deleted", "fiscal_document", did, {})
            return {"document_id": did, "deleted": True}
        if action == "fiscal_register":
            doc = _document(c, did, "draft")
            number = str(data.get("number", "")).strip()
            if not re.fullmatch(r"\d{1,15}", number): raise ValueError("Informe o número da nota (só números).")
            series = str(data.get("series", "")).strip()[:5]
            key = re.sub(r"[\s.\-]", "", str(data.get("access_key", ""))).upper()
            if doc["type"] in ("nfe", "nfce"):
                if not valid_key(key): raise ValueError("Chave de acesso inválida: são 44 caracteres e o dígito final precisa conferir.")
            elif key and not re.fullmatch(r"[0-9A-Z]{20,60}", key): raise ValueError("Chave de acesso inválida.")
            issued = g._iso_date(data.get("issued_on"), "Informe a data de emissão.")
            if issued > date.today().isoformat(): raise ValueError("A data de emissão não pode ser no futuro.")
            environment = str(data.get("environment") or doc["environment"])
            if environment not in ("homologacao", "producao"): raise ValueError("Ambiente inválido.")
            if key and c.execute("SELECT 1 FROM fiscal_documents WHERE access_key=? AND status<>'cancelled'", (key,)).fetchone():
                raise ValueError("Essa chave de acesso já está registrada.")
            customer = c.execute("SELECT data FROM fiscal_customers WHERE id=?", (doc["customer_id"],)).fetchone()
            c.execute("""UPDATE fiscal_documents SET status='registered',number=?,series=?,access_key=?,protocol=?,issued_on=?,environment=?,customer=? WHERE id=?""",
                      (number, series, key, str(data.get("protocol", "")).strip()[:40], issued, environment,
                       json.loads(customer["data"])["name"] if customer else doc["customer"], did))
            _event(c, user, did, "Emissão externa registrada", f"número {number}")
            g._audit(c, user["id"], "fiscal_registered", "fiscal_document", did, {"number": number, "series": series, "environment": environment})
            return {"document_id": did, "status": "registered"}
        if action == "fiscal_attach":
            _document(c, did)
            kind = str(data.get("kind", ""))
            if kind not in FILE_LIMITS: raise ValueError("Anexe um arquivo XML ou PDF.")
            try: raw = base64.b64decode(str(data.get("data", "")), validate=True)
            except (ValueError, binascii.Error): raise ValueError("Arquivo inválido.")
            if not raw or len(raw) > FILE_LIMITS[kind]:
                raise ValueError(f"O {kind.upper()} precisa ter até {FILE_LIMITS[kind]//1000} KB.")
            head = raw.lstrip(b"\xef\xbb\xbf \r\n\t")
            if kind == "pdf" and not raw.startswith(b"%PDF-"): raise ValueError("O arquivo não é um PDF.")
            if kind == "xml" and (not head.startswith(b"<") or b"<!DOCTYPE" in raw.upper()): raise ValueError("O arquivo não é um XML de nota.")
            name = re.sub(r"[^\w.\- ]", "_", str(data.get("name", "")).strip())[-100:] or f"nota-{did}.{kind}"
            digest = hashlib.sha256(raw).hexdigest()
            if c.execute("SELECT 1 FROM fiscal_files WHERE document_id=? AND sha256=?", (did, digest)).fetchone():
                raise ValueError("Esse arquivo já está anexado.")
            with disco_conta.reservar(len(raw)):
                fid = c.execute("INSERT INTO fiscal_files(document_id,kind,name,data,sha256,actor,created) VALUES(?,?,?,?,?,?,?)",
                                (did, kind, name, raw, digest, user["id"], int(time.time()))).lastrowid
            _event(c, user, did, "Arquivo anexado", name)
            g._audit(c, user["id"], "fiscal_file", "fiscal_document", did, {"kind": kind, "sha256": digest})
            return {"file_id": fid}
        if action == "fiscal_cancel":
            _document(c, did, "registered"); reason = g._reason(data)
            c.execute("UPDATE fiscal_documents SET status='cancelled',cancel_reason=? WHERE id=?", (reason, did))
            _event(c, user, did, "Cancelamento registrado", reason)
            g._audit(c, user["id"], "fiscal_cancelled", "fiscal_document", did, {"reason": reason})
            return {"document_id": did, "status": "cancelled"}
    raise ValueError("Ação fiscal desconhecida.")


def _save_row(c, g, user, table, key, values):
    text = json.dumps(values, ensure_ascii=False)
    if key:
        if not c.execute(f"UPDATE {table} SET data=? WHERE id=?", (text, key)).rowcount: raise ValueError("Cadastro não encontrado.")
    else:
        key = c.execute(f"INSERT INTO {table}(data) VALUES(?)", (text,)).lastrowid
    g._audit(c, user["id"], table + "_saved", table, key, {})
    return key


def _draft(c, g, user, data):
    kind = str(data.get("type", ""))
    if kind not in TYPES: raise ValueError("Escolha o tipo de nota.")
    customer, customer_id = "", None
    if data.get("customer_key"):
        customer_id = g._whole(data["customer_key"], "Cliente")
        row = c.execute("SELECT data FROM fiscal_customers WHERE id=?", (customer_id,)).fetchone()
        if not row: raise ValueError("Cliente não encontrado.")
        customer = json.loads(row["data"])["name"]
    items, moves = [], []
    if kind == "nfse":
        row = c.execute("SELECT data FROM fiscal_services WHERE id=?", (g._whole(data.get("service_key", 0), "Serviço"),)).fetchone()
        if not row: raise ValueError("Escolha o serviço.")
        service = json.loads(row["data"])
        quantity = g._whole(data.get("quantity", 1), "delta")
        value = g._whole(data.get("value_cents", service["value_cents"]), "unit_value_cents")
        if quantity <= 0 or value <= 0: raise ValueError("Informe quantidade e valor maiores que zero.")
        items.append({**service, "description": str(data.get("description") or service["description"])[:300], "quantity": quantity, "value_cents": value})
    else:
        moves = data.get("move_ids")
        if not isinstance(moves, list) or not 1 <= len(moves) <= 50: raise ValueError("Escolha de 1 a 50 vendas.")
        moves = sorted({g._whole(m, "move_id") for m in moves})
        fiscal = _products(c)
        for mid in moves:
            row = c.execute("""SELECT m.*,p.sku,p.name,p.unit FROM stock_moves m JOIN products p ON p.id=m.product_id
                WHERE m.id=? AND m.kind='sale' AND NOT EXISTS(SELECT 1 FROM stock_moves r WHERE r.reverses_id=m.id)""", (mid,)).fetchone()
            if not row: raise ValueError(f"A venda {mid} não existe ou foi estornada.")
            if locked_move(c, mid): raise ValueError(f"A venda {mid} já está em outra nota.")
            items.append({**fiscal.get(row["product_id"], {}), "product_id": row["product_id"], "sku": row["sku"], "description": row["name"],
                          "unit": row["unit"], "quantity": -row["delta"], "value_cents": row["unit_value_cents"] or 0, "move_id": mid})
    total = sum(i["quantity"] * i["value_cents"] for i in items)
    environment = _company(c).get("environment") or "homologacao"
    did = c.execute("""INSERT INTO fiscal_documents(type,environment,customer,customer_id,items,total_cents,note,actor,created) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (kind, environment, customer, customer_id, json.dumps(items, ensure_ascii=False), total,
                     str(data.get("note", "")).strip()[:500], user["id"], int(time.time()))).lastrowid
    c.executemany("INSERT INTO fiscal_document_moves VALUES(?,?)", [(did, m) for m in moves])
    _event(c, user, did, "Rascunho criado")
    g._audit(c, user["id"], "fiscal_draft", "fiscal_document", did, {"type": kind, "total_cents": total})
    return {"document_id": did, "total_cents": total}
