"""Prévia local da tela Hotel com dados fictícios.

Sobe um servidor só na interface 127.0.0.1, sem bibliotecas externas. Serve
painel/hotel.tpl em /modulos/hotel com o mesmo CSP de painel/server.py (hash
sha256 do script inline) e responde às rotas de docs/hotel.md com respostas
fictícias. Os cenários mudam permissões e estado do módulo:

    python tests/hotel_preview.py                  # porta 8765, cenário gerente
    python tests/hotel_preview.py --porta 8800

Troque de cenário sem reiniciar:
    http://127.0.0.1:8765/preview/cenario?nome=recepcao

Cenários: gerente, recepcao, leitura, desligado, desligado_leitura, sem_acesso, erro.
Nenhum dado real: nomes, telefones e documentos são inventados.
"""
from __future__ import annotations

import argparse
import base64
import copy
import datetime as dt
import hashlib
import json
import math
import re
import struct
import sys
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
TEMPLATE = RAIZ / "painel" / "hotel.tpl"
CONTA = "conta-previa"          # conta padrão (a que o servidor põe na página)
CONTAS = (CONTA, "conta-outra")  # duas contas fictícias, com dados separados, para testar o isolamento

CENARIOS = {
    "gerente": {"ativo": True, "perm": {"ver": True, "editar": True, "gerir": True}},
    "recepcao": {"ativo": True, "perm": {"ver": True, "editar": True, "gerir": False}},
    "leitura": {"ativo": True, "perm": {"ver": True, "editar": False, "gerir": False}},
    "desligado": {"ativo": False, "perm": {"ver": True, "editar": True, "gerir": True}},
    "desligado_leitura": {"ativo": False, "perm": {"ver": True, "editar": False, "gerir": False}},
    "sem_acesso": {"ativo": False, "perm": {"ver": False, "editar": False, "gerir": False}},
    "erro": {"ativo": True, "perm": {"ver": True, "editar": True, "gerir": True}, "falha": True},
}


def script_hash(html: str) -> str:
    """Mesmo cálculo do csp_com_scripts: CRLF vira LF antes do hash."""
    partes = []
    for bloco in re.findall(r"<script>(.*?)</script>", html, re.S):
        texto = bloco.replace("\r\n", "\n").encode("utf-8")
        partes.append("'sha256-" + base64.b64encode(hashlib.sha256(texto).digest()).decode() + "'")
    return " ".join(partes)


def csp(html: str) -> str:
    return (
        "default-src 'none'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src " + script_hash(html) + "; connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; object-src 'none'; frame-src 'self'; worker-src 'none'; "
        "manifest-src 'self'; frame-ancestors 'self'"
    )


def png_1x1() -> bytes:
    """PNG fictício de 1x1 pixel, sem arquivo externo."""
    def bloco(tipo: bytes, dados: bytes) -> bytes:
        corpo = tipo + dados
        return struct.pack(">I", len(dados)) + corpo + struct.pack(">I", zlib.crc32(corpo) & 0xFFFFFFFF)
    cabeca = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    linha = b"\x00" + bytes([0x9A, 0xF0, 0xCF])
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", cabeca) + bloco(b"IDAT", zlib.compress(linha)) + bloco(b"IEND", b"")


def dados_iniciais(conta: str = CONTA) -> dict:
    dados = _dados_base()
    if conta != CONTA:
        # Outra conta: nomes e configuração diferentes, para ver se algum dado vaza entre contas.
        dados["config"]["nome"] = "Pousada da outra conta"
        for r in dados["reservas"]:
            r["nome"] = "Outra conta · " + r["nome"]
        dados["quartos"] = [dict(q, nome="B" + q["nome"]) for q in dados["quartos"]]
    return dados


