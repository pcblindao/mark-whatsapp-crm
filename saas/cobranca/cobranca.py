
"""Configuração, preços e estado local da cobrança MarkCloud."""
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

AQUI = Path(__file__).resolve().parent
SLUG = r"[a-z][a-z0-9-]{2,30}"
RESERVADOS = set("admin www api status demo mail app suporte site".split())
MEIOS = {"ESCOLHER": "UNDEFINED", "BOLETO": "BOLETO", "PIX": "PIX"}
try:
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    BRASILIA = timezone(timedelta(hours=-3))


class EntradaInvalida(ValueError):
    pass


class Conflito(RuntimeError):
    pass


def identificador(valor, padrao, campo):
    if not isinstance(valor, str) or not re.fullmatch(padrao, valor):
        raise EntradaInvalida(f"{campo} inválido.")
    return valor


def codigo_cliente(valor):
    return identificador(valor, r"cus_[a-zA-Z0-9_-]{1,100}", "cliente Asaas")


def codigo_assinatura(valor):
    return identificador(valor, r"sub_[a-zA-Z0-9_-]{1,100}", "assinatura Asaas")


def data_iso(valor):
    identificador(valor, r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "data")
    try:
        return date.fromisoformat(valor)
    except ValueError as erro:
        raise EntradaInvalida("Data inválida.") from erro


def hoje():
    return datetime.now(BRASILIA).date()


def inteiro(valor, minimo, maximo, campo):
    if type(valor) is not int or not minimo <= valor <= maximo:
        raise EntradaInvalida(f"{campo} deve ser um inteiro de {minimo} a {maximo}.")
    return valor


@dataclass(frozen=True)
class Config:
    ambiente: str
    simulacao: bool
    banco: Path
    planos: Path
    registro: Path
    markctl: tuple
    token_webhook: str
    token_checkout: str
    chave: str
    carencia: int
    bind: str
    porta: int
    token_gestao: str = ""

    @classmethod
    def carregar(cls):
        arquivo = Path("/etc/markcloud/cobranca.conf")
        valores = {}
        if arquivo.is_file():
            for linha in arquivo.read_text(encoding="utf-8").splitlines():
                if linha.strip() and not linha.lstrip().startswith("#"):
                    chave, separador, valor = linha.partition("=")
                    if not separador:
                        raise EntradaInvalida("Use CHAVE=valor no arquivo de cobrança.")
                    valores[chave.strip()] = valor.strip()

        def ler(chave, padrao=""):
            return os.environ.get(chave, valores.get(chave, padrao))

        ambiente = ler("COBRANCA_AMBIENTE", "sandbox")
        modo = ler("COBRANCA_SIMULACAO", "1")
        if ambiente not in {"sandbox", "producao"} or modo not in {"0", "1"}:
            raise EntradaInvalida("Confira o ambiente e o modo de simulação.")
        simulacao = ambiente == "sandbox" or modo == "1"
        banco = Path(ler("COBRANCA_DB", "cobranca.db"))
        sufixo = "-simulacao" if simulacao else ""
        banco = banco.with_name(f"{banco.stem}-{ambiente}{sufixo}{banco.suffix}")
        markctl = (ler("COBRANCA_MARKCTL", "/usr/local/bin/markctl"),)
        if ler("COBRANCA_SUDO", "0") == "1":
            markctl = ("/usr/bin/sudo", "-n", *markctl)
        return cls(
            ambiente, simulacao, banco,
            Path(ler("COBRANCA_PLANOS", str(AQUI.parent / "planos.json"))),
            Path(ler("COBRANCA_REGISTRO", "/srv/markcloud/apps/markcrm/registro.tsv")),
            markctl, ler("ASAAS_WEBHOOK_TOKEN"), ler("COBRANCA_CHECKOUT_TOKEN"),
            ler("ASAAS_API_KEY"), inteiro(int(ler("COBRANCA_CARENCIA_DIAS", "5")), 0, 365, "carência"),
            ler("COBRANCA_BIND", "127.0.0.1"), inteiro(int(ler("COBRANCA_PORTA", "8787")), 1, 65535, "porta"),
            ler("COBRANCA_GESTAO_TOKEN"),
        )


