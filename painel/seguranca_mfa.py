"""Verificação em duas etapas, confirmação de sessão e auditoria da matriz."""
import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from cryptography.fernet import Fernet, InvalidToken


DONO = "dono"
ROTA_MFA = "/api/seguranca/mfa"
ROTA_GESTAO = "/api/gestao/mfa"
ROTA_CONFIRMAR = "/api/saas/seguranca"
ROTA_AUDITORIA = "/api/saas/auditoria"
SEM_CACHE = {"Cache-Control": "no-store"}
JANELA = 600
CLIENTE = re.compile(r"[a-z][a-z0-9-]{1,29}[a-z0-9]", re.ASCII)
SENSIVEIS = frozenset(("excluir", "suspender", "pausar", "bloquear", "reativar", "atualizar",
                        "backup", "exportar", "alterar-plano", "criar", "precos", "plano",
                        "arquivar", "vinculo", "mcp"))
AUDITAVEIS = SENSIVEIS | {"editar", "configurar-suporte"}


class Erro(Exception):
    def __init__(self, mensagem, status=400, **campos):
        super().__init__(mensagem)
        self.status = status
        self.corpo = {"erro": mensagem, **campos}


def totp(chave, passo):
    digest = hmac.digest(chave, passo.to_bytes(8, "big"), "sha1")
    deslocamento = digest[-1] & 15
    numero = int.from_bytes(digest[deslocamento:deslocamento + 4], "big") & 0x7fffffff
    return f"{numero % 1_000_000:06d}"


def digest(valor):
    return hashlib.sha256(valor.encode()).hexdigest()


