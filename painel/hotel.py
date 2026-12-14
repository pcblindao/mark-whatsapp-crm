"""Módulo Hotel: quartos, tarifas, pré-reservas, sinal, Pix e cadastro de hóspedes.

O servidor calcula preço e disponibilidade. Cada escrita roda em `BEGIN IMMEDIATE`,
então um quarto nunca recebe duas ocupações na mesma noite.
"""
import base64
import binascii
import importlib
import importlib.util
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from cryptography.fernet import Fernet, InvalidToken
from PIL import Image
try:
    from . import modulos
except ImportError:
    import modulos

ROTA = "/api/hotel"
PAGINA = "/modulos/hotel"
FOTO = "/api/hotel/foto"
EXTRAS = ("hotel_canais", "hotel_estadia", "hotel_agente")
CABECALHO_REPASSE = "X-Hotel-Repasse"  # nível e autor que o central já conferiu (lido só pelo worker)
LIMITE_POST = 2_000_000
LIMITE_FOTO = 1_000_000
MAX_FOTOS = 12
MAX_NOITES = 90
TAMANHO_PAGINA = 30
DEFAULTS = {
    "ativo": True, "nome": "", "checkin": "14:00", "checkout": "12:00", "sinal_pct": 30,
    "prazo_min": 120, "crianca_gratis_ate": 5, "pix_chave": "", "pix_nome": "", "pix_cidade": "",
    "politica": "", "avaliacao_url": "", "ia_pre_reserva": False,
}
STATUS = ("pre_reserva", "confirmada", "hospedado", "finalizada", "cancelada", "expirada", "nao_compareceu")
OCUPA = ("confirmada", "hospedado")
TRANSICOES = {
    "pre_reserva": ("confirmada", "cancelada"),
    "confirmada": ("hospedado", "cancelada", "nao_compareceu"),
    "hospedado": ("finalizada",),
}
ENCERRADAS = ("cancelada", "expirada", "nao_compareceu")
ORIGENS = ("recepcao", "ia", "canal")
FORMAS = ("pix", "dinheiro", "cartao", "transferencia", "outro")
LIMPEZA = ("limpo", "sujo", "limpando", "manutencao")
DOC_TIPOS = ("", "rg", "cpf", "passaporte", "cnh", "outro")
FORMATOS_FOTO = {"jpeg": "jpg", "png": "png", "webp": "webp"}
MIME_FOTO = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
SCHEMA = """
CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY CHECK (id = 1), dados TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tipos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, descricao TEXT NOT NULL DEFAULT '',
    ocupacao_base INTEGER NOT NULL, capacidade INTEGER NOT NULL, aceita_pet INTEGER NOT NULL DEFAULT 0,
    diaria_cent INTEGER NOT NULL, adulto_extra_cent INTEGER NOT NULL DEFAULT 0,
    crianca_cent INTEGER NOT NULL DEFAULT 0, pet_cent INTEGER NOT NULL DEFAULT 0,
    comodidades TEXT NOT NULL DEFAULT '[]', ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS quartos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tipo_id INTEGER NOT NULL REFERENCES tipos(id),
    nome TEXT NOT NULL UNIQUE,
    limpeza TEXT NOT NULL DEFAULT 'limpo' CHECK (limpeza IN ('limpo', 'sujo', 'limpando', 'manutencao')),
    ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS fotos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tipo_id INTEGER NOT NULL REFERENCES tipos(id),
    arquivo TEXT NOT NULL, legenda TEXT NOT NULL DEFAULT '', ordem INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tarifas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, tipo_id INTEGER REFERENCES tipos(id),
    inicio TEXT NOT NULL, fim TEXT NOT NULL, dias TEXT NOT NULL DEFAULT '[]',
    diaria_cent INTEGER NOT NULL, min_noites INTEGER NOT NULL DEFAULT 1,
    prioridade INTEGER NOT NULL DEFAULT 0, ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS reservas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT NOT NULL UNIQUE,
    quarto_id INTEGER NOT NULL REFERENCES quartos(id), tipo_id INTEGER NOT NULL REFERENCES tipos(id),
    jid TEXT NOT NULL DEFAULT '', nome TEXT NOT NULL, telefone TEXT NOT NULL DEFAULT '',
    adultos INTEGER NOT NULL, criancas TEXT NOT NULL DEFAULT '[]', pets INTEGER NOT NULL DEFAULT 0,
    entrada TEXT NOT NULL, saida TEXT NOT NULL, status TEXT NOT NULL, origem TEXT NOT NULL,
    expira_em INTEGER, total_cent INTEGER NOT NULL, sinal_cent INTEGER NOT NULL,
    detalhe TEXT NOT NULL DEFAULT '{}', observacoes TEXT NOT NULL DEFAULT '',
    chave TEXT NOT NULL UNIQUE, criado INTEGER NOT NULL, alterado INTEGER NOT NULL,
    autor TEXT NOT NULL DEFAULT '', CHECK (saida > entrada));
CREATE INDEX IF NOT EXISTS reservas_quarto_datas ON reservas (quarto_id, entrada, saida);
CREATE TABLE IF NOT EXISTS bloqueios (
    id INTEGER PRIMARY KEY AUTOINCREMENT, quarto_id INTEGER NOT NULL REFERENCES quartos(id),
    inicio TEXT NOT NULL, fim TEXT NOT NULL, motivo TEXT NOT NULL DEFAULT '',
    canal_id INTEGER, uid TEXT NOT NULL DEFAULT '', CHECK (fim > inicio));
CREATE TABLE IF NOT EXISTS pagamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, reserva_id INTEGER NOT NULL REFERENCES reservas(id),
    valor_cent INTEGER NOT NULL CHECK (valor_cent > 0), forma TEXT NOT NULL, em INTEGER NOT NULL,
    autor TEXT NOT NULL DEFAULT '', estornado_em INTEGER, chave TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS hospedes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, reserva_id INTEGER NOT NULL REFERENCES reservas(id),
    nome TEXT NOT NULL, nascimento TEXT NOT NULL DEFAULT '', documento_tipo TEXT NOT NULL DEFAULT '',
    documento TEXT NOT NULL DEFAULT '', nacionalidade TEXT NOT NULL DEFAULT '',
    telefone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS pedidos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, reserva_id INTEGER REFERENCES reservas(id),
    quarto_id INTEGER REFERENCES quartos(id), tipo TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'aberto',
    responsavel TEXT NOT NULL DEFAULT '', criado INTEGER NOT NULL, alterado INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS canais (
    id INTEGER PRIMARY KEY AUTOINCREMENT, quarto_id INTEGER REFERENCES quartos(id),
    nome TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', token_saida TEXT NOT NULL DEFAULT '',
    ultima_ok INTEGER, ultimo_erro TEXT NOT NULL DEFAULT '', ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS historico (
    id INTEGER PRIMARY KEY AUTOINCREMENT, entidade TEXT NOT NULL, registro_id INTEGER NOT NULL,
    evento TEXT NOT NULL, autor TEXT NOT NULL DEFAULT '', em INTEGER NOT NULL);
"""
log = logging.getLogger("hotel")


class Problema(ValueError):
    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.status = status


# ---------- validação ----------

def _inteiro(valor, campo, minimo, maximo, padrao=None):
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if padrao is not None:
            return padrao
        raise Problema(f"Informe {campo.lower()}.")
    if isinstance(valor, str) and re.fullmatch(r"\s*-?\d+\s*", valor):
        valor = int(valor)
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise Problema(f"{campo}: use um número inteiro.")
    if not minimo <= valor <= maximo:
        raise Problema(f"{campo}: use um valor de {minimo} a {maximo}.")
    return valor


def _id(dados, campo, nome):
    return _inteiro(dados.get(campo), nome, 1, 10**9)


def _texto(valor, campo, maximo, obrigatorio=False):
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        raise Problema(f"{campo}: texto inválido.")
    texto = valor.strip()
    if len(texto) > maximo:
        raise Problema(f"{campo}: use até {maximo} caracteres.")
    if obrigatorio and not texto:
        raise Problema(f"Informe {campo.lower()}.")
    return texto


def _flag(valor):
    if isinstance(valor, str):
        return valor.strip().lower() in ("1", "true", "sim", "on")
    return bool(valor)


