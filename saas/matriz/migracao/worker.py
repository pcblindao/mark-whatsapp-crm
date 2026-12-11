"""Inicia a rotina importada mantendo diretórios e contas da instalação."""
import json
import os
import sys
from pathlib import Path

HOME = Path("/home/whats")
PRINCIPAL = HOME / "WhatsApp-Assistente"
SEGUNDA = HOME / "WhatsApp-Assistente-conta2"
PONTE = HOME / "whatsapp-mcp/whatsapp-bridge"
PONTE2 = HOME / "whatsapp-mcp/whatsapp-bridge-conta2"
PONTE_IMAGEM = "/usr/local/bin/whatsapp-bridge"
RUNTIME = Path(__file__).parent
ROTINAS = {
    "ponte": (PONTE, [str(PONTE / "whatsapp-bridge")]),
    "ponte-conta2": (PONTE2, [str(PONTE2 / "whatsapp-bridge")]),
    "painel": (PRINCIPAL, [sys.executable, "painel/server.py"]),
    "painel-conta2": (SEGUNDA, [sys.executable, "painel/server.py"]),
    "notificador": (PRINCIPAL, [sys.executable, "notificador.py"]),
    "transcritor": (PRINCIPAL, [sys.executable, "transcritor_servico.py"]),
}


def executar(nome):
    diretorio, comando = ROTINAS[nome]
    anterior = json.loads((RUNTIME / "ambiente.json").read_text(encoding="utf-8"))[nome]
    ambiente = {k: os.environ[k] for k in ("PATH", "LANG", "TZ", "PYTHONUNBUFFERED") if k in os.environ} | anterior
    ambiente["HOME"] = str(HOME)
    if nome in ("ponte", "ponte-conta2", "painel", "painel-conta2") and "MARK_DOWNLOADS_SIMULTANEOS" in os.environ:
        ambiente.setdefault("MARK_DOWNLOADS_SIMULTANEOS", os.environ["MARK_DOWNLOADS_SIMULTANEOS"])
    if nome in ("ponte", "ponte-conta2"):
        if os.environ.get("MARK_MATRIZ_BRIDGE_IMAGEM") == "1":
            comando = [PONTE_IMAGEM]
        store = diretorio / "store"
        ambiente.update(
            BRIDGE_STORE=str(store),
            BRIDGE_MESSAGES_DB=str(store / "messages.db"),
            BRIDGE_WHATSAPP_DB=str(store / "whatsapp.db"),
            BRIDGE_PORT="8080" if nome == "ponte" else "8081",
            BRIDGE_ACCOUNT_ID="principal" if nome == "ponte" else "conta2",
        )
    if nome in ("painel", "painel-conta2") and "MARK_SAUDE_CHAVE" in os.environ:
        ambiente["MARK_SAUDE_CHAVE"] = os.environ["MARK_SAUDE_CHAVE"]
    if nome in ("painel", "painel-conta2"):
        for chave in ("PAINEL_TRANSCRICAO_WORKERS", "PAINEL_TRANSCRICAO_FILA", "PAINEL_CAMPANHA_WORKERS"):
            if chave in os.environ:
                ambiente.setdefault(chave, os.environ[chave])
    if nome == "painel":
        for chave in ("MARK_SAAS_MATRIZ_CATALOGO", "MARK_SAAS_MATRIZ_LOCAL"):
            if chave in os.environ:
                ambiente[chave] = os.environ[chave]
        ambiente["SLUG"] = os.environ["SLUG"]
        ambiente["PAINEL_HOST"] = "0.0.0.0"
        ambiente["PAINEL_PROXY"] = "whatsapp.mktcommarcos.com.br"
        ambiente["PAINEL_PROXY_ALIAS"] = os.environ["CRM_DOMAIN"]
        ambiente["PAINEL_PROXY_CONFIAVEL"] = "1"
        ambiente["MARK_TENANT_SLUG"] = ambiente["SLUG"]
        ambiente["PAINEL_PORTA"] = "8780"
        ambiente["BRIDGE_URL"] = "http://127.0.0.1:8080"
        ambiente["BRIDGE_STORE"] = str(PONTE / "store")
        ambiente["TRANSCRICOES_DB"] = str(PRINCIPAL / "transcricoes.db")
    if nome == "painel-conta2":
        ambiente["PAINEL_HOST"] = "127.0.0.1"
        ambiente["PAINEL_PORTA"] = "8781"
        ambiente["BRIDGE_URL"] = "http://127.0.0.1:8081"
        ambiente["BRIDGE_STORE"] = str(PONTE2 / "store")
    os.chdir(diretorio)
    os.execve(comando[0], comando, ambiente)


if __name__ == "__main__":
    executar(sys.argv[1])
