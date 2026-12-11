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
    ambiente = os.environ | anterior
    ambiente["HOME"] = str(HOME)
    if nome == "painel":
        ambiente["PAINEL_HOST"] = "0.0.0.0"
        ambiente["PAINEL_PROXY"] = "whatsapp.mktcommarcos.com.br"
        ambiente["PAINEL_PROXY_ALIAS"] = os.environ["CRM_DOMAIN"]
        ambiente["PAINEL_PROXY_CONFIAVEL"] = "1"
    if nome == "painel-conta2":
        ambiente["PAINEL_HOST"] = "127.0.0.1"
    os.chdir(diretorio)
    os.execve(comando[0], comando, ambiente)


if __name__ == "__main__":
    executar(sys.argv[1])
