import re
import unicodedata

SLUG = re.compile(r"[a-z][a-z0-9-]{1,29}[a-z0-9]")
EMAIL = re.compile(r"[a-zA-Z0-9_+.'%-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
RESERVADOS = frozenset("""
matriz
    admin api app assets cadastro checkout demo docs entrar faturamento mail markcloud
    markcrm pagamento pagamentos planos postmaster root smtp status suporte site www
""".split())

SEGMENTOS = frozenset((
    "Clínica e saúde",
    "Estética e beleza",
    "Odontologia",
    "Academia e bem-estar",
    "Hotel e pousada",
    "Restaurante e alimentação",
    "Imobiliária",
    "Educação e cursos",
    "Advocacia e contabilidade",
    "Agência de marketing",
    "Varejo e loja",
    "E-commerce",
    "Serviços automotivos",
    "Construção e reformas",
    "Tecnologia",
    "Indústria",
    "Outro",
))
CARGOS = frozenset((
    "Dono(a) ou sócio(a)",
    "Diretor(a)",
    "Gerente",
    "Comercial ou vendas",
    "Marketing",
    "Atendimento",
    "Financeiro",
    "Outro",
))
MAX_SEGMENTO_OUTRO = 60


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


def validar_segmento_cargo(obj):
    segmento = texto(obj, "segmento")
    cargo = texto(obj, "cargo")
    if segmento not in SEGMENTOS:
        raise ErroCadastro(400, "Selecione o segmento da empresa.", "segmento")
    if cargo not in CARGOS:
        raise ErroCadastro(400, "Selecione seu cargo.", "cargo")
    outro = None
    if segmento == "Outro":
        detalhe = obj.get("segmento_outro", "")
        if not isinstance(detalhe, str) or len(detalhe.strip()) > MAX_SEGMENTO_OUTRO:
            raise ErroCadastro(400, "Informe o segmento em até 60 caracteres.", "segmento_outro")
        detalhe = detalhe.strip()
        if detalhe and not detalhe.isprintable():
            raise ErroCadastro(400, "Use apenas texto no segmento.", "segmento_outro")
        outro = detalhe or None
    return segmento, outro, cargo


def validar_dados(obj):
    from politica_senha import verificar
    from telefones import normalizar_whatsapp

    company, name, email = validar_contato(obj)
    whatsapp = normalizar_whatsapp(texto(obj, "whatsapp").strip(), texto(obj, "whatsapp_pais").strip().upper())
    if whatsapp is None:
        raise ErroCadastro(400, "Confira o número e o país do WhatsApp.", "whatsapp")
    password = texto(obj, "senha")
    erro = verificar(password, email, company, maximo=128)
    if erro:
        raise ErroCadastro(400, erro, "senha")
    if password != texto(obj, "confirmar_senha"):
        raise ErroCadastro(400, "As senhas precisam coincidir.", "confirmar_senha")
    if obj.get("aceite") is not True:
        raise ErroCadastro(400, "Confirme o aceite para continuar.", "aceite")
    return company, name, email, whatsapp, password