def _dados_base() -> dict:
    hoje = dt.date.today()
    def d(n: int) -> str:
        return (hoje + dt.timedelta(days=n)).isoformat()
    agora = int(dt.datetime.now().timestamp())
    tipos = [
        {"id": 1, "nome": "Standard casal", "descricao": "Cama de casal, banheiro privativo.", "ocupacao_base": 2,
         "capacidade": 3, "aceita_pet": False, "diaria_cent": 18000, "adulto_extra_cent": 5000,
         "crianca_cent": 3000, "pet_cent": 0, "comodidades": ["ar-condicionado", "wifi"], "ativo": True},
        {"id": 2, "nome": "Família", "descricao": "Duas camas de solteiro e cama de casal.", "ocupacao_base": 3,
         "capacidade": 5, "aceita_pet": True, "diaria_cent": 26000, "adulto_extra_cent": 6000,
         "crianca_cent": 4000, "pet_cent": 4000, "comodidades": ["varanda"], "ativo": True},
    ]
    quartos = [
        {"id": 101, "tipo_id": 1, "nome": "101", "limpeza": "limpo", "ativo": True},
        {"id": 102, "tipo_id": 1, "nome": "102", "limpeza": "sujo", "ativo": True},
        {"id": 201, "tipo_id": 2, "nome": "201", "limpeza": "limpando", "ativo": True},
        {"id": 202, "tipo_id": 2, "nome": "202", "limpeza": "manutencao", "ativo": True},
    ]
    reservas = [
        {"id": 1, "codigo": "EX1001", "quarto_id": 101, "tipo_id": 1, "nome": "Hóspede Exemplo A", "telefone": "(00) 00000-0001",
         "adultos": 2, "criancas": [], "pets": 0, "entrada": d(0), "saida": d(3), "status": "hospedado",
         "origem": "recepcao", "expira_em": None, "total_cent": 54000, "sinal_cent": 16200, "observacoes": ""},
        {"id": 2, "codigo": "EX1002", "quarto_id": 102, "tipo_id": 1, "nome": "Hóspede Exemplo B", "telefone": "(00) 00000-0002",
         "adultos": 1, "criancas": [], "pets": 0, "entrada": d(1), "saida": d(2), "status": "confirmada",
         "origem": "recepcao", "expira_em": None, "total_cent": 18000, "sinal_cent": 5400, "observacoes": ""},
        {"id": 3, "codigo": "EX1003", "quarto_id": 201, "tipo_id": 2, "nome": "Hóspede Exemplo C", "telefone": "(00) 00000-0003",
         "adultos": 2, "criancas": [3, 8], "pets": 1, "entrada": d(2), "saida": d(6), "status": "pre_reserva",
         "origem": "ia", "expira_em": agora + 95 * 60, "total_cent": 104000, "sinal_cent": 31200, "observacoes": ""},
        {"id": 4, "codigo": "EX1004", "quarto_id": 202, "tipo_id": 2, "nome": "Hóspede Exemplo D", "telefone": "(00) 00000-0004",
         "adultos": 2, "criancas": [], "pets": 0, "entrada": d(-4), "saida": d(-1), "status": "finalizada",
         "origem": "recepcao", "expira_em": None, "total_cent": 78000, "sinal_cent": 23400, "observacoes": ""},
    ]
    bloqueios = [
        {"id": 1, "quarto_id": 102, "inicio": d(4), "fim": d(6), "motivo": "Troca de chuveiro", "canal_id": None, "uid": None},
    ]
    tarifas = [
        {"id": 1, "nome": "Fim de semana", "tipo_id": None, "inicio": d(0), "fim": d(60), "dias": [4, 5],
         "diaria_cent": 22000, "min_noites": 2, "prioridade": 5, "ativo": True},
    ]
    canais = [
        {"id": 1, "quarto_id": 101, "nome": "Canal Exemplo", "url_mascarada": "https://exemplo.invalido/…",
         "ultima_ok": agora - 3600, "ultimo_erro": None, "conflitos": 0, "ativo": True},
    ]
    pagamentos = {1: [{"id": 1, "valor_cent": 16200, "forma": "pix", "em": agora - 7200, "estornado_em": None}]}
    hospedes = {1: [{"id": 1, "nome": "Hóspede Exemplo A", "telefone": "(00) 00000-0001", "documento_mascarado": "***.***.***-00"}]}
    pedidos = [
        {"id": 1, "reserva_id": 1, "quarto_id": 101, "tipo": "limpeza", "descricao": "Toalhas extras", "status": "aberto",
         "responsavel": "Equipe exemplo", "reserva_codigo": "EX1001"},
    ]
    fotos = [{"id": 1, "tipo_id": 1, "legenda": "Vista do quarto exemplo", "ordem": 1}]
    config = {"ativo": True, "nome": "Pousada Exemplo", "checkin": "14:00", "checkout": "12:00", "sinal_pct": 30,
              "prazo_min": 120, "crianca_gratis_ate": 5, "pix_chave": "exemplo@invalido.test", "pix_nome": "Pousada Exemplo",
              "pix_cidade": "CIDADE", "politica": "", "avaliacao_url": "", "ia_pre_reserva": False}
    return {"tipos": tipos, "quartos": quartos, "reservas": reservas, "bloqueios": bloqueios, "tarifas": tarifas,
            "canais": canais, "pagamentos": pagamentos, "hospedes": hospedes, "pedidos": pedidos, "fotos": fotos,
            "config": config, "historico": {}, "prox_id": 100}


