from datetime import datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    BRASILIA = timezone(timedelta(hours=-3))

SUPORTE = "https://wa.me/5511970530923"


def data_brasilia(timestamp):
    return datetime.fromtimestamp(timestamp, BRASILIA).strftime("%d/%m/%Y às %H:%M (horário de Brasília)")


def enviar(mailer, email, assunto, paragrafos, acao, link, *, suporte=False):
    texto = [*paragrafos, f"{acao}: {link}"]
    html = [f"<p>{escape(paragrafo)}</p>" for paragrafo in paragrafos]
    html.append(f'<p><a href="{escape(link, quote=True)}">{escape(acao)}</a></p>')
    if suporte:
        texto.append(f"Suporte no WhatsApp (+55 11 97053-0923): {SUPORTE}")
        html.append(f'<p><a href="{SUPORTE}">Suporte no WhatsApp (+55 11 97053-0923)</a></p>')
    mailer.enviar(email, assunto, "\n\n".join(texto), '<html lang="pt-BR"><body>' + "".join(html) + "</body></html>")


def confirmacao(mailer, email, codigo, link):
    enviar(mailer, email, "Confirme sua conta no Mark CRM", [
        f"Seu código de confirmação é {codigo}.",
        "Use o código na página de cadastro ou clique no link abaixo. Ambos vencem em 15 minutos.",
        "Se você não solicitou este cadastro, ignore este e-mail.",
    ], "Confirmar minha conta", link)


def boas_vindas(mailer, email, origem, vence):
    enviar(mailer, email, "Seu teste do Mark CRM começou", [
        "Seu painel está pronto. Use o e-mail e a senha cadastrados para entrar.",
        f"Seu teste de 24 horas termina em {data_brasilia(vence)}.",
    ], "Entrar no Mark CRM", f"{origem}/entrar/", suporte=True)
