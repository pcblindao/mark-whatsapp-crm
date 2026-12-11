"""Chamados de suporte do SaaS, gravados na conta matriz."""
import base64
import binascii
from contextlib import closing
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path


ROTA = "/api/saas/suporte"
ROTA_NOVO = ROTA + "/novo"
ROTA_INFO = ROTA + "/info"
ROTA_PRINT = ROTA + "/print"
MAX_BODY = 3 * 1024 * 1024
MAX_PRINT = 2 * 1024 * 1024
MAX_TICKETS_PER_MINUTE = 3
_TENANT = re.compile(r"crm-([a-z][a-z0-9-]{1,29}[a-z0-9])\Z", re.ASCII)
_IDEMPOTENCIA = re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\Z", re.ASCII)
_TELEFONE = re.compile(r"\+?[0-9]{10,15}\Z", re.ASCII)
_ASSUNTOS = {"Erro", "Dúvida", "Sugestão"}


def tenant_autenticado(headers):
    """A entrada central remove o cabeçalho de origem e repõe a conta validada."""
    m = _TENANT.fullmatch(headers.get("X-MarkCloud-Account", ""))
    return m.group(1) if m else ""


def _db(conexao):
    conexao.execute("PRAGMA journal_mode=WAL")
    conexao.execute("""CREATE TABLE IF NOT EXISTS suporte_chamados (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT NOT NULL UNIQUE,
        tenant TEXT NOT NULL,
        request_id TEXT NOT NULL,
        assunto TEXT NOT NULL,
        descricao TEXT NOT NULL,
        tecnico TEXT NOT NULL,
        print_path TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL,
        notificado INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant, request_id)
    )""")
    conexao.execute("""CREATE TABLE IF NOT EXISTS suporte_config (
        chave TEXT PRIMARY KEY, valor TEXT NOT NULL
    )""")
    conexao.commit()


