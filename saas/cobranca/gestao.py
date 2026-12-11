"""Operações de cobrança autenticadas para a gestão SaaS da matriz."""
import time
from decimal import Decimal, InvalidOperation

from asaas import FalhaAsaas, pago
from cobranca import Conflito, EntradaInvalida, Pedido, codigo_assinatura, data_iso, hoje
from encerramento import ABERTAS, impede_exclusao, prazo_baixa, verificar_cobrancas

STATUS_GESTAO = "/interno/gestao/status"
PLANO_GESTAO = "/interno/gestao/plano"
CANCELAR_GESTAO = "/interno/gestao/cancelar"
ROTAS_GESTAO = {STATUS_GESTAO, PLANO_GESTAO, CANCELAR_GESTAO}
QUITADAS = {"RECEIVED_IN_CASH", "DUNNING_RECEIVED"}


def quitada(cobranca):
    return pago(cobranca) or cobranca["status"] in QUITADAS


def valor_decimal(valor):
    try:
        numero = Decimal(str(valor))
        if numero.is_finite() and numero >= 0 and numero == numero.quantize(Decimal("0.01")):
            return numero
    except InvalidOperation:
        pass
    raise FalhaAsaas("O Asaas retornou um valor inválido.")


def data_remota(valor):
    try:
        return data_iso(valor).isoformat()
    except EntradaInvalida:
        raise FalhaAsaas("O Asaas retornou um vencimento inválido.") from None


def conferir_assinatura(remota, conta, referencia):
    if (remota.get("id") != conta["assinatura"] or remota.get("customer") != conta["cliente"]
            or remota.get("externalReference") != referencia or remota.get("cycle") != "MONTHLY"
            or remota.get("deleted") is True or remota.get("status") not in ("ACTIVE", "INACTIVE", "EXPIRED")):
        raise FalhaAsaas("O Asaas retornou uma assinatura fora do vínculo esperado.")
    return remota


def dados_plano(conta):
    return {"plano": conta["plano"], "numeros": conta["numeros"],
            "armazenamento_extra": conta["extra"], "valor_mensal": conta["valor"]}


def revisao_plano(pedido, registro):
    return (pedido.plano, pedido.numeros, pedido.extra) == (registro["plano"], registro["numeros"], registro["extra"])


def processando(cobranca):
    return not quitada(cobranca) and cobranca["status"] != "REFUNDED" and impede_exclusao(cobranca)