class Estado:
    def __init__(self, conta: str = CONTA) -> None:
        self.conta = conta
        self.dados = dados_iniciais(conta)
        self.lock = threading.Lock()
        self.trocar("gerente")

    def trocar(self, nome: str) -> None:
        self.cenario = nome
        self.ativo = CENARIOS[nome]["ativo"]

    def perfil(self) -> dict:
        # Cópia: ligar ou desligar o módulo não altera o cenário original.
        return dict(CENARIOS[self.cenario], ativo=self.ativo)


ESTADOS = {c: Estado(c) for c in CONTAS}
ESTADO = ESTADOS[CONTA]      # conta da requisição atual; trocada sob TRAVA
CONTA_ATUAL = CONTA
TRAVA = threading.RLock()    # uma requisição por vez: a prévia é pequena e isso evita misturar contas


def noites(entrada: str, saida: str) -> list[str]:
    a = dt.date.fromisoformat(entrada)
    b = dt.date.fromisoformat(saida)
    return [(a + dt.timedelta(days=i)).isoformat() for i in range((b - a).days)]


def cotar(params: dict) -> dict:
    entrada = params["entrada"]
    saida = params["saida"]
    adultos = int(params.get("adultos", 2))
    criancas = [int(x) for x in str(params.get("criancas", "")).split(",") if x.strip() != ""]
    pets = int(params.get("pets", 0))
    dados = ESTADO.dados
    opcoes, motivos = [], []
    ns = noites(entrada, saida)
    for t in dados["tipos"]:
        if not t["ativo"]:
            continue
        if adultos + sum(1 for c in criancas if c > 5) > t["capacidade"]:
            motivos.append({"tipo_id": t["id"], "nome": t["nome"], "motivo": "Capacidade menor que o grupo."})
            continue
        if pets and not t["aceita_pet"]:
            motivos.append({"tipo_id": t["id"], "nome": t["nome"], "motivo": "Não aceita pet."})
            continue
        livres = [q for q in dados["quartos"] if q["tipo_id"] == t["id"] and q["ativo"] and not ocupado(q["id"], ns)]
        if not livres:
            motivos.append({"tipo_id": t["id"], "nome": t["nome"], "motivo": "Sem vaga nessas datas."})
            continue
        det, total = [], 0
        for n in ns:
            tarifa = next((x for x in dados["tarifas"] if x["ativo"] and x["tipo_id"] in (None, t["id"])
                           and x["inicio"] <= n <= x["fim"] and dt.date.fromisoformat(n).weekday() in x["dias"]), None)
            cent = tarifa["diaria_cent"] if tarifa else t["diaria_cent"]
            det.append({"data": n, "cent": cent, "tarifa": tarifa["nome"] if tarifa else None})
            total += cent
        extra_adultos = max(adultos - t["ocupacao_base"], 0) * t["adulto_extra_cent"] * len(ns)
        total += extra_adultos + pets * t["pet_cent"] * len(ns)
        sinal = math.ceil(total * dados["config"]["sinal_pct"] / 100)
        opcoes.append({"tipo_id": t["id"], "nome": t["nome"], "descricao": t["descricao"], "livres": len(livres),
                       "noites": len(ns), "total_cent": total, "sinal_cent": sinal, "noites_detalhe": det})
    return {"opcoes": opcoes, "motivos": motivos}


