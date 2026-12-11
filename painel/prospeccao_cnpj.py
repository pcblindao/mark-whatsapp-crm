"""Consulta pontual de CNPJ com cache da conta e respostas minimizadas."""
import json
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from prospeccao_web import limpo

PROVEDORES = (
    ("Minha Receita", "https://minhareceita.org/", 1.2),
    ("BrasilAPI", "https://brasilapi.com.br/api/cnpj/v1/", 1.2),
    ("CNPJá Open", "https://open.cnpja.com/office/", 15),
)
VALIDADE = 30 * 24 * 3600
_lock = threading.Lock()
_proxima = {}
_aguardar = {}
_em_curso = set()
CPF_NO_NOME = re.compile(r"(?<!\d)(?:\d{11}|\d{3}\.\d{3}\.\d{3}-\d{2})\s*$")


class SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def digitos(valor):
    if not isinstance(valor, str) or len(valor) > 22:
        return ""
    chave = re.sub(r"[./\s-]", "", valor).upper()
    if not re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", chave) or chave == chave[0] * 14:
        return ""
    for pos in (12, 13):
        pesos = (list(range(6, 1, -1)) if pos == 13 else list(range(5, 1, -1))) + list(range(9, 1, -1))
        resto = sum((ord(c)-48)*p for c, p in zip(chave, pesos)) % 11
        if int(chave[pos]) != (11-resto if resto >= 2 else 0):
            return ""
    return chave


def nome_comercial(valor):
    valor = limpo(valor, 300)
    return "" if CPF_NO_NOME.search(valor) else valor


def email_comercial(valor):
    email = limpo(valor, 160).lower()
    if re.fullmatch(r"(contato|comercial|vendas|atendimento|info|sac|financeiro|recepcao|suporte|reservas|pedidos)"
                    r"(?:[._+-][a-z0-9]+)?@[^@\s]+\.[^@\s]+", email):
        return email
    return ""


def dados(db):
    db.execute("""CREATE TABLE IF NOT EXISTS prospeccao_cnpj_cache (
        cnpj TEXT PRIMARY KEY, dados TEXT NOT NULL, fonte TEXT NOT NULL, edicao_receita TEXT NOT NULL,
        consultado_em INTEGER NOT NULL, validade INTEGER NOT NULL, http_status INTEGER NOT NULL)""")


def _http(url):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "MarkCRM-Prospeccao/1.0"})
    with build_opener(SemRedirecionamento()).open(req, timeout=3) as r:
        if r.headers.get_content_type() != "application/json":
            return None
        corpo = r.read(512_001)
        return json.loads(corpo) if len(corpo) <= 512_000 else None


