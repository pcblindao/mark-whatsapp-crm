#!/usr/bin/env bash
set -euo pipefail
umask 077

CONF=/etc/markcloud/backup-markcrm.conf
RAIZ=/srv/markcloud/markcrm
[[ ! -f "$CONF" ]] || . "$CONF"
dias="${BACKUP_RETENCAO_DIAS:-3}"
destino="${BACKUP_DESTINO:-}"
[[ "$dias" =~ ^[1-9][0-9]{0,2}$ ]] || { echo "Retenção inválida." >&2; exit 1; }
[ "$dias" -le 30 ] || { echo "A retenção máxima das cópias diárias é 30 dias." >&2; exit 1; }
if [[ -n "$destino" && ! "$destino" =~ ^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+:/[^[:space:]]*/$ ]]; then
  echo "Destino de backup inválido." >&2
  exit 1
fi

exec 8>/run/lock/markcloud-backup.lock
flock -n 8 || { echo "Já há um backup em execução." >&2; exit 1; }

registrar_backup() {
  install -d -m 700 "$1"
  python3 - "$1/.estado.json" "$2" <<'PY'
import json
from pathlib import Path
import sys
import tempfile
import time

caminho, evento = Path(sys.argv[1]), sys.argv[2]
estado = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}
with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=caminho.parent, delete=False) as arquivo:
    estado[evento] = int(time.time())
    json.dump(estado, arquivo)
    temporario = Path(arquivo.name)
try:
    temporario.replace(caminho)
finally:
    temporario.unlink(missing_ok=True)
PY
}

falhas=0
for cliente in "$RAIZ/tenants"/*/tenant.env; do
  [ -f "$cliente" ] || continue
  slug="$(basename "$(dirname "$cliente")")"
  pasta="$RAIZ/backups/$slug"
  # O backup e as mudanças no cliente usam a mesma trava através do markctl.
  if ! markctl backup "$slug"; then
    registrar_backup "$pasta" falha_em
    falhas=1
    continue
  fi
  registrar_backup "$pasta" local_em
  [ -n "$destino" ] || continue
  if ! timeout 30m rsync -a --chmod=D700,F600 \
      -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes' \
      --include='*.tar.zst' --exclude='*' -- "$pasta/" "${destino}${slug}/" >/dev/null 2>&1; then
    echo "Falha no envio da cópia de $slug. Retenção local adiada para este cliente." >&2
    registrar_backup "$pasta" falha_em
    falhas=1
    continue
  fi
  registrar_backup "$pasta" externo_em
done

# Também expira cópias de clientes removidos. Exportações manuais e finais ficam em exports/.
# Se um backup ou envio falhou, as cópias anteriores ficam disponíveis para nova tentativa.
if [ "$falhas" -eq 0 ]; then
  find "$RAIZ/backups" -mindepth 2 -maxdepth 2 -type f -name '*.tar.zst' \
    ! -path "$RAIZ/backups/migracao-producao/*" -mmin "+$((dias * 1440))" -delete
fi
find "$RAIZ/backups" -mindepth 2 -maxdepth 2 -type f -name '*.tar.zst' \
  ! -path "$RAIZ/backups/migracao-producao/*" -mmin +43200 -delete
while IFS= read -r -d '' copia; do
  rm -f -- "$copia" "$copia.sha256"
done < <(find "$RAIZ/backups" -mindepth 3 -maxdepth 3 -type f -path '*/deploy/*.tar.zst' \
  ! -path "$RAIZ/backups/migracao-producao/*" -mmin +43200 -print0)
python3 - "$RAIZ" <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

raiz = Path(sys.argv[1])
agora = datetime.now(timezone.utc)
for marcador in (raiz / "pedidos-cadastro").glob("*.encerrado"):
    slug = marcador.name.removesuffix(".encerrado")
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,29}[a-z0-9]", slug) or (raiz / "tenants" / slug).exists():
        continue
    data = datetime.fromtimestamp(marcador.stat().st_mtime, timezone.utc)
    try:
        expira = data.replace(year=data.year + 1)
    except ValueError:
        expira = data.replace(year=data.year + 1, day=28)
    if expira <= agora:
        marcador.with_name(slug).unlink(missing_ok=True)
        marcador.unlink()
PY
exit "$falhas"