def ocupado(quarto_id: int, ns: list[str]) -> bool:
    dados = ESTADO.dados
    for r in dados["reservas"]:
        if r["quarto_id"] != quarto_id or r["status"] not in ("pre_reserva", "confirmada", "hospedado"):
            continue
        if r["status"] == "pre_reserva" and r["expira_em"] and r["expira_em"] < dt.datetime.now().timestamp():
            continue
        if any(r["entrada"] <= n < r["saida"] for n in ns):
            return True
    for b in dados["bloqueios"]:
        if b["quarto_id"] == quarto_id and any(b["inicio"] <= n < b["fim"] for n in ns):
            return True
    return False


def mapa(params: dict) -> dict:
    dados = ESTADO.dados
    return {"quartos": copy.deepcopy(dados["quartos"]), "reservas": copy.deepcopy(dados["reservas"]),
            "bloqueios": copy.deepcopy(dados["bloqueios"])}


def resumo() -> dict:
    dados = ESTADO.dados
    hoje = dt.date.today().isoformat()
    return {
        "chegadas": sum(1 for r in dados["reservas"] if r["entrada"] == hoje and r["status"] in ("confirmada", "pre_reserva")),
        "saidas": sum(1 for r in dados["reservas"] if r["saida"] == hoje and r["status"] == "hospedado"),
        "hospedados": sum(1 for r in dados["reservas"] if r["status"] == "hospedado"),
        "pre_reservas": sum(1 for r in dados["reservas"] if r["status"] == "pre_reserva"),
        "livres_hoje": sum(1 for q in dados["quartos"] if not ocupado(q["id"], [hoje])),
        "pedidos": sum(1 for p in dados["pedidos"] if p["status"] != "feito"),
    }


def ficha(rid: int) -> dict | None:
    dados = ESTADO.dados
    r = next((x for x in dados["reservas"] if x["id"] == rid), None)
    if r is None:
        return None
    return {
        "reserva": copy.deepcopy(r),
        "pagamentos": copy.deepcopy(dados["pagamentos"].get(rid, [])),
        "hospedes": copy.deepcopy(dados["hospedes"].get(rid, [])),
        "pedidos": [copy.deepcopy(p) for p in dados["pedidos"] if p["reserva_id"] == rid],
        "historico": [{"em": int(dt.datetime.now().timestamp()), "evento": "Criada (exemplo)", "autor": "Recepção exemplo"}],
    }


def mudar_status(rid: int, novo: str, motivo: str) -> dict:
    dados = ESTADO.dados
    r = next((x for x in dados["reservas"] if x["id"] == rid), None)
    if r is None:
        raise ValueError("Reserva não encontrada.")
    permitidos = {"pre_reserva": ["confirmada", "cancelada", "expirada"], "confirmada": ["hospedado", "cancelada", "nao_compareceu"],
                  "hospedado": ["finalizada"]}
    if novo not in permitidos.get(r["status"], []):
        raise ValueError(f"Não dá para mudar de {r['status']} para {novo}.")
    r["status"] = novo
    return r