def _data(valor, campo):
    if isinstance(valor, date):
        return valor
    if not isinstance(valor, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor):
        raise Problema(f"{campo}: use a data no formato AAAA-MM-DD.")
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise Problema(f"{campo}: data inexistente.") from None


def _hora(valor, campo):
    texto = _texto(valor, campo, 5, True)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", texto):
        raise Problema(f"{campo}: use o formato HH:MM.")
    return texto


def _telefone(valor):
    if valor in (None, ""):
        return ""
    if not isinstance(valor, (str, int)) or isinstance(valor, bool):
        raise Problema("Telefone inválido.")
    digitos = re.sub(r"\D", "", str(valor))
    if not 8 <= len(digitos) <= 20:
        raise Problema("Telefone inválido.")
    return digitos


def _criancas(valor):
    if valor in (None, ""):
        return []
    if isinstance(valor, str):
        itens = [p for p in valor.split(",") if p.strip()]
    elif isinstance(valor, (list, tuple)):
        itens = list(valor)
    else:
        raise Problema("Idades das crianças inválidas.")
    if len(itens) > 10:
        raise Problema("No máximo 10 crianças por reserva.")
    return [_inteiro(i, "Idade da criança", 0, 17) for i in itens]


def _estadia(entrada, saida, adultos, criancas, pets):
    ent = _data(entrada, "Entrada")
    sai = _data(saida, "Saída")
    if sai <= ent:
        raise Problema("A saída precisa ser depois da entrada.")
    if (sai - ent).days > MAX_NOITES:
        raise Problema(f"A estadia pode ter no máximo {MAX_NOITES} noites.")
    return ent, sai, _inteiro(adultos, "Adultos", 1, 20, 2), _criancas(criancas), _inteiro(pets, "Pets", 0, 10, 0)


def _mascara(texto):
    if not texto:
        return ""
    return "*" * max(len(texto) - 2, 2) + texto[-2:]


# ---------- Pix (BR Code estático) ----------