@dataclass(frozen=True)
class Pedido:
    slug: str
    plano: str
    numeros: int
    extra: int
    meio: str
    vencimento: date
    teste: bool
    valor: Decimal
    descricao: str

    @classmethod
    def montar(cls, config, dados):
        slug = identificador(dados.get("slug"), SLUG, "slug")
        if slug in RESERVADOS:
            raise EntradaInvalida("Slug reservado.")
        tabela = json.loads(config.planos.read_text(encoding="utf-8"), parse_float=Decimal)
        plano = dados.get("plano", "essencial")
        if not isinstance(plano, str) or plano not in tabela or plano == "addons":
            raise EntradaInvalida("Plano inválido.")
        if plano == "gratis":
            raise EntradaInvalida("O plano Grátis não tem assinatura.")
        oferta = tabela[plano]
        minimo = oferta["numeros_incluidos"]
        numeros = inteiro(dados.get("numeros", minimo), minimo, 999, "números")
        extra = inteiro(dados.get("armazenamento_extra", 0), 0, 999, "blocos de 10 GB")
        meio = dados.get("meio", "ESCOLHER")
        teste = dados.get("teste", False)
        if not isinstance(meio, str) or meio not in MEIOS or type(teste) is not bool:
            raise EntradaInvalida("Confira o meio de pagamento e o campo teste.")
        vencimento = data_iso(dados.get("vencimento", hoje().isoformat()))
        adicionais = tabela["addons"]
        valor = (Decimal(oferta["preco_mensal"])
                 + (numeros - minimo) * adicionais["whatsapp_adicional"]
                 + extra * adicionais["armazenamento_10gb"]).quantize(Decimal("0.01"))
        return cls(slug, plano, numeros, extra, meio, vencimento, teste, valor, oferta["nome"])

    @property
    def referencia(self):
        return f"markcloud-markcrm-{self.slug}"

    def assinatura(self, cliente):
        return {
            "customer": cliente, "billingType": MEIOS[self.meio], "value": float(self.valor),
            "nextDueDate": self.vencimento.isoformat(), "cycle": "MONTHLY",
            "description": self.descricao, "externalReference": self.referencia,
        }

    def conferir_tenant(self, config):
        tenant = ler_tenant(config, self.slug)
        if (tenant["plano"], int(tenant.get("numeros") or 1),
                int(tenant.get("armaz_extra_10gb") or 0)) != (self.plano, self.numeros, self.extra):
            raise Conflito("Plano ou adicionais diferem do cadastro no Mark CRM.")


def ler_tenant(config, slug):
    # Leia somente a linha do slug. O registro também contém dados de contato.
    with config.registro.open(encoding="utf-8") as registro:
        colunas = next(registro, "").rstrip("\r\n").split("\t")
        for linha in registro:
            campos = linha.rstrip("\r\n").split("\t")
            if campos[0] == slug:
                return dict(zip(colunas, campos))
    raise Conflito("Cliente ainda não consta no registro do Mark CRM.")


