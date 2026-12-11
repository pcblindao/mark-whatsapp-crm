
"""Cliente da API Asaas e criação repetível da assinatura mensal."""
import json
import re
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cobranca import (Conflito, EntradaInvalida, codigo_assinatura, codigo_cliente,
                      hoje, identificador)

BASES = {
    "sandbox": "https://api-sandbox.asaas.com/v3",
    "producao": "https://api.asaas.com/v3",
}
PAGO = {"RECEIVED", "CONFIRMED"}
RECUSAS = {400, 401, 403, 404, 422}


class FalhaAsaas(RuntimeError):
    def __init__(self, mensagem, status=None):
        super().__init__(mensagem)
        self.status = status


class SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Asaas:
    def __init__(self, config):
        self.base = BASES[config.ambiente]
        self.chave = config.chave
        self.http = build_opener(SemRedirecionamento())

    def requisitar(self, rota, dados=None, *, metodo=None, timeout=None):
        if not self.chave:
            raise FalhaAsaas("Configure ASAAS_API_KEY neste ambiente.")
        corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
        pedido = Request(self.base + rota, data=corpo, method=metodo, headers={
            "access_token": self.chave, "User-Agent": "MarkCloud-Cobranca/1",
            "Content-Type": "application/json", "Accept": "application/json",
        })
        try:
            with self.http.open(pedido, timeout=timeout or (60 if corpo else 15)) as resposta:
                bruto = resposta.read()
                resultado = {} if metodo == "DELETE" and not bruto else json.loads(bruto)
        except HTTPError as erro:
            erro.close()
            raise FalhaAsaas(f"Asaas retornou HTTP {erro.code}.", erro.code) from None
        except (URLError, OSError, ValueError):
            raise FalhaAsaas("Não foi possível confirmar a resposta do Asaas.") from None
        if not isinstance(resultado, dict):
            raise FalhaAsaas("Resposta inesperada do Asaas.")
        return resultado

    def listar(self, rota, **filtros):
        offset = 0
        while True:
            dados = self.requisitar(rota + "?" + urlencode(filtros | {"offset": offset, "limit": 100}))
            itens, mais = dados.get("data"), dados.get("hasMore")
            if (not isinstance(itens, list) or type(mais) is not bool
                    or any(not isinstance(item, dict) for item in itens)):
                raise FalhaAsaas("Listagem inválida do Asaas.")
            yield from itens
            if not mais:
                return
            if not itens:
                raise FalhaAsaas("Paginação inválida do Asaas.")
            offset += len(itens)

    def pagamentos(self, assinatura):
        return list(self.listar(f"/subscriptions/{codigo_assinatura(assinatura)}/payments"))

    def pagamentos_para_encerramento(self, assinatura):
        # Este filtro continua disponível após a remoção da assinatura.
        return list(self.listar("/payments", subscription=codigo_assinatura(assinatura)))

    def cancelar_assinatura(self, assinatura, referencia):
        try:
            resposta = self.requisitar(f"/subscriptions/{codigo_assinatura(assinatura)}",
                                       metodo="DELETE", timeout=8)
        except FalhaAsaas as erro:
            if erro.status != 404:
                raise
        else:
            if resposta.get("id") == assinatura and resposta.get("deleted") is True:
                return
        # Depois de timeout, 404 sozinho não prova que a assinatura foi removida.
        for removida in self.listar("/subscriptions", externalReference=referencia, deletedOnly="true"):
            if removida.get("id") == assinatura and removida.get("externalReference") == referencia:
                return
        raise FalhaAsaas("O Asaas não confirmou o cancelamento da assinatura.")

    def cancelar_cobranca(self, cobranca):
        codigo = identificador(cobranca, r"pay_[a-zA-Z0-9_-]{1,100}", "cobrança")
        try:
            resposta = self.requisitar(f"/payments/{codigo}", metodo="DELETE", timeout=8)
        except FalhaAsaas as erro:
            if erro.status != 404:
                raise
            # A próxima listagem ainda precisa confirmar que a cobrança deixou de estar aberta.
            return
        if resposta and (resposta.get("id") != codigo or resposta.get("deleted") is not True):
            raise FalhaAsaas("O Asaas não confirmou o cancelamento da cobrança.")


