import http.client
import json
from contextlib import closing
from datetime import date
from pathlib import Path

from regras import ErroCadastro


SITUACOES = {
    "sem_assinatura": "Sem assinatura registrada",
    "criacao_pendente": "Criação pendente",
    "aguardando_pagamento": "Aguardando pagamento",
    "ativa": "Assinatura ativa",
    "inadimplente": "Pagamento em atraso",
    "inativa": "Assinatura inativa",
    "expirada": "Assinatura expirada",
    "encerramento_teste": "Teste em encerramento",
    "cancelamento_pendente": "Cancelamento pendente",
    "cancelada": "Assinatura cancelada",
}


def ler_cobranca(caminho):
    if not caminho.is_file():
        return {}
    usar = {"COBRANCA_GESTAO_TOKEN", "COBRANCA_PORTA", "COBRANCA_BIND", "COBRANCA_SIMULACAO",
            "COBRANCA_AMBIENTE", "COBRANCA_DB"}
    valores = {}
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        chave, _, valor = linha.strip().partition("=")
        if chave.strip() in usar:
            valores[chave.strip()] = valor.strip()
    return valores


def caminho_banco(valores):
    base = valores.get("COBRANCA_DB")
    if not base:
        return None
    caminho = Path(base)
    ambiente = valores.get("COBRANCA_AMBIENTE", "sandbox")
    modo = valores.get("COBRANCA_SIMULACAO", "1")
    if not caminho.is_absolute() or ambiente not in ("sandbox", "producao") or modo not in ("0", "1"):
        raise ValueError("Configuração da base de cobrança inválida.")
    sufixo = "-simulacao" if ambiente == "sandbox" or modo == "1" else ""
    return caminho.with_name(f"{caminho.stem}-{ambiente}{sufixo}{caminho.suffix}")


class Gestao:
    def __init__(self, porta, token):
        self.porta, self.token = porta, token

    @classmethod
    def configurar(cls, valores):
        token = valores.get("COBRANCA_GESTAO_TOKEN", "")
        if not token:
            return None
        porta = int(valores.get("COBRANCA_PORTA", "8787"))
        if len(token) < 32 or not token.isascii() or any(c.isspace() for c in token) or not 1 <= porta <= 65535:
            raise ValueError("Configuração da gestão de cobrança inválida.")
        if valores.get("COBRANCA_BIND", "127.0.0.1") not in ("127.0.0.1", "localhost"):
            raise ValueError("A gestão de cobrança precisa estar em loopback.")
        return cls(porta, token)

    def solicitar(self, rota, slug, **dados):
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", self.porta, timeout=15)) as conexao:
                conexao.request("POST", f"/interno/gestao/{rota}", json.dumps({"slug": slug, **dados}), headers={
                    "Content-Type": "application/json", "X-MarkCloud-Token": self.token,
                })
                resposta = conexao.getresponse()
                corpo = json.loads(resposta.read(32769))
                if not isinstance(corpo, dict):
                    raise ValueError
                if resposta.status in (400, 409):
                    mensagem = corpo.get("erro") or corpo.get("mensagem")
                    if isinstance(mensagem, str) and 0 < len(mensagem) <= 300:
                        raise ErroCadastro(resposta.status, mensagem)
                if resposta.status != 200 or corpo.get("slug") != slug or type(corpo.get("simulacao")) is not bool:
                    raise ValueError
                return corpo
        except (ValueError, OSError, http.client.HTTPException):
            raise ErroCadastro(503, "Não foi possível confirmar a operação com a cobrança.") from None

    def status(self, slug):
        return self.solicitar("status", slug)

    def alterar(self, slug, **dados):
        return self.solicitar("plano", slug, **dados)

    def cancelar(self, slug):
        return self.solicitar("cancelar", slug, confirmar=slug)


def resumo(status):
    datas = set()
    candidatos = [status.get("proximo_vencimento")] + [
        previsto.get("data") for previsto in status.get("vencimentos", []) if isinstance(previsto, dict)
    ]
    for candidato in candidatos:
        if isinstance(candidato, str):
            try:
                datas.add(date.fromisoformat(candidato))
            except ValueError:
                continue
    return {"situacao": SITUACOES.get(status["estado"], "Consulta indisponível"),
            "vencimentos": [data.isoformat() for data in sorted(datas)[:12]]}