class Seguranca:
    def __init__(self, pasta, relogio=time.time):
        pasta = Path(pasta)
        self.banco = pasta / "seguranca-mfa.db"
        self.chave = Path(os.environ.get("MARK_MFA_KEY_FILE") or pasta / "seguranca-mfa.key")
        self.relogio = relogio

    @contextmanager
    def banco_aberto(self, escrita=False):
        if not self.banco.exists():
            try:
                fd = os.open(self.banco, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            except OSError as erro:
                raise Erro("Segurança temporariamente indisponível.", 503) from erro
            else:
                os.close(fd)
        with closing(sqlite3.connect(self.banco, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS fatores (
                    pessoa TEXT PRIMARY KEY, segredo TEXT, versao INTEGER NOT NULL,
                    ultimo INTEGER NOT NULL, recuperacao TEXT NOT NULL,
                    obrigatorio INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS preparos (
                    pessoa TEXT PRIMARY KEY, sessao TEXT NOT NULL, segredo TEXT NOT NULL, expira INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS erros (
                    pessoa TEXT PRIMARY KEY, ate INTEGER NOT NULL, total INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS confirmacoes (
                    sessao TEXT PRIMARY KEY, expira INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS auditoria (
                    id INTEGER PRIMARY KEY, quando INTEGER NOT NULL, ator TEXT NOT NULL,
                    acao TEXT NOT NULL, cliente TEXT, resultado INTEGER);
            """)
            if escrita:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def cifra(self, criar=False):
        try:
            if criar and not self.chave.exists() and not os.environ.get("MARK_MFA_KEY_FILE"):
                fd = os.open(self.chave, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as arquivo:
                    arquivo.write(Fernet.generate_key())
            return Fernet(self.chave.read_bytes().strip())
        except (OSError, ValueError) as erro:
            raise Erro("A verificação em duas etapas está indisponível.", 503) from erro

    def ler(self, db, pessoa):
        return db.execute("SELECT * FROM fatores WHERE pessoa=?", (pessoa,)).fetchone()

    def estado(self, pessoa):
        if not self.banco.exists():
            return False, 0, False
        with self.banco_aberto() as db:
            estado = self.ler(db, pessoa)
        return (bool(estado["segredo"]), estado["versao"], bool(estado["obrigatorio"])) if estado else (False, 0, False)

    def sessao_atual(self, pessoa, sessao):
        try:
            return (sessao[2] if len(sessao) > 2 else 0) == self.estado(pessoa)[1]
        except (sqlite3.Error, Erro):
            return False

    def liberar_tentativa(self, db, pessoa):
        agora = int(self.relogio())
        registro = db.execute("SELECT ate, total FROM erros WHERE pessoa=?", (pessoa,)).fetchone()
        if registro and registro["ate"] > agora and registro["total"] >= 8:
            raise Erro("Muitas tentativas. Aguarde até 15 minutos e tente novamente.", 429, mfa=True)

    def falha(self, db, pessoa):
        agora = int(self.relogio())
        db.execute("DELETE FROM erros WHERE pessoa=? AND ate<=?", (pessoa, agora))
        db.execute("INSERT INTO erros VALUES(?, ?, 1) ON CONFLICT(pessoa) DO UPDATE SET total=total+1",
                   (pessoa, agora + 900))

    def passo(self, segredo, codigo, ultimo=-1):
        if not isinstance(codigo, str) or not re.fullmatch(r"[0-9]{6}", codigo.strip()):
            return None
        try:
            chave = self.cifra().decrypt(segredo.encode())
        except InvalidToken as erro:
            raise Erro("A verificação em duas etapas está indisponível.", 503) from erro
        agora = int(self.relogio()) // 30
        for passo in (agora, agora - 1, agora + 1):
            if passo > ultimo and hmac.compare_digest(totp(chave, passo), codigo.strip()):
                return passo
        return None

    def verificar(self, db, estado, codigo, recuperar=False):
        passo = self.passo(estado["segredo"], codigo, estado["ultimo"])
        pessoa = estado["pessoa"]
        if passo is not None:
            db.execute("UPDATE fatores SET ultimo=? WHERE pessoa=?", (passo, pessoa))
        else:
            if not recuperar or not isinstance(codigo, str) or len(codigo) > 32:
                return False
            normalizado = codigo.strip().upper().replace("-", "")
            if not re.fullmatch(r"[A-F0-9]{20}", normalizado):
                return False
            alvo = digest(normalizado)
            codigos = json.loads(estado["recuperacao"])
            restantes = [item for item in codigos if not hmac.compare_digest(item, alvo)]
            if restantes == codigos:
                return False
            db.execute("UPDATE fatores SET recuperacao=? WHERE pessoa=?", (json.dumps(restantes), pessoa))
        db.execute("DELETE FROM erros WHERE pessoa=?", (pessoa,))
        return True

    def login(self, pessoa, codigo):
        ativo, versao, obrigatorio = self.estado(pessoa)
        if not ativo and not obrigatorio:
            return versao
        if not codigo:
            raise Erro("Informe o código do aplicativo ou um código de recuperação.", 428, mfa=True)
        with self.banco_aberto(escrita=True) as db:
            estado = self.ler(db, pessoa)
            if not estado or not estado["segredo"]:
                raise Erro("Verifique as configurações de segurança e tente entrar novamente.", 403)
            self.liberar_tentativa(db, pessoa)
            if self.verificar(db, estado, codigo, recuperar=True):
                return estado["versao"]
            self.falha(db, pessoa)
        raise Erro("Código inválido ou já usado. Confira e tente novamente.", 401, mfa=True)

    def iniciar(self, pessoa, sessao, identidade):
        import qrcode

        chave = secrets.token_bytes(20)
        manual = base64.b32encode(chave).decode()
        uri = "otpauth://totp/" + quote("Mark CRM:" + identidade, safe=":") + "?" + urlencode(
            {"secret": manual, "issuer": "Mark CRM", "algorithm": "SHA1", "digits": 6, "period": 30})
        imagem = io.BytesIO()
        qrcode.make(uri, box_size=5).save(imagem, format="PNG")
        with self.banco_aberto(escrita=True) as db:
            estado = self.ler(db, pessoa)
            if estado and estado["segredo"]:
                raise Erro("A verificação em duas etapas já está ativa.", 409)
            tem_fator = db.execute("SELECT 1 FROM fatores WHERE segredo IS NOT NULL LIMIT 1").fetchone()
            segredo = self.cifra(criar=not tem_fator).encrypt(chave).decode()
            db.execute("INSERT OR REPLACE INTO preparos VALUES(?, ?, ?, ?)",
                       (pessoa, sessao, segredo, int(self.relogio()) + JANELA))
        return {"chave": manual, "qr": base64.b64encode(imagem.getvalue()).decode()}

    def ativar(self, pessoa, sessao, codigo):
        with self.banco_aberto(escrita=True) as db:
            self.liberar_tentativa(db, pessoa)
            preparo = db.execute("SELECT segredo, expira FROM preparos WHERE pessoa=? AND sessao=?",
                                 (pessoa, sessao)).fetchone()
            if not preparo or preparo["expira"] <= self.relogio():
                raise Erro("A configuração expirou. Gere outro código QR.", 409)
            passo = self.passo(preparo["segredo"], codigo)
            if passo is not None:
                dados = self.ler(db, pessoa)
                versao = (dados["versao"] if dados else 0) + 1
                codigos = [secrets.token_hex(10).upper() for _ in range(8)]
                db.execute("INSERT OR REPLACE INTO fatores VALUES(?, ?, ?, ?, ?, 0)",
                           (pessoa, preparo["segredo"], versao, passo, json.dumps([digest(c) for c in codigos])))
                db.execute("DELETE FROM preparos WHERE pessoa=?", (pessoa,))
                db.execute("DELETE FROM erros WHERE pessoa=?", (pessoa,))
                return versao, ["-".join(c[i:i + 5] for i in range(0, 20, 5)) for c in codigos]
            self.falha(db, pessoa)
        raise Erro("O código não conferiu. Use o código atual do aplicativo.")

    def alterar(self, pessoa, codigo, acao, exigir=False):
        with self.banco_aberto(escrita=True) as db:
            estado = self.ler(db, pessoa)
            if not estado or not estado["segredo"]:
                raise Erro("Ative a verificação em duas etapas primeiro.", 409)
            if acao == "desativar" and estado["obrigatorio"]:
                raise Erro("Desligue a exigência da matriz antes de desativar a verificação.", 409)
            self.liberar_tentativa(db, pessoa)
            if self.verificar(db, estado, codigo):
                if acao == "exigir":
                    db.execute("UPDATE fatores SET obrigatorio=? WHERE pessoa=?", (int(exigir), pessoa))
                    return estado["versao"]
                versao = estado["versao"] + 1
                db.execute("UPDATE fatores SET segredo=NULL, versao=?, ultimo=-1, recuperacao='[]' WHERE pessoa=?",
                           (versao, pessoa))
                return versao
            self.falha(db, pessoa)
        raise Erro("Código inválido ou já usado. Aguarde o próximo código.")

    def confirmar(self, vinculo, codigo, confere_senha):
        with self.banco_aberto(escrita=True) as db:
            estado = self.ler(db, DONO)
            usa_mfa = bool(estado and (estado["segredo"] or estado["obrigatorio"]))
            self.liberar_tentativa(db, DONO)
            if usa_mfa:
                valido = bool(estado["segredo"] and self.verificar(db, estado, codigo))
            else:
                valido = confere_senha()
            if valido:
                agora = int(self.relogio())
                db.execute("DELETE FROM confirmacoes WHERE expira<=?", (agora,))
                db.execute("INSERT OR REPLACE INTO confirmacoes VALUES (?, ?)", (vinculo, agora + JANELA))
                db.execute("DELETE FROM erros WHERE pessoa=?", (DONO,))
                return
            self.falha(db, DONO)
        raise Erro("Código inválido ou já usado. Aguarde o próximo código." if usa_mfa else "Senha incorreta.", 403)

    def confirmada(self, vinculo):
        if not vinculo or not self.banco.exists():
            return False
        with self.banco_aberto() as db:
            return bool(db.execute("SELECT 1 FROM confirmacoes WHERE sessao=? AND expira>?",
                                   (vinculo, self.relogio())).fetchone())

    def auditar(self, ator, acao, cliente):
        with self.banco_aberto(escrita=True) as db:
            agora = int(self.relogio())
            db.execute("DELETE FROM auditoria WHERE quando<?", (agora - 90 * 86400,))
            return db.execute("INSERT INTO auditoria (quando, ator, acao, cliente) VALUES (?, ?, ?, ?)",
                              (agora, ator, acao, cliente)).lastrowid

    def resultado(self, evento, status):
        with self.banco_aberto(escrita=True) as db:
            db.execute("UPDATE auditoria SET resultado=? WHERE id=?", (status, evento))

    def auditoria(self):
        with self.banco_aberto() as db:
            return [dict(row) for row in db.execute(
                "SELECT quando, ator, acao, cliente, resultado FROM auditoria ORDER BY id DESC LIMIT 100")]

    def conferir_senha(self, pessoa, confere):
        with self.banco_aberto(escrita=True) as db:
            self.liberar_tentativa(db, pessoa)
            if confere():
                return
            self.falha(db, pessoa)
        raise Erro("Senha incorreta.", 403)


def corpo_json(cabecalhos, entrada, limite):
    tamanhos = cabecalhos.get_all("Content-Length") or []
    if (cabecalhos.get_content_type() != "application/json" or cabecalhos.get("Transfer-Encoding")
            or len(tamanhos) != 1 or not re.fullmatch(r"[0-9]{1,6}", tamanhos[0])
            or not 0 < int(tamanhos[0]) <= limite):
        raise Erro("Confira os dados do pedido.")
    bruto = entrada.read(int(tamanhos[0]))
    try:
        dados = json.loads(bruto) if len(bruto) == int(tamanhos[0]) else None
    except (ValueError, RecursionError):
        dados = None
    if not isinstance(dados, dict):
        raise Erro("Confira os dados do pedido.")
    return dados


def instalar(Handler, g):
    seguranca = g["MFA"]
    get0, post0 = Handler.do_GET, Handler.do_POST
    matriz_mod = g["saas_matriz"]
    gestao = g["gestao_mod"]
    gestao.validar_sessao_mfa = lambda uid, versao: seguranca.sessao_atual("gestao:" + str(uid), (None, None, versao))

    def credencial(req):
        token = req._token()
        if not token or not g["sessao_valida"](token):
            return ""
        with g["_acesso_lock"]:
            sessao = g["_sessoes"].get(g["_chave"](token))
        return digest(token + "|" + str(sessao[1:])) if sessao else ""

    def politica(req):
        return matriz_mod.autoriza_pagina(*req._sessao_matriz())

    def autenticado(req):
        sessao = credencial(req)
        if not sessao:
            raise Erro("Entre com seu e-mail e senha para mudar esta configuração.", 403)
        return sessao

    def operacao(req, dados, executar):
        acao = dados.get("acao")
        if not isinstance(acao, str) or acao not in AUDITAVEIS:
            return executar()
        # A confirmação pertence à sessão nativa e às credenciais que a emitiram.
        if acao in SENSIVEIS and not seguranca.confirmada(credencial(req)):
            ativo, _, obrigatorio = seguranca.estado(DONO)
            raise Erro("Confirme sua identidade para continuar.", 428, confirmar="codigo" if ativo or obrigatorio else "senha")
        slug = dados.get("slug")
        if isinstance(slug, str):
            slug = slug.strip().lower()
        cliente = slug if isinstance(slug, str) and CLIENTE.fullmatch(slug) else None
        ator = g["_cfg_painel"]().get("email_login") or "Dono da matriz"
        evento = seguranca.auditar(ator, acao, cliente)
        status = 503
        try:
            status, retorno = executar()
            return status, retorno
        finally:
            seguranca.resultado(evento, status)

    def responder(req, post):
        rota = urlparse(req.path).path
        if rota not in (ROTA_MFA, ROTA_GESTAO, ROTA_CONFIRMAR, ROTA_AUDITORIA):
            return (post0 if post else get0)(req)
        if post:
            req.close_connection = True
        if not req.portaria(post):
            return
        quem = getattr(req, "_ac_quem", None) or {}
        dono = quem.get("tipo") == DONO
        pessoa = quem.get("pessoa") or {}
        id_pessoa = DONO if dono else "pessoa:" + pessoa["id"] if pessoa.get("id") else ""
        da_gestao = rota == ROTA_GESTAO
        if da_gestao:
            token = req._cookie("gestao_sessao")
            usuario = gestao.user_for_token(token)
            if not usuario:
                return req.json({"erro": "Entre com seu usuário individual."}, 401, extra=SEM_CACHE)
            id_pessoa = "gestao:" + str(usuario["id"])
        try:
            if not id_pessoa or (rota not in (ROTA_MFA, ROTA_GESTAO) and not politica(req)):
                raise Erro("Rota inexistente.", 404)
            if rota == ROTA_AUDITORIA and not post:
                return req.json({"eventos": seguranca.auditoria()}, extra=SEM_CACHE)
            ativo, _, obrigatorio = seguranca.estado(id_pessoa)
            if rota in (ROTA_MFA, ROTA_GESTAO) and not post:
                matriz = not da_gestao and dono and politica(req)
                return req.json({"ativo": ativo, "obrigatorio": obrigatorio, "matriz": matriz,
                                 "sessao": da_gestao or bool(credencial(req))}, extra=SEM_CACHE)
            if not post or rota == ROTA_AUDITORIA:
                raise Erro("Método não permitido.", 405)
            sessao = digest(token) if da_gestao else autenticado(req)
            dados = corpo_json(req.headers, req.rfile, 4096)
            senha = dados.get("senha")
            codigo = dados.get("codigo")
            if da_gestao:
                confere = lambda: gestao.senha_confere(usuario["id"], senha)
            elif dono:
                confere = lambda: g["senha_confere"](senha)
            else:
                confere = lambda: g["_acessos_mod"]._senha_ok(
                    g["_acessos_mod"].pessoa_por_id(pessoa["id"]), senha)
            if rota == ROTA_CONFIRMAR:
                seguranca.confirmar(sessao, codigo, confere)
                return req.json({"confirmada": True, "validade": JANELA}, extra=SEM_CACHE)
            acao = dados.get("acao")
            if pessoa.get("trocar_senha"):
                raise Erro("Troque a senha inicial antes de configurar esta proteção.", 403)
            if acao == "ativar":
                _, codigos = seguranca.ativar(id_pessoa, sessao, codigo)
                retorno = {"ativo": True, "recuperacao": codigos}
            elif acao in ("iniciar", "desativar", "exigir"):
                seguranca.conferir_senha(id_pessoa, confere)
                if acao == "iniciar":
                    identidade = usuario["username"] if da_gestao else (
                        g["_cfg_painel"]().get("email_login") if dono else pessoa.get("email"))
                    if not identidade:
                        raise Erro("Cadastre seu e-mail de login primeiro.", 409)
                    slug = os.environ.get("SLUG", "")
                    if CLIENTE.fullmatch(slug):
                        identidade += " (" + slug + ")"
                    return req.json(seguranca.iniciar(id_pessoa, sessao, identidade), extra=SEM_CACHE)
                exigir = dados.get("exigir")
                if acao == "exigir" and (da_gestao or not dono or not politica(req) or type(exigir) is not bool):
                    raise Erro("Apenas o dono da matriz pode alterar esta exigência.", 403)
                seguranca.alterar(id_pessoa, codigo, acao, exigir)
                retorno = {"ativo": acao != "desativar", "obrigatorio": acao == "exigir" and exigir}
            else:
                raise Erro("Ação inválida.")
            return req.json(retorno, extra=SEM_CACHE)
        except Erro as erro:
            return req.json(erro.corpo, erro.status, extra=SEM_CACHE)
        except (OSError, sqlite3.Error):
            return req.json({"erro": "Segurança temporariamente indisponível."}, 503, extra=SEM_CACHE)

    g["operacao_saas_confirmada"] = operacao
    Handler.do_GET = lambda self: responder(self, False)
    Handler.do_POST = lambda self: responder(self, True)
