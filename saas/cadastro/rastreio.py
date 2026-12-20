"""Origem do cadastro (UTM, fbclid, cookies da Meta) e aviso da conversão ao webhook do CRM.

O formulário manda a origem da chegada; ela é limpa aqui, guardada com o cadastro e, quando o
e-mail é confirmado, segue para o webhook configurado em CADASTRO_META_WEBHOOK_URL no formato de
docs/meta-integracao.md. O aviso sai em segundo plano: nenhuma falha dele trava o cadastro e o
log não leva dados pessoais. Com CADASTRO_META_PIXEL_ID vazio nada da Meta sai (nem evento, nem
cookies, nem IP e navegador) e a página não recebe o ID do pixel.
"""
import json
import logging
import re
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

EVENTO = "CompleteRegistration"
ORIGEM = "Cadastro no site"
LIMITES = {"utm_source": 200, "utm_medium": 200, "utm_campaign": 200, "utm_content": 200, "utm_term": 200,
           "fbclid": 512, "fbc": 600, "fbp": 64, "url": 200}
CONTROLES = re.compile(r"[\x00-\x1f\x7f]")
PIXEL = re.compile(r"[0-9]{1,30}")
EVENTO_ID = re.compile(r"[!-~]{1,100}")
TENTATIVAS = 3
PAUSA = 1


def novo_evento_id():
    return uuid.uuid4().hex


def limpar(valor, limite):
    """Texto sem controles nem espaços das pontas, com o limite de caracteres; '' se não for texto."""
    return CONTROLES.sub("", valor).strip()[:limite] if isinstance(valor, str) else ""


def extrair_origem(dados):
    """UTMs, fbclid, cookies _fbc/_fbp e endereço da página: só o que veio preenchido, já limpo."""
    dados = dados if isinstance(dados, dict) else {}
    return {campo: valor for campo, limite in LIMITES.items() if (valor := limpar(dados.get(campo), limite))}


def origem_guardada(row):
    try:
        origem = json.loads(row["origem"]) if row["origem"] else {}
    except ValueError:
        origem = {}
    return extrair_origem(origem)


def pixel_valido(valor):
    valor = (valor or "").strip()
    if valor and not PIXEL.fullmatch(valor):
        raise ValueError("CADASTRO_META_PIXEL_ID deve ter só números (o ID do pixel da Meta).")
    return valor


def webhook_valido(valor):
    """Endereço https do webhook do CRM; http só em máquina local, para os testes."""
    valor = (valor or "").strip()
    if not valor:
        return ""
    try:
        url = urlsplit(valor)
        local = url.hostname in ("127.0.0.1", "::1", "localhost")
        if (len(valor) > 500 or CONTROLES.search(valor) or any(c.isspace() for c in valor)
                or url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                or url.query or url.fragment or (url.scheme != "https" and not local)):
            raise ValueError
    except ValueError:
        raise ValueError("Confira CADASTRO_META_WEBHOOK_URL: use o endereço https do webhook do CRM.") from None
    return valor


class SemRedirecionar(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def postar(endereco, corpo, cabecalhos=()):
    """POST JSON sem seguir redirecionamento; levanta o erro do urllib quando não entrega."""
    requisicao = Request(endereco, json.dumps(corpo, ensure_ascii=False).encode(), {
        "Content-Type": "application/json", "User-Agent": "markcloud-cadastro", **dict(cabecalhos)})
    with build_opener(SemRedirecionar).open(requisicao, timeout=10) as resposta:
        resposta.read(4096)


class Rastreio:
    """Aviso da conversão (CompleteRegistration) ao webhook do CRM, em segundo plano.

    `config` é a Config do cadastro: sem CADASTRO_META_WEBHOOK_URL nada é enviado; com
    CADASTRO_META_PIXEL_ID vazio o corpo não leva nada da Meta (evento, cookies, IP, navegador).
    """

    def __init__(self, config, *, postar=None, tentativas=TENTATIVAS, pausa=PAUSA):
        self.config = config
        self.postar = postar      # None = o postar deste módulo, resolvido na hora (os testes trocam)
        self.tentativas, self.pausa = tentativas, pausa

    @property
    def ativo(self):
        return bool(self.config.meta_webhook_url)

    def corpo(self, cadastro, origem, ip="", user_agent=""):
        """Campos do webhook para um cadastro confirmado (docs/meta-integracao.md)."""
        corpo = {"nome": cadastro["nome"], "telefone": cadastro["whatsapp_contato"] or "", "email": cadastro["email"],
                 "origem": ORIGEM, "event_id": cadastro["meta_event_id"], **origem}
        corpo["url"] = corpo.get("url") or f"{self.config.origem}/"
        if self.config.meta_pixel_id:
            corpo.update(meta_evento=EVENTO, ip=limpar(ip, 64), user_agent=limpar(user_agent, 600))
        else:
            for campo in ("fbc", "fbp"):
                corpo.pop(campo, None)
        return {campo: valor for campo, valor in corpo.items() if valor}

    def completar(self, cadastro, origem, ip="", user_agent=""):
        """Agenda o aviso e devolve a thread (None quando não há webhook). Nunca levanta exceção."""
        if not self.ativo:
            return None
        try:
            corpo = self.corpo(cadastro, origem, ip, user_agent)
        except Exception as error:   # dado imprevisto: o cadastro já foi confirmado, só fica o log
            logging.error("Aviso de conversão do cadastro não montado (%s)", type(error).__name__)
            return None
        thread = threading.Thread(target=self.entregar, args=(corpo,), name="rastreio-cadastro", daemon=True)
        thread.start()
        return thread

    def entregar(self, corpo):
        """Até `tentativas` entregas; o Idempotency-Key (o event_id) faz o CRM desprezar a repetição."""
        falha = None
        for tentativa in range(1, self.tentativas + 1):
            try:
                (self.postar or postar)(self.config.meta_webhook_url, corpo, {"Idempotency-Key": corpo["event_id"]})
                return True
            except Exception as error:
                falha = error
                if hasattr(error, "close"):
                    error.close()   # o HTTPError do urllib segura a resposta aberta
            if tentativa < self.tentativas:
                time.sleep(self.pausa)
        logging.warning("Aviso de conversão do cadastro não entregue (%s)", type(falha).__name__)
        return False
