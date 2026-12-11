import re
import unicodedata


MINIMO = 10
BASES_COMUNS = (
    "admin", "administrador", "administrator", "abc", "abc123", "asdf", "asdfgh", "asdfghjkl",
    "brasil", "changeme", "default", "iloveyou", "letmein", "login", "markcloud", "markcrm", "mudar",
    "password", "password1", "password123", "passw0rd", "p@ssw0rd", "passwd", "qwerty", "qwertyuiop",
    "senha", "senha123", "senhaforte", "senhapadrao", "semsenha", "test", "teste", "welcome", "zxcvbn",
)
COMUM = re.compile(r"(?:" + "|".join(map(re.escape, BASES_COMUNS)) + r")[0-9!@#$%._-]*", re.ASCII)


def normalizada(texto):
    return " ".join(unicodedata.normalize("NFKC", texto).split()).casefold()


def verificar(senha, email="", empresa="", *, maximo=200):
    if not isinstance(senha, str) or not MINIMO <= len(senha) <= maximo or not senha.isprintable():
        return f"Use de {MINIMO} a {maximo} caracteres na senha."
    if not any(letra.isalpha() for letra in senha) or not any(numero in "0123456789" for numero in senha):
        return "Inclua pelo menos uma letra e um número na senha."
    valor = normalizada(senha)
    if valor in (normalizada(email or ""), normalizada(empresa or "")):
        return "Escolha uma senha diferente do e-mail e do nome da empresa."
    if COMUM.fullmatch(valor):
        return "Essa senha é comum. Escolha outra."
    return ""
