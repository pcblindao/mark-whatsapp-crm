import os
import re
import smtplib
import ssl
import subprocess
import tempfile
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from urllib.parse import urlsplit

from rastreio import pixel_valido, webhook_valido
from regras import EMAIL

REMETENTE_CADASTRO = "no-reply@markcloud.com.br"


def ler_conf(path):
    config = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, sep, value = line.partition("=")
            if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key.strip()):
                raise ValueError(f"Linha de configuração inválida em {path.name}")
            config[key.strip()] = value.strip()
    return config


@dataclass(frozen=True)
class Config:
    chave: bytes
    dominio: str
    dados: Path
    socket: Path
    tenants: Path
    smtp: Path
    termos_versao: str
    privacidade_versao: str
    cobranca_url: str = ""
    cobranca_token: str = ""
    trava_cobranca: Path | None = None
    markctl: str = "/usr/local/bin/markctl"
    prazo_exclusao_dias: int = 7
    simulacao_token: str = ""
    max_testes: int = 1
    homologacao_hash: str = ""
    homologacao_expira_em: int = 0
    homologacao_email: str = ""
    meta_pixel_id: str = ""       # CADASTRO_META_PIXEL_ID: pixel da Meta na página; vazio = nada da Meta
    meta_webhook_url: str = ""    # CADASTRO_META_WEBHOOK_URL: webhook do CRM para o aviso da conversão; vazio = não avisa

    @property
    def origem(self):
        return f"https://{self.dominio}"

    @classmethod
    def carregar(cls, path):
        c = ler_conf(path)
        key = bytes.fromhex(c["CADASTRO_CHAVE"])
        if len(key) != 32:
            raise ValueError("CADASTRO_CHAVE deve conter 32 bytes em hexadecimal")
        domain = c.get("BASE_DOMAIN", "crm.markcloud.com.br")
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if not re.fullmatch(fr"{label}(?:\.{label})+", domain):
            raise ValueError("BASE_DOMAIN inválido")
        cobranca = c.get("CADASTRO_COBRANCA_URL", "").rstrip("/")
        token = c.get("COBRANCA_CHECKOUT_TOKEN", "")
        trava = Path(c.get("CADASTRO_TRAVA_COBRANCA", "/var/lib/markcloud-cobranca/markctl.lock"))
        if cobranca:
            url = urlsplit(cobranca)
            if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                    or url.path or url.query or url.fragment or len(token) < 32
                    or any(char.isspace() for char in token) or not trava.is_absolute()):
                raise ValueError("Confira URL, token e caminho de trava da cobrança")
        for name in ("TERMOS_VERSAO", "PRIVACIDADE_VERSAO"):
            if not c.get(name):
                raise ValueError(f"Preencha {name}")
        prazo = int(c.get("CADASTRO_EXCLUSAO_DIAS", "7"))
        if prazo < 1:
            raise ValueError("CADASTRO_EXCLUSAO_DIAS deve ser um inteiro positivo")
        max_testes = int(c.get("CADASTRO_MAX_TESTES", "1"))
        if not 1 <= max_testes <= 999:
            raise ValueError("CADASTRO_MAX_TESTES deve ser de 1 a 999")
        simulacao = c.get("CADASTRO_SIMULACAO", "0")
        acesso_simulacao = c.get("CADASTRO_SIMULACAO_TOKEN", "")
        if simulacao not in ("0", "1") or (simulacao == "1" and (
            not re.fullmatch(r"[0-9a-f]{64}", acesso_simulacao)
            or cobranca != "http://127.0.0.1:8787"
        )):
            raise ValueError("Confira a configuração da simulação local.")
        homologacao_hash = c.get("CADASTRO_HOMOLOGACAO_HASH", "")
        homologacao_email = c.get("CADASTRO_HOMOLOGACAO_EMAIL", "").lower()
        homologacao_expira_em = int(c.get("CADASTRO_HOMOLOGACAO_EXPIRA_EM", "0"))
        if homologacao_hash or homologacao_email or homologacao_expira_em:
            if (simulacao != "0" or cobranca or token or max_testes != 1
                    or not re.fullmatch(r"[0-9a-f]{64}", homologacao_hash)
                    or not EMAIL.fullmatch(homologacao_email) or homologacao_email.endswith(".invalid")
                    or not 0 < homologacao_expira_em <= time.time() + 3600):
                raise ValueError("Confira a configuração do cadastro privado.")
        smtp = Path("/etc/markcloud/smtp.conf")
        credenciais = os.environ.get("CREDENTIALS_DIRECTORY")
        if credenciais and (copia := Path(credenciais) / "smtp.conf").is_file():
            smtp = copia
        return cls(
            key, domain, Path("/var/lib/markcloud-cadastro"),
            Path("/srv/markcloud/edge/cadastro-run/cadastro.sock"),
            Path("/srv/markcloud/markcrm/tenants"), smtp,
            c["TERMOS_VERSAO"], c["PRIVACIDADE_VERSAO"], cobranca, token, trava if cobranca else None,
            prazo_exclusao_dias=prazo,
            simulacao_token=acesso_simulacao if simulacao == "1" else "",
            max_testes=max_testes,
            homologacao_hash=homologacao_hash,
            homologacao_expira_em=homologacao_expira_em,
            homologacao_email=homologacao_email,
            meta_pixel_id=pixel_valido(os.environ.get("CADASTRO_META_PIXEL_ID")),
            meta_webhook_url=webhook_valido(os.environ.get("CADASTRO_META_WEBHOOK_URL")),
        )


