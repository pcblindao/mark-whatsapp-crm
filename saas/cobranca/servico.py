
"""Webhook Asaas e aplicação da carência no Mark CRM."""
import hmac
import json
import logging
import os
import sqlite3
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, time as hora, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from asaas import Asaas, FalhaAsaas, criar_assinatura, pago
from encerramento import verificar_exclusao
from cobranca import (BRASILIA, SLUG, Banco, Config, Conflito, EntradaInvalida, Pedido,
                      codigo_assinatura, codigo_cliente, data_iso, identificador, ler_tenant)
from gestao import CANCELAR_GESTAO, PLANO_GESTAO, ROTAS_GESTAO, STATUS_GESTAO, Gestao

WEBHOOK = "/webhooks/asaas"
CHECKOUT = "/interno/checkout"
STATUS = "/interno/status"
CONFIRMACOES = {"PAYMENT_CONFIRMED", "PAYMENT_RECEIVED", "PAYMENT_RECEIVED_IN_CASH", "PAYMENT_DUNNING_RECEIVED"}
EVENTOS = CONFIRMACOES | {"PAYMENT_CREATED", "PAYMENT_OVERDUE", "PAYMENT_UPDATED",
                         "PAYMENT_DELETED", "PAYMENT_RESTORED", "PAYMENT_REFUNDED"}
MAX_CORPO = 65536
LOG = logging.getLogger("cobranca")


def receber_evento(banco, evento):
    nome = evento.get("event")
    if not isinstance(nome, str):
        raise EntradaInvalida("Evento inválido.")
    if nome not in EVENTOS:
        return
    pagamento = evento.get("payment")
    if not isinstance(pagamento, dict):
        raise EntradaInvalida("Cobrança ausente.")
    if not pagamento.get("subscription"):
        return
    banco.sinalizar(
        identificador(evento.get("id"), r"[a-zA-Z0-9_&.-]{1,160}", "evento"),
        codigo_assinatura(pagamento["subscription"]), codigo_cliente(pagamento.get("customer")),
        confirmado=nome in CONFIRMACOES,
    )


@contextmanager
def trava_markctl(config):
    if config.simulacao:
        yield
        return
    import fcntl

    arquivo = config.banco.with_name("markctl.lock")
    with arquivo.open("a", encoding="utf-8") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        yield