def _crc16(texto):
    crc = 0xFFFF
    for byte in texto.encode("ascii"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def _tlv(identificador, valor):
    return f"{identificador}{len(valor):02d}{valor}"


def _ascii(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def _pix_codigo(chave, nome, cidade, valor_cent, txid):
    nome = _ascii(nome).upper()[:25] or "RECEBEDOR"
    cidade = _ascii(cidade).upper()[:15] or "BRASIL"
    conta = _tlv("00", "br.gov.bcb.pix") + _tlv("01", chave)
    base = (_tlv("00", "01") + _tlv("01", "11") + _tlv("26", conta) + _tlv("52", "0000")
            + _tlv("53", "986") + _tlv("54", f"{valor_cent // 100}.{valor_cent % 100:02d}")
            + _tlv("58", "BR") + _tlv("59", nome) + _tlv("60", cidade)
            + _tlv("62", _tlv("05", txid)) + "6304")
    return base + f"{_crc16(base):04X}"


def _pix_chave(valor):
    chave = _texto(valor, "Chave Pix", 77)
    if chave and (not chave.isascii() or any(c.isspace() for c in chave)):
        raise Problema("Chave Pix: use só letras, números e sinais, sem espaços.")
    return chave


def _link(valor):
    link = _texto(valor, "Link de avaliação", 300)
    if link and not link.startswith("https://"):
        raise Problema("O link de avaliação precisa começar com https://.")
    return link


class Hotel:
    def __init__(self, raiz, tz=None, agora=None):
        self.raiz = Path(raiz)
        self.arquivo = self.raiz / "hotel.db"
        self.fotos_dir = self.raiz / "hotel_fotos"
        self.chave_arquivo = self.raiz / "hotel_chave.key"
        self._tz = tz or timezone(timedelta(hours=-3))
        self._agora = agora or time.time
        self._migrado = False
        self._trava = threading.Lock()
        self._cifra_lock = threading.Lock()
        self._cifra_obj = None
        self._local = threading.local()
        self._ouvintes = []
        self.acoes_get = {}
        self.acoes_post = {}
        self._registrar_acoes()

    # ----- conexão e transação -----

    def _conectar(self):
        if not self._migrado:
            with self._trava:
                if not self._migrado:
                    self.raiz.mkdir(parents=True, exist_ok=True)
                    inicial = sqlite3.connect(self.arquivo, timeout=15, isolation_level=None)
                    try:
                        inicial.executescript(SCHEMA)
                    finally:
                        inicial.close()
                    self._migrado = True
        conn = sqlite3.connect(self.arquivo, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def db(self):
        conn = self._conectar()
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._local.eventos = []
            try:
                self._expirar(conn)
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                self._local.eventos = []
                raise
            pendentes = self._local.eventos
            self._local.eventos = []
        finally:
            conn.close()
        for evento, reserva in pendentes:
            self._disparar(evento, reserva)

    def ao_mudar(self, fn):
        self._ouvintes.append(fn)

    def _avisar(self, evento, reserva):
        fila = getattr(self._local, "eventos", None)
        if fila is not None:
            fila.append((evento, dict(reserva)))

    def _disparar(self, evento, reserva):
        for fn in list(self._ouvintes):
            try:
                fn(evento, reserva)
            except Exception as exc:
                log.warning("Ouvinte do hotel falhou no evento %s: %s", evento, type(exc).__name__)

    def _historico(self, conn, entidade, rid, evento, autor):
        conn.execute("insert into historico (entidade, registro_id, evento, autor, em) values (?,?,?,?,?)",
                     (entidade, rid, evento, autor or "", int(self._agora())))

    def _expirar(self, conn):
        agora = int(self._agora())
        ids = [r["id"] for r in conn.execute(
            "select id from reservas where status = 'pre_reserva' and expira_em <= ?", (agora,)).fetchall()]
        for rid in ids:
            conn.execute("update reservas set status = 'expirada', alterado = ? where id = ?", (agora, rid))
            self._historico(conn, "reserva", rid, "expirada", "sistema")
            self._avisar("expirada", self._ler(conn, rid))

    def _linha(self, conn, rid):
        row = conn.execute("select * from reservas where id = ?", (rid,)).fetchone()
        if row is None:
            raise Problema("Reserva não encontrada.", 404)
        return row

    def _ler(self, conn, rid):
        d = dict(self._linha(conn, rid))
        d.pop("chave", None)
        d["criancas"] = json.loads(d["criancas"])
        d["detalhe"] = json.loads(d["detalhe"])
        d["pago_cent"] = conn.execute(
            "select coalesce(sum(valor_cent), 0) from pagamentos where reserva_id = ? and estornado_em is null",
            (rid,)).fetchone()[0]
        return d

    def _cfg(self, conn):
        row = conn.execute("select dados from config where id = 1").fetchone()
        cfg = dict(DEFAULTS)
        if row:
            cfg.update(json.loads(row["dados"]))
        return cfg

    def config(self):
        if not self.arquivo.exists():
            cfg = dict(DEFAULTS)
        else:
            with self.db() as conn:
                cfg = self._cfg(conn)
        # Ligar e desligar o Hotel é só em /api/modulos; o campo ativo do banco não manda mais.
        cfg["ativo"] = modulos.ativo(self.raiz, "hotel")
        return cfg

    def ativo(self):
        return bool(self.config()["ativo"])

    def _hoje(self):
        return datetime.fromtimestamp(self._agora(), self._tz).date()

    def _codigo(self, conn):
        for _ in range(100):
            codigo = "".join(secrets.choice(ALFABETO) for _ in range(6))
            if not conn.execute("select 1 from reservas where codigo = ?", (codigo,)).fetchone():
                return codigo
        raise Problema("Não foi possível gerar o código da reserva. Tente novamente.", 503)

    # ----- preço e disponibilidade -----

    @staticmethod
    def _tarifa(tarifas, dia, tipo_id):
        cands = []
        for t in tarifas:
            if not date.fromisoformat(t["inicio"]) <= dia <= date.fromisoformat(t["fim"]):
                continue
            dias = json.loads(t["dias"])
            if dias and dia.weekday() not in dias:
                continue
            if t["tipo_id"] not in (None, tipo_id):
                continue
            cands.append(t)
        if not cands:
            return None
        return min(cands, key=lambda t: (
            -t["prioridade"],
            0 if t["tipo_id"] == tipo_id else 1,
            (date.fromisoformat(t["fim"]) - date.fromisoformat(t["inicio"])).days,
            -t["id"],
        ))

    def _precos(self, conn, tipo, ent, sai, adultos, criancas, pets, cfg):
        ultima = (sai - timedelta(days=1)).isoformat()
        tarifas = conn.execute(
            "select * from tarifas where ativo = 1 and inicio <= ? and fim >= ? order by id",
            (ultima, ent.isoformat())).fetchall()
        pagas = sum(1 for idade in criancas if idade > cfg["crianca_gratis_ate"])
        adicional = (max(0, adultos - tipo["ocupacao_base"]) * tipo["adulto_extra_cent"]
                     + pagas * tipo["crianca_cent"] + pets * tipo["pet_cent"])
        noites, minimo = [], 1
        for i in range((sai - ent).days):
            dia = ent + timedelta(days=i)
            t = self._tarifa(tarifas, dia, tipo["id"])
            base = t["diaria_cent"] if t else tipo["diaria_cent"]
            if t:
                minimo = max(minimo, t["min_noites"])
            noites.append({"data": dia.isoformat(), "cent": base + adicional,
                           "tarifa": t["nome"] if t else "Tabela do tipo", "adicional_cent": adicional})
        return noites, minimo

    def _livres(self, conn, tipo_id, ent, sai, ignorar=None):
        agora = int(self._agora())
        filtro, args = "", []
        if tipo_id is not None:
            filtro = " and q.tipo_id = ?"
            args.append(tipo_id)
        # Quarto em manutenção não recebe reserva nova (cotação, seleção direta e gravação).
        # Reservas que já existem nele não são mexidas: só ficam de fora as novas.
        sql = f"""select q.id from quartos q where q.ativo = 1 and q.limpeza <> 'manutencao'{filtro}
            and not exists (select 1 from reservas r where r.quarto_id = q.id and r.id <> ?
                and r.entrada < ? and ? < r.saida
                and (r.status in ('confirmada', 'hospedado')
                     or (r.status = 'pre_reserva' and r.expira_em > ?)))
            and not exists (select 1 from bloqueios b where b.quarto_id = q.id
                and b.inicio < ? and ? < b.fim)
            order by q.id"""
        params = args + [ignorar or -1, sai.isoformat(), ent.isoformat(), agora, sai.isoformat(), ent.isoformat()]
        return [r["id"] for r in conn.execute(sql, params).fetchall()]

    def _opcao(self, conn, tipo, ent, sai, adultos, criancas, pets, cfg, ignorar=None, quarto_id=None):
        pessoas = adultos + len(criancas)
        if pessoas > tipo["capacidade"]:
            raise Problema(f"{tipo['nome']}: capacidade máxima é {tipo['capacidade']} pessoas.")
        if pets and not tipo["aceita_pet"]:
            raise Problema(f"{tipo['nome']} não aceita pet.")
        livres = self._livres(conn, tipo["id"], ent, sai, ignorar)
        if not livres:
            raise Problema("Sem quarto livre nestas datas.", 409)
        if quarto_id is not None and quarto_id not in livres:
            raise Problema("Este quarto não está livre nestas datas.", 409)
        noites, minimo = self._precos(conn, tipo, ent, sai, adultos, criancas, pets, cfg)
        if len(noites) < minimo:
            raise Problema(f"Estas datas exigem no mínimo {minimo} noites.")
        total = sum(n["cent"] for n in noites)
        return {
            "tipo_id": tipo["id"], "nome": tipo["nome"], "descricao": tipo["descricao"],
            "livres": len(livres), "noites": len(noites), "total_cent": total,
            "sinal_cent": -(-total * cfg["sinal_pct"] // 100), "noites_detalhe": noites,
            "quarto_id": quarto_id if quarto_id is not None else livres[0],
        }

    def _cotar(self, conn, ent, sai, adultos, criancas, pets):
        cfg = self._cfg(conn)
        opcoes, motivos = [], []
        for tipo in conn.execute("select * from tipos where ativo = 1 order by id").fetchall():
            try:
                opcoes.append(self._opcao(conn, tipo, ent, sai, adultos, criancas, pets, cfg))
            except Problema as exc:
                motivos.append({"tipo_id": tipo["id"], "nome": tipo["nome"], "motivo": str(exc)})
        return {"opcoes": opcoes, "motivos": motivos}

    def cotar(self, entrada, saida, adultos=2, criancas=(), pets=0):
        ent, sai, adultos, criancas, pets = _estadia(entrada, saida, adultos, criancas, pets)
        with self.db() as conn:
            return self._cotar(conn, ent, sai, adultos, criancas, pets)

    # ----- reservas -----

    def pre_reservar(self, dados, autor, origem, chave=None):
        if origem not in ORIGENS:
            raise Problema("Origem inválida.")
        nome = _texto(dados.get("nome"), "Nome", 120, True)
        telefone = _telefone(dados.get("telefone"))
        jid = _texto(dados.get("jid"), "Contato", 120)
        observacoes = _texto(dados.get("observacoes"), "Observações", 500)
        chave = _texto(chave, "Chave", 120) or secrets.token_hex(16)
        ent, sai, adultos, criancas, pets = _estadia(
            dados.get("entrada"), dados.get("saida"), dados.get("adultos"), dados.get("criancas"), dados.get("pets"))
        if ent < self._hoje():
            raise Problema("A entrada não pode ser no passado.")
        quarto_pedido = None if dados.get("quarto_id") in (None, "") else _id(dados, "quarto_id", "Quarto")
        tipo_pedido = None if dados.get("tipo_id") in (None, "") else _id(dados, "tipo_id", "Tipo de quarto")
        with self.db() as conn:
            ja = conn.execute("select id from reservas where chave = ?", (chave,)).fetchone()
            if ja:
                return self._ler(conn, ja["id"])
            if quarto_pedido is not None:
                quarto = conn.execute("select * from quartos where id = ? and ativo = 1", (quarto_pedido,)).fetchone()
                if quarto is None:
                    raise Problema("Quarto não encontrado.", 404)
                if tipo_pedido is not None and tipo_pedido != quarto["tipo_id"]:
                    raise Problema("O quarto escolhido não é deste tipo.", 409)
                tipo_id = quarto["tipo_id"]
            else:
                tipo_id = tipo_pedido
                if tipo_id is None:
                    raise Problema("Escolha o tipo de quarto.")
            tipo = conn.execute("select * from tipos where id = ? and ativo = 1", (tipo_id,)).fetchone()
            if tipo is None:
                raise Problema("Tipo de quarto não encontrado.", 404)
            cfg = self._cfg(conn)
            op = self._opcao(conn, tipo, ent, sai, adultos, criancas, pets, cfg, quarto_id=quarto_pedido)
            agora = int(self._agora())
            cur = conn.execute(
                """insert into reservas (codigo, quarto_id, tipo_id, jid, nome, telefone, adultos, criancas, pets,
                   entrada, saida, status, origem, expira_em, total_cent, sinal_cent, detalhe, observacoes,
                   chave, criado, alterado, autor)
                   values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (self._codigo(conn), op["quarto_id"], tipo["id"], jid, nome, telefone, adultos,
                 json.dumps(criancas), pets, ent.isoformat(), sai.isoformat(), "pre_reserva", origem,
                 agora + cfg["prazo_min"] * 60, op["total_cent"], op["sinal_cent"],
                 json.dumps({"noites": op["noites_detalhe"]}, ensure_ascii=False), observacoes,
                 chave, agora, agora, autor or ""))
            rid = cur.lastrowid
            self._historico(conn, "reserva", rid, "pre_reserva_criada", autor)
            reserva = self._ler(conn, rid)
            self._avisar("pre_reserva_criada", reserva)
        return reserva

    def mudar_status(self, rid, status, autor, motivo=""):
        if status not in STATUS:
            raise Problema("Status desconhecido.")
        motivo = _texto(motivo, "Motivo", 200)
        with self.db() as conn:
            atual = self._linha(conn, rid)
            if status not in TRANSICOES.get(atual["status"], ()):
                raise Problema(f"Não é possível mudar de {atual['status']} para {status}.", 409)
            agora = int(self._agora())
            conn.execute("update reservas set status = ?, alterado = ? where id = ?", (status, agora, rid))
            if status == "finalizada":
                conn.execute("update quartos set limpeza = 'sujo' where id = ? and limpeza <> 'manutencao'", (atual["quarto_id"],))
            evento = f"{atual['status']}->{status}" + (f": {motivo}" if motivo else "")
            self._historico(conn, "reserva", rid, evento, autor)
            reserva = self._ler(conn, rid)
            self._avisar(status, reserva)
        return reserva

    def reserva_editar(self, rid, dados, autor):
        with self.db() as conn:
            atual = self._ler(conn, rid)
            if atual["status"] not in ("pre_reserva", "confirmada", "hospedado"):
                raise Problema("Esta reserva não pode mais ser editada.", 409)
            campos = {}
            if "nome" in dados:
                campos["nome"] = _texto(dados.get("nome"), "Nome", 120, True)
            if "telefone" in dados:
                campos["telefone"] = _telefone(dados.get("telefone"))
            if "observacoes" in dados:
                campos["observacoes"] = _texto(dados.get("observacoes"), "Observações", 500)
            if {"entrada", "saida", "adultos", "criancas", "pets", "tipo_id", "quarto_id"} & set(dados):
                if atual["status"] == "hospedado":
                    raise Problema("Não é possível mudar as datas de quem já está hospedado.", 409)
                ent, sai, adultos, criancas, pets = _estadia(
                    dados.get("entrada", atual["entrada"]), dados.get("saida", atual["saida"]),
                    dados.get("adultos", atual["adultos"]), dados.get("criancas", atual["criancas"]),
                    dados.get("pets", atual["pets"]))
                if "entrada" in dados and ent < self._hoje():
                    raise Problema("A entrada não pode ser no passado.")
                tipo_id = _id(dados, "tipo_id", "Tipo de quarto") if "tipo_id" in dados else atual["tipo_id"]
                if "quarto_id" in dados:
                    quarto = None if dados.get("quarto_id") in (None, "") else _id(dados, "quarto_id", "Quarto")
                elif "tipo_id" in dados:
                    quarto = None
                else:
                    quarto = atual["quarto_id"]
                tipo = conn.execute("select * from tipos where id = ? and ativo = 1", (tipo_id,)).fetchone()
                if tipo is None:
                    raise Problema("Tipo de quarto não encontrado.", 404)
                op = self._opcao(conn, tipo, ent, sai, adultos, criancas, pets, self._cfg(conn),
                                 ignorar=rid, quarto_id=quarto)
                if op["total_cent"] < atual["pago_cent"]:
                    raise Problema("Os pagamentos já feitos passam do novo total.", 409)
                campos.update(entrada=ent.isoformat(), saida=sai.isoformat(), adultos=adultos,
                              criancas=json.dumps(criancas), pets=pets, tipo_id=tipo_id,
                              quarto_id=op["quarto_id"], total_cent=op["total_cent"],
                              sinal_cent=op["sinal_cent"],
                              detalhe=json.dumps({"noites": op["noites_detalhe"]}, ensure_ascii=False))
            if campos:
                sets = ", ".join(f"{k} = ?" for k in campos)
                conn.execute(f"update reservas set {sets}, alterado = ? where id = ?",
                             (*campos.values(), int(self._agora()), rid))
                self._historico(conn, "reserva", rid, "reserva_editada", autor)
                self._avisar("reserva_editada", self._ler(conn, rid))
            return self._ler(conn, rid)

    def registrar_pagamento(self, rid, valor_cent, forma, autor, chave=None):
        valor = _inteiro(valor_cent, "Valor", 1, 10**9)
        if forma not in FORMAS:
            raise Problema("Forma de pagamento inválida.")
        chave = _texto(chave, "Chave", 120) or secrets.token_hex(16)
        with self.db() as conn:
            ja = conn.execute("select reserva_id from pagamentos where chave = ?", (chave,)).fetchone()
            if ja:
                if ja["reserva_id"] != rid:
                    raise Problema("Esta chave já foi usada em outra reserva.", 409)
                return self._ler(conn, rid)
            atual = self._ler(conn, rid)
            if atual["status"] in ENCERRADAS:
                raise Problema("Reserva encerrada não recebe pagamento.", 409)
            if atual["pago_cent"] + valor > atual["total_cent"]:
                raise Problema("Pagamento maior que o saldo da reserva.", 409)
            conn.execute("insert into pagamentos (reserva_id, valor_cent, forma, em, autor, chave) values (?,?,?,?,?,?)",
                         (rid, valor, forma, int(self._agora()), autor or "", chave))
            self._historico(conn, "reserva", rid, f"pagamento {valor} centavos ({forma})", autor)
            reserva = self._ler(conn, rid)
            self._avisar("pagamento", reserva)
        return reserva

    def pagamento_estornar(self, pagamento_id, autor, motivo=""):
        motivo = _texto(motivo, "Motivo", 200)
        with self.db() as conn:
            pag = conn.execute("select * from pagamentos where id = ?", (pagamento_id,)).fetchone()
            if pag is None:
                raise Problema("Pagamento não encontrado.", 404)
            if pag["estornado_em"]:
                raise Problema("Este pagamento já foi estornado.", 409)
            conn.execute("update pagamentos set estornado_em = ? where id = ?", (int(self._agora()), pagamento_id))
            self._historico(conn, "reserva", pag["reserva_id"],
                            f"estorno do pagamento {pagamento_id}" + (f": {motivo}" if motivo else ""), autor)
            reserva = self._ler(conn, pag["reserva_id"])
            self._avisar("pagamento_estornado", reserva)
        return reserva

    def pix(self, rid):
        with self.db() as conn:
            cfg = self._cfg(conn)
            reserva = self._ler(conn, rid)
        if not cfg["pix_chave"]:
            raise Problema("Pix não configurado. Informe a chave em Configurações do hotel.", 409)
        if reserva["status"] in ENCERRADAS:
            raise Problema("Reserva encerrada.", 409)
        valor = reserva["sinal_cent"] - reserva["pago_cent"]
        if valor <= 0:
            raise Problema("O sinal desta reserva já está pago.", 409)
        codigo = _pix_codigo(cfg["pix_chave"], cfg["pix_nome"], cfg["pix_cidade"], valor, reserva["codigo"])
        return {"copia_cola": codigo, "valor_cent": valor, "recebedor": cfg["pix_nome"]}

    # ----- hóspedes e documentos -----

    def _fernet(self):
        with self._cifra_lock:
            if self._cifra_obj is None:
                self.raiz.mkdir(parents=True, exist_ok=True)
                if not self.chave_arquivo.exists():
                    temp = self.chave_arquivo.with_name(f"{self.chave_arquivo.name}.{secrets.token_hex(8)}.tmp")
                    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "wb") as arq:
                        arq.write(Fernet.generate_key())
                    try:
                        os.link(temp, self.chave_arquivo)
                    except FileExistsError:
                        pass
                    finally:
                        temp.unlink(missing_ok=True)
                self._cifra_obj = Fernet(self.chave_arquivo.read_bytes())
            return self._cifra_obj

    def _cifrar(self, texto):
        return self._fernet().encrypt(texto.encode("utf-8")).decode("ascii")

    def _decifrar(self, token):
        try:
            return self._fernet().decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeError, ValueError):
            return ""

    def _hospede_publico(self, row):
        d = dict(row)
        token = d.pop("documento") or ""
        d["tem_documento"] = bool(token)
        d["documento_mascarado"] = _mascara(self._decifrar(token)) if token else ""
        return d

    def hospede_salvar(self, rid, dados, autor):
        hid = None if dados.get("id") in (None, "") else _id(dados, "id", "Hóspede")
        nome = _texto(dados.get("nome"), "Nome", 120, True)
        nascimento = "" if dados.get("nascimento") in (None, "") else _data(dados.get("nascimento"), "Nascimento").isoformat()
        dtipo = _texto(dados.get("documento_tipo"), "Tipo de documento", 20)
        if dtipo not in DOC_TIPOS:
            raise Problema("Tipo de documento inválido.")
        nacionalidade = _texto(dados.get("nacionalidade"), "Nacionalidade", 60)
        telefone = _telefone(dados.get("telefone"))
        email = _texto(dados.get("email"), "E-mail", 120)
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise Problema("E-mail inválido.")
        trazer_documento = "documento" in dados
        documento = _texto(dados.get("documento"), "Documento", 40) if trazer_documento else ""
        cifrado = self._cifrar(documento) if documento else ""
        with self.db() as conn:
            self._linha(conn, rid)
            if hid is None:
                cur = conn.execute(
                    """insert into hospedes (reserva_id, nome, nascimento, documento_tipo, documento,
                       nacionalidade, telefone, email) values (?,?,?,?,?,?,?,?)""",
                    (rid, nome, nascimento, dtipo, cifrado, nacionalidade, telefone, email))
                hid = cur.lastrowid
            else:
                existente = conn.execute("select * from hospedes where id = ?", (hid,)).fetchone()
                if existente is None or existente["reserva_id"] != rid:
                    raise Problema("Hóspede não encontrado nesta reserva.", 404)
                campos = dict(nome=nome, nascimento=nascimento, documento_tipo=dtipo,
                              nacionalidade=nacionalidade, telefone=telefone, email=email)
                if trazer_documento:
                    campos["documento"] = cifrado
                sets = ", ".join(f"{k} = ?" for k in campos)
                conn.execute(f"update hospedes set {sets} where id = ?", (*campos.values(), hid))
            self._historico(conn, "reserva", rid, f"hospede_salvo {hid}", autor)
            row = conn.execute("select * from hospedes where id = ?", (hid,)).fetchone()
            return self._hospede_publico(row)

    def hospede_documento(self, hid, autor):
        with self.db() as conn:
            row = conn.execute("select * from hospedes where id = ?", (hid,)).fetchone()
            if row is None:
                raise Problema("Hóspede não encontrado.", 404)
            if not row["documento"]:
                raise Problema("Este hóspede não tem documento salvo.", 404)
            texto = self._decifrar(row["documento"])
            if not texto:
                raise Problema("Documento indisponível. Cadastre de novo.", 503)
            self._historico(conn, "reserva", row["reserva_id"], f"documento_visto {hid}", autor)
        return {"hospede_id": hid, "documento": texto}

    # ----- bloqueios e limpeza -----

    def bloquear(self, dados, autor):
        qid = _id(dados, "quarto_id", "Quarto")
        ini = _data(dados.get("inicio"), "Início")
        fim = _data(dados.get("fim"), "Fim")
        if fim <= ini:
            raise Problema("O fim do bloqueio precisa ser depois do início.")
        motivo = _texto(dados.get("motivo"), "Motivo", 200)
        with self.db() as conn:
            if conn.execute("select 1 from quartos where id = ?", (qid,)).fetchone() is None:
                raise Problema("Quarto não encontrado.", 404)
            conflito = conn.execute(
                """select id from reservas where quarto_id = ? and entrada < ? and ? < saida
                   and status in ('pre_reserva', 'confirmada', 'hospedado')""",
                (qid, fim.isoformat(), ini.isoformat())).fetchone()
            if conflito:
                raise Problema("Há reserva nesse período.", 409)
            cur = conn.execute("insert into bloqueios (quarto_id, inicio, fim, motivo) values (?,?,?,?)",
                               (qid, ini.isoformat(), fim.isoformat(), motivo))
            self._historico(conn, "quarto", qid, f"bloqueio {cur.lastrowid}", autor)
            row = conn.execute("select * from bloqueios where id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def desbloquear(self, bid, autor):
        with self.db() as conn:
            row = conn.execute("select * from bloqueios where id = ?", (bid,)).fetchone()
            if row is None:
                raise Problema("Bloqueio não encontrado.", 404)
            if row["canal_id"]:
                raise Problema("Bloqueio vindo de canal não pode ser removido aqui.", 409)
            conn.execute("delete from bloqueios where id = ?", (bid,))
            self._historico(conn, "quarto", row["quarto_id"], f"desbloqueio {bid}", autor)
        return {"bloqueio_id": bid}

    def limpeza(self, qid, valor, autor):
        if valor not in LIMPEZA:
            raise Problema("Estado de limpeza inválido.")
        with self.db() as conn:
            if conn.execute("select 1 from quartos where id = ?", (qid,)).fetchone() is None:
                raise Problema("Quarto não encontrado.", 404)
            conn.execute("update quartos set limpeza = ? where id = ?", (valor, qid))
            self._historico(conn, "quarto", qid, f"limpeza {valor}", autor)
            row = conn.execute("select * from quartos where id = ?", (qid,)).fetchone()
        return dict(row, ativo=bool(row["ativo"]))

    # ----- cadastro -----

    def tipo_salvar(self, dados, autor):
        tid = None if dados.get("id") in (None, "") else _id(dados, "id", "Tipo")
        nome = _texto(dados.get("nome"), "Nome", 60, True)
        descricao = _texto(dados.get("descricao"), "Descrição", 500)
        capacidade = _inteiro(dados.get("capacidade"), "Capacidade", 1, 20, 2)
        base = _inteiro(dados.get("ocupacao_base"), "Ocupação base", 1, 20, capacidade)
        if base > capacidade:
            raise Problema("A ocupação base não pode passar da capacidade.")
        comodidades = dados.get("comodidades") or []
        if not isinstance(comodidades, list) or len(comodidades) > 30:
            raise Problema("Comodidades inválidas.")
        itens = [_texto(c, "Comodidade", 40) for c in comodidades if str(c).strip()]
        valores = (
            nome, descricao, base, capacidade, int(_flag(dados.get("aceita_pet"))),
            _inteiro(dados.get("diaria_cent"), "Diária", 0, 10**9),
            _inteiro(dados.get("adulto_extra_cent"), "Adulto extra", 0, 10**9, 0),
            _inteiro(dados.get("crianca_cent"), "Criança", 0, 10**9, 0),
            _inteiro(dados.get("pet_cent"), "Pet", 0, 10**9, 0),
            json.dumps(itens, ensure_ascii=False), int(_flag(dados.get("ativo", True))),
        )
        with self.db() as conn:
            if tid is None:
                tid = conn.execute(
                    """insert into tipos (nome, descricao, ocupacao_base, capacidade, aceita_pet, diaria_cent,
                       adulto_extra_cent, crianca_cent, pet_cent, comodidades, ativo)
                       values (?,?,?,?,?,?,?,?,?,?,?)""", valores).lastrowid
            else:
                if conn.execute("select 1 from tipos where id = ?", (tid,)).fetchone() is None:
                    raise Problema("Tipo não encontrado.", 404)
                conn.execute(
                    """update tipos set nome=?, descricao=?, ocupacao_base=?, capacidade=?, aceita_pet=?,
                       diaria_cent=?, adulto_extra_cent=?, crianca_cent=?, pet_cent=?, comodidades=?, ativo=?
                       where id = ?""", valores + (tid,))
            self._historico(conn, "tipo", tid, "tipo_salvo", autor)
            row = conn.execute("select * from tipos where id = ?", (tid,)).fetchone()
        return self._tipo_publico(row)

    @staticmethod
    def _tipo_publico(row):
        d = dict(row)
        d["comodidades"] = json.loads(d["comodidades"])
        d["aceita_pet"] = bool(d["aceita_pet"])
        d["ativo"] = bool(d["ativo"])
        return d

    def quarto_salvar(self, dados, autor):
        qid = None if dados.get("id") in (None, "") else _id(dados, "id", "Quarto")
        nome = _texto(dados.get("nome"), "Nome do quarto", 40, True)
        tipo_id = _id(dados, "tipo_id", "Tipo de quarto")
        ativo = int(_flag(dados.get("ativo", True)))
        with self.db() as conn:
            if conn.execute("select 1 from tipos where id = ?", (tipo_id,)).fetchone() is None:
                raise Problema("Tipo de quarto não encontrado.", 404)
            try:
                if qid is None:
                    qid = conn.execute("insert into quartos (tipo_id, nome, ativo) values (?,?,?)",
                                       (tipo_id, nome, ativo)).lastrowid
                else:
                    if conn.execute("select 1 from quartos where id = ?", (qid,)).fetchone() is None:
                        raise Problema("Quarto não encontrado.", 404)
                    conn.execute("update quartos set tipo_id = ?, nome = ?, ativo = ? where id = ?",
                                 (tipo_id, nome, ativo, qid))
            except sqlite3.IntegrityError:
                raise Problema("Já existe quarto com este nome.", 409) from None
            self._historico(conn, "quarto", qid, "quarto_salvo", autor)
            row = conn.execute("select * from quartos where id = ?", (qid,)).fetchone()
        return dict(row, ativo=bool(row["ativo"]))

    def tarifa_salvar(self, dados, autor):
        tid = None if dados.get("id") in (None, "") else _id(dados, "id", "Tarifa")
        nome = _texto(dados.get("nome"), "Nome da tarifa", 60, True)
        tipo_id = None if dados.get("tipo_id") in (None, "") else _id(dados, "tipo_id", "Tipo de quarto")
        inicio = _data(dados.get("inicio"), "Início")
        fim = _data(dados.get("fim"), "Fim")
        if fim < inicio:
            raise Problema("O fim da tarifa precisa ser igual ou depois do início.")
        dias_bruto = dados.get("dias") or []
        if not isinstance(dias_bruto, list):
            raise Problema("Dias da semana inválidos.")
        dias = sorted({_inteiro(d, "Dia da semana", 0, 6) for d in dias_bruto})
        valores = (
            nome, tipo_id, inicio.isoformat(), fim.isoformat(), json.dumps(dias),
            _inteiro(dados.get("diaria_cent"), "Diária", 0, 10**9),
            _inteiro(dados.get("min_noites"), "Mínimo de noites", 1, MAX_NOITES, 1),
            _inteiro(dados.get("prioridade"), "Prioridade", 0, 100, 0),
            int(_flag(dados.get("ativo", True))),
        )
        with self.db() as conn:
            if tipo_id is not None and conn.execute("select 1 from tipos where id = ?", (tipo_id,)).fetchone() is None:
                raise Problema("Tipo de quarto não encontrado.", 404)
            if tid is None:
                tid = conn.execute(
                    """insert into tarifas (nome, tipo_id, inicio, fim, dias, diaria_cent, min_noites, prioridade, ativo)
                       values (?,?,?,?,?,?,?,?,?)""", valores).lastrowid
            else:
                if conn.execute("select 1 from tarifas where id = ?", (tid,)).fetchone() is None:
                    raise Problema("Tarifa não encontrada.", 404)
                conn.execute(
                    """update tarifas set nome=?, tipo_id=?, inicio=?, fim=?, dias=?, diaria_cent=?,
                       min_noites=?, prioridade=?, ativo=? where id = ?""", valores + (tid,))
            self._historico(conn, "tarifa", tid, "tarifa_salva", autor)
            row = conn.execute("select * from tarifas where id = ?", (tid,)).fetchone()
        return dict(row, dias=json.loads(row["dias"]), ativo=bool(row["ativo"]))

    def config_salvar(self, dados, autor):
        novo = self.config()
        regras = {
            "nome": lambda v: _texto(v, "Nome do hotel", 80),
            "checkin": lambda v: _hora(v, "Check-in"),
            "checkout": lambda v: _hora(v, "Check-out"),
            "sinal_pct": lambda v: _inteiro(v, "Sinal", 0, 100),
            "prazo_min": lambda v: _inteiro(v, "Prazo da pré-reserva", 5, 10080),
            "crianca_gratis_ate": lambda v: _inteiro(v, "Idade sem cobrança", 0, 17),
            "pix_chave": _pix_chave,
            "pix_nome": lambda v: _ascii(_texto(v, "Nome do recebedor", 25)),
            "pix_cidade": lambda v: _ascii(_texto(v, "Cidade do recebedor", 15)),
            "politica": lambda v: _texto(v, "Política", 2000),
            "avaliacao_url": _link,
            "ia_pre_reserva": _flag,
        }
        for chave, fn in regras.items():
            if chave in dados:
                novo[chave] = fn(dados[chave])
        with self.db() as conn:
            conn.execute("insert into config (id, dados) values (1, ?) on conflict(id) do update set dados = excluded.dados",
                         (json.dumps(novo, ensure_ascii=False),))
            self._historico(conn, "config", 1, "config_salva", autor)
        return novo

    def foto_salvar(self, dados, autor):
        tipo_id = _id(dados, "tipo_id", "Tipo de quarto")
        legenda = _texto(dados.get("legenda"), "Legenda", 120)
        ordem = _inteiro(dados.get("ordem"), "Ordem", 0, 999, 0)
        bruto = dados.get("arquivo")
        if not isinstance(bruto, str) or not bruto:
            raise Problema("Envie a foto.")
        if bruto.startswith("data:"):
            bruto = bruto.split(",", 1)[-1]
        try:
            raw = base64.b64decode(bruto, validate=True)
        except (binascii.Error, ValueError):
            raise Problema("Foto inválida.") from None
        if len(raw) > LIMITE_FOTO:
            raise Problema("Cada foto pode ter no máximo 1 MB.")
        try:
            with Image.open(io.BytesIO(raw)) as img:
                formato = (img.format or "").lower()
            with Image.open(io.BytesIO(raw)) as img:
                img.verify()
        except Exception:
            raise Problema("Use uma foto JPEG, PNG ou WEBP válida.") from None
        if formato not in FORMATOS_FOTO:
            raise Problema("Use uma foto JPEG, PNG ou WEBP.")
        ext = FORMATOS_FOTO[formato]
        with self.db() as conn:
            if conn.execute("select 1 from tipos where id = ?", (tipo_id,)).fetchone() is None:
                raise Problema("Tipo de quarto não encontrado.", 404)
            total = conn.execute("select count(*) from fotos where tipo_id = ?", (tipo_id,)).fetchone()[0]
            if total >= MAX_FOTOS:
                raise Problema(f"Cada tipo aceita até {MAX_FOTOS} fotos.", 409)
            nome = f"tipo{tipo_id}-{secrets.token_hex(12)}.{ext}"
            self.fotos_dir.mkdir(parents=True, exist_ok=True)
            caminho = self.fotos_dir / nome
            caminho.write_bytes(raw)
            try:
                fid = conn.execute("insert into fotos (tipo_id, arquivo, legenda, ordem) values (?,?,?,?)",
                                   (tipo_id, nome, legenda, ordem)).lastrowid
            except BaseException:
                caminho.unlink(missing_ok=True)
                raise
            self._historico(conn, "tipo", tipo_id, f"foto_salva {fid}", autor)
        return {"id": fid, "tipo_id": tipo_id, "legenda": legenda, "ordem": ordem, "url": f"{FOTO}?id={fid}"}

    def foto_apagar(self, fid, autor):
        with self.db() as conn:
            row = conn.execute("select * from fotos where id = ?", (fid,)).fetchone()
            if row is None:
                raise Problema("Foto não encontrada.", 404)
            conn.execute("delete from fotos where id = ?", (fid,))
            self._historico(conn, "tipo", row["tipo_id"], f"foto_apagada {fid}", autor)
        (self.fotos_dir / row["arquivo"]).unlink(missing_ok=True)
        return {"foto_id": fid}

    def fotos(self, tipo_id):
        with self.db() as conn:
            rows = conn.execute("select * from fotos where tipo_id = ? order by ordem, id", (tipo_id,)).fetchall()
        return [{"caminho": str(self.fotos_dir / r["arquivo"]), "legenda": r["legenda"]} for r in rows]

    def foto_arquivo(self, fid):
        with self.db() as conn:
            row = conn.execute("select arquivo from fotos where id = ?", (fid,)).fetchone()
        if row is None:
            raise Problema("Foto não encontrada.", 404)
        base = self.fotos_dir.resolve()
        caminho = (self.fotos_dir / row["arquivo"]).resolve()
        if caminho.parent != base or not caminho.is_file():
            raise Problema("Foto não encontrada.", 404)
        return caminho, MIME_FOTO[caminho.suffix.lstrip(".")]

    # ----- leituras -----

    def _estado(self, nivel):
        cfg = self.config()
        if nivel >= 3:
            publica = dict(cfg)
        else:
            publica = {k: cfg[k] for k in ("ativo", "nome", "checkin", "checkout", "sinal_pct", "prazo_min", "ia_pre_reserva")}
        resumo = {}
        if cfg["ativo"]:
            hoje = self._hoje()
            hoje_iso, amanha = hoje.isoformat(), (hoje + timedelta(days=1))
            with self.db() as conn:
                def conta(sql, *args):
                    return conn.execute(sql, args).fetchone()[0]
                resumo = {
                    "chegadas": conta("select count(*) from reservas where entrada = ? and status in ('pre_reserva', 'confirmada')", hoje_iso),
                    "saidas": conta("select count(*) from reservas where saida = ? and status in ('confirmada', 'hospedado')", hoje_iso),
                    "hospedados": conta("select count(*) from reservas where status = 'hospedado'"),
                    "pre_reservas": conta("select count(*) from reservas where status = 'pre_reserva'"),
                    "livres_hoje": len(self._livres(conn, None, hoje, amanha)),
                    "pedidos": conta("select count(*) from pedidos where status <> 'feito'"),
                }
        return {"ativo": cfg["ativo"], "config": publica,
                "permissoes": {"ver": nivel >= 1, "editar": nivel >= 2, "gerir": nivel >= 3},
                "resumo": resumo}

    def _mapa(self, dados):
        ini = _data(dados.get("inicio") or self._hoje().isoformat(), "Início")
        dias = _inteiro(dados.get("dias"), "Dias", 1, 60, 14)
        fim = ini + timedelta(days=dias)
        with self.db() as conn:
            quartos = [dict(r, ativo=bool(r["ativo"])) for r in conn.execute(
                """select q.id, q.nome, q.tipo_id, t.nome as tipo, q.limpeza, q.ativo
                   from quartos q join tipos t on t.id = q.tipo_id order by q.id""").fetchall()]
            reservas = [dict(r) for r in conn.execute(
                """select id, codigo, quarto_id, nome, entrada, saida, status, origem from reservas
                   where status not in ('cancelada', 'expirada', 'nao_compareceu')
                   and entrada < ? and ? < saida order by entrada, id""",
                (fim.isoformat(), ini.isoformat())).fetchall()]
            bloqueios = [dict(r) for r in conn.execute(
                "select id, quarto_id, inicio, fim, motivo from bloqueios where inicio < ? and ? < fim order by inicio",
                (fim.isoformat(), ini.isoformat())).fetchall()]
        return {"inicio": ini.isoformat(), "dias": dias, "quartos": quartos,
                "reservas": reservas, "bloqueios": bloqueios}

    def _lista_reservas(self, dados):
        status = dados.get("status") or ""
        if status and status not in STATUS:
            raise Problema("Status desconhecido.")
        busca = _texto(dados.get("busca"), "Busca", 60)
        pagina = _inteiro(dados.get("pagina"), "Página", 1, 1000, 1)
        filtros, args = [], []
        if status:
            filtros.append("r.status = ?")
            args.append(status)
        if busca:
            like = f"%{busca}%"
            filtros.append("(r.nome LIKE ? OR r.codigo LIKE ? OR r.telefone LIKE ?)")
            args += [like, like, like]
        where = ("where " + " and ".join(filtros)) if filtros else ""
        with self.db() as conn:
            total = conn.execute(f"select count(*) from reservas r {where}", args).fetchone()[0]
            rows = conn.execute(
                f"""select r.id, r.codigo, r.nome, r.telefone, r.entrada, r.saida, r.status, r.origem,
                    r.quarto_id, r.total_cent, r.sinal_cent,
                    (select coalesce(sum(p.valor_cent), 0) from pagamentos p
                     where p.reserva_id = r.id and p.estornado_em is null) as pago_cent
                    from reservas r {where} order by r.entrada, r.id limit ? offset ?""",
                args + [TAMANHO_PAGINA, (pagina - 1) * TAMANHO_PAGINA]).fetchall()
        return {"reservas": [dict(r) for r in rows], "pagina": pagina, "total": total, "tamanho": TAMANHO_PAGINA}

    def _ficha(self, dados):
        rid = _id(dados, "id", "Reserva")
        with self.db() as conn:
            r = self._ler(conn, rid)
            r["quarto"] = conn.execute("select nome from quartos where id = ?", (r["quarto_id"],)).fetchone()[0]
            r["pagamentos"] = [dict(p) for p in conn.execute(
                "select id, valor_cent, forma, em, autor, estornado_em from pagamentos where reserva_id = ? order by id",
                (rid,)).fetchall()]
            r["hospedes"] = [self._hospede_publico(h) for h in conn.execute(
                "select * from hospedes where reserva_id = ? order by id", (rid,)).fetchall()]
            r["pedidos"] = [dict(p) for p in conn.execute(
                "select * from pedidos where reserva_id = ? order by id", (rid,)).fetchall()]
            r["historico"] = [dict(h) for h in conn.execute(
                "select evento, autor, em from historico where entidade = 'reserva' and registro_id = ? order by id desc limit 50",
                (rid,)).fetchall()]
        return r

    def _cadastro(self):
        with self.db() as conn:
            tipos = [dict(self._tipo_publico(t), fotos=conn.execute(
                "select count(*) from fotos where tipo_id = ?", (t["id"],)).fetchone()[0])
                for t in conn.execute("select * from tipos order by id").fetchall()]
            quartos = [dict(q, ativo=bool(q["ativo"])) for q in conn.execute(
                """select q.id, q.tipo_id, q.nome, q.limpeza, q.ativo, t.nome as tipo
                   from quartos q join tipos t on t.id = q.tipo_id order by q.id""").fetchall()]
            tarifas = [dict(t, dias=json.loads(t["dias"]), ativo=bool(t["ativo"]))
                       for t in conn.execute("select * from tarifas order by id").fetchall()]
            fotos = [{"id": f["id"], "tipo_id": f["tipo_id"], "legenda": f["legenda"], "ordem": f["ordem"],
                      "url": f"{FOTO}?id={f['id']}"}
                     for f in conn.execute("select * from fotos order by tipo_id, ordem, id").fetchall()]
        return {"tipos": tipos, "quartos": quartos, "tarifas": tarifas, "fotos": fotos}

    # ----- despacho -----

    def _registrar_acoes(self):
        self.acoes_get = {
            "estado": (1, lambda d, a, n: self._estado(n)),
            "mapa": (1, lambda d, a, n: self._mapa(d)),
            "cotar": (1, lambda d, a, n: self.cotar(d.get("entrada"), d.get("saida"), d.get("adultos"),
                                                     _criancas(d.get("criancas")), d.get("pets"))),
            "reservas": (1, lambda d, a, n: self._lista_reservas(d)),
            "reserva": (1, lambda d, a, n: {"reserva": self._ficha(d)}),
            "cadastro": (1, lambda d, a, n: self._cadastro()),
            "pix": (2, lambda d, a, n: self.pix(_id(d, "id", "Reserva"))),
        }
        self.acoes_post = {
            "pre_reservar": (2, lambda d, a, n: {"reserva": self.pre_reservar(d, a, "recepcao", d.get("chave"))}),
            "reserva_editar": (2, lambda d, a, n: {"reserva": self.reserva_editar(_id(d, "reserva_id", "Reserva"), d, a)}),
            "status": (2, lambda d, a, n: {"reserva": self.mudar_status(
                _id(d, "reserva_id", "Reserva"), d.get("status", ""), a, d.get("motivo", ""))}),
            "pagamento": (2, lambda d, a, n: {"reserva": self.registrar_pagamento(
                _id(d, "reserva_id", "Reserva"), d.get("valor_cent"), d.get("forma", ""), a, d.get("chave"))}),
            "hospede_salvar": (2, lambda d, a, n: {"hospede": self.hospede_salvar(
                _id(d, "reserva_id", "Reserva"), d, a)}),
            "bloquear": (2, lambda d, a, n: {"bloqueio": self.bloquear(d, a)}),
            "desbloquear": (2, lambda d, a, n: self.desbloquear(_id(d, "id", "Bloqueio"), a)),
            "limpeza": (2, lambda d, a, n: {"quarto": self.limpeza(_id(d, "quarto_id", "Quarto"), d.get("limpeza"), a)}),
            "config": (3, lambda d, a, n: {"config": self.config_salvar(d, a)}),
            "tipo_salvar": (3, lambda d, a, n: {"tipo": self.tipo_salvar(d, a)}),
            "quarto_salvar": (3, lambda d, a, n: {"quarto": self.quarto_salvar(d, a)}),
            "tarifa_salvar": (3, lambda d, a, n: {"tarifa": self.tarifa_salvar(d, a)}),
            "foto_salvar": (3, lambda d, a, n: {"foto": self.foto_salvar(d, a)}),
            "foto_apagar": (3, lambda d, a, n: self.foto_apagar(_id(d, "id", "Foto"), a)),
            "pagamento_estornar": (3, lambda d, a, n: {"reserva": self.pagamento_estornar(
                _id(d, "pagamento_id", "Pagamento"), a, d.get("motivo", ""))}),
            "hospede_documento": (3, lambda d, a, n: self.hospede_documento(_id(d, "hospede_id", "Hóspede"), a)),
        }

    def executar(self, metodo, acao, dados, autor, nivel):
        tabela = self.acoes_get if metodo == "GET" else self.acoes_post
        if acao not in tabela:
            raise Problema("Ação desconhecida.")
        exigido, fn = tabela[acao]
        if nivel < exigido:
            raise Problema("Seu perfil não permite esta ação.", 403)
        if acao not in ("estado", "config") and not self.ativo():
            raise Problema("O módulo Hotel está desligado. Ligue em Configurações do hotel.", 409)
        return fn(dados, autor, nivel)


def _repasse_confiavel(req, eu):
    # O gateway repassa só uma lista fixa de cabeçalhos, então um valor vindo de fora não chega aqui.
    # Vale só no worker (conexão local) e só quando o pedido não tem sessão de pessoa (identidade de dono).
    valor = req.headers.get(CABECALHO_REPASSE) if hasattr(req, "headers") else None
    if not valor or getattr(req, "remoto", True) or eu.get("tipo") != "dono":
        return None
    nivel_txt, _, autor = valor.partition(":")
    if nivel_txt not in ("0", "1", "2", "3"):
        raise Problema("Pedido inválido.")
    return int(nivel_txt), unquote(autor)[:80] or "Dono da conta"


def _carregar_extras(h, handler, g):
    for nome in EXTRAS:
        if importlib.util.find_spec(nome) is None:
            continue
        mod = importlib.import_module(nome)
        for atributo, destino in (("acoes_get", h.acoes_get), ("acoes_post", h.acoes_post)):
            for acao, (nivel, fn) in getattr(mod, atributo, {}).items():
                if acao in destino:
                    raise RuntimeError(f"Ação de Hotel duplicada: {acao}")
                def executar_extra(d, a, n, f=fn, erro=getattr(mod, "CanalErro", ())):
                    try:
                        return f(d, a)
                    except erro as exc:
                        raise Problema(str(exc)) from exc
                destino[acao] = (nivel, executar_extra)
        if hasattr(mod, "instalar"):
            mod.instalar(handler, g, h)


def instalar(handler, g):
    h = Hotel(Path(g["AQUI"]), g.get("CAD_TZ"))
    g["_hotel"] = h
    _carregar_extras(h, handler, g)
    get_ant, post_ant = handler.do_GET, handler.do_POST
    template = Path(__file__).with_name("hotel.tpl")

    def permissoes(req):
        ac = g["_acessos_mod"]
        eu = ac.resumo_eu(getattr(req, "_ac_quem", None))
        if not eu.get("success"):
            raise Problema("Entre no painel novamente.", 401)
        nome = eu.get("nome") or ""
        if not nome and eu.get("tipo") == "dono":
            usuarios = g["usuarios_do_painel"]()
            nome = usuarios[0] if usuarios else ""
        repassado = _repasse_confiavel(req, eu)
        if repassado is not None:
            return repassado
        return eu["niveis"].get("hotel", 0), nome or "Dono da conta"

    def responder_erro(self, exc):
        if isinstance(exc, Problema):
            return self.json({"success": False, "erro": str(exc)}, exc.status)
        if isinstance(exc, (OSError, sqlite3.Error)):
            return self.json({"success": False, "erro": "O Hotel está indisponível. Tente novamente."}, 503)
        return self.json({"success": False, "erro": "Pedido inválido."}, 400)

    def get(self):
        url = urlsplit(self.path)
        if url.path == PAGINA:
            # A tela tambem oferece o primeiro acesso. As operacoes continuam
            # bloqueadas por executar() ate a ativacao por um gestor.
            if not self.portaria(False):
                return
            try:
                nivel, _ = permissoes(self)
                if nivel < 1:
                    raise Problema("Seu perfil não permite esta ação.", 403)
            except Problema as exc:
                return responder_erro(self, exc)
            if not template.is_file():
                return self.enviar(503, "A tela do Hotel ainda não está disponível.", "text/plain; charset=utf-8")
            html = template.read_text(encoding="utf-8-sig").replace("__WA_ACCOUNT_ID__", str(g.get("CONTA_ID", "")))
            return self.enviar(200, html, "text/html; charset=utf-8",
                               {"Content-Security-Policy": g["csp_com_scripts"](html), "Cache-Control": "no-store"})
        if url.path == FOTO:
            if not self.portaria(False):
                return
            try:
                nivel, _ = permissoes(self)
                if nivel < 1:
                    raise Problema("Seu perfil não permite esta ação.", 403)
                if not h.ativo():
                    raise Problema("O módulo Hotel está desligado. Ligue em Configurações do hotel.", 409)
                fid = _inteiro(parse_qs(url.query).get("id", [""])[0], "Foto", 1, 10**9)
                caminho, mime = h.foto_arquivo(fid)
                return self.enviar(200, caminho.read_bytes(), mime, {"Cache-Control": "private, max-age=3600"})
            except (Problema, OSError, sqlite3.Error, ValueError) as exc:
                return responder_erro(self, exc)
        if url.path != ROTA:
            return get_ant(self)
        if not self.portaria(False):
            return
        try:
            nivel, autor = permissoes(self)
            dados = {k: v[-1] for k, v in parse_qs(url.query).items()}
            resultado = h.executar("GET", dados.get("acao", ""), dados, autor, nivel)
            return self.json(dict(success=True, **resultado))
        except (Problema, OSError, sqlite3.Error, ValueError, TypeError) as exc:
            return responder_erro(self, exc)

    def post(self):
        if urlsplit(self.path).path != ROTA:
            return post_ant(self)
        if not self.portaria(True):
            return
        try:
            tam = int(self.headers.get("Content-Length", "0"))
            if not 0 < tam <= LIMITE_POST:
                self.close_connection = True
                raise Problema("Pedido inválido.")
            dados = json.loads(self.rfile.read(tam))
            if not isinstance(dados, dict):
                raise Problema("Pedido inválido.")
            nivel, autor = permissoes(self)
            resultado = h.executar("POST", str(dados.get("acao", "")), dados, autor, nivel)
            return self.json(dict(success=True, **resultado))
        except (Problema, OSError, sqlite3.Error, ValueError, TypeError, UnicodeError) as exc:
            return responder_erro(self, exc)

    def autorizar(req, metodo, caminho, conta):
        # Chamado pelo gateway antes de repassar a conta. O worker trata o repasse como dono,
        # então a pessoa, a conta, o nível e a autoria são conferidos aqui, no painel central.
        if caminho not in (PAGINA, FOTO, ROTA):
            return True
        quem = getattr(req, "_ac_quem", None)
        if quem and quem.get("tipo") == "pessoa" and not quem.get("gestor"):
            contas = quem["pessoa"].get("contas") or ["*"]
            if contas != ["*"] and conta not in contas:
                responder_erro(req, Problema("Você não tem acesso a este número de WhatsApp.", 403))
                return False
        try:
            nivel, autor = permissoes(req)
            if caminho == ROTA:
                if metodo == "POST":
                    tam = int(req.headers.get("Content-Length", "0"))
                    if not 0 < tam <= LIMITE_POST:
                        raise Problema("Pedido inválido.")
                    bruto = req.rfile.read(tam)
                    pedido = json.loads(bruto)
                    if not isinstance(pedido, dict):
                        raise Problema("Pedido inválido.")
                    req.rfile = io.BytesIO(bruto)  # o repasse lê o mesmo corpo outra vez
                    acao, tabela = str(pedido.get("acao", "")), h.acoes_post
                else:
                    acao = parse_qs(urlsplit(req.path).query).get("acao", [""])[-1]
                    tabela = h.acoes_get
                if acao not in tabela:
                    raise Problema("Ação desconhecida.")
                exigido = tabela[acao][0]
            else:
                exigido = 1  # página e foto: ver o Hotel
            if nivel < exigido:
                raise Problema("Seu perfil não permite esta ação.", 403)
            req._repasse_cabecalhos = {CABECALHO_REPASSE: f"{nivel}:{quote(autor, safe='')}"}
            return True
        except (Problema, OSError, ValueError, TypeError, UnicodeError) as exc:
            if metodo == "POST":
                req.close_connection = True
            responder_erro(req, exc)
            return False

    g["_rota_por_conta"] = lambda caminho: caminho == PAGINA
    g.setdefault("_autorizadores_repasse", []).append(autorizar)
    handler.do_GET, handler.do_POST = get, post
    return h
