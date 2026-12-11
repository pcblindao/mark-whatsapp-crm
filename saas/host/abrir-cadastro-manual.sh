#!/usr/bin/env bash
set -euo pipefail
umask 077

modo="${1:---verificar}"
if [[ $# -gt 1 || ( "$modo" != --verificar && "$modo" != --abrir ) ]]; then
  echo "Uso: bash abrir-cadastro-manual.sh [--verificar|--abrir]" >&2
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
export PYTHONPATH=/opt/markcloud/cadastro

python3 -B - <<'PY'
import json
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path
from urllib.request import urlopen

from configuracao import Mailer, ler_conf

problemas = []
smtp = Path("/etc/markcloud/smtp.conf")
if not smtp.is_file() or stat.S_IMODE(smtp.stat().st_mode) != 0o600 or not Mailer(smtp).configurado():
    problemas.append("Configure o SMTP do cadastro em arquivo 0600.")
if ler_conf(Path("/etc/markcloud/cobranca.conf")).get("COBRANCA_SIMULACAO") != "1":
    problemas.append("Mantenha a cobrança automática em simulação durante a operação manual.")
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
for rota in ("termos.md", "privacidade.md"):
    try:
        with urlopen(f"https://crm.markcloud.com.br/legal/{rota}", timeout=8) as resposta:
            documento = resposta.read(200_000).decode("utf-8")
            if "**Versão:** 1.0" not in documento or "**[" in documento:
                problemas.append(f"Publique a versão 1.0 preenchida de {rota}.")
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
reverter() {
  cp -a "$backup/cadastro.conf" "$conf"
  if [[ -e "$backup/smtp.conf" ]]; then
    cp -a "$backup/smtp.conf" "$dropin"
  else
    rm -f -- "$dropin"
  fi
  systemctl daemon-reload
  systemctl restart "$api" "$fila"
}
trap 'reverter' ERR

install -d -m 0755 "$(dirname "$dropin")"
printf '[Service]\nLoadCredential=smtp.conf:%s\n' "$smtp" > "$backup/dropin"
install -m 0644 "$backup/dropin" "$dropin"
awk -F= '$1 !~ /^(CADASTRO_SIMULACAO|CADASTRO_SIMULACAO_TOKEN|CADASTRO_COBRANCA_URL|COBRANCA_CHECKOUT_TOKEN|CADASTRO_MAX_TESTES|TERMOS_VERSAO|PRIVACIDADE_VERSAO)$/' "$conf" > "$backup/novo.conf"
cat >> "$backup/novo.conf" <<'CONF'
CADASTRO_SIMULACAO=0
CADASTRO_MAX_TESTES=1
CADASTRO_COBRANCA_URL=
TERMOS_VERSAO=1.0
PRIVACIDADE_VERSAO=1.0
CONF
python3 -B -c 'from configuracao import Config; from pathlib import Path; import sys; Config.carregar(Path(sys.argv[1]))' "$backup/novo.conf"
install -o root -g root -m 0600 "$backup/novo.conf" "$conf.novo"
mv -f -- "$conf.novo" "$conf"
systemctl daemon-reload
systemctl restart "$api" "$fila"
conferir_servicos
curl -fsS --retry 4 --retry-all-errors --max-time 8 "$origem/api/cadastro/config" |
  python3 -B -c 'import json, sys; c=json.load(sys.stdin); sys.exit(0 if c["checkout"] == "" and not c.get("simulacao") and not c.get("cadastro_abre_em_breve") and c["termos_versao"] == c["privacidade_versao"] == "1.0" else "Configuração pública diferente da esperada.")'
trap - ERR
echo "Cadastro público aberto com um teste de 24 horas por vez e cobrança manual. Configuração anterior em $backup."