class Conciliador:
    def __init__(self, config, banco, api):
        self.config = config
        self.banco = banco
        self.api = api

    def acionar(self, comando, slug):
        identificador(slug, SLUG, "slug")
        if self.config.simulacao:
            LOG.info("Simulação: %s %s", comando, slug)
            return
        subprocess.run(
            [*self.config.markctl, comando, slug], check=True, timeout=180,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        LOG.info("markctl %s concluído para %s", comando, slug)

    def situacao(self, slug):
        estado = ler_tenant(self.config, slug).get("estado")
        if estado not in {"ativo", "suspenso"}:
            raise Conflito("Estado do cliente indisponível no registro.")
        return estado

    def reconciliar(self, conta, agora):
        if self.banco.cancelamento(conta["slug"]):
            self.banco.atualizar(conta, revisar=None)
            return
        encerramento = self.banco.encerramento(conta["slug"])
        if encerramento and encerramento["autorizado"]:
            if self.banco.tem_confirmacao(conta["assinatura"]):
                LOG.error("Pagamento informado após autorizar a exclusão de %s. Confira no Asaas.", conta["slug"])
            self.banco.atualizar(conta, revisar=None)
            return
        consultar = self.api.pagamentos_para_encerramento if encerramento else self.api.pagamentos
        cobrancas = consultar(conta["assinatura"])
        pagas, atrasadas, prazos = set(), set(), []
        for c in cobrancas:
            if (not isinstance(c.get("status"), str)
                    or c.get("subscription", conta["assinatura"]) != conta["assinatura"]
                    or c.get("customer", conta["cliente"]) != conta["cliente"]):
                raise FalhaAsaas("A cobrança retornada não pertence à assinatura vinculada.")
            codigo = identificador(c.get("id"), r"pay_[a-zA-Z0-9_-]{1,100}", "cobrança")
            if pago(c):
                pagas.add(codigo)
            if c.get("status") == "OVERDUE" and c.get("deleted") is not True:
                data = data_iso(c.get("dueDate")) + timedelta(days=self.config.carencia + 1)
                limite = datetime.combine(data, hora.min, BRASILIA)
                if limite <= agora:
                    atrasadas.add(codigo)
                else:
                    prazos.append(int(limite.timestamp()))

        anterior = set(json.loads(conta["bloqueios"]))
        bloqueios = (anterior - pagas) | atrasadas
        fase = conta["fase"]
        convertido = bool(conta["convertido"])
        liberar_teste = bool(conta["liberar_teste"])
        primeira_confirmacao = conta["teste"] and not convertido and bool(pagas)
        if primeira_confirmacao:
            convertido = liberar_teste = True

        with trava_markctl(self.config), self.banco.travar_checkout(conta["slug"]):
            if self.banco.cancelamento(conta["slug"]):
                return
            atual = self.banco.encerramento(conta["slug"])
            if atual and (not encerramento or atual["autorizado"]):
                return
            if atual and not liberar_teste:
                # O fluxo de encerramento só permite a primeira ativação por pagamento.
                self.banco.atualizar(conta, revisar=None)
                return
            if not self.banco.atualizar(conta, convertido=convertido, liberar_teste=liberar_teste):
                return
            if bloqueios:
                if fase != "suspenso":
                    estado = "ativo" if self.config.simulacao else self.situacao(conta["slug"])
                    bloqueio_manual = fase == "ativo" and estado == "suspenso" and not liberar_teste
                    if bloqueio_manual:
                        self.banco.atualizar(conta, revisar=min(prazos, default=None))
                        return
                    if not self.banco.atualizar(conta, fase="suspendendo", bloqueios=json.dumps(sorted(bloqueios))):
                        return
                    if estado == "ativo" or fase == "suspendendo":
                        self.acionar("suspender", conta["slug"])
                fase = "suspenso"
            elif fase != "ativo" or liberar_teste:
                self.acionar("reativar", conta["slug"])
                fase = "ativo"
                liberar_teste = False
            self.banco.atualizar(
                conta, fase=fase, bloqueios=json.dumps(sorted(bloqueios)),
                liberar_teste=liberar_teste, revisar=min(prazos, default=None),
            )

    def rodar(self, parar):
        while not parar.is_set():
            agora = datetime.now(BRASILIA)
            try:
                for conta in self.banco.prontas(int(agora.timestamp())):
                    if parar.is_set():
                        return
                    try:
                        self.reconciliar(conta, agora)
                    except (EntradaInvalida, Conflito, FalhaAsaas, sqlite3.Error,
                            OSError, OverflowError, subprocess.SubprocessError) as erro:
                        detalhe = str(erro) if isinstance(erro, (Conflito, FalhaAsaas)) else type(erro).__name__
                        LOG.error("Falha ao conferir a cobrança de %s (%s). Nova tentativa em 60 s.",
                                  conta["slug"], detalhe)
                        self.banco.atualizar(conta, revisar=int(time.time()) + 60)
            except sqlite3.Error:
                LOG.error("Banco de cobrança indisponível. Nova tentativa em 15 s.")
            parar.wait(15)


def token_valido(headers, nome, esperado):
    recebidos = headers.get_all(nome) or []
    return bool(esperado and len(recebidos) == 1
                and hmac.compare_digest(recebidos[0].encode("utf-8"), esperado.encode("utf-8")))


def criar_servidor(config, banco, api):
    gestao = Gestao(config, banco, api)

    class Receptor(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, formato, *args):
            # A URL da requisição e os dados do pagador ficam fora dos logs.
            return

        def responder(self, status, dados):
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def ler_json(self):
            tamanhos = self.headers.get_all("Content-Length") or []
            if (len(tamanhos) != 1 or self.headers.get("Transfer-Encoding")
                    or not tamanhos[0].isascii() or not tamanhos[0].isdigit()
                    or len(tamanhos[0]) > 6 or not 0 < int(tamanhos[0]) <= MAX_CORPO):
                raise EntradaInvalida("Tamanho de requisição inválido.")
            if self.headers.get_content_type() != "application/json":
                raise EntradaInvalida("Envie application/json.")
            try:
                dados = json.loads(self.rfile.read(int(tamanhos[0])))
            except (ValueError, RecursionError):
                raise EntradaInvalida("JSON inválido.") from None
            if not isinstance(dados, dict):
                raise EntradaInvalida("Envie um objeto JSON.")
            return dados

        def do_POST(self):
            if self.path == WEBHOOK:
                cabecalho, token = "asaas-access-token", config.token_webhook
            elif self.path in {CHECKOUT, STATUS} and config.token_checkout:
                cabecalho, token = "X-MarkCloud-Token", config.token_checkout
            elif self.path in ROTAS_GESTAO and config.token_gestao:
                cabecalho, token = "X-MarkCloud-Token", config.token_gestao
            else:
                self.responder(404, {"erro": "Rota inexistente."})
                return
            if not token_valido(self.headers, cabecalho, token):
                self.responder(403, {"erro": "Acesso negado."})
                return
            try:
                dados = self.ler_json()
                if self.path == WEBHOOK:
                    receber_evento(banco, dados)
                    resultado = {"ok": True}
                elif self.path == CHECKOUT:
                    resultado = criar_assinatura(config, banco, api, Pedido.montar(config, dados),
                                                dados.get("cliente_asaas"), dados.get("pagador"))
                elif self.path in ROTAS_GESTAO:
                    slug = identificador(dados.get("slug"), SLUG, "slug")
                    if self.path == STATUS_GESTAO:
                        resultado = gestao.status(slug)
                    elif self.path == PLANO_GESTAO:
                        resultado = gestao.alterar_plano(slug, dados)
                    elif self.path == CANCELAR_GESTAO:
                        resultado = gestao.cancelar(slug, dados.get("confirmar"))
                else:
                    slug = identificador(dados.get("slug"), SLUG, "slug")
                    final = dados.get("verificar_exclusao", False)
                    if type(final) is not bool:
                        raise EntradaInvalida("verificar_exclusao deve ser verdadeiro ou falso.")
                    if final:
                        # O verificador do cadastro já segura a trava global do markctl.
                        resultado = verificar_exclusao(config, banco, api, slug)
                    else:
                        conta = banco.obter(slug)
                        resultado = {"teste_convertido": bool(conta and conta["convertido"])}
            except EntradaInvalida as erro:
                self.responder(400, {"erro": str(erro)})
            except Conflito as erro:
                self.responder(409, {"erro": str(erro)})
            except FalhaAsaas as erro:
                self.responder(502, {"erro": str(erro)})
            except (sqlite3.Error, OSError, ValueError):
                LOG.error("Não foi possível processar a requisição de cobrança.")
                self.responder(503, {"erro": "Cobrança temporariamente indisponível."})
            else:
                self.responder(200, resultado)

    return ThreadingHTTPServer((config.bind, config.porta), Receptor)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = Config.carregar()
        if not 32 <= len(config.token_webhook) <= 255 or any(c.isspace() for c in config.token_webhook):
            raise EntradaInvalida("Configure ASAAS_WEBHOOK_TOKEN com 32 a 255 caracteres, sem espaços.")
        if config.token_checkout and (len(config.token_checkout) < 32
                                      or any(c.isspace() for c in config.token_checkout)
                                      or config.token_checkout in {config.token_webhook, config.chave}):
            raise EntradaInvalida("Use um token interno distinto, com pelo menos 32 caracteres.")
        if config.token_gestao and (len(config.token_gestao) < 32
                                   or any(c.isspace() for c in config.token_gestao)
                                   or config.token_gestao in {config.token_checkout, config.token_webhook, config.chave}):
            raise EntradaInvalida("Use um token de gestão distinto, com pelo menos 32 caracteres.")
        if not config.chave or config.chave == config.token_webhook:
            raise EntradaInvalida("Configure ASAAS_API_KEY separadamente do token do webhook.")
        if not config.simulacao and os.name != "posix":
            raise EntradaInvalida("O modo real requer o host Linux do markctl.")
        if os.name == "posix":
            os.umask(0o077)
        config.banco.parent.mkdir(parents=True, exist_ok=True)
        banco, api = Banco(config.banco), Asaas(config)
        parar = threading.Event()
        conciliador = threading.Thread(target=Conciliador(config, banco, api).rodar, args=(parar,), daemon=True)
        with criar_servidor(config, banco, api) as servidor:
            LOG.info("Cobrança Asaas em %s. Simulação do markctl: %s.", config.ambiente, config.simulacao)
            conciliador.start()
            try:
                servidor.serve_forever()
            finally:
                parar.set()
    except (ValueError, OSError, sqlite3.Error) as erro:
        if isinstance(erro, EntradaInvalida):
            LOG.error("%s", erro)
        else:
            LOG.error("Não foi possível iniciar a cobrança (%s).", type(erro).__name__)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
