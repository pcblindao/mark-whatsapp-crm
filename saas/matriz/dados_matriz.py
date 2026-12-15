import json
import re
import sqlite3
import subprocess
import time
from contextlib import closing, nullcontext
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


CADASTROS = Path("/var/lib/markcloud-cadastro/cadastro.sqlite3")
COBRANCA_CONF = Path("/etc/markcloud/cobranca.conf")
TRAVA_COBRANCA = Path("/var/lib/markcloud-cobranca/markctl.lock")
ACOES = {
    "backup": "Cópia de segurança criada", "novo": "Conta criada", "suspender": "Acesso suspenso", "reativar": "Acesso reativado",
    "atualizar": "Versão atualizada", "alterar-plano": "Plano atualizado", "excluir": "Conta excluída",
}
EVENTO = re.compile(r"(?P<data>\S+) (?P<acao>[a-z-]+) (?P<slug>[a-z0-9-]+)(?: (?P<resto>.*))?$")


def consulta(path, sql, args=()):
    if path is None:
        raise ValueError("Banco de cobrança indisponível")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args)]


def cadastro_resumo(path=CADASTROS):
    try:
        return {row["slug"]: row for row in consulta(
            path, "SELECT slug, estado, trial_expira_em, exclusao_prevista_em FROM cadastros",
        )}
    except (sqlite3.Error, OSError):
        return {}


