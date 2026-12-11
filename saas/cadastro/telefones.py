import re

from dados_telefone import REGIOES


PAISES_PUBLICOS = {pais: {"codigo": codigo, "tamanhos": tamanhos, "mascaras": mascaras}
                  for pais, (codigo, tamanhos, _, mascaras) in REGIOES.items()}


def normalizar_whatsapp(numero, pais=""):
    if len(numero) > 32 or not re.fullmatch(r"\+?[0-9 ().-]+", numero):
        return None
    digitos = re.sub(r"[^0-9]", "", numero)
    if not numero.startswith("+"):
        # O seletor já transmite o código. Números nacionais começam pelo DDD, quando houver.
        codigo = REGIOES.get(pais or "BR", ("",))[0]
        if not codigo:
            return None
        digitos = codigo + digitos
    if not re.fullmatch(r"[1-9][0-9]{3,14}", digitos):
        return None
    regioes = (REGIOES[pais],) if pais in REGIOES else REGIOES.values() if not pais else ()
    for codigo, tamanhos, padrao, _ in regioes:
        if not digitos.startswith(codigo):
            continue
        nacional = digitos[len(codigo):]
        if len(nacional) in tamanhos and re.fullmatch(padrao, nacional):
            return "+" + digitos
    return None
