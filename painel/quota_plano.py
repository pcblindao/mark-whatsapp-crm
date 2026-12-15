"""Validação local dos limites entregues pela matriz ao volume da conta."""
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

ARQUIVO = Path("/data/quota-plano.json")

# Piso conhecido para o intervalo sem arquivo da matriz. A imagem do painel
# não leva o catálogo do host. O teste de contrato compara ambos.
FRANQUIA_GRATIS = dict(usuarios_incluidos=1, contatos_incluidos=500, agendas_incluidas=1,
                        numeros_incluidos=1, disco_limite_bytes=500_000_000)
MODULOS_GRATIS = ("crm", "tarefas", "contatos", "agenda", "ia", "oficial")


def documento():
    slugs = (os.getenv("MARK_TENANT_SLUG"), os.getenv("SLUG"))
    gratis = os.getenv("MARK_PLANO") == "gratis"
    if "marcos" in slugs or (not any(slugs) and not gratis):
        return {}
    try:
        doc = json.loads(ARQUIVO.read_bytes())
        if not isinstance(doc, dict):
            raise ValueError
    except FileNotFoundError:
        doc = {}
    except (OSError, ValueError, AttributeError):
        raise ValueError("Não foi possível conferir os limites do plano. Tente novamente.") from None
    if gratis:
        # Ausência ou entrega parcial nunca transforma uma conta por uso em legado.
        for campo, base in FRANQUIA_GRATIS.items():
            if doc.get(campo) is None:
                doc[campo] = base
    return doc


def limite(campo):
    n = documento().get(campo)
    if n is not None and (type(n) is not int or n < 1):
        raise ValueError("Não foi possível conferir os limites do plano. Tente novamente.")
    return n


def consumir_prospeccao(db, mes, tipo):
    """Debita na mesma transação da busca ou da inclusão da empresa."""
    teto = limite("prospeccao_" + tipo)
    atual = db.execute("SELECT usos FROM prospeccao_cota WHERE mes=? AND tipo=?", (mes, tipo)).fetchone()
    if teto is not None:
        singular, plural = ("busca mensal", "buscas mensais") if tipo == "buscas" else ("novo contato mensal", "novos contatos mensais")
        validar(teto, atual[0] if atual else 0, singular, plural)
    db.execute("""INSERT INTO prospeccao_cota VALUES(?,?,1)
                  ON CONFLICT(mes,tipo) DO UPDATE SET usos=usos+1""", (mes, tipo))


@contextmanager
def inclusao(campo):
    n = limite(campo)
    if n is None:
        yield None
        return
    import fcntl
    with ARQUIVO.with_name("." + campo + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield limite(campo)


def validar(n, usados, singular, plural):
    if usados >= n:
        raise ValueError(f"Seu plano inclui {n} {singular if n == 1 else plural}. Peça a ampliação pelo WhatsApp em Configurações → Módulos.")


def usuarios_usados(acessos, gestao):
    try:
        pessoas = json.loads(Path(acessos).read_bytes())["pessoas"]
    except FileNotFoundError:
        pessoas = []
    # Gestão cria espelhos técnicos dos perfis de Acessos. Conte a pessoa uma vez.
    espelhos = {"ac:" + p["id"] for p in pessoas}
    # Chaves de integração têm usuários técnicos com senha aleatória.
    integracoes = Path(os.getenv("PAINEL_INTEGRACOES_DB", Path(acessos).with_name("integracoes.db")))
    if integracoes.is_file():
        with closing(sqlite3.connect(integracoes.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            espelhos.update("api_" + chave[:16] for chave, in db.execute(
                "SELECT id FROM api_keys WHERE owner_uid IS NOT NULL"))
    usados = 1 + sum(bool(p.get("ativo")) for p in pessoas)
    if Path(gestao).is_file():
        with closing(sqlite3.connect(Path(gestao).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            usados += sum(nome not in espelhos for nome, in db.execute(
                "SELECT username FROM users WHERE enabled=1 AND username!='__painel__'"))
    return usados


def conferir_usuarios(n, acessos, gestao):
    if n is not None:
        validar(n, usuarios_usados(acessos, gestao), "usuário", "usuários")


@contextmanager
def numero(alvo, contas, situacao, oficiais, *, substituir=False):
    with inclusao("numeros_incluidos") as n:
        if n is not None:
            # Um aparelho identificado pode reconectar mesmo depois de uma redução.
            def estado(aid):
                status = situacao(aid)
                if type(status.get("logged_in")) is not bool or type(status.get("active")) is not bool:
                    raise ValueError("Não foi possível conferir os números conectados. Tente novamente.")
                return status
            if alvo is None or substituir or not estado(alvo)["logged_in"]:
                usados = len(oficiais())
                for aid in contas:
                    if aid != alvo:
                        atual = estado(aid)
                        usados += int(atual["logged_in"] or atual["active"])
                validar(n, usados, "número de WhatsApp", "números de WhatsApp")
        yield