def cobranca_resumo(path):
    if path is None:
        return {}
    try:
        assinaturas = consulta(path, "SELECT slug, fase, bloqueios FROM assinaturas")
        cancelamentos = []
        if consulta(path, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cancelamentos'"):
            cancelamentos = consulta(path, "SELECT slug, concluido FROM cancelamentos")
    except (sqlite3.Error, OSError, ValueError):
        return {}
    estados = {}
    for row in assinaturas:
        if row["fase"] in ("suspenso", "suspendendo") or row["bloqueios"] not in ("[]", "", None):
            estados[row["slug"]] = "inadimplente"
    for row in cancelamentos:
        if row["concluido"]:
            estados[row["slug"]] = "cancelado"
    return estados


def estado_cliente(registro, cadastro, agora, cobranca=None):
    estado = registro["estado"]
    situacao = cadastro.get("estado")
    prazo = cadastro.get("exclusao_prevista_em")
    fim = cadastro.get("trial_expira_em")
    if cobranca in ("cancelado", "inadimplente"):
        return cobranca
    if situacao == "encerrando" or (situacao == "bloqueado" and prazo and prazo <= agora):
        return "a_excluir"
    if situacao == "bloqueado" or (situacao == "teste" and fim and fim <= agora):
        return "bloqueado"
    if estado == "suspenso":
        return "pausado" if registro.get("pausado") else "bloqueado"
    if estado == "ativo" and (situacao in ("criando", "teste") or registro["plano"] == "teste"):
        return "teste"
    return estado


def inteiro(valor):
    try:
        return max(0, int(valor))
    except (ValueError, TypeError):
        return None


def centavos(valor):
    try:
        decimal = Decimal(valor)
        if not decimal.is_finite() or not 0 <= decimal <= 1_000_000:
            return None
        return int(decimal * 100)
    except (ValueError, TypeError, InvalidOperation):
        return None


def data_iso(valor):
    try:
        return datetime.fromisoformat(valor).isoformat()
    except (ValueError, TypeError):
        return None


def eventos(registro, cadastro, log):
    resultado = {}
    for campo, rotulo in (
        ("verificado_em", "E-mail confirmado"), ("suspenso_em", "Teste bloqueado"),
        ("bloqueio_avisado_em", "Aviso de bloqueio enviado"), ("aviso_exclusao_em", "Aviso final enviado"),
        ("pago_em", "Assinatura ativada"),
    ):
        if cadastro.get(campo):
            data = datetime.fromtimestamp(cadastro[campo], timezone.utc).isoformat()
            resultado[(data, rotulo)] = None
    data = data_iso(registro.get("criado_em"))
    if data:
        resultado[(data, "Conta criada")] = None
    try:
        with log.open("rb") as arquivo:
            tamanho = arquivo.seek(0, 2)
            inicio = max(0, tamanho - 262144)
            arquivo.seek(inicio)
            if inicio:
                arquivo.readline()
            for linha in arquivo:
                evento = EVENTO.fullmatch(linha.decode("utf-8", errors="replace").strip())
                if evento and evento["acao"] == "backup":
                    # O markctl escreve "backup diario <slug> -> arquivo".
                    partes = (evento["resto"] or "").split()
                    if evento["slug"] not in ("diario", "deploy") or not partes or partes[0] != registro["slug"]:
                        continue
                    data = data_iso(evento["data"])
                    if data:
                        resultado[(data, ACOES["backup"])] = None
                    continue
                if not evento or evento["slug"] != registro["slug"] or evento["acao"] not in ACOES:
                    continue
                data = data_iso(evento["data"])
                if data and "FALHOU" not in (evento["resto"] or ""):
                    rotulo = ACOES[evento["acao"]]
                    if evento["acao"] == "suspender":
                        rotulo = {"pausa": "Acesso pausado", "bloqueio": "Conta bloqueada"}.get(evento["resto"], rotulo)
                    resultado[(data, rotulo)] = None
    except OSError:
        pass
    ordenados = sorted(resultado, key=lambda item: datetime.fromisoformat(item[0]).astimezone(timezone.utc),
                       reverse=True)
    return [{"data": data, "evento": rotulo} for data, rotulo in ordenados[:20]]


def espaco_usado(pasta):
    if not pasta.is_dir() or pasta.is_symlink():
        return None
    try:
        resultado = subprocess.run(["/usr/bin/du", "-s", "-B1", "-x", "--", str(pasta)],
                                   capture_output=True, text=True, timeout=3, check=True)
        return inteiro(resultado.stdout.split("\t", 1)[0])
    except (OSError, subprocess.SubprocessError):
        return None


def cadastro_detalhe(slug, path):
    if not path.is_file():
        return {}
    campos = {row["name"] for row in consulta(path, "PRAGMA table_info(cadastros)")}
    colunas = ("nome", "whatsapp_contato", "segmento", "segmento_outro", "cargo",
               "verificado_em", "trial_expira_em", "suspenso_em",
               "bloqueio_avisado_em", "aviso_exclusao_em", "exclusao_prevista_em", "pago_em")
    select = ", ".join(campo for campo in colunas if campo in campos)
    return next(iter(consulta(path, f"SELECT {select} FROM cadastros WHERE slug=?", (slug,))), {})


def conta_cobranca(slug, path):
    return next(iter(consulta(path, "SELECT fase, bloqueios, assinatura, vencimento, teste, convertido "
                                   "FROM assinaturas WHERE slug=?", (slug,))), {})


def resumo_cobranca(slug, path, instalado, teste):
    try:
        conta = conta_cobranca(slug, path) if instalado or path is not None else {}
    except (sqlite3.Error, OSError, ValueError):
        return {"situacao": "Consulta indisponível", "vencimentos": []}
    if not conta:
        return {"situacao": "Em teste" if teste else "Sem assinatura registrada", "vencimentos": []}
    if conta["fase"] == "suspenso" or json.loads(conta["bloqueios"]):
        situacao = "Pagamento em atraso"
    elif not conta["assinatura"] or conta["teste"] and not conta["convertido"]:
        situacao = "Aguardando pagamento"
    else:
        situacao = "Assinatura ativa"
    try:
        vencimento = date.fromisoformat(conta["vencimento"])
    except (TypeError, ValueError):
        vencimento = None
    vencimentos = [vencimento.isoformat()] if vencimento and vencimento >= date.today() else []
    return {"situacao": situacao, "vencimentos": vencimentos}


def detalhe(registro, app, banco_cadastro, banco_cobranca, cobranca_instalada):
    slug = registro["slug"]
    cadastro = cadastro_detalhe(slug, banco_cadastro)
    return {
        "slug": slug,
        "empresa": registro["empresa"],
        "vencimento_manual": registro.get("vencimento_manual"),
        "contato": registro.get("responsavel") or cadastro.get("nome"),
        "versao": registro.get("versao"),
        "email": registro.get("email"),
        "whatsapp": cadastro.get("whatsapp_contato"),
        "segmento": cadastro.get("segmento"),
        "segmento_outro": cadastro.get("segmento_outro"),
        "cargo": cadastro.get("cargo"),
        "plano": registro["plano"],
        "numeros": inteiro(registro.get("numeros")),
        "armazenamento_extra": inteiro(registro.get("armaz_extra_10gb")),
        "espaco_usado": espaco_usado(app / "tenants" / slug / "data"),
        "criado_em": data_iso(registro.get("criado_em")),
        "teste_ate": cadastro.get("trial_expira_em"),
        "exclusao_prevista": cadastro.get("exclusao_prevista_em"),
        "cobranca": resumo_cobranca(slug, banco_cobranca, cobranca_instalada, registro["plano"] == "teste"),
        "eventos": eventos(registro, cadastro, app / "logs" / "markctl.log"),
    }


def hora_atual():
    return int(time.time())


def trava_cobranca(instalada, caminho=TRAVA_COBRANCA):
    if not instalada:
        return nullcontext(False)
    from contextlib import contextmanager

    @contextmanager
    def travar():
        import fcntl
        with caminho.open("r+b") as arquivo:
            fcntl.flock(arquivo, fcntl.LOCK_EX)
            yield True

    return travar()
