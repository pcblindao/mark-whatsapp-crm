#!/usr/bin/env bash
set -euo pipefail
umask 077

modo="${1:---verificar}"
if [[ $# -gt 1 || ( "$modo" != --verificar && "$modo" != --abrir && "$modo" != --abrir-teste && "$modo" != --fechar-teste ) ]]; then
  echo "Uso: bash abrir-cadastro-manual.sh [--verificar|--abrir|--abrir-teste|--fechar-teste]" >&2
  exit 2
fi
if [[ $EUID -ne 0 ]]; then
  echo "Execute como root na VPS MarkCloud." >&2
  exit 2
fi

conf=/etc/markcloud/cadastro.conf
smtp=/etc/markcloud/smtp.conf
dropin=/etc/systemd/system/markcloud-cadastro.service.d/smtp.conf
api=markcloud-cadastro.service
fila=markcloud-cadastro-fila.service
origem=https://crm.markcloud.com.br
teste_atual=/root/cadastro-teste-atual
export PYTHONPATH=/opt/markcloud/cadastro

exec 9>/run/lock/markcloud-cadastro-abertura.lock
flock -x 9

reverter() {
  install -o root -g root -m 0600 "$backup/cadastro.conf" "$conf.novo"
  mv -f -- "$conf.novo" "$conf"
  if [[ -e "$backup/smtp.conf" ]]; then
    cp -a "$backup/smtp.conf" "$dropin"
  else
    rm -f -- "$dropin"
  fi
  systemctl daemon-reload
  systemctl restart "$api" "$fila"
}

verificar_modo() {
  curl -fsS --retry 4 --retry-all-errors --max-time 8 "$origem/api/cadastro/config" |
    python3 -B -c 'import json, sys
c = json.load(sys.stdin)
modo, checkout = sys.argv[1:]
esperado = (c.get("simulacao") is True) if modo == "simulacao" else (
    not c.get("simulacao") and bool(c.get("cadastro_abre_em_breve")) == (modo == "privado")
    and (c["termos_versao"], c["privacidade_versao"]) == ("2.0", "1.0"))
sys.exit(0 if esperado and c["checkout"] == checkout else "Configuração pública diferente da esperada.")' "$1" "${2:-}"
}

if [[ "$modo" == --fechar-teste ]]; then
  [[ -L "$teste_atual" ]] || { echo "Nenhum teste privado está configurado." >&2; exit 1; }
  backup="$(readlink -- "$teste_atual")"
  [[ "$backup" =~ ^/root/cadastro-manual-[a-zA-Z0-9]{8}$ ]] || exit 2
  cmp -s "$conf" "$backup/novo.conf" || cmp -s "$conf" "$backup/cadastro.conf" || {
    echo "A configuração mudou desde a abertura. Confira antes de restaurar." >&2
    exit 1
  }
  reverter
  verificar_modo simulacao
  rm -f -- "$backup/convite.txt" "$teste_atual"
  echo "Janela privada encerrada. Cadastro público em homologação."
  exit 0
fi

if [[ "$modo" != --verificar && -L "$teste_atual" ]]; then
  echo "Encerre a janela privada com --fechar-teste antes de abrir novamente." >&2
  exit 1
fi

python3 -B - <<'PY'
import json
import re
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path
from urllib.request import urlopen

from configuracao import Mailer

problemas = []
smtp = Path("/etc/markcloud/smtp.conf")
if not smtp.is_file() or stat.S_IMODE(smtp.stat().st_mode) != 0o600 or not Mailer(smtp).configurado():
    problemas.append("Configure o SMTP do cadastro em arquivo 0600.")
capacidade = Path("/var/lib/markcloud-entrada-indice/capacidade.json")
try:
    dados = json.loads(capacidade.read_text(encoding="utf-8"))
    if dados["ativos"] >= dados["limite"]:
        problemas.append(f"Sem vaga no host ({dados['ativos']}/{dados['limite']} clientes ativos).")
except (OSError, ValueError, TypeError, KeyError):
    problemas.append("Confira a capacidade publicada pelo índice de entrada.")
banco = "file:/var/lib/markcloud-cadastro/cadastro.sqlite3?mode=ro"
with closing(sqlite3.connect(banco, uri=True, timeout=5)) as conn:
    if conn.execute("SELECT 1 FROM cadastros WHERE email LIKE '%.invalid' LIMIT 1").fetchone():
        problemas.append("Encerre os cadastros fictícios antes de habilitar o envio real.")
for rota, versao in (("termos.html", "2.0"), ("privacidade.html", "1.0")):
    try:
        with urlopen(f"https://crm.markcloud.com.br/legal/{rota}", timeout=8) as resposta:
            documento = resposta.read(200_000).decode("utf-8")
            if (not re.search(rf"<strong>Versão:</strong>\s*{re.escape(versao)}(?=\s|<)", documento)
                    or "Versão preliminar." in documento
                    or re.search(r"<(?:strong|b)>\s*\[", documento)):
                problemas.append(f"Publique a versão {versao} preenchida de {rota}.")
    except (OSError, UnicodeError):
        problemas.append(f"Documento público indisponível em /legal/{rota}.")
if problemas:
    sys.exit("\n".join(problemas))
PY
conferir_servicos() {
  local unidade
  for unidade in "$api" "$fila" markcloud-cadastro-verificar.timer; do
    systemctl is-active --quiet "$unidade" || {
      echo "Unidade inativa: $unidade" >&2
      return 1
    }
  done
}
conferir_servicos
if [[ "$modo" == --verificar ]]; then
  echo "Pré-checagem aprovada. Confirme a entrega SMTP com a equipe antes da abertura."
  exit 0
fi

backup="$(mktemp -d /root/cadastro-manual-XXXXXXXX)"
cp -a "$conf" "$backup/cadastro.conf"
if [[ -e "$dropin" ]]; then cp -a "$dropin" "$backup/smtp.conf"; fi
awk -F= '$1 !~ /^[[:space:]]*(CADASTRO_SIMULACAO|CADASTRO_SIMULACAO_TOKEN|CADASTRO_COBRANCA_URL|COBRANCA_CHECKOUT_TOKEN|CADASTRO_MAX_TESTES|CADASTRO_HOMOLOGACAO_(HASH|EMAIL|EXPIRA_EM)|TERMOS_VERSAO|PRIVACIDADE_VERSAO)[[:space:]]*$/' "$conf" > "$backup/novo.conf"
cat >> "$backup/novo.conf" <<'CONF'
CADASTRO_SIMULACAO=0
CADASTRO_MAX_TESTES=1
TERMOS_VERSAO=2.0
PRIVACIDADE_VERSAO=1.0
CONF
if [[ "$modo" == --abrir ]] && ! grep -Eq '^[[:space:]]*CADASTRO_SIMULACAO[[:space:]]*=[[:space:]]*1[[:space:]]*$' "$conf"; then
  # Conserva o checkout legado quando já configurado fora da simulação.
  awk -F= '$1 ~ /^[[:space:]]*(CADASTRO_COBRANCA_URL|COBRANCA_CHECKOUT_TOKEN)[[:space:]]*$/' "$conf" >> "$backup/novo.conf"
fi
if [[ "$modo" == --abrir-teste ]]; then
  verificar_modo simulacao
  python3 -B - "$backup" <<'PY'
import getpass
import hashlib
import secrets
import sys
import time
from pathlib import Path

from regras import ErroCadastro, validar_email

backup = Path(sys.argv[1])
try:
    email = validar_email({"email": getpass.getpass("E-mail que a equipe autorizou para este teste: ")})
except ErroCadastro:
    sys.exit("Informe um e-mail válido.")
if email.endswith(".invalid"):
    sys.exit("Informe uma caixa real de teste.")
token = secrets.token_hex(32)
resumo = hashlib.sha256(token.encode()).hexdigest()
with (backup / "novo.conf").open("a") as conf:
    conf.write(f"CADASTRO_HOMOLOGACAO_HASH={resumo}\n"
               f"CADASTRO_HOMOLOGACAO_EMAIL={email}\n"
               f"CADASTRO_HOMOLOGACAO_EXPIRA_EM={int(time.time()) + 3600}\n")
(backup / "convite.txt").write_text("https://crm.markcloud.com.br/cadastro/#homologacao=" + token + "\n")
PY
fi

checkout="$(python3 -B -c 'import sys
from pathlib import Path
from configuracao import Config
config = Config.carregar(Path(sys.argv[1]))
print("/api/cadastro/checkout" if config.cobranca_url else "")' "$backup/novo.conf")"
if [[ "$modo" == --abrir-teste ]]; then ln -s -- "$backup" "$teste_atual"; fi
trap 'reverter' ERR
install -d -m 0755 "$(dirname "$dropin")"
printf '[Service]\nLoadCredential=smtp.conf:%s\n' "$smtp" > "$backup/dropin"
install -m 0644 "$backup/dropin" "$dropin"
install -o root -g root -m 0600 "$backup/novo.conf" "$conf.novo"
mv -f -- "$conf.novo" "$conf"
systemctl daemon-reload
systemctl restart "$api" "$fila"
conferir_servicos
if [[ "$modo" == --abrir-teste ]]; then
  verificar_modo privado
  python3 -B - "$origem" "$backup/convite.txt" <<'PY'
import json
import sys
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

origem, arquivo = sys.argv[1:]
token = parse_qs(urlsplit(Path(arquivo).read_text().strip()).fragment)["homologacao"][0]
api = origem + "/api/cadastro/"
headers = {"Origin": origem, "Content-Type": "application/json"}
try:
    with urlopen(Request(api + "iniciar", b"{}", headers), timeout=8):
        sys.exit("A API aceitou uma tentativa sem convite.")
except HTTPError as erro:
    if erro.code != 403:
        sys.exit("A API não confirmou o bloqueio sem convite.")
dados = json.dumps({"token": token}).encode()
with urlopen(Request(api + "homologacao", dados, headers), timeout=8) as resposta:
    cookie = SimpleCookie(resposta.headers.get("Set-Cookie", ""))["__Host-markcloud-homologacao"]
    if not (cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Lax"):
        sys.exit("O convite não criou um acesso privado seguro.")
with urlopen(Request(api + "config", headers={"Cookie": f"{cookie.key}={cookie.value}"}), timeout=8) as resposta:
    config = json.load(resposta)
    if config.get("cadastro_abre_em_breve") or config.get("simulacao") or config["checkout"]:
        sys.exit("O convite não habilitou o cadastro privado sem checkout.")
PY
  echo "Janela privada válida por uma hora. Convite em $backup/convite.txt."
else
  verificar_modo publico "$checkout"
  echo "Cadastro público aberto no plano Grátis. Configuração anterior em $backup."
fi
trap - ERR