class CorreioSimulado:
    def __init__(self, pasta):
        self.pasta = pasta

    def enviar(self, destino, assunto, corpo, html=None):
        if not destino.endswith(".invalid"):
            raise ValueError("Destinatário de simulação inválido.")
        with tempfile.NamedTemporaryFile(dir=self.pasta, suffix=".eml", delete=False) as arquivo:
            arquivo.write(mensagem(destino, assunto, corpo, html).as_bytes())


class Mailer:
    def __init__(self, path, *, destinatario="", ate=0):
        self.path = path
        self.destinatario = destinatario
        self.ate = ate

    def parametros(self):
        c = ler_conf(self.path)
        port = int(c.get("SMTP_PORT") or 587)
        if (not re.fullmatch(r"[a-zA-Z0-9.-]+", c.get("SMTP_HOST", ""))
                or not 1 <= port <= 65535 or (c.get("SMTP_USER") and not c.get("SMTP_PASSWORD"))
                or c.get("SMTP_FROM", REMETENTE_CADASTRO).lower() != REMETENTE_CADASTRO):
            raise ValueError("Configuração SMTP do cadastro incompleta.")
        return c, port

    def configurado(self):
        try:
            self.parametros()
            return True
        except (OSError, ValueError):
            return False

    def enviar(self, destino, assunto, corpo, html=None):
        if self.destinatario and (destino != self.destinatario or time.time() >= self.ate):
            raise ValueError("Envio fora da homologação privada.")
        c, port = self.parametros()
        msg = mensagem(destino, assunto, corpo, html, c.get("SMTP_FROM_NAME") or "MarkCloud")
        tls = ssl.create_default_context()
        if port == 465:
            client = smtplib.SMTP_SSL(c["SMTP_HOST"], port, timeout=12, context=tls)
        else:
            client = smtplib.SMTP(c["SMTP_HOST"], port, timeout=12)
        with client:
            if port != 465:
                client.starttls(context=tls)
            if c.get("SMTP_USER"):
                client.login(c["SMTP_USER"], c["SMTP_PASSWORD"])
            client.send_message(msg)


def mensagem(destino, assunto, corpo, html=None, remetente="MarkCloud"):
    msg = EmailMessage()
    msg["From"] = formataddr((remetente, REMETENTE_CADASTRO))
    msg["To"] = destino
    msg["Subject"] = assunto
    msg.set_content(corpo)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


class Markctl:
    def __init__(self, executavel, trava_compartilhada=False):
        self.executavel = executavel
        self.trava_compartilhada = trava_compartilhada

    def executar(self, *args, entrada=None):
        subprocess.run(
            [self.executavel, *args], input=entrada or "", text=True, encoding="utf-8",
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=150,
            env=os.environ | {"MARKCTL_TRAVA_COBRANCA_HERDADA": str(int(self.trava_compartilhada))},
        )