class Banco:
    def __init__(self, caminho):
        self.caminho = caminho
        with self.conectar() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS assinaturas (
                    slug TEXT PRIMARY KEY, plano TEXT NOT NULL, numeros INTEGER NOT NULL,
                    extra INTEGER NOT NULL, meio TEXT NOT NULL, vencimento TEXT NOT NULL,
                    valor TEXT NOT NULL, teste INTEGER NOT NULL,
                    cliente TEXT, assinatura TEXT UNIQUE,
                    versao INTEGER NOT NULL DEFAULT 0, revisar INTEGER,
                    bloqueios TEXT NOT NULL DEFAULT '[]',
                    fase TEXT NOT NULL DEFAULT 'ativo',
                    convertido INTEGER NOT NULL DEFAULT 0,
                    liberar_teste INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS eventos (id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS confirmacoes (assinatura TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS encerramentos (
                    slug TEXT PRIMARY KEY,
                    boleto INTEGER NOT NULL DEFAULT 0,
                    conferir_apos INTEGER,
                    autorizado INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS alteracoes_plano (
                    slug TEXT PRIMARY KEY, plano TEXT NOT NULL, numeros INTEGER NOT NULL,
                    extra INTEGER NOT NULL, valor TEXT NOT NULL, descricao TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cancelamentos (
                    slug TEXT PRIMARY KEY, conferir_apos INTEGER, concluido INTEGER NOT NULL DEFAULT 0
                );
            """)

    @contextmanager
    def conectar(self):
        db = sqlite3.connect(self.caminho, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def obter(self, slug):
        with self.conectar() as db:
            return db.execute("SELECT * FROM assinaturas WHERE slug = ?", (slug,)).fetchone()

    def reservar(self, pedido):
        with self.conectar() as db:
            db.execute("""
                INSERT INTO assinaturas (slug, plano, numeros, extra, meio, vencimento, valor, teste)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (slug) DO NOTHING
            """, (pedido.slug, pedido.plano, pedido.numeros, pedido.extra, pedido.meio,
                  pedido.vencimento.isoformat(), str(pedido.valor), pedido.teste))
            return db.execute("SELECT * FROM assinaturas WHERE slug = ?", (pedido.slug,)).fetchone()

    def trocar_id(self, slug, campo, anterior, novo):
        campo = {"cliente": "cliente", "assinatura": "assinatura"}[campo]
        with self.conectar() as db:
            # O marcador pendente evita repetir uma criação que pode ter ocorrido.
            alterar = f"{campo} = ?"
            params = [novo]
            if campo == "assinatura" and novo and novo.startswith("sub_"):
                alterar += ", revisar = ?, versao = versao + 1"
                params.append(int(time.time()))
            return db.execute(f"""
                UPDATE assinaturas SET {alterar} WHERE slug = ? AND {campo} IS ?
            """, (*params, slug, anterior)).rowcount == 1

    @contextmanager
    def travar_checkout(self, slug):
        """Exclusão, checkout HTTP e CLI compartilham a trava por slug."""
        identificador(slug, SLUG, "slug")
        pasta = self.caminho.with_name(self.caminho.name + ".lock")
        pasta.mkdir(exist_ok=True)
        # Locks do sistema operacional são liberados também se o processo cair.
        with (pasta / slug).open("a+b") as arquivo:
            try:
                if os.name == "nt":
                    import msvcrt

                    arquivo.seek(0)
                    msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as erro:
                raise Conflito("Há outra operação de cobrança em andamento para este cliente.") from erro
            yield

    def encerramento(self, slug):
        with self.conectar() as db:
            return db.execute("SELECT * FROM encerramentos WHERE slug = ?", (slug,)).fetchone()

    def alteracao_plano(self, slug):
        with self.conectar() as db:
            return db.execute("SELECT * FROM alteracoes_plano WHERE slug = ?", (slug,)).fetchone()

    def reservar_alteracao(self, pedido):
        with self.conectar() as db:
            db.execute("INSERT INTO alteracoes_plano VALUES (?, ?, ?, ?, ?, ?)",
                       (pedido.slug, pedido.plano, pedido.numeros, pedido.extra, str(pedido.valor), pedido.descricao))

    def concluir_alteracao(self, slug):
        with self.conectar() as db:
            db.execute("""
                UPDATE assinaturas SET (plano, numeros, extra, valor) = (
                    SELECT plano, numeros, extra, valor FROM alteracoes_plano WHERE slug = ?
                ) WHERE slug = ?
            """, (slug, slug))
            db.execute("DELETE FROM alteracoes_plano WHERE slug = ?", (slug,))

    def descartar_alteracao(self, slug):
        with self.conectar() as db:
            db.execute("DELETE FROM alteracoes_plano WHERE slug = ?", (slug,))

    def cancelamento(self, slug):
        with self.conectar() as db:
            return db.execute("SELECT * FROM cancelamentos WHERE slug = ?", (slug,)).fetchone()

    def reservar_cancelamento(self, slug):
        with self.conectar() as db:
            db.execute("INSERT INTO cancelamentos (slug) VALUES (?)", (slug,))

    def confirmar_baixa(self, slug, conferir_apos):
        with self.conectar() as db:
            db.execute("UPDATE cancelamentos SET conferir_apos = ? WHERE slug = ?", (conferir_apos, slug))

    def concluir_cancelamento(self, slug, versao):
        with self.conectar() as db:
            if db.execute("UPDATE assinaturas SET revisar = NULL WHERE slug = ? AND versao = ?",
                          (slug, versao)).rowcount:
                db.execute("UPDATE cancelamentos SET concluido = 1 WHERE slug = ?", (slug,))

    def bloquear_checkout(self, slug, boleto=False):
        with self.conectar() as db:
            db.execute("""
                INSERT INTO encerramentos (slug, boleto) VALUES (?, ?)
                ON CONFLICT (slug) DO UPDATE SET boleto = max(boleto, excluded.boleto)
            """, (slug, boleto))

    def agendar_conferencia_encerramento(self, slug, prazo):
        with self.conectar() as db:
            db.execute("""
                UPDATE encerramentos SET conferir_apos = max(coalesce(conferir_apos, ?), ?)
                WHERE slug = ?
            """, (prazo, prazo, slug))

    def tem_confirmacao(self, assinatura):
        with self.conectar() as db:
            return db.execute("SELECT 1 FROM confirmacoes WHERE assinatura = ?", (assinatura,)).fetchone() is not None

    def registrar_confirmacao(self, conta, agora):
        # A confirmação síncrona também deve prevalecer se o webhook ainda não chegou.
        with self.conectar() as db:
            db.execute("INSERT OR IGNORE INTO confirmacoes VALUES (?)", (conta["assinatura"],))
            db.execute("""
                UPDATE assinaturas SET revisar = ?, versao = versao + 1 WHERE assinatura = ?
            """, (agora, conta["assinatura"]))

    def autorizar_exclusao(self, slug, versao, agora):
        with self.conectar() as db:
            return db.execute("""
                UPDATE encerramentos SET autorizado = 1
                WHERE slug = ? AND conferir_apos <= ? AND NOT EXISTS (
                    SELECT 1 FROM assinaturas AS a WHERE a.slug = encerramentos.slug AND (
                        a.convertido = 1 OR a.versao IS NOT ? OR
                        EXISTS (SELECT 1 FROM confirmacoes WHERE assinatura = a.assinatura)
                    )
                )
            """, (slug, agora, versao)).rowcount == 1

    def sinalizar(self, evento, assinatura, cliente, confirmado=False):
        with self.conectar() as db:
            db.execute("BEGIN IMMEDIATE")
            existe = db.execute("""
                SELECT 1 FROM assinaturas WHERE assinatura = ? AND cliente = ?
            """, (assinatura, cliente)).fetchone()
            if existe and db.execute("INSERT OR IGNORE INTO eventos VALUES (?)", (evento,)).rowcount:
                if confirmado:
                    db.execute("INSERT OR IGNORE INTO confirmacoes VALUES (?)", (assinatura,))
                db.execute("""
                    UPDATE assinaturas SET revisar = ?, versao = versao + 1 WHERE assinatura = ?
                """, (int(time.time()), assinatura))

    def prontas(self, agora):
        with self.conectar() as db:
            return db.execute("""
                SELECT * FROM assinaturas WHERE revisar <= ? ORDER BY revisar, slug
            """, (agora,)).fetchall()

    def atualizar(self, conta, **campos):
        permitidos = {"revisar", "fase", "bloqueios", "convertido", "liberar_teste"}
        if campos.keys() - permitidos:
            raise ValueError("Campo de atualização inválido.")
        set_sql = ", ".join(f"{campo} = ?" for campo in campos)
        with self.conectar() as db:
            return db.execute(f"""
                UPDATE assinaturas SET {set_sql} WHERE slug = ? AND versao = ?
            """, (*campos.values(), conta["slug"], conta["versao"])).rowcount == 1