class Suporte:
    def __init__(self, banco, pasta_print, enviar_aviso=None, relogio=None):
        self.banco = Path(banco)
        self.pasta_print = Path(pasta_print)
        self.enviar_aviso = enviar_aviso or (lambda chamado, destino: False)
        self.relogio = relogio or time.time

    def _conectar(self):
        self.banco.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.banco, timeout=10)
        c.row_factory = sqlite3.Row
        _db(c)
        return c

    def destino(self):
        with closing(self._conectar()) as c:
            row = c.execute("SELECT valor FROM suporte_config WHERE chave='whatsapp'").fetchone()
        return row["valor"] if row else ""

    def configurar(self, telefone):
        telefone = str(telefone or "").strip()
        if telefone and not _TELEFONE.fullmatch(telefone):
            raise ValueError("Informe o número de suporte com código do país, só com dígitos e + opcional.")
        with closing(self._conectar()) as c:
            c.execute("INSERT INTO suporte_config(chave,valor) VALUES('whatsapp',?) "
                      "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (telefone,))
            c.commit()
        return telefone

    def listar(self, limite=100):
        with closing(self._conectar()) as c:
            rows = c.execute("SELECT codigo,tenant,assunto,descricao,tecnico,criado_em,"
                             "print_path,notificado FROM suporte_chamados ORDER BY id DESC LIMIT ?",
                             (max(1, min(int(limite), 200)),)).fetchall()
        return [{"codigo": r["codigo"], "tenant": r["tenant"], "assunto": r["assunto"],
                 "descricao": r["descricao"], "tecnico": json.loads(r["tecnico"]),
                 "criado_em": r["criado_em"], "notificado": bool(r["notificado"]),
                 "tem_print": bool(r["print_path"])} for r in rows]

    def imagem(self, codigo):
        with closing(self._conectar()) as c:
            row = c.execute("SELECT print_path FROM suporte_chamados WHERE codigo=?", (codigo,)).fetchone()
        if not row or not row["print_path"]:
            return None
        path = Path(row["print_path"])
        try:
            if path.parent.resolve() != self.pasta_print.resolve() or path.is_symlink():
                return None
            return path.read_bytes()
        except OSError:
            return None

    def imagem_tipo(self, codigo):
        with closing(self._conectar()) as c:
            row = c.execute("SELECT print_path FROM suporte_chamados WHERE codigo=?", (codigo,)).fetchone()
        if not row or not row["print_path"]:
            return ""
        return "image/png" if row["print_path"].endswith(".png") else "image/jpeg"

    def criar(self, tenant, dados):
        if not _TENANT.fullmatch("crm-" + str(tenant)):
            raise ValueError("Conta inválida.")
        if not isinstance(dados, dict):
            raise ValueError("Confira os dados do chamado.")
        descricao = dados.get("descricao")
        if not isinstance(descricao, str) or not descricao.strip() or len(descricao) > 5000:
            raise ValueError("Descreva o que aconteceu (até 5.000 caracteres).")
        assunto = dados.get("assunto", "")
        if assunto not in ("", None, *_ASSUNTOS):
            raise ValueError("Escolha um assunto válido.")
        request_id = dados.get("request_id", "")
        if not isinstance(request_id, str) or not _IDEMPOTENCIA.fullmatch(request_id):
            raise ValueError("Atualize o formulário e tente novamente.")
        tecnico = _sanitizar_tecnico(dados.get("tecnico"))
        img, ext = _decodificar_print(dados.get("print"))
        agora = float(self.relogio())
        self.pasta_print.mkdir(parents=True, exist_ok=True)
        with closing(self._conectar()) as c:
            recentes = c.execute("SELECT COUNT(*) FROM suporte_chamados WHERE tenant=? AND criado_em>=?",
                                 (tenant, datetime.fromtimestamp(agora - 60, timezone.utc).isoformat())).fetchone()[0]
            anterior = c.execute("SELECT * FROM suporte_chamados WHERE tenant=? AND request_id=?",
                                 (tenant, request_id)).fetchone()
            if not anterior and recentes >= MAX_TICKETS_PER_MINUTE:
                raise Limite("Muitos chamados em pouco tempo. Aguarde um minuto e tente de novo.")
            if anterior:
                chamado = dict(anterior)
            else:
                codigo = "SUP-" + datetime.fromtimestamp(agora, timezone.utc).strftime("%Y%m%d") + "-" + secrets.token_hex(3).upper()
                caminho = ""
                if img:
                    caminho = str(self.pasta_print / (codigo.lower() + ext))
                    Path(caminho).write_bytes(img)
                criado = datetime.fromtimestamp(agora, timezone.utc).isoformat()
                c.execute("INSERT INTO suporte_chamados(codigo,tenant,request_id,assunto,descricao,tecnico,"
                          "print_path,criado_em) VALUES(?,?,?,?,?,?,?,?)",
                          (codigo, tenant, request_id, assunto or "Sem assunto", descricao.strip(),
                           json.dumps(tecnico, ensure_ascii=False), caminho, criado))
                c.commit()
                chamado = dict(c.execute("SELECT * FROM suporte_chamados WHERE codigo=?", (codigo,)).fetchone())
        if not chamado["notificado"]:
            destino = self.destino()
            try:
                enviado = bool(destino and self.enviar_aviso(chamado, destino))
            except Exception:
                enviado = False
            if enviado:
                with closing(self._conectar()) as c:
                    c.execute("UPDATE suporte_chamados SET notificado=1 WHERE codigo=?", (chamado["codigo"],))
                    c.commit()
                chamado["notificado"] = 1
        return {"success": True, "ticket": chamado["codigo"], "notificado": bool(chamado["notificado"])}


class Limite(ValueError):
    pass


def _sanitizar_tecnico(dados):
    if not isinstance(dados, dict):
        return {}
    saida = {}
    for campo, maximo in (("conta", 80), ("numero_ativo", 80), ("pagina", 100), ("navegador", 160), ("versao", 80)):
        valor = dados.get(campo, "")
        if isinstance(valor, str):
            # Não guardar query strings, fragmentos, linhas de mensagem ou conteúdo livre.
            valor = valor.split("?", 1)[0].split("#", 1)[0][:maximo]
            saida[campo] = valor
    erros = dados.get("erros", [])
    if isinstance(erros, list):
        saida["erros"] = [{"tipo": str(e.get("tipo", ""))[:24],
                            "rota": str(e.get("rota", "")).split("?", 1)[0][:100],
                            "status": int(e.get("status", 0)) if str(e.get("status", "0")).isdigit() else 0}
                           for e in erros[-10:] if isinstance(e, dict)]
    return saida


def _decodificar_print(valor):
    if not valor:
        return b"", ""
    if not isinstance(valor, str):
        raise ValueError("O print não pôde ser lido. Remova-o e tente novamente.")
    m = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", valor)
    if not m:
        raise ValueError("Anexe um print PNG ou JPEG válido.")
    try:
        dados = base64.b64decode(m.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("O print não pôde ser lido. Remova-o e tente novamente.")
    if not dados or len(dados) > MAX_PRINT:
        raise ValueError("O print deve ter no máximo 2 MB.")
    if (m.group(1) == "png" and not dados.startswith(b"\x89PNG\r\n\x1a\n") or
            m.group(1) == "jpeg" and not dados.startswith(b"\xff\xd8\xff")):
        raise ValueError("O arquivo anexado não é uma imagem válida.")
    return dados, ".png" if m.group(1) == "png" else ".jpg"
