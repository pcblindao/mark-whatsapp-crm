import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from cobranca_cliente import Cobranca
from configuracao import CorreioSimulado, Mailer, Markctl
from regras import ErroCadastro, TOKEN, texto, validar_dados, validar_slug

MINUTO = 60
HORA = 60 * MINUTO
DIA = 24 * HORA
VIDA_CODIGO = 15 * MINUTO
PENDENTE = "pendente"
LOTADO = "Os testes estão ocupados agora. Fale com a gente pelo WhatsApp: 5511970530923."

def daqui_a_12_meses(agora):
    data = datetime.fromtimestamp(agora, timezone.utc)
    try:
        expira = data.replace(year=data.year + 1)
    except ValueError:  # 29 de fevereiro em ano não bissexto.
        expira = data.replace(year=data.year + 1, day=28)
    return int(expira.timestamp())


class Cadastro:
    def __init__(self, config, *, mailer=None, markctl=None, cobranca=None, clock=time.time):
        self.config = config
        if mailer is None:
            mailer = CorreioSimulado(config.dados / "correio") if config.simulacao_token else Mailer(config.smtp)
        self.mailer = mailer
        self.markctl = markctl if markctl is not None else Markctl(config.markctl, bool(config.trava_cobranca))
        self.cobranca = cobranca if cobranca is not None else Cobranca(config)
        self.clock = clock
        self.db = config.dados / "cadastro.sqlite3"
        with self.conexao() as conn:
            conn.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        with self.conexao(escrita=True) as conn:
            colunas = {row["name"] for row in conn.execute("PRAGMA table_info(cadastros)")}
            if "exclusao_prevista_em" not in colunas:
                conn.execute("ALTER TABLE cadastros ADD COLUMN exclusao_prevista_em INTEGER")
            if "aviso_exclusao_em" not in colunas:
                conn.execute("ALTER TABLE cadastros ADD COLUMN aviso_exclusao_em INTEGER")
            if "link_acesso_em" not in colunas:
                conn.execute("ALTER TABLE cadastros ADD COLUMN link_acesso_em INTEGER")
            encerrados = {row["name"] for row in conn.execute("PRAGMA table_info(testes_encerrados)")}
            if "expira_em" not in encerrados:
                conn.execute("ALTER TABLE testes_encerrados ADD COLUMN expira_em INTEGER")
                conn.execute("UPDATE testes_encerrados SET expira_em=?", (daqui_a_12_meses(self.agora()),))

    @contextmanager
    def conexao(self, escrita=False):
        with closing(sqlite3.connect(self.db, timeout=3)) as conn, conn:
            conn.row_factory = sqlite3.Row
            if escrita:
                conn.execute("PRAGMA secure_delete=ON")
                conn.execute("BEGIN IMMEDIATE")
            yield conn

    @contextmanager
    def operacao(self):
        # Em produção, o reconciliador do Asaas usa o mesmo arquivo de trava.
        if self.config.trava_cobranca:
            import fcntl

            with self.config.trava_cobranca.open("r+b") as arquivo:
                fcntl.flock(arquivo, fcntl.LOCK_EX)
                yield
        else:
            with closing(sqlite3.connect(self.config.dados / "operacoes.sqlite3", timeout=30)) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                yield

    def agora(self):
        return int(self.clock())

    def digest(self, tipo, value):
        return hmac.digest(self.config.chave, f"{tipo}:{value}".encode(), "sha256").hex()

    def limite(self, acao, chave, maximo, janela):
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM limites WHERE acao=? AND chave=? AND momento>?",
                (acao, chave, agora - janela),
            ).fetchone()[0]
            if count >= maximo:
                raise ErroCadastro(429, "Muitas tentativas. Aguarde alguns minutos antes de tentar novamente.")
            conn.execute("INSERT INTO limites VALUES (?, ?, ?)", (acao, chave, agora))

    def limpar(self):
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            conn.execute("DELETE FROM limites WHERE momento<=?", (agora - DIA,))
            conn.execute("DELETE FROM captcha WHERE expira_em<=?", (agora,))
            conn.execute("DELETE FROM testes_encerrados WHERE expira_em<=?", (agora,))
            conn.execute("DELETE FROM cadastros WHERE estado=? AND codigo_expira_em<=?", (PENDENTE, agora))

    def configuracao_publica(self):
        publico = {
            "checkout": "/api/cadastro/checkout" if self.config.cobranca_url else "",
            "prazo_exclusao_dias": self.config.prazo_exclusao_dias,
            "termos_versao": self.config.termos_versao,
            "privacidade_versao": self.config.privacidade_versao,
        }
        if self.config.simulacao_token:
            publico.update(simulacao=True, checkout="")
        elif isinstance(self.mailer, Mailer) and not self.config.smtp.is_file():
            publico.update(cadastro_abre_em_breve=True, checkout="")
        return publico

    def conferir_vaga(self, conn):
        ativos = conn.execute(
            "SELECT COUNT(*) FROM cadastros WHERE estado IN ('criando', 'teste')",
        ).fetchone()[0]
        capacidade = Path("/var/lib/markcloud-entrada-indice/capacidade.json")
        lotado = False
        if capacidade.is_file():
            valores = json.loads(capacidade.read_text(encoding="utf-8"))
            lotado = valores["ativos"] >= valores["limite"]
        if lotado or ativos >= self.config.max_testes:
            raise ErroCadastro(409, LOTADO)

    def captcha(self, ip):
        self.limite("captcha", ip, 30, MINUTO)
        a, b = (secrets.randbelow(9) + 1 for _ in range(2))
        token = secrets.token_urlsafe(32)
        with self.conexao(escrita=True) as conn:
            conn.execute("INSERT INTO captcha VALUES (?, ?, ?, ?)", (token, ip, a + b, self.agora() + 5 * MINUTO))
        return {"id": token, "pergunta": f"{a} + {b}"}

    def conferir_captcha(self, dados, ip):
        token = texto(dados, "captcha_id")
        resposta = texto(dados, "captcha_resposta").strip()
        with self.conexao(escrita=True) as conn:
            row = conn.execute("SELECT * FROM captcha WHERE id=? AND ip_hash=?", (token, ip)).fetchone()
            if row:
                conn.execute("DELETE FROM captcha WHERE id=?", (token,))
        if not row or row["expira_em"] <= self.agora() or str(row["resposta"]) != resposta:
            raise ErroCadastro(400, "Confira a soma e tente com a nova pergunta.", "captcha_resposta")

    def disponivel(self, slug, ip):
        self.limite("endereco", ip, 60, MINUTO)
        slug = validar_slug(slug.strip().lower())
        with self.conexao() as conn:
            row = conn.execute(
                """SELECT 1 FROM cadastros WHERE slug=? AND (estado!=? OR codigo_expira_em>?)
                UNION ALL SELECT 1 FROM testes_encerrados WHERE slug_hash=? AND expira_em>?""",
                (slug, PENDENTE, self.agora(), self.digest("slug", slug), self.agora()),
            ).fetchone()
        return {"disponivel": row is None and not (self.config.tenants / slug).exists()}

    def iniciar(self, dados, ip):
        self.limite("iniciar", ip, 10, HORA)
        slug, empresa, nome, email, whatsapp, senha = validar_dados(dados)
        if self.config.simulacao_token and not email.endswith(".invalid"):
            raise ErroCadastro(400, "Use apenas e-mail fictício com final .invalid.", "email")
        legal = self.configuracao_publica()
        if any(dados.get(k) != legal[k] for k in ("termos_versao", "privacidade_versao")):
            raise ErroCadastro(409, "Os documentos foram atualizados. Recarregue a página e confira o aceite.", "aceite")
        self.conferir_captcha(dados, ip)
        self.limite("envio", self.digest("email", email), 3, HORA)
        if (self.config.tenants / slug).exists():
            raise ErroCadastro(409, "Esse endereço já está em uso.", "slug")
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(salt), 600_000).hex()
        senha_hash = "$".join(("pbkdf2_sha256", "600000", salt, digest))
        token = secrets.token_urlsafe(32)
        token_hash = self.digest("token", token)
        code = f"{secrets.randbelow(1_000_000):06d}"
        code_hash = self.digest(token_hash, code)
        phone_hash = self.digest("whatsapp", whatsapp)
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            conn.execute("DELETE FROM cadastros WHERE estado=? AND codigo_expira_em<=?", (PENDENTE, agora))
            for campo, coluna, valor, msg in (
                ("slug", "slug", slug, "Esse endereço já está em uso."),
                ("email", "email", email, "Já existe um cadastro ou teste com esse e-mail."),
                ("whatsapp", "whatsapp_hash", phone_hash, "Já existe um cadastro ou teste com esse WhatsApp."),
            ):
                anterior = self.digest(campo, valor) if campo != "whatsapp" else valor
                usado = conn.execute(
                    f"""SELECT 1 FROM cadastros WHERE {coluna}=?
                    UNION ALL SELECT 1 FROM testes_encerrados WHERE {campo}_hash=? AND expira_em>?""",
                    (valor, anterior, agora),
                ).fetchone()
                if usado:
                    raise ErroCadastro(409, msg, campo)
            self.conferir_vaga(conn)
            conn.execute(
                """INSERT INTO cadastros (
                    token_hash, slug, email, whatsapp_hash, empresa, nome, senha_hash, codigo_hash,
                    codigo_expira_em, criado_em, aceite_em, termos_versao, privacidade_versao
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (token_hash, slug, email, phone_hash, empresa, nome, senha_hash, code_hash,
                 agora + VIDA_CODIGO, agora, agora, self.config.termos_versao, self.config.privacidade_versao),
            )
        try:
            self.mailer.enviar(email, "Seu código do Mark CRM", f"Seu código de confirmação é {code}.\nEle vence em 15 minutos.")
        except (OSError, ValueError, KeyError):
            with self.conexao(escrita=True) as conn:
                conn.execute("DELETE FROM cadastros WHERE token_hash=? AND estado=?", (token_hash, PENDENTE))
            raise ErroCadastro(503, "O e-mail não pôde ser enviado agora. Tente novamente em instantes.") from None
        with self.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET codigo_enviado_em=? WHERE token_hash=?", (self.agora(), token_hash))
        return {"token": token}

    def localizar(self, conn, dados):
        token = texto(dados, "token")
        if TOKEN.fullmatch(token):
            row = conn.execute("SELECT * FROM cadastros WHERE token_hash=?", (self.digest("token", token),)).fetchone()
            if row:
                return row
        raise ErroCadastro(404, "Cadastro não encontrado. Volte e preencha seus dados novamente.")

    def cancelar(self, dados, ip):
        self.limite("confirmar", ip, 45, 15 * MINUTO)
        with self.conexao(escrita=True) as conn:
            row = self.localizar(conn, dados)
            if row["estado"] != PENDENTE:
                raise ErroCadastro(409, "Seu e-mail já foi confirmado. Aguarde a criação do painel.")
            conn.execute("DELETE FROM cadastros WHERE id=?", (row["id"],))
        return {}

    def confirmar(self, dados, ip):
        self.limite("confirmar", ip, 45, 15 * MINUTO)
        codigo = texto(dados, "codigo").strip()
        if not re.fullmatch(r"[0-9]{6}", codigo):
            raise ErroCadastro(400, "Digite os seis números do código.", "codigo")
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            row = self.localizar(conn, dados)
            if row["estado"] != PENDENTE:
                return self.situacao(row)
            if row["codigo_expira_em"] <= agora or row["chances"] <= 0:
                raise ErroCadastro(410, "O código expirou ou atingiu o limite de tentativas. Solicite um novo código.", "codigo")
            certo = row["codigo_enviado_em"] is not None and hmac.compare_digest(
                row["codigo_hash"], self.digest(row["token_hash"], codigo),
            )
            if certo:
                self.conferir_vaga(conn)
                conn.execute(
                    "UPDATE cadastros SET estado='criando', verificado_em=?, codigo_hash=NULL WHERE id=?",
                    (agora, row["id"]),
                )
                return {"estado": "criando"}
            conn.execute("UPDATE cadastros SET chances=chances-1 WHERE id=?", (row["id"],))
        raise ErroCadastro(400, "O código não confere. Verifique o e-mail recebido.", "codigo")

    def progresso(self, dados, ip):
        self.limite("progresso", ip, 120, MINUTO)
        with self.conexao() as conn:
            return self.situacao(self.localizar(conn, dados))

    def entrada_confirmada(self, dados, ip):
        self.limite("entrada", ip, 30, MINUTO)
        with self.conexao() as conn:
            row = self.localizar(conn, dados)
            if row["estado"] == "teste" and row["verificado_em"] and self.agora() < row["trial_expira_em"]:
                return {"slug": row["slug"], "pedido": row["token_hash"]}

    def enviar_link_acesso(self, dados, ip):
        self.limite("link_acesso", ip, 10, HORA)
        with self.conexao(escrita=True) as conn:
            row = self.localizar(conn, dados)
            if not row["verificado_em"] or row["link_acesso_em"] is not None:
                return {}
            conn.execute("UPDATE cadastros SET link_acesso_em=? WHERE id=?", (self.agora(), row["id"]))
        try:
            self.mailer.enviar(row["email"], "Como abrir seu painel do Mark CRM",
                              f"Quando a preparação terminar, entre com seu e-mail e senha:\n{self.config.origem}/entrar/")
        except (OSError, ValueError, KeyError):
            with self.conexao(escrita=True) as conn:
                conn.execute("UPDATE cadastros SET link_acesso_em=NULL WHERE id=?", (row["id"],))
            raise ErroCadastro(503, "Não foi possível enviar o link. Acesse /entrar/ quando seu painel estiver pronto.") from None
        return {}

    def situacao(self, row):
        estado = row["estado"]
        if estado == "teste" and self.agora() >= row["trial_expira_em"]:
            estado = "bloqueado"
        result = {"estado": estado, "slug": row["slug"]}
        if estado in ("teste", "pago"):
            result["url"] = f"{self.config.origem}/entrar/"
        if row["trial_expira_em"] is not None:
            result["trial_expira_em"] = datetime.fromtimestamp(row["trial_expira_em"], timezone.utc).isoformat()
        return result

    def enviar_link_checkout(self, dados, ip):
        if not self.config.cobranca_url:
            raise ErroCadastro(503, "A assinatura está temporariamente indisponível.")
        self.limite("link_checkout_ip", ip, 10, HORA)
        slug = validar_slug(texto(dados, "slug").strip().lower())
        self.limite("link_checkout_conta", self.digest("slug", slug), 3, HORA)
        with self.conexao(escrita=True) as conn:
            row = conn.execute("SELECT email, estado FROM cadastros WHERE slug=?", (slug,)).fetchone()
            if not row or row["estado"] not in ("teste", "bloqueado"):
                return {}
            token = secrets.token_urlsafe(32)
            conn.execute(
                "UPDATE cadastros SET link_checkout_hash=?, link_checkout_expira_em=? WHERE slug=?",
                (self.digest("checkout", token), self.agora() + 30 * MINUTO, slug),
            )
        link = f"{self.config.origem}/planos/?conta={slug}#chave={token}"
        try:
            self.mailer.enviar(row["email"], "Confirme o acesso à assinatura do Mark CRM", f"Abra este link em até 30 minutos:\n{link}")
        except (OSError, ValueError, KeyError):
            raise ErroCadastro(503, "O e-mail não pôde ser enviado agora. Tente novamente em instantes.") from None
        return {}

    def checkout(self, dados, ip):
        if not self.config.cobranca_url:
            raise ErroCadastro(503, "A assinatura está temporariamente indisponível.")
        self.limite("checkout", ip, 45, 15 * MINUTO)
        slug = validar_slug(texto(dados, "slug").strip().lower())
        token = texto(dados, "token")
        if not TOKEN.fullmatch(token):
            raise ErroCadastro(403, "Confirme o acesso à conta por e-mail.")
        wa = dados.get("whatsapp_extra")
        disco = dados.get("armazenamento_extra")
        if type(wa) is not int or type(disco) is not int or not 0 <= wa <= 998 or not 0 <= disco <= 999:
            raise ErroCadastro(400, "Confira as quantidades de WhatsApps e de armazenamento.")
        nome = texto(dados, "pagador_nome").strip()
        documento = texto(dados, "cpf_cnpj").strip()
        if not 2 <= len(nome) <= 100 or not nome.isprintable():
            raise ErroCadastro(400, "Informe o nome do pagador.", "pagador_nome")
        if not re.fullmatch(r"[0-9./-]{11,18}", documento) or len(re.sub(r"\D", "", documento)) not in (11, 14):
            raise ErroCadastro(400, "Informe 11 dígitos para CPF ou 14 para CNPJ.", "cpf_cnpj")
        if dados.get("aceite_mensal") is not True:
            raise ErroCadastro(400, "Confirme o valor mensal para abrir a fatura.", "aceite_mensal")
        with self.conexao(escrita=True) as conn:
            row = conn.execute("SELECT * FROM cadastros WHERE slug=?", (slug,)).fetchone()
            auto = row and hmac.compare_digest(row["token_hash"], self.digest("token", token))
            link = row and (row["link_checkout_expira_em"] or 0) > self.agora() and hmac.compare_digest(
                row["link_checkout_hash"], self.digest("checkout", token),
            )
            if not (auto or link):
                raise ErroCadastro(403, "Confirme o acesso à conta por e-mail.")
            if row["estado"] == "pago":
                return {"estado": "pago"}
            if row["estado"] == "encerrando":
                raise ErroCadastro(409, "O encerramento desta conta já começou.")
            if row["estado"] not in ("teste", "bloqueado"):
                raise ErroCadastro(409, "Aguarde a criação do painel para abrir a assinatura.")
            if row["numeros"] is None:
                conn.execute(
                    "UPDATE cadastros SET numeros=?, armazenamento_extra=?, proxima_tentativa=0 WHERE slug=?",
                    (wa + 1, disco, slug),
                )
            elif (row["numeros"], row["armazenamento_extra"]) != (wa + 1, disco):
                raise ErroCadastro(409, "Já existe um pedido com outros adicionais. Reabra com os mesmos valores ou fale com o suporte.")
        if row["pedido_preparado_em"] is None:
            return {"estado": "preparando"}
        pedido = {
            "slug": slug, "plano": "essencial", "numeros": wa + 1, "armazenamento_extra": disco, "teste": True,
            "pagador": {"nome": nome, "cpf_cnpj": documento, "email": row["email"]},
        }
        if self.config.simulacao_token:
            resultado = self.cobranca.post("checkout", pedido)
            if resultado.get("simulacao") is not True:
                raise ErroCadastro(503, "A cobrança local precisa estar em simulação.")
            return {"estado": "simulacao"}
        fatura = self.cobranca.checkout(pedido)
        return {"estado": "fatura", "url_pagamento": fatura} if fatura else {"estado": "pagamento_confirmado"}

    def acesso(self, slug):
        with self.conexao() as conn:
            row = conn.execute("SELECT estado, trial_expira_em FROM cadastros WHERE slug=?", (slug,)).fetchone()
        if not row or row["estado"] in (PENDENTE, "criando"):
            return 503
        if row["estado"] == "pago" or (row["estado"] == "teste" and self.agora() < row["trial_expira_em"]):
            return 204
        return 303