def pago(cobranca):
    # No Pix, aguarde o recebimento para evitar liberar por uma confirmação sob análise.
    status = cobranca.get("status")
    return (isinstance(status, str) and status in PAGO
            and (cobranca.get("billingType") != "PIX" or status == "RECEIVED"))


def validar_pagador(dados):
    if not isinstance(dados, dict):
        raise EntradaInvalida("Informe cliente_asaas ou os dados do pagador.")
    nome = dados.get("nome")
    if not isinstance(nome, str) or not 1 <= len(nome.strip()) <= 150:
        raise EntradaInvalida("Informe o nome do pagador.")
    documento = dados.get("cpf_cnpj")
    if not isinstance(documento, str) or not re.fullmatch(r"[0-9./-]{11,18}", documento):
        raise EntradaInvalida("Informe CPF ou CNPJ.")
    documento = re.sub(r"\D", "", documento)
    identificador(documento, r"[0-9]{11}|[0-9]{14}", "CPF ou CNPJ")
    pagador = {"name": nome.strip(), "cpfCnpj": documento}
    if dados.get("email") is not None:
        pagador["email"] = identificador(dados["email"], r"[^@\s]{1,150}@[^@\s.]+[.][^@\s]{1,100}", "e-mail")
    return pagador


def resolver_id(banco, api, slug, campo, rota, filtros, corpo, validar):
    anterior = banco.obter(slug)[campo]
    if anterior not in (None, "-"):
        return validar({"id": anterior}, recuperando=False)
    remotos = list(api.listar(rota, **filtros))
    if len(remotos) > 1:
        raise Conflito("Há registros duplicados no Asaas. Confira pelo código de referência.")
    if remotos:
        novo = validar(remotos[0], recuperando=True)
        banco.trocar_id(slug, campo, anterior, novo)
    elif anterior is None and banco.trocar_id(slug, campo, None, "-"):
        try:
            novo = validar(api.requisitar(rota, corpo), recuperando=False)
        except FalhaAsaas as erro:
            if erro.status in RECUSAS:
                banco.trocar_id(slug, campo, "-", None)
            raise
        banco.trocar_id(slug, campo, "-", novo)

    atual = banco.obter(slug)[campo]
    if atual in (None, "-"):
        raise Conflito("Criação pendente de confirmação no Asaas. Consulte pela referência antes de repetir.")
    return validar({"id": atual}, recuperando=False)


def liberar_tentativa(banco, api, pedido):
    """Libera a reserva local após confirmar que a tentativa não criou um registro."""
    with banco.travar_checkout(pedido.slug):
        if banco.encerramento(pedido.slug):
            raise Conflito("O teste está em encerramento e o checkout foi bloqueado.")
        return _liberar_tentativa(banco, api, pedido)


def _liberar_tentativa(banco, api, pedido):
    conta = banco.obter(pedido.slug)
    if not conta:
        raise Conflito("Este slug ainda não tem um pedido registrado.")
    campos = {"cliente": "/customers", "assinatura": "/subscriptions"}
    for campo, rota in campos.items():
        if conta[campo] != "-":
            continue
        filtros = {"externalReference": pedido.referencia}
        if campo == "assinatura":
            filtros["includeDeleted"] = "true"
        if next(api.listar(rota, **filtros), None) is not None:
            raise Conflito("O Asaas encontrou um registro. Reabra o checkout para reaproveitá-lo.")
        if banco.trocar_id(pedido.slug, campo, "-", None):
            return campo
    raise Conflito("Não há tentativa pendente para liberar.")


def criar_assinatura(config, banco, api, pedido, cliente=None, dados_pagador=None):
    with banco.travar_checkout(pedido.slug):
        if banco.cancelamento(pedido.slug):
            raise Conflito("A assinatura está em cancelamento ou foi cancelada.")
        if banco.encerramento(pedido.slug):
            raise Conflito("O teste está em encerramento e o checkout foi bloqueado.")
        return _criar_assinatura(config, banco, api, pedido, cliente, dados_pagador)


