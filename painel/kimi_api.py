"""Configuração comum das chamadas à API da Moonshot."""
import os


MODELOS = ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3")
BASE_URL = os.environ.get("PAINEL_KIMI_BASE_URL") or "https://api.moonshot.ai/v1"


def cliente(chave, timeout):
    import openai
    return openai.OpenAI(api_key=chave, base_url=BASE_URL, timeout=timeout, max_retries=0)


def erro_publico(exc, *, busca=False):
    import openai
    codigo = getattr(exc, "status_code", None)
    if codigo == 401:
        return "Chave do Kimi inválida. Use uma chave da plataforma Kimi API.", 400
    if codigo == 429:
        return "O Kimi atingiu o limite de uso ou está sem saldo. Confira a conta na plataforma Kimi API.", 429
    if codigo == 408 or isinstance(exc, openai.APITimeoutError):
        return "O Kimi demorou demais para responder. Tente novamente.", 504
    if busca and codigo in (400, 403, 404, 422):
        return "O Kimi recusou a pesquisa web. Confira a chave, o modelo e o acesso à busca em Integrações.", 502
    if codigo == 403:
        return "A chave do Kimi não tem acesso a esse modelo. Confira em Integrações.", 400
    if codigo == 404:
        return "Modelo do Kimi não encontrado. Escolha outro em Integrações.", 400
    return "O Kimi ficou indisponível ou recusou o pedido. Tente novamente.", 502