class Gestao:
    def __init__(self, config, banco, api):
        self.config = config
        self.banco = banco
        self.api = api

    def dados_assinatura(self, conta, referencia):
        rota = "/subscriptions/" + codigo_assinatura(conta["assinatura"])
        return conferir_assinatura(self.api.requisitar(rota), conta, referencia)

    def cobrancas(self, conta):
        return [] if self.config.simulacao else verificar_cobrancas(self.api, conta)

    def tem_pagamento(self, conta, cobrancas):
        return (bool(conta["convertido"]) or any(quitada(c) for c in cobrancas)
                or (self.config.simulacao and self.banco.tem_confirmacao(conta["assinatura"])))

    def conta_gerenciavel(self, slug):
        conta = self.banco.obter(slug)
        if not conta or conta["assinatura"] in (None, "-"):
            raise Conflito("O cliente precisa ter uma assinatura vinculada.")
        if conta["teste"] and (not conta["convertido"] or conta["liberar_teste"]):
            raise Conflito("Aguarde a conclusão da primeira ativação paga.")
        return conta

    def status(self, slug):
        with self.banco.travar_checkout(slug):
            conta = self.banco.obter(slug)
            cancelamento = self.banco.cancelamento(slug)
            alteracao = self.banco.alteracao_plano(slug)
            resultado = {"slug": slug, "simulacao": self.config.simulacao, "assinatura": None,
                         "proximo_vencimento": None, "vencimentos": [], "pagamento_confirmado": False,
                         "alteracao_pendente": dados_plano(alteracao) if alteracao else None}
            if conta:
                resultado["assinatura"] = dados_plano(conta)
            if cancelamento:
                return resultado | self.resposta_cancelamento(slug, cancelamento) | {"pagamento_confirmado": True}
            if self.banco.encerramento(slug):
                return resultado | {"estado": "encerramento_teste",
                                    "pagamento_confirmado": bool(conta and conta["convertido"])}
            if not conta or not conta["assinatura"]:
                return resultado | {"estado": "sem_assinatura"}
            if conta["assinatura"] == "-":
                return resultado | {"estado": "criacao_pendente"}

            cobrancas = self.cobrancas(conta)
            confirmado = self.tem_pagamento(conta, cobrancas)
            estado = "ativa" if confirmado else "aguardando_pagamento"
            if not self.config.simulacao:
                remota = self.dados_assinatura(conta, f"markcloud-markcrm-{slug}")
                if remota["status"] != "ACTIVE":
                    estado = {"INACTIVE": "inativa", "EXPIRED": "expirada"}[remota["status"]]
                elif remota.get("nextDueDate"):
                    resultado["proximo_vencimento"] = data_remota(remota["nextDueDate"])
            if estado not in ("inativa", "expirada") and any(
                    c["status"] == "OVERDUE" and c.get("deleted") is not True for c in cobrancas):
                estado = "inadimplente"
            if self.config.simulacao and conta["fase"] in ("suspenso", "suspendendo"):
                estado = "inadimplente"
            vencimentos = []
            for c in cobrancas:
                if c["status"] == "PENDING" and c.get("deleted") is not True:
                    data = data_remota(c.get("dueDate"))
                    if data >= hoje().isoformat():
                        vencimentos.append({"data": data, "valor": format(valor_decimal(c.get("value")), ".2f")})
            resultado["vencimentos"] = sorted(vencimentos, key=lambda item: item["data"])
            return resultado | {"estado": estado, "pagamento_confirmado": confirmado}

    def alterar_plano(self, slug, dados):
        if not {"plano", "numeros", "armazenamento_extra"} <= dados.keys():
            raise EntradaInvalida("Informe plano, números e armazenamento_extra.")
        pedido = Pedido.montar(self.config, {"slug": slug, "plano": dados["plano"], "numeros": dados["numeros"],
                                             "armazenamento_extra": dados["armazenamento_extra"]})
        if pedido.valor <= 0:
            raise EntradaInvalida("Escolha um plano pago.")
        with self.banco.travar_checkout(slug):
            conta = self.conta_gerenciavel(slug)
            if self.banco.cancelamento(slug) or self.banco.encerramento(slug):
                raise Conflito("A assinatura está em encerramento.")
            pendente = self.banco.alteracao_plano(slug)
            primeira = pendente is None
            if pendente and not revisao_plano(pedido, pendente):
                raise Conflito("Repita a alteração pendente antes de pedir outra.")
            if not self.tem_pagamento(conta, self.cobrancas(conta)):
                raise Conflito("O primeiro pagamento ainda não foi confirmado.")
            remota = None
            if not self.config.simulacao:
                remota = self.dados_assinatura(conta, pedido.referencia)
                if remota["status"] != "ACTIVE":
                    raise Conflito("A assinatura não está ativa.")

            if not pendente:
                self.banco.reservar_alteracao(pedido)
                pendente = self.banco.alteracao_plano(slug)
            if remota is not None:
                self.atualizar_asaas(conta, pedido.referencia, remota, pendente, primeira)
            self.banco.concluir_alteracao(slug)
            return {"slug": slug, "simulacao": self.config.simulacao,
                    "assinatura": dados_plano(pendente), "aplicacao": "proximas_faturas_a_gerar"}

    def atualizar_asaas(self, conta, referencia, remota, pendente, primeira):
        valor = Decimal(pendente["valor"])
        descricao = pendente["descricao"]
        if valor_decimal(remota.get("value")) != valor or remota.get("description") != descricao:
            try:
                resposta = self.api.requisitar(
                    "/subscriptions/" + codigo_assinatura(conta["assinatura"]),
                    {"value": float(valor), "description": descricao, "updatePendingPayments": False},
                    metodo="PUT", timeout=8,
                )
            except FalhaAsaas as erro:
                if primeira and erro.status in (400, 422):
                    self.banco.descartar_alteracao(conta["slug"])
                raise
            atual = conferir_assinatura(resposta, conta, referencia)
            if (atual["status"] != "ACTIVE" or valor_decimal(atual.get("value")) != valor
                    or atual.get("description") != descricao):
                raise FalhaAsaas("O Asaas ainda não confirmou o novo plano.")

    def cancelar(self, slug, confirmar):
        if confirmar != slug:
            raise EntradaInvalida("Confirme o cancelamento com o mesmo slug.")
        with self.banco.travar_checkout(slug):
            conta = self.conta_gerenciavel(slug)
            cancelamento = self.banco.cancelamento(slug)
            if cancelamento and cancelamento["concluido"]:
                return self.resposta_cancelamento(slug, cancelamento)
            cobrancas = self.cobrancas(conta)
            if not cancelamento:
                if not self.tem_pagamento(conta, cobrancas):
                    raise Conflito("O primeiro pagamento ainda não foi confirmado.")
                if self.banco.alteracao_plano(slug):
                    raise Conflito("Confirme a alteração de plano pendente antes de cancelar.")
                self.banco.reservar_cancelamento(slug)
                cancelamento = self.banco.cancelamento(slug)

            if self.config.simulacao:
                self.banco.concluir_cancelamento(slug, conta["versao"])
            elif not any(processando(c) for c in cobrancas):
                self.encerrar_asaas(conta, cobrancas, cancelamento)
            return self.resposta_cancelamento(slug, self.banco.cancelamento(slug))

    def encerrar_asaas(self, conta, cobrancas, cancelamento):
        slug = conta["slug"]
        abertas = [c for c in cobrancas if c["status"] in ABERTAS and c.get("deleted") is not True]
        boleto = conta["meio"] != "PIX" or any(c.get("billingType") != "PIX" for c in abertas)
        if cancelamento["conferir_apos"] is None:
            self.api.cancelar_assinatura(conta["assinatura"], f"markcloud-markcrm-{slug}")
            self.banco.confirmar_baixa(slug, prazo_baixa(int(time.time()), boleto))
        elif abertas:
            for cobranca in abertas:
                self.api.cancelar_cobranca(cobranca["id"])
            self.banco.confirmar_baixa(slug, prazo_baixa(int(time.time()), boleto))
        elif int(time.time()) >= cancelamento["conferir_apos"]:
            self.banco.concluir_cancelamento(slug, conta["versao"])

    def resposta_cancelamento(self, slug, cancelamento):
        concluido = bool(cancelamento["concluido"])
        data = cancelamento["conferir_apos"] if not concluido else None
        return {"slug": slug, "simulacao": self.config.simulacao,
                "estado": "cancelada" if concluido else "cancelamento_pendente",
                "exclusao_autorizada": concluido and not self.config.simulacao,
                "repetir_a_partir_de": data}
