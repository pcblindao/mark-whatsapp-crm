
"""Encerramento de testes. Autoriza a exclusão só após a baixa e a conferência."""
import time
from datetime import date, datetime, timedelta

from asaas import FalhaAsaas
from cobranca import BRASILIA, codigo_assinatura, identificador

ABERTAS = ("PENDING", "OVERDUE")
CONFIRMADAS = ("CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED")


def feriados_bancarios(ano):
    # Páscoa gregoriana, algoritmo de Meeus/Jones/Butcher.
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    pascoa = date(ano, mes, dia + 1)
    fixos = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)}
    ultimo = date(ano, 12, 31)
    ultimo -= timedelta(days=max(0, ultimo.weekday() - 4))
    return {date(ano, mes, dia) for mes, dia in fixos} | {ultimo} | {
        pascoa + timedelta(days=distancia) for distancia in (-48, -47, -2, 60)
    }


def prazo_baixa(agora, boleto):
    if not boleto:
        return agora + 15
    dia = datetime.fromtimestamp(agora, BRASILIA).date()
    faltam = 2
    while faltam:
        dia += timedelta(days=1)
        if dia.weekday() < 5 and dia not in feriados_bancarios(dia.year):
            faltam -= 1
    fim = datetime.combine(dia + timedelta(days=1), datetime.min.time(), BRASILIA)
    return int(fim.timestamp())


def verificar_cobrancas(api, conta):
    cobrancas = api.pagamentos_para_encerramento(conta["assinatura"])
    for cobranca in cobrancas:
        identificador(cobranca.get("id"), r"pay_[a-zA-Z0-9_-]{1,100}", "cobrança")
        if (cobranca.get("subscription") != conta["assinatura"]
                or cobranca.get("customer") != conta["cliente"]):
            raise FalhaAsaas("A lista contém uma cobrança fora da assinatura vinculada.")
        if not isinstance(cobranca.get("status"), str):
            raise FalhaAsaas("O Asaas retornou uma cobrança sem situação válida.")
    return cobrancas


def impede_exclusao(cobranca):
    # Pendente/vencida sem indício de pagamento é a única situação cancelável.
    return (cobranca.get("status") not in ABERTAS or bool(cobranca.get("confirmedDate"))
            or bool(cobranca.get("paymentDate")) or bool(cobranca.get("clientPaymentDate")))


def recuperar_pendente(banco, api, conta, referencia):
    candidatas = list(api.listar("/subscriptions", externalReference=referencia, includeDeleted="true"))
    if not candidatas:
        # A tentativa excedeu o prazo sem resultado. A ausência na lista não prova que nunca foi criada.
        return conta
    if len(candidatas) != 1:
        raise FalhaAsaas("Há mais de uma assinatura vinculada à referência do teste.")
    remota = candidatas[0]
    if remota.get("externalReference") != referencia or remota.get("customer") != conta["cliente"]:
        raise FalhaAsaas("A assinatura encontrada não pertence ao teste.")
    banco.trocar_id(conta["slug"], "assinatura", "-", codigo_assinatura(remota.get("id")))
    return banco.obter(conta["slug"])


def verificar_exclusao(config, banco, api, slug):
    with banco.travar_checkout(slug):
        conta = banco.obter(slug)
        convertido = bool(conta and conta["convertido"])
        negada = {"teste_convertido": convertido, "exclusao_autorizada": False}
        if convertido or (conta and not conta["teste"]):
            return negada
        if config.ambiente == "producao" and config.simulacao:
            return negada

        referencia = f"markcloud-markcrm-{slug}"
        if conta and conta["assinatura"] == "-":
            conta = recuperar_pendente(banco, api, conta, referencia)
            if conta["assinatura"] == "-":
                return negada

        assinatura = conta["assinatura"] if conta else None
        versao = conta["versao"] if conta else None
        agora = int(time.time())
        if not assinatura:
            # A reserva de assinatura é gravada antes do POST ao Asaas.
            banco.bloquear_checkout(slug)
            banco.agendar_conferencia_encerramento(slug, agora)
        else:
            if banco.tem_confirmacao(assinatura):
                return negada
            cobrancas = verificar_cobrancas(api, conta)
            if any(impede_exclusao(cobranca) for cobranca in cobrancas):
                if any(cobranca.get("status") in CONFIRMADAS for cobranca in cobrancas):
                    banco.registrar_confirmacao(conta, agora)
                return negada
            abertas = [c for c in cobrancas if c.get("deleted") is not True]
            encerramento = banco.encerramento(slug)
            if not encerramento or encerramento["conferir_apos"] is None:
                # Feche o checkout antes de cancelar. Preserve a marca se a chamada for inconclusiva.
                boleto = conta["meio"] != "PIX" or any(
                    c.get("billingType") not in ("PIX", "CREDIT_CARD", "DEBIT_CARD") for c in cobrancas
                )
                banco.bloquear_checkout(slug, boleto)
                if banco.tem_confirmacao(assinatura):
                    return negada
                api.cancelar_assinatura(assinatura, referencia)
                fechamento = int(time.time())
                boleto = banco.encerramento(slug)["boleto"]
                banco.agendar_conferencia_encerramento(slug, prazo_baixa(fechamento, boleto))
                # Se houver pagamento ou cancelamento assíncrono, a próxima consulta precisa observá-lo.
                return negada
            if abertas:
                # O Asaas normalmente remove as faturas junto com a assinatura.
                # Se sobrar alguma, encerre-a e refaça a janela de conferência.
                boleto = any(c.get("billingType") not in ("PIX", "CREDIT_CARD", "DEBIT_CARD") for c in abertas)
                banco.bloquear_checkout(slug, boleto)
                if banco.tem_confirmacao(assinatura):
                    return negada
                boleto = banco.encerramento(slug)["boleto"]
                for fatura in abertas:
                    banco.agendar_conferencia_encerramento(slug, prazo_baixa(int(time.time()), boleto))
                    try:
                        api.cancelar_cobranca(fatura["id"])
                    finally:
                        # Um timeout também pode ter cancelado a fatura no Asaas.
                        banco.agendar_conferencia_encerramento(slug, prazo_baixa(int(time.time()), boleto))
                return negada

        autorizada = banco.autorizar_exclusao(slug, versao, agora)
        return {"teste_convertido": False, "exclusao_autorizada": autorizada}
