import re
import string
import unicodedata

SLUG = re.compile(r"[a-z][a-z0-9-]{1,29}[a-z0-9]")
EMAIL = re.compile(r"[a-zA-Z0-9_+.'%-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
RESERVADOS = frozenset("""
matriz
    admin api app assets cadastro checkout demo docs entrar faturamento mail markcloud
    markcrm pagamento pagamentos planos postmaster root smtp status suporte site www
""".split())


class ErroCadastro(Exception):
    def __init__(self, status, mensagem, campo=None):
        super().__init__(mensagem)
        self.status = status
        self.mensagem = mensagem
        self.campo = campo


def texto(obj, campo):
    value = obj.get(campo)
    return value if isinstance(value, str) else ""


def validar_slug(value):
    if not SLUG.fullmatch(value):
        raise ErroCadastro(400, "Use de 3 a 31 letras minúsculas, números ou hifens. Comece com uma letra e termine com letra ou número.", "slug")
    if value in RESERVADOS:
        raise ErroCadastro(409, "Esse endereço está reservado.", "slug")
    return value


def validar_identidade(obj):
    slug = validar_slug(texto(obj, "slug").strip().lower())
    return (slug, *validar_contato(obj))


def validar_email(obj):
    email = texto(obj, "email").strip().lower()
    if not EMAIL.fullmatch(email) or len(email) > 254 or ".." in email or len(email.split("@")[0]) > 64:
        raise ErroCadastro(400, "Informe um e-mail válido.", "email")
    return email


def validar_contato(obj):
    company = texto(obj, "empresa").strip()
    name = texto(obj, "nome").strip()
    for value, field, label in ((company, "empresa", "o nome da empresa"), (name, "nome", "seu nome")):
        if not 2 <= len(value) <= 100 or not value.isprintable():
            raise ErroCadastro(400, f"Informe {label} com 2 a 100 caracteres.", field)
    return company, name, validar_email(obj)


def base_slug(empresa):
    nome_ascii = unicodedata.normalize("NFKD", empresa).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", nome_ascii.lower()).strip("-")
    if not base or len(base) < 3 or not base[0].isalpha():
        base = f"empresa-{base}"
    base = base[:31].rstrip("-")
    return f"{base}-crm" if base in RESERVADOS else base


def validar_dados(obj):
    company, name, email = validar_contato(obj)
    phone = texto(obj, "whatsapp").strip()
    if not re.fullmatch(r"\+?[0-9 ()-]{10,22}", phone):
        raise ErroCadastro(400, "Informe o WhatsApp com DDD ou com + e código do país.", "whatsapp")
    digits = "".join(c for c in phone if c in string.digits)
    if not phone.startswith("+") and len(digits) in (10, 11):
        digits = f"55{digits}"
    if not re.fullmatch(r"[1-9][0-9]{9,14}", digits):
        raise ErroCadastro(400, "Confira o DDD e o número do WhatsApp.", "whatsapp")
    password = texto(obj, "senha")
    if not 8 <= len(password) <= 128 or not password.isprintable() or not password.strip():
        raise ErroCadastro(400, "Use uma senha de 8 a 128 caracteres.", "senha")
    if obj.get("aceite") is not True:
        raise ErroCadastro(400, "Confirme o aceite para continuar.", "aceite")
    return company, name, email, digits, password
