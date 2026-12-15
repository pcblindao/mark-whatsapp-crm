from datetime import datetime, timedelta, timezone
from html import escape
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    BRASILIA = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    BRASILIA = timezone(timedelta(hours=-3))

WHATS_VENDAS = "5511970530923"
SUPORTE = f"https://wa.me/{WHATS_VENDAS}"
ASSINAR = SUPORTE + "?text=" + quote("Olá, quero contratar o plano Essencial do Mark CRM.")
TELEFONE = f"+{WHATS_VENDAS[:2]} {WHATS_VENDAS[2:4]} {WHATS_VENDAS[4:-4]}-{WHATS_VENDAS[-4:]}"


def data_brasilia(timestamp):
    return datetime.fromtimestamp(timestamp, BRASILIA).strftime("%d/%m/%Y às %H:%M (horário de Brasília)")


def enviar(mailer, email, assunto, paragrafos, acao, link, *, suporte=False):
    texto = [*paragrafos, f"{acao}: {link}"]
    html = [f"<p>{escape(paragrafo)}</p>" for paragrafo in paragrafos]
    html.append(f'<p><a href="{escape(link, quote=True)}">{escape(acao)}</a></p>')
    if suporte:
        texto.append(f"Suporte no WhatsApp ({TELEFONE}): {SUPORTE}")
        html.append(f'<p><a href="{SUPORTE}">Suporte no WhatsApp ({TELEFONE})</a></p>')
    mailer.enviar(email, assunto, "\n\n".join(texto), '<html lang="pt-BR"><body>' + "".join(html) + "</body></html>")


def confirmacao(mailer, email, codigo, link):
    enviar(mailer, email, "Confirme sua conta no Mark CRM", [
        f"Seu código de confirmação é {codigo}.",
        "Use o código na página de cadastro ou clique no link abaixo. Ambos vencem em 15 minutos.",
        "Se você não solicitou este cadastro, ignore este e-mail.",
    ], "Confirmar minha conta", link)


def boas_vindas(mailer, email, origem, vence):
    if vence is None:
        assunto = "Sua conta Grátis do Mark CRM está pronta"
        plano = "Sua conta é gratuita e não tem prazo de expiração."
    else:
        assunto = "Seu teste do Mark CRM começou"
        plano = f"Seu teste de 24 horas termina em {data_brasilia(vence)}."
    enviar(mailer, email, assunto, [
        "Seu painel está pronto. Use o e-mail e a senha cadastrados para entrar.", plano,
    ], "Entrar no Mark CRM", f"{origem}/entrar/", suporte=True)