def _criar_assinatura(config, banco, api, pedido, cliente, dados_pagador):
    if config.ambiente == "producao" and config.simulacao:
        raise Conflito("A criação no Asaas de produção depende de ativar o modo real.")
    if not config.chave:
        raise FalhaAsaas("Configure ASAAS_API_KEY neste ambiente.")
    if cliente is not None:
        codigo_cliente(cliente)
    if cliente is not None and dados_pagador is not None:
        raise EntradaInvalida("Informe cliente_asaas ou pagador, em um único campo.")
    pagador = validar_pagador(dados_pagador) if dados_pagador is not None else None
    pedido.conferir_tenant(config)
    conta = banco.obter(pedido.slug)
    if conta is None:
        if pedido.vencimento < hoje():
            raise EntradaInvalida("O primeiro vencimento deve ser hoje ou no futuro.")
        if cliente is None and pagador is None:
            raise EntradaInvalida("Informe cliente_asaas ou pagador para o primeiro acesso.")
        conta = banco.reservar(pedido)

    # Uma segunda visita abre a fatura existente mesmo se a data inicial já passou.
    contrato = (pedido.plano, pedido.numeros, pedido.extra, pedido.meio, pedido.teste)
    if tuple(conta[c] for c in ("plano", "numeros", "extra", "meio", "teste")) != contrato:
        raise Conflito("Já existe um pedido com outra configuração para este cliente.")
    if conta["cliente"] not in (None, "-"):
        if cliente is not None and conta["cliente"] != cliente:
            raise Conflito("Este slug já está vinculado a outro cliente Asaas.")
        if pagador is not None:
            remoto = api.requisitar("/customers/" + codigo_cliente(conta["cliente"]))
            if remoto.get("cpfCnpj") != pagador["cpfCnpj"]:
                raise Conflito("O documento difere do cadastro já vinculado.")
        cliente = conta["cliente"]
    elif cliente is not None:
        if conta["cliente"] == "-" or not banco.trocar_id(pedido.slug, "cliente", None, cliente):
            if banco.obter(pedido.slug)["cliente"] != cliente:
                raise Conflito("Já existe uma tentativa de cadastro deste pagador.")
    elif pagador is not None:
        def validar_cliente(resultado, recuperando):
            if recuperando and resultado.get("cpfCnpj") != pagador["cpfCnpj"]:
                raise Conflito("O documento difere do cadastro encontrado no Asaas.")
            return codigo_cliente(resultado.get("id"))

        cliente = resolver_id(
            banco, api, pedido.slug, "cliente", "/customers",
            {"externalReference": pedido.referencia}, pagador | {"externalReference": pedido.referencia},
            validar_cliente,
        )
    else:
        raise EntradaInvalida("Informe o pagador para concluir a tentativa existente.")

    dados = pedido.assinatura(cliente)
    dados["value"] = float(Decimal(conta["valor"]))
    dados["nextDueDate"] = conta["vencimento"]

    def validar_assinatura(resultado, recuperando):
        if recuperando:
            try:
                valor_remoto = Decimal(str(resultado.get("value")))
            except InvalidOperation:
                raise FalhaAsaas("Valor inválido na assinatura do Asaas.") from None
            if (resultado.get("customer") != cliente or resultado.get("externalReference") != pedido.referencia
                    or resultado.get("cycle") != "MONTHLY" or valor_remoto != Decimal(conta["valor"])
                    or resultado.get("status") != "ACTIVE" or resultado.get("deleted") is True):
                raise Conflito("A assinatura encontrada no Asaas diverge do pedido registrado.")
        return codigo_assinatura(resultado.get("id"))

    assinatura = resolver_id(
        banco, api, pedido.slug, "assinatura", "/subscriptions",
        {"externalReference": pedido.referencia, "includeDeleted": "true"}, dados, validar_assinatura,
    )
    return {"slug": pedido.slug, "assinatura": assinatura, "valor_mensal": conta["valor"],
            "url_pagamento": fatura_aberta(api.pagamentos(assinatura))}


def fatura_aberta(cobrancas):
    abertas = [c for c in cobrancas if c.get("status") in ("PENDING", "OVERDUE")]
    if not abertas:
        if any(pago(c) for c in cobrancas):
            return None
        raise Conflito("O Asaas ainda está preparando a fatura. Tente abrir o mesmo pedido novamente.")
    url = min(abertas, key=lambda c: str(c.get("dueDate") or "")).get("invoiceUrl")
    if not isinstance(url, str):
        raise FalhaAsaas("O Asaas ainda não retornou a URL da fatura.")
    partes = urlsplit(url)
    if partes.scheme != "https" or partes.netloc not in {"asaas.com", "www.asaas.com", "sandbox.asaas.com"}:
        raise FalhaAsaas("URL de fatura inesperada do Asaas.")
    return url
