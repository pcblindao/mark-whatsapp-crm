import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from regras import ErroCadastro


class SemRedirecionar(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Cobranca:
    def __init__(self, config):
        self.url = config.cobranca_url
        self.token = config.cobranca_token
        self.simulacao = bool(config.simulacao_token)
        self.opener = build_opener(SemRedirecionar())

    def post(self, rota, dados):
        if not self.url:
            raise ErroCadastro(503, "A cobrança está temporariamente indisponível.")
        headers = {"Content-Type": "application/json", "X-MarkCloud-Token": self.token}
        if self.simulacao:
            headers["X-MarkCloud-Simulacao"] = "1"
        requisicao = Request(
            f"{self.url}/interno/{rota}", data=json.dumps(dados).encode(),
            headers=headers,
        )
        try:
            with self.opener.open(requisicao, timeout=12) as resposta:
                corpo = json.loads(resposta.read(32768))
                if isinstance(corpo, dict):
                    return corpo
        except HTTPError as error:
            if error.code == 409:
                raise ErroCadastro(409, "A fatura está em preparação ou já existe um pedido diferente. Confira os dados e tente novamente.") from None
            if error.code == 400:
                raise ErroCadastro(400, "A cobrança recusou os dados informados. Confira os dados do pagador.") from None
        except (URLError, OSError, ValueError):
            pass
        raise ErroCadastro(503, "A cobrança está temporariamente indisponível. Tente novamente em instantes.")

    def checkout(self, dados):
        fatura = self.post("checkout", dados).get("url_pagamento")
        if fatura is None:
            return None
        try:
            url = urlsplit(fatura)
            if url.scheme == "https" and url.netloc in {"asaas.com", "www.asaas.com", "sandbox.asaas.com"}:
                return fatura
        except (TypeError, ValueError):
            pass
        raise ErroCadastro(503, "Não foi possível abrir a fatura do Asaas.")

    def confirmar_exclusao(self, slug):
        resultado = self.post("status", {"slug": slug, "verificar_exclusao": True})
        if resultado.get("teste_convertido") is True:
            return False
        if resultado.get("teste_convertido") is not False or type(resultado.get("exclusao_autorizada")) is not bool:
            raise ErroCadastro(503, "A cobrança ainda não confirmou se o teste pode ser encerrado.")
        return resultado["exclusao_autorizada"]

    def convertido(self, slug):
        convertido = self.post("status", {"slug": slug}).get("teste_convertido")
        if type(convertido) is not bool:
            raise ErroCadastro(503, "Não foi possível conferir a situação do pagamento.")
        return convertido
