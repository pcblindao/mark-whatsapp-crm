"""Identidade do cliente (SaaS): nomes que o painel usa em textos, páginas legais e prompts de IA.

Variáveis de ambiente (todas opcionais):
  MARK_EMPRESA_NOME      nome da empresa do cliente
  MARK_ATENDENTE_NOME    nome de quem atende no WhatsApp
  PAINEL_OPERADOR_NOME   quem opera o aplicativo nas páginas legais (padrão: a empresa)
  PAINEL_OPERADOR_SITE   site do operador nas páginas legais
  PAINEL_CONTATO_EMAIL   e-mail de contato nas páginas legais

Sem nenhuma delas o painel segue com os textos de sempre: cada chamada recebe o texto atual como `padrao`.
Com qualquer uma de empresa/atendente/operador definida, o modo SaaS vale e o padrão nunca é usado.
"""
import os

_VARS_IDENTIDADE = ("MARK_EMPRESA_NOME", "MARK_ATENDENTE_NOME", "PAINEL_OPERADOR_NOME", "PAINEL_OPERADOR_SITE")


def _env(nome):
    return " ".join((os.environ.get(nome) or "").split())[:120]


def saas_ativo():
    return any(_env(n) for n in _VARS_IDENTIDADE)


def empresa(padrao=""):
    return _env("MARK_EMPRESA_NOME") or ("" if saas_ativo() else padrao)


def atendente(padrao=""):
    """Nome de quem atende ('' no SaaS sem nome informado)."""
    return _env("MARK_ATENDENTE_NOME") or ("" if saas_ativo() else padrao)


def rotulo(padrao):
    """Rótulo de quem fala nas transcrições enviadas à IA."""
    return _env("MARK_ATENDENTE_NOME") or ("Atendente" if saas_ativo() else padrao)


def personalizar(texto, nome_padrao="Marcos", clausula_padrao=""):
    """Troca o nome de quem atende em textos de prompt. Sem variáveis de SaaS devolve o texto intacto.
    `clausula_padrao` (ex.: ', dono de uma agência') é trocada pela empresa do cliente, ou removida."""
    if not saas_ativo():
        return texto
    n = _env("MARK_ATENDENTE_NOME")
    emp = _env("MARK_EMPRESA_NOME")
    if clausula_padrao:
        texto = texto.replace(clausula_padrao, f", da empresa {emp}" if emp else "")
    de, a, o, por, solo = ((f"de {n}", f"a {n}", n, f"por {n}", n) if n else
                           ("de quem atende", "a quem atende", "quem atende", "por quem atende", "quem atende"))
    for velho, novo in ((f"do {nome_padrao}", de), (f"ao {nome_padrao}", a), (f"pelo {nome_padrao}", por),
                        (f"o {nome_padrao}", o), (f"O {nome_padrao}", o), (nome_padrao, solo)):
        texto = texto.replace(velho, novo)
    return texto


def operador(padrao=""):
    """Texto do operador nas páginas legais: 'Nome (site)'."""
    nome = _env("PAINEL_OPERADOR_NOME") or _env("MARK_EMPRESA_NOME")
    site = _env("PAINEL_OPERADOR_SITE")
    if nome:
        return f"{nome} ({site})" if site else nome
    if site:
        return site
    return padrao if not saas_ativo() else "a empresa responsável por este painel"
