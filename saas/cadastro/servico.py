import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from cobranca_cliente import Cobranca
from configuracao import CorreioSimulado, Mailer, Markctl
from emails import ASSINAR, WHATS_VENDAS, confirmacao, enviar
from politica_senha import BASES_COMUNS
from rastreio import EVENTO_ID, Rastreio, extrair_origem, novo_evento_id, origem_guardada
from regras import (ErroCadastro, RESERVADOS, TOKEN, base_slug, texto, validar_dados, validar_email,
                    validar_segmento_cargo, validar_slug)
from telefones import PAISES_PUBLICOS

MINUTO = 60
HORA = 60 * MINUTO
DIA = 24 * HORA
VIDA_CODIGO = 15 * MINUTO
INTERVALO_REENVIO = MINUTO
PENDENTE = "pendente"
GRATIS = "gratis"
LOTADO = f"O cadastro está sem vagas agora. Fale com a gente pelo WhatsApp: {WHATS_VENDAS}."
CAPACIDADE = Path("/var/lib/markcloud-entrada-indice/capacidade.json")

def daqui_a_12_meses(agora):
    data = datetime.fromtimestamp(agora, timezone.utc)
    try:
        expira = data.replace(year=data.year + 1)
    except ValueError:  # 29 de fevereiro em ano não bissexto.
        expira = data.replace(year=data.year + 1, day=28)
    return int(expira.timestamp())