class Handler(BaseHTTPRequestHandler):
    server_version = "HotelPrevia/1.0"

    def log_message(self, formato, *args):  # silencioso no terminal
        return

    def enviar(self, status: int, corpo: bytes, tipo: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, status: int, payload: dict) -> None:
        self.enviar(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def erro(self, status: int, mensagem: str) -> None:
        self.json(status, {"success": False, "erro": mensagem})

    def corpo_json(self) -> dict:
        tam = int(self.headers.get("Content-Length") or 0)
        bruto = self.rfile.read(tam) if tam else b"{}"
        try:
            return json.loads(bruto.decode("utf-8") or "{}")
        except ValueError:
            return {}

    def conta_pedida(self, q: dict) -> str:
        # Como o servidor real: cabeçalho X-WhatsApp-Account-ID; na foto (que o navegador busca em <img>), account_id na URL.
        return (self.headers.get("X-WhatsApp-Account-ID") or q.get("account_id") or "").strip()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/preview/cenario":
            nome = q.get("nome", "")
            if nome not in CENARIOS:
                return self.erro(400, "Cenário desconhecido.")
            with TRAVA:
                for estado in ESTADOS.values():
                    with estado.lock:
                        estado.trocar(nome)
            return self.json(200, {"success": True, "cenario": nome})
        if url.path == "/modulos/hotel":
            return self.pagina()
        if url.path == "/preview/pai":
            # Página que faz o papel do painel: define a conta ativa e embute a tela do Hotel (mesma origem).
            conta = q.get("conta", CONTA)
            if conta not in CONTAS:
                return self.erro(400, "Conta desconhecida.")
            pai = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Painel de exemplo</title>'
                   f'<script>window.__WA_ACCOUNT_ID = "{conta}";</script>'
                   '<iframe id="quadro" title="Hotel" src="/modulos/hotel" style="width:100%;height:900px;border:0"></iframe>')
            return self.enviar(200, pai.encode("utf-8"), "text/html; charset=utf-8")
        if url.path == "/favicon.ico":
            return self.enviar(204, b"", "image/x-icon")
        if url.path.startswith("/api/hotel"):
            return self.com_conta(self.conta_pedida(q), lambda: self.rota_get(url, q))
        self.enviar(404, b"Nao encontrado", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        url = urlparse(self.path)
        if url.path != "/api/hotel":
            return self.enviar(404, b"Nao encontrado", "text/plain; charset=utf-8")
        if self.headers.get("X-Painel") != "1" or not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.erro(400, "Requisição inválida.")
        dados = self.corpo_json()
        self.com_conta(self.conta_pedida({}), lambda: self.api_post(dados))

    def com_conta(self, conta: str, rota) -> None:
        # Escolhe os dados da conta pedida e só então responde. Conta desconhecida: 401.
        global ESTADO, CONTA_ATUAL
        if conta not in ESTADOS:
            return self.erro(401, "Conta não informada.")
        with TRAVA:
            ESTADO = ESTADOS[conta]
            CONTA_ATUAL = conta
            return rota()

    def rota_get(self, url, q: dict) -> None:
        if url.path == "/api/hotel/foto":
            return self.enviar(200, png_1x1(), "image/png")
        if url.path == "/api/hotel":
            return self.api_get(q)
        self.enviar(404, b"Nao encontrado", "text/plain; charset=utf-8")

    def pagina(self) -> None:
        html = TEMPLATE.read_text(encoding="utf-8-sig").replace("__WA_ACCOUNT_ID__", CONTA)
        corpo = html.encode("utf-8")
        self.enviar(200, corpo, "text/html; charset=utf-8", {"Content-Security-Policy": csp(html)})

    def cabecalho_ok(self) -> bool:
        return CONTA_ATUAL in ESTADOS

    def api_get(self, q: dict) -> None:
        if not self.cabecalho_ok():
            return self.erro(401, "Conta não informada.")
        acao = q.get("acao", "")
        perfil = ESTADO.perfil()
        if perfil.get("falha") and acao == "estado":
            return self.erro(500, "Falha simulada para teste de erro.")
        if acao == "estado":
            cfg = dict(ESTADO.dados["config"], ativo=perfil["ativo"])
            if not perfil["perm"]["ver"]:
                return self.json(200, {"success": True, "ativo": perfil["ativo"], "config": {}, "resumo": {},
                                       "permissoes": {"ver": False, "editar": False, "gerir": False}})
            return self.json(200, {"success": True, "ativo": perfil["ativo"], "config": cfg, "resumo": resumo(),
                                   "permissoes": perfil["perm"]})
        if not perfil["ativo"]:
            return self.erro(409, "O módulo Hotel está desligado.")
        if not perfil["perm"]["ver"]:
            return self.erro(403, "Sem permissão para ver o Hotel.")
        if acao == "mapa":
            return self.json(200, dict({"success": True}, **mapa(q)))
        if acao == "cotar":
            return self.json(200, dict({"success": True}, **cotar(q)))
        if acao == "cadastro":
            d = ESTADO.dados
            return self.json(200, {"success": True, "tipos": d["tipos"], "quartos": d["quartos"], "tarifas": d["tarifas"],
                                   "fotos": d["fotos"]})
        if acao == "reservas":
            busca = q.get("busca", "").lower()
            status = q.get("status", "")
            itens = [r for r in ESTADO.dados["reservas"]
                     if (not status or r["status"] == status) and (not busca or busca in r["nome"].lower() or busca in r["codigo"].lower())]
            return self.json(200, {"success": True, "reservas": itens, "mais": False})
        if acao == "reserva":
            f = ficha(int(q.get("id", "0") or 0))
            if f is None:
                return self.erro(404, "Reserva não encontrada.")
            return self.json(200, dict({"success": True}, **f))
        if acao == "pix":
            if not perfil["perm"]["editar"]:
                return self.erro(403, "Sem permissão para gerar Pix.")
            valor = 16200
            return self.json(200, {"success": True, "copia_cola": "00020126EXEMPLO0000000000000000000000000000052040000",
                                   "valor_cent": valor, "recebedor": "Pousada Exemplo"})
        if acao == "pedidos":
            return self.json(200, {"success": True, "pedidos": ESTADO.dados["pedidos"]})
        if acao == "canais":
            if not perfil["perm"]["gerir"]:
                return self.erro(403, "Sem permissão para ver canais.")
            return self.json(200, {"success": True, "canais": ESTADO.dados["canais"]})
        self.erro(400, "Ação desconhecida.")

    def api_post(self, dados: dict) -> None:
        if not self.cabecalho_ok():
            return self.erro(401, "Conta não informada.")
        perfil = ESTADO.perfil()
        acao = dados.get("acao", "")
        if not perfil["ativo"] and acao != "config":
            return self.erro(409, "O módulo Hotel está desligado.")
        niveis = {"pre_reservar": 2, "reserva_editar": 2, "status": 2, "pagamento": 2, "hospede_salvar": 2,
                  "bloquear": 2, "desbloquear": 2, "limpeza": 2, "pedido_salvar": 2,
                  "config": 3, "tipo_salvar": 3, "quarto_salvar": 3, "tarifa_salvar": 3, "foto_salvar": 3,
                  "foto_apagar": 3, "pagamento_estornar": 3, "hospede_documento": 3, "canal_salvar": 3,
                  "canal_sincronizar": 3, "canal_apagar": 3}
        nivel = niveis.get(acao)
        if nivel is None:
            return self.erro(400, "Ação desconhecida.")
        nivel_do_perfil = 3 if perfil["perm"]["gerir"] else 2 if perfil["perm"]["editar"] else 1 if perfil["perm"]["ver"] else 0
        if nivel_do_perfil < nivel:
            return self.erro(403, "Sem permissão para esta ação.")
        with ESTADO.lock:
            return self.executar(acao, dados)

    def executar(self, acao: str, dados: dict) -> None:
        d = ESTADO.dados
        if acao == "pre_reservar":
            ESTADO.dados["prox_id"] += 1
            rid = ESTADO.dados["prox_id"]
            opc = dados.get("tipo_id")
            livres = [q for q in d["quartos"] if q["tipo_id"] == opc and not ocupado(q["id"], noites(dados["entrada"], dados["saida"]))]
            if not livres:
                return self.erro(409, "Este quarto acabou de ser reservado por outra pessoa. Refaça a cotação.")
            reserva = {"id": rid, "codigo": f"EX{rid}", "quarto_id": livres[0]["id"], "tipo_id": opc,
                       "nome": dados.get("nome", ""), "telefone": dados.get("telefone", ""), "adultos": dados.get("adultos", 1),
                       "criancas": dados.get("criancas", []), "pets": dados.get("pets", 0), "entrada": dados["entrada"],
                       "saida": dados["saida"], "status": "pre_reserva", "origem": "recepcao",
                       "expira_em": int(dt.datetime.now().timestamp()) + 120 * 60, "total_cent": 0, "sinal_cent": 0,
                       "observacoes": dados.get("observacoes", "")}
            d["reservas"].append(reserva)
            return self.json(200, {"success": True, "reserva": reserva})
        if acao == "status":
            try:
                r = mudar_status(int(dados["reserva_id"]), dados["status"], dados.get("motivo", ""))
            except ValueError as e:
                return self.erro(409, str(e))
            return self.json(200, {"success": True, "reserva": r})
        if acao == "pagamento":
            rid = int(dados["reserva_id"])
            lista = d["pagamentos"].setdefault(rid, [])
            if any(p.get("chave") == dados.get("chave") for p in lista if dados.get("chave")):
                return self.json(200, {"success": True})
            lista.append({"id": len(lista) + 1, "valor_cent": int(dados["valor_cent"]), "forma": dados.get("forma", "pix"),
                          "em": int(dt.datetime.now().timestamp()), "estornado_em": None, "chave": dados.get("chave")})
            return self.json(200, {"success": True})
        if acao == "bloquear":
            d["bloqueios"].append({"id": len(d["bloqueios"]) + 1, "quarto_id": int(dados["quarto_id"]), "inicio": dados["inicio"],
                                   "fim": dados["fim"], "motivo": dados.get("motivo", ""), "canal_id": None, "uid": None})
            return self.json(200, {"success": True})
        if acao == "desbloquear":
            d["bloqueios"] = [b for b in d["bloqueios"] if b["id"] != int(dados["id"])]
            return self.json(200, {"success": True})
        if acao == "limpeza":
            for q in d["quartos"]:
                if q["id"] == int(dados["quarto_id"]):
                    q["limpeza"] = dados["limpeza"]
            return self.json(200, {"success": True})
        if acao == "pedido_salvar":
            pid = dados.get("id")
            if pid:
                p = next((x for x in d["pedidos"] if x["id"] == int(pid)), None)
                if p:
                    p["status"] = dados.get("status", p["status"])
                return self.json(200, {"success": True})
            d["pedidos"].append({"id": len(d["pedidos"]) + 1, "reserva_id": dados.get("reserva_id"), "quarto_id": int(dados["quarto_id"]),
                                 "tipo": dados.get("tipo", "outro"), "descricao": dados.get("descricao", ""),
                                 "status": "aberto", "responsavel": dados.get("responsavel", ""), "reserva_codigo": ""})
            return self.json(200, {"success": True})
        if acao == "config":
            cfg = {k: v for k, v in dados.items() if k != "acao"}
            d["config"].update({k: v for k, v in cfg.items() if k in d["config"]})
            ESTADO.ativo = bool(cfg.get("ativo", ESTADO.ativo))
            return self.json(200, {"success": True, "config": d["config"]})
        if acao == "tipo_salvar":
            tid = dados.get("id")
            if tid:
                t = next(x for x in d["tipos"] if x["id"] == int(tid))
                t.update({k: v for k, v in dados.items() if k in t})
            else:
                tid = max(x["id"] for x in d["tipos"]) + 1
                d["tipos"].append(dict({"id": tid, "descricao": "", "ocupacao_base": 2, "capacidade": 2, "aceita_pet": False,
                                        "adulto_extra_cent": 0, "crianca_cent": 0, "pet_cent": 0, "comodidades": [], "ativo": True},
                                       **{k: v for k, v in dados.items() if k in ("nome", "diaria_cent", "ocupacao_base", "capacidade",
                                                                                 "aceita_pet", "pet_cent", "descricao",
                                                                                 "adulto_extra_cent", "crianca_cent", "ativo",
                                                                                 "comodidades")}))
            return self.json(200, {"success": True})
        if acao == "quarto_salvar":
            qid = dados.get("id")
            if qid:
                q = next(x for x in d["quartos"] if x["id"] == int(qid))
                q.update({k: v for k, v in dados.items() if k in ("nome", "tipo_id", "limpeza", "ativo")})
            else:
                d["quartos"].append({"id": max(x["id"] for x in d["quartos"]) + 1, "tipo_id": dados["tipo_id"], "nome": dados["nome"],
                                     "limpeza": dados.get("limpeza", "limpo"), "ativo": dados.get("ativo", True)})
            return self.json(200, {"success": True})
        if acao == "tarifa_salvar":
            d["tarifas"].append({"id": len(d["tarifas"]) + 1, **{k: v for k, v in dados.items() if k != "acao"}})
            return self.json(200, {"success": True})
        if acao == "foto_salvar":
            d["fotos"].append({"id": len(d["fotos"]) + 1, "tipo_id": dados["tipo_id"], "legenda": dados.get("legenda", ""),
                               "ordem": dados.get("ordem", 1)})
            return self.json(200, {"success": True})
        if acao == "foto_apagar":
            d["fotos"] = [f for f in d["fotos"] if f["id"] != int(dados["id"])]
            return self.json(200, {"success": True})
        if acao == "canal_salvar":
            d["canais"].append({"id": len(d["canais"]) + 1, "quarto_id": int(dados["quarto_id"]), "nome": dados["nome"],
                                "url_mascarada": "https://exemplo.invalido/…", "ultima_ok": None, "ultimo_erro": None,
                                "conflitos": 0, "ativo": dados.get("ativo", True)})
            return self.json(200, {"success": True})
        if acao == "canal_sincronizar":
            return self.json(200, {"success": True})
        if acao == "canal_apagar":
            d["canais"] = [c for c in d["canais"] if c["id"] != int(dados["id"])]
            return self.json(200, {"success": True})
        if acao == "reserva_editar":
            r = next((x for x in d["reservas"] if x["id"] == int(dados["reserva_id"])), None)
            if r:
                r.update({k: dados[k] for k in ("nome", "telefone", "observacoes") if k in dados})
            return self.json(200, {"success": True})
        if acao == "hospede_salvar":
            # Igual ao backend: sem 'id' cria; com 'id' regrava todos os campos (vazios viram '')
            # e só troca o documento se 'documento' vier no envio.
            rid = int(dados["reserva_id"])
            lista = d["hospedes"].setdefault(rid, [])
            campos = {k: dados.get(k) or "" for k in ("nome", "nascimento", "nacionalidade", "telefone", "email")}
            if dados.get("id") not in (None, ""):
                g = next((x for x in lista if x["id"] == int(dados["id"])), None)
                if g is None:
                    return self.erro(404, "Hóspede não encontrado nesta reserva.")
                g.update(campos)
                if "documento" in dados:
                    g["documento_mascarado"] = "***" + str(dados["documento"])[-2:]
                return self.json(200, {"success": True, "hospede": g})
            g = {"id": len(lista) + 1, **campos, "documento_mascarado": ""}
            if "documento" in dados:
                g["documento_mascarado"] = "***" + str(dados["documento"])[-2:]
            lista.append(g)
            return self.json(200, {"success": True, "hospede": g})
        if acao == "hospede_documento":
            return self.json(200, {"success": True})
        if acao == "pagamento_estornar":
            for lista in d["pagamentos"].values():
                for p in lista:
                    if p["id"] == int(dados["pagamento_id"]):
                        p["estornado_em"] = int(dt.datetime.now().timestamp())
            return self.json(200, {"success": True})
        self.erro(400, "Ação desconhecida.")


def iniciar(porta: int) -> ThreadingHTTPServer:
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    return servidor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Prévia local da tela Hotel com dados fictícios.")
    ap.add_argument("--porta", type=int, default=8765)
    args = ap.parse_args(argv)
    servidor = iniciar(args.porta)
    print(f"Prévia do Hotel em http://127.0.0.1:{args.porta}/modulos/hotel (cenário: gerente)", file=sys.stderr)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