def _retry_after(headers):
    valor = (headers or {}).get("Retry-After", "")
    try:
        return max(0, int(valor))
    except ValueError:
        try:
            return max(0, parsedate_to_datetime(valor).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 60


def _consultar(provedor, url, intervalo, conferir, prazo):
    while True:
        conferir()
        with _lock:
            agora = time.monotonic()
            if _aguardar.get(provedor, 0) > agora:
                return 0, None
            espera = _proxima.get(provedor, 0) - agora
            if espera <= 0 and provedor not in _em_curso:
                _proxima[provedor] = agora + intervalo
                _em_curso.add(provedor)
                break
            espera = max(.1, espera)
        # Não faça fila longa no fallback público limitado a 5 consultas por minuto.
        if espera > 2 or agora + espera + 3 > prazo:
            return 0, None
        time.sleep(min(.2, espera))
    try:
        return 200, _http(url)
    except HTTPError as exc:
        if exc.code in (429, 503):
            with _lock:
                _aguardar[provedor] = time.monotonic() + max(intervalo, _retry_after(exc.headers))
        exc.close()
        return exc.code, None
    except (OSError, ValueError, RecursionError):
        return 0, None
    finally:
        with _lock:
            _em_curso.discard(provedor)


def _normalizar(bruto, chave, fonte):
    if not isinstance(bruto, dict):
        return None
    if fonte != "CNPJá Open":
        if digitos(bruto.get("cnpj")) != chave or bruto.get("situacao_cadastral") not in (1, 2, 3, 4, 8, "01", "02", "03", "04", "08"):
            return None
        ativa = str(bruto["situacao_cadastral"]).lstrip("0") == "2"
        logradouro = " ".join(filter(None, (limpo(bruto.get("descricao_tipo_de_logradouro"), 40), limpo(bruto.get("logradouro"), 150))))
        endereco = (logradouro, bruto.get("numero"), bruto.get("bairro"), str(bruto.get("cep") or ""))
        nome = nome_comercial(bruto.get("nome_fantasia")) or nome_comercial(bruto.get("razao_social"))
        f = dict(nome=nome, cidade=bruto.get("municipio"), uf=bruto.get("uf"),
                 cnae=str(bruto.get("cnae_fiscal") or ""), segmento=bruto.get("cnae_fiscal_descricao"),
                 telefone=bruto.get("ddd_telefone_1") or bruto.get("ddd_telefone_2"), email=bruto.get("email"),
                 abertura=bruto.get("data_inicio_atividade"), porte=bruto.get("codigo_porte"))
    else:
        status = bruto.get("status") or {}
        if digitos(bruto.get("taxId")) != chave or not isinstance(status, dict) or type(status.get("id")) is not int:
            return None
        ativa = status["id"] == 2
        end, empresa, cnae = (bruto.get(k) or {} for k in ("address", "company", "mainActivity"))
        if not all(isinstance(k, dict) for k in (end, empresa, cnae)):
            return None
        endereco = (end.get("street"), end.get("number"), end.get("district"), end.get("zip"))
        tels = [x for x in (bruto.get("phones") or []) if isinstance(x, dict)]
        emails = [x for x in (bruto.get("emails") or []) if isinstance(x, dict)]
        tamanho = empresa.get("size") or {}
        f = dict(nome=nome_comercial(bruto.get("alias")) or nome_comercial(empresa.get("name")), cidade=end.get("city"), uf=end.get("state"),
                 cnae=str(cnae.get("id") or ""), segmento=cnae.get("text"),
                 telefone="".join(str(tels[0].get(k) or "") for k in ("area","number")) if tels else "",
                 email=emails[0].get("address") if emails else "", abertura=bruto.get("founded"),
                 porte=tamanho.get("id") if isinstance(tamanho, dict) else None)
    f["endereco"] = ", ".join(p for x in endereco if (p := limpo(x, 150)))
    f["porte"] = {"1": "micro", "3": "pequena", "5": "demais"}.get(str(f["porte"]).lstrip("0"), "")
    f = {k: limpo(v, 300) for k, v in f.items()}
    if not re.fullmatch(r"[0-9]{7}", f["cnae"]):
        f["cnae"] = ""
    f["email"] = email_comercial(f["email"])
    try:
        f["abertura"] = datetime.fromisoformat(f["abertura"]).date().isoformat()
    except ValueError:
        f["abertura"] = ""
    return dict(f, ativo=ativa, cnpj=chave)


class Cadastros:
    def __init__(self, carteira, consultar=_consultar):
        self.carteira = carteira
        self.consultar = consultar
        self.edicao = None

    def validar(self, valor, conferir, prazo, consumir=lambda: True, edicao_local=""):
        chave = digitos(valor)
        if not chave:
            return None
        agora = int(time.time())
        with self.carteira.abrir() as db:
            r = db.execute("SELECT * FROM prospeccao_cnpj_cache WHERE cnpj=? AND validade>?", (chave, agora)).fetchone()
            if r:
                data_cache = r["edicao_receita"] or datetime.fromtimestamp(r["consultado_em"], timezone.utc).date().isoformat()
                if not edicao_local or edicao_local[:7] <= data_cache[:7]:
                    if r["http_status"] == 404:
                        return None
                    return self._ficha(json.loads(r["dados"]), r["fonte"], r["edicao_receita"], r["consultado_em"])
        codigos = []
        for fonte, base, intervalo in PROVEDORES:
            if time.monotonic() + 3 > prazo or not consumir():
                break
            status, bruto = self.consultar(fonte, base + chave, intervalo, conferir, prazo)
            codigos.append(status)
            if ficha := _normalizar(bruto, chave, fonte):
                conferir()
                edicao = limpo(bruto.get("edicao_receita"), 10)
                if not re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", edicao):
                    edicao = ""
                if fonte != "CNPJá Open":
                    if not edicao:
                        edicao = self._edicao_publicada(conferir, prazo, consumir)
                    self._guardar(chave, ficha, fonte, edicao, agora, VALIDADE, 200)
                else:
                    # Use estes dados apenas na comparação; a pesquisa guarda a confirmação, não a ficha deste serviço.
                    ficha["validacao_sem_ficha"] = True
                return self._ficha(ficha, fonte, edicao, agora)
        if len(codigos) == len(PROVEDORES) and all(c == 404 for c in codigos):
            self._guardar(chave, {}, "Consulta pública", "", agora, 7*24*3600, 404)
        return None

    def _edicao_publicada(self, conferir, prazo, consumir):
        if self.edicao is None:
            self.edicao = ""
            if time.monotonic() + 4.5 <= prazo and consumir():
                fonte, base, intervalo = PROVEDORES[0]
                _, bruto = self.consultar(fonte, base + "updated", intervalo, conferir, prazo)
                if isinstance(bruto, dict) and re.fullmatch(r"\d{4}-\d{2}", limpo(bruto.get("message"), 7)):
                    self.edicao = bruto["message"]
        return self.edicao

    def _guardar(self, chave, ficha, fonte, edicao, agora, ttl, status):
        with self.carteira.abrir() as db, db:
            db.execute("INSERT OR REPLACE INTO prospeccao_cnpj_cache VALUES (?,?,?,?,?,?,?)",
                       (chave, json.dumps(ficha, ensure_ascii=False), fonte, edicao, agora, agora+ttl, status))

    @staticmethod
    def _ficha(item, fonte, edicao, ts):
        return dict(item, cadastro_fonte=fonte, edicao=edicao,
                    cadastro_consultado=datetime.fromtimestamp(ts, timezone.utc).date().isoformat())