class Cadastro:
    def __init__(self, config, *, mailer=None, markctl=None, cobranca=None, rastreio=None, clock=time.time):
        self.config = config
        if mailer is None:
            if config.simulacao_token:
                mailer = CorreioSimulado(config.dados / "correio")
            else:
                mailer = Mailer(config.smtp, destinatario=config.homologacao_email, ate=config.homologacao_expira_em)
        self.mailer = mailer
        self.markctl = markctl if markctl is not None else Markctl(config.markctl, bool(config.trava_cobranca))
        self.cobranca = cobranca if cobranca is not None else Cobranca(config)
        self.rastreio = rastreio if rastreio is not None else Rastreio(config)
        self.clock = clock
        self.db = config.dados / "cadastro.sqlite3"
        with self.conexao() as conn:
            conn.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        with self.conexao(escrita=True) as conn:
            conn.execute("DROP TABLE IF EXISTS captcha")
            colunas = {row["name"] for row in conn.execute("PRAGMA table_info(cadastros)")}
            for coluna, tipo in (
                ("exclusao_prevista_em", "INTEGER"), ("aviso_exclusao_em", "INTEGER"),
                ("confirmacao_link_hash", "TEXT"), ("reenvio_liberado_em", "INTEGER"),
                ("entrada_hash", "TEXT"),
                ("boas_vindas_pendente", "INTEGER NOT NULL DEFAULT 0"),
                ("whatsapp_contato", "TEXT"),
                ("plano_inicial", "TEXT NOT NULL DEFAULT 'teste'"),
                ("segmento", "TEXT"), ("segmento_outro", "TEXT"), ("cargo", "TEXT"),
                ("origem", "TEXT"), ("meta_event_id", "TEXT NOT NULL DEFAULT ''"),
            ):
                if coluna not in colunas:
                    conn.execute(f"ALTER TABLE cadastros ADD COLUMN {coluna} {tipo}")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS cadastro_link ON cadastros(confirmacao_link_hash)")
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
        with self.conexao(escrita=True) as conn:
            self.registrar_limite(conn, acao, chave, maximo, janela)

    def registrar_limite(self, conn, acao, chave, maximo, janela):
        agora = self.agora()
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
            conn.execute("DELETE FROM testes_encerrados WHERE expira_em<=?", (agora,))
            conn.execute("DELETE FROM cadastros WHERE estado=? AND criado_em<=?", (PENDENTE, agora - DIA))
            conn.execute("UPDATE cadastros SET confirmacao_link_hash=NULL WHERE codigo_expira_em<=? "
                         "AND confirmacao_link_hash IS NOT NULL", (agora,))
            conn.execute("UPDATE cadastros SET entrada_hash=NULL WHERE verificado_em<=? AND entrada_hash IS NOT NULL",
                         (agora - VIDA_CODIGO,))

    def configuracao_publica(self):
        publico = {
            "checkout": "/api/cadastro/checkout" if self.config.cobranca_url else "",
            "prazo_exclusao_dias": self.config.prazo_exclusao_dias,
            "termos_versao": self.config.termos_versao,
            "privacidade_versao": self.config.privacidade_versao,
            "paises_whatsapp": PAISES_PUBLICOS,
            "bases_senhas_comuns": BASES_COMUNS,
        }
        if self.config.meta_pixel_id:
            publico["meta_pixel_id"] = self.config.meta_pixel_id
        if self.config.simulacao_token:
            publico.update(simulacao=True, checkout="")
        elif not self.smtp_configurado():
            publico.update(cadastro_abre_em_breve=True, checkout="")
        return publico

    def smtp_configurado(self):
        return not isinstance(self.mailer, Mailer) or self.mailer.configurado()

    def conferir_vaga(self, conn):
        ativos = conn.execute(
            "SELECT COUNT(*) FROM cadastros WHERE estado IN ('criando', 'teste')",
        ).fetchone()[0]
        lotado = False
        if CAPACIDADE.is_file():
            valores = json.loads(CAPACIDADE.read_text(encoding="utf-8"))
            lotado = valores["ativos"] >= valores["limite"]
        if lotado or ativos >= self.config.max_testes:
            raise ErroCadastro(409, LOTADO)

    def disponivel(self, slug, ip):
        self.limite("endereco", ip, 60, MINUTO)
        slug = validar_slug(slug.strip().lower())
        with self.conexao() as conn:
            row = conn.execute(
                """SELECT 1 FROM cadastros WHERE slug=? AND (estado!=? OR criado_em>?)
                UNION ALL SELECT 1 FROM testes_encerrados WHERE slug_hash=? AND expira_em>?""",
                (slug, PENDENTE, self.agora() - DIA, self.digest("slug", slug), self.agora()),
            ).fetchone()
        return {"disponivel": row is None and not (self.config.tenants / slug).exists()}

    def slug_da_empresa(self, conn, empresa):
        base = base_slug(empresa)
        for numero in range(1, 10001):
            sufixo = f"-{numero}" if numero > 1 else ""
            slug = base[:31 - len(sufixo)].rstrip("-") + sufixo
            ocupado = conn.execute(
                "SELECT 1 FROM cadastros WHERE slug=? UNION ALL SELECT 1 FROM testes_encerrados WHERE slug_hash=? AND expira_em>?",
                (slug, self.digest("slug", slug), self.agora()),
            ).fetchone()
            if slug not in RESERVADOS and not ocupado and not (self.config.tenants / slug).exists():
                return slug
        raise ErroCadastro(503, "Não foi possível preparar o cadastro desta empresa. Fale com o suporte.")

    def validar_destino(self, email):
        if self.config.simulacao_token and not email.endswith(".invalid"):
            raise ErroCadastro(400, "Use apenas e-mail fictício com final .invalid.", "email")
        if self.config.homologacao_email and email != self.config.homologacao_email:
            raise ErroCadastro(400, "Use o e-mail autorizado para este teste.", "email")

    def contato_livre(self, conn, campo, valor, excluir_id=0):
        coluna = "email" if campo == "email" else "whatsapp_hash"
        anterior = self.digest("email", valor) if campo == "email" else valor
        if conn.execute(
            f"SELECT 1 FROM cadastros WHERE {coluna}=? AND id!=? "
            f"UNION ALL SELECT 1 FROM testes_encerrados WHERE {campo}_hash=? AND expira_em>?",
            (valor, excluir_id, anterior, self.agora()),
        ).fetchone():
            rotulo = "e-mail" if campo == "email" else "WhatsApp"
            raise ErroCadastro(409, f"Já existe um cadastro ou teste com esse {rotulo}.", campo)

    def novo_codigo(self, token_hash, anterior=None):
        while True:
            codigo = f"{secrets.randbelow(1_000_000):06d}"
            codigo_hash = self.digest(token_hash, codigo)
            if codigo_hash != anterior:
                return codigo, codigo_hash

    def enviar_confirmacao(self, token_hash, email, codigo, chave, chave_hash):
        url = f"{self.config.origem}/cadastro/#confirmar={chave}"
        try:
            confirmacao(self.mailer, email, codigo, url)
        except (OSError, ValueError, KeyError):
            return False
        with self.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET codigo_enviado_em=? WHERE token_hash=? AND confirmacao_link_hash=?",
                         (self.agora(), token_hash, chave_hash))
        return True

    def iniciar(self, dados, ip):
        self.limite("iniciar", ip, 10, HORA)
        if dados.get("empresa_site") not in (None, ""):
            raise ErroCadastro(400, "Não foi possível receber o formulário. Atualize a página e tente novamente.")
        empresa, nome, email, whatsapp, senha = validar_dados(dados)
        segmento, segmento_outro, cargo = validar_segmento_cargo(dados)
        self.validar_destino(email)
        legal = self.configuracao_publica()
        if any(dados.get(k) != legal[k] for k in ("termos_versao", "privacidade_versao")):
            raise ErroCadastro(409, "Os documentos foram atualizados. Recarregue a página e confira o aceite.", "aceite")
        self.limite("envio", self.digest("email", email), 3, HORA)
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(salt), 600_000).hex()
        senha_hash = "$".join(("pbkdf2_sha256", "600000", salt, digest))
        token = secrets.token_urlsafe(32)
        token_hash = self.digest("token", token)
        codigo, codigo_hash = self.novo_codigo(token_hash)
        chave = secrets.token_urlsafe(32)
        chave_hash = self.digest("confirmar-link", chave)
        phone_hash = self.digest("whatsapp", whatsapp.removeprefix("+"))
        rastro = extrair_origem(dados)   # UTM, fbclid, cookies da Meta e página: só o que veio preenchido
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            conn.execute("DELETE FROM cadastros WHERE estado=? AND criado_em<=?", (PENDENTE, agora - DIA))
            self.contato_livre(conn, "email", email)
            self.contato_livre(conn, "whatsapp", phone_hash)
            self.conferir_vaga(conn)
            slug = self.slug_da_empresa(conn, empresa)
            conn.execute(
                """INSERT INTO cadastros (
                    token_hash, slug, email, whatsapp_hash, whatsapp_contato, empresa, nome, senha_hash, codigo_hash,
                    codigo_expira_em, criado_em, aceite_em, termos_versao, privacidade_versao,
                    confirmacao_link_hash, reenvio_liberado_em, plano_inicial, segmento, segmento_outro, cargo,
                    origem, meta_event_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (token_hash, slug, email, phone_hash, whatsapp, empresa, nome, senha_hash, codigo_hash,
                 agora + VIDA_CODIGO, agora, agora, self.config.termos_versao, self.config.privacidade_versao,
                 chave_hash, agora + INTERVALO_REENVIO, GRATIS, segmento, segmento_outro, cargo,
                 json.dumps(rastro, ensure_ascii=False) if rastro else None, novo_evento_id()),
            )
        if not self.enviar_confirmacao(token_hash, email, codigo, chave, chave_hash):
            with self.conexao(escrita=True) as conn:
                conn.execute("DELETE FROM cadastros WHERE token_hash=? AND estado=?", (token_hash, PENDENTE))
            raise ErroCadastro(503, "O e-mail não pôde ser enviado agora. Tente novamente em instantes.")
        return {"token": token, "reenvio_em": max(0, agora + INTERVALO_REENVIO - self.agora())}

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

    def reenviar(self, dados, ip):
        self.limite("reenvio_ip", ip, 10, HORA)
        return self.atualizar_confirmacao(dados)

    def trocar_email(self, dados, ip):
        self.limite("reenvio_ip", ip, 10, HORA)
        email = validar_email(dados)
        self.validar_destino(email)
        return self.atualizar_confirmacao(dados, email)

    def atualizar_confirmacao(self, dados, novo_email=None):
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            row = self.localizar(conn, dados)
            if row["estado"] != PENDENTE:
                return self.situacao(row)
            if row["criado_em"] + DIA <= agora:
                raise ErroCadastro(404, "Cadastro não encontrado. Volte e preencha seus dados novamente.")
            if novo_email is None and self.segundos_reenvio(row) > 0:
                raise ErroCadastro(429, "Aguarde a contagem para reenviar.")
            email = novo_email or row["email"]
            self.contato_livre(conn, "email", email, row["id"])
            token_hash = row["token_hash"]
            self.registrar_limite(conn, "reenvio_cadastro", token_hash, 5, DIA)
            self.registrar_limite(conn, "envio", self.digest("email", email), 3, HORA)
            codigo, codigo_hash = self.novo_codigo(token_hash, row["codigo_hash"])
            chave = secrets.token_urlsafe(32)
            chave_hash = self.digest("confirmar-link", chave)
            reenvio = agora + INTERVALO_REENVIO
            conn.execute(
                """UPDATE cadastros SET email=?, codigo_hash=?, codigo_expira_em=?, chances=5,
                   codigo_enviado_em=NULL, confirmacao_link_hash=?, reenvio_liberado_em=? WHERE id=?""",
                (email, codigo_hash, agora + VIDA_CODIGO, chave_hash, reenvio, row["id"]),
            )
        if not self.enviar_confirmacao(token_hash, email, codigo, chave, chave_hash):
            raise ErroCadastro(503, "O e-mail não pôde ser enviado agora. Aguarde para reenviar.")
        return {"estado": PENDENTE, "email": email, "reenvio_em": max(0, reenvio - self.agora())}

    def segundos_reenvio(self, row):
        liberado = row["reenvio_liberado_em"] or (row["codigo_enviado_em"] or 0) + INTERVALO_REENVIO
        return max(0, liberado - self.agora())

    def localizar_link(self, conn, dados):
        chave = texto(dados, "chave")
        if TOKEN.fullmatch(chave):
            row = conn.execute(
                "SELECT * FROM cadastros WHERE confirmacao_link_hash=? AND codigo_expira_em>?",
                (self.digest("confirmar-link", chave), self.agora()),
            ).fetchone()
            if row and (row["estado"] != PENDENTE or row["criado_em"] + DIA > self.agora()):
                return row
        raise ErroCadastro(410, "O link expirou ou foi substituído. Volte ao cadastro e solicite um novo e-mail.")

    def confirmar_link(self, dados, ip, ip_pessoa="", user_agent=""):
        self.limite("confirmar", ip, 45, VIDA_CODIGO)
        with self.conexao(escrita=True) as conn:
            row = self.localizar_link(conn, dados)
            if row["estado"] != PENDENTE:
                return self.situacao(row)
            if row["codigo_enviado_em"] is None:
                raise ErroCadastro(409, "O envio ainda está sendo confirmado. Abra o link novamente em instantes.")
            situacao, aviso = self.verificar(conn, row, ip_pessoa, user_agent)
            conn.execute("UPDATE cadastros SET codigo_expira_em=? WHERE id=?",
                         (self.agora() + VIDA_CODIGO, row["id"]))
        self.rastreio.completar(*aviso)   # depois de gravar; a entrega é em segundo plano
        return situacao

    def verificar(self, conn, row, ip_pessoa="", user_agent=""):
        """E-mail confirmado: o cadastro passa a 'criando'. Devolve a situação e o aviso da conversão
        (dados da pessoa, origem da chegada, IP e navegador), que o chamador entrega depois de gravar."""
        self.conferir_vaga(conn)
        evento = row["meta_event_id"] if EVENTO_ID.fullmatch(row["meta_event_id"] or "") else novo_evento_id()
        conn.execute(
            "UPDATE cadastros SET estado='criando', verificado_em=?, codigo_hash=NULL, meta_event_id=? WHERE id=?",
            (self.agora(), evento, row["id"]),
        )
        situacao = {"estado": "criando"}
        if self.config.meta_pixel_id:
            situacao["event_id"] = evento   # o mesmo ID que a página manda ao pixel da Meta
        confirmado = {"nome": row["nome"], "whatsapp_contato": row["whatsapp_contato"], "email": row["email"],
                      "meta_event_id": evento}
        return situacao, (confirmado, origem_guardada(row), ip_pessoa, user_agent)

    def confirmar(self, dados, ip, ip_pessoa="", user_agent=""):
        self.limite("confirmar", ip, 45, 15 * MINUTO)
        codigo = texto(dados, "codigo").strip()
        if not re.fullmatch(r"[0-9]{6}", codigo):
            raise ErroCadastro(400, "Digite os seis números do código.", "codigo")
        token = texto(dados, "token")
        if TOKEN.fullmatch(token):
            self.limite("tentativas_codigo", self.digest("token", token), 5, VIDA_CODIGO)
        agora = self.agora()
        situacao = aviso = None
        with self.conexao(escrita=True) as conn:
            row = self.localizar(conn, dados)
            if row["estado"] != PENDENTE:
                return self.situacao(row)
            if row["codigo_expira_em"] <= agora or row["criado_em"] + DIA <= agora or row["chances"] <= 0:
                raise ErroCadastro(410, "O código expirou ou atingiu o limite de tentativas. Solicite um novo código.", "codigo")
            certo = row["codigo_enviado_em"] is not None and hmac.compare_digest(
                row["codigo_hash"], self.digest(row["token_hash"], codigo),
            )
            if certo:
                situacao, aviso = self.verificar(conn, row, ip_pessoa, user_agent)
                situacao["entrada"] = entrada = secrets.token_urlsafe(32)
                conn.execute("UPDATE cadastros SET entrada_hash=? WHERE id=?",
                             (self.digest("entrada", entrada), row["id"]))
            else:
                conn.execute("UPDATE cadastros SET chances=chances-1 WHERE id=?", (row["id"],))
        if situacao is None:
            raise ErroCadastro(400, "O código não confere. Verifique o e-mail recebido.", "codigo")
        self.rastreio.completar(*aviso)   # depois de gravar; a entrega é em segundo plano
        return situacao

    def progresso(self, dados, ip):
        self.limite("progresso", ip, 120, MINUTO)
        with self.conexao() as conn:
            if "chave" in dados:
                row = self.localizar_link(conn, dados)
                if row["estado"] == PENDENTE:
                    return {"estado": PENDENTE}
                return self.situacao(row)
            row = self.localizar(conn, dados)
            if row["estado"] == PENDENTE and row["criado_em"] + DIA <= self.agora():
                raise ErroCadastro(404, "Cadastro não encontrado. Volte e preencha seus dados novamente.")
            return self.situacao(row)

    def entrada_confirmada(self, dados, ip):
        self.limite("entrada", ip, 30, MINUTO)
        with self.conexao() as conn:
            if dados.get("chave"):
                row = self.localizar_link(conn, dados)
            else:
                row = self.localizar(conn, dados)
                entrada = dados.get("entrada")
                if (not isinstance(entrada, str) or not TOKEN.fullmatch(entrada)
                        or not row["entrada_hash"] or self.agora() >= row["verificado_em"] + VIDA_CODIGO
                        or not hmac.compare_digest(row["entrada_hash"], self.digest("entrada", entrada))):
                    return None
            if row["estado"] == "criando" and row["verificado_em"]:
                raise ErroCadastro(425, "Estamos preparando o acesso ao painel.")
            if row["verificado_em"] and self.situacao(row)["estado"] in ("teste", GRATIS):
                return {"slug": row["slug"], "pedido": row["token_hash"]}

    def enviar_link_acesso(self, dados, ip):
        self.limite("link_acesso", ip, 10, HORA)
        agora = self.agora()
        with self.conexao(escrita=True) as conn:
            row = self.localizar_link(conn, dados) if dados.get("chave") else self.localizar(conn, dados)
            if not row["verificado_em"] or self.situacao(row)["estado"] not in ("criando", "teste", GRATIS):
                return {"enviado": False}
            envio = row["link_acesso_em"] or 0
            if envio > 0:
                return {"enviado": True}
            if envio < 0 and agora + envio < 2 * MINUTO:
                return {"enviado": False}
            # Guarda o envio em curso antes de sair da transação para falar com o SMTP.
            conn.execute("UPDATE cadastros SET link_acesso_em=? WHERE id=?", (-agora, row["id"]))
        plano = ("Sua conta é gratuita e não tem prazo de expiração." if row["plano_inicial"] == GRATIS
                 else "O teste de 24 horas começa quando o painel estiver pronto.")
        try:
            enviar(self.mailer, row["email"], "Como abrir seu painel do Mark CRM", [
                "Seu e-mail já foi confirmado. Assim que o painel estiver pronto, entre com seu e-mail e senha.",
                plano,
            ], "Entrar no Mark CRM", f"{self.config.origem}/entrar/", suporte=True)
        except (OSError, ValueError, KeyError):
            with self.conexao(escrita=True) as conn:
                conn.execute("UPDATE cadastros SET link_acesso_em=NULL WHERE id=? AND link_acesso_em=?",
                             (row["id"], -agora))
            raise ErroCadastro(503, "Não foi possível enviar o link. Acesse /entrar/ quando seu painel estiver pronto.") from None
        with self.conexao(escrita=True) as conn:
            conn.execute("UPDATE cadastros SET link_acesso_em=? WHERE id=? AND link_acesso_em=?",
                         (self.agora(), row["id"], -agora))
        return {"enviado": True}

    def situacao(self, row):
        estado = row["estado"]
        if estado == "teste" and self.agora() >= row["trial_expira_em"]:
            estado = "bloqueado"
        result = {"estado": estado}
        if estado != PENDENTE and self.config.meta_pixel_id and row["meta_event_id"]:
            result["event_id"] = row["meta_event_id"]   # a página marca o pixel com este mesmo ID
        if estado == PENDENTE:
            result.update(email=row["email"], reenvio_em=self.segundos_reenvio(row))
        if estado in ("teste", "pago", GRATIS):
            result["url"] = f"{self.config.origem}/entrar/"
        if estado == "bloqueado":
            result["slug"] = row["slug"]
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
            self.mailer.enviar(row["email"], "Assinatura do Mark CRM",
                               f"Assinar o plano Essencial pelo WhatsApp: {ASSINAR}\n\n"
                               f"Para conferir os adicionais, abra o link privado em até 30 minutos. Não o compartilhe.\n{link}")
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
            if row["plano_inicial"] == GRATIS:
                raise ErroCadastro(409, "O plano Grátis não tem assinatura.")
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
        if row["estado"] in ("pago", GRATIS) or (row["estado"] == "teste" and self.agora() < row["trial_expira_em"]):
            return 204
        return 303
