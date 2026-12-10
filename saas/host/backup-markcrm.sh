#!/usr/bin/env bash
set -euo pipefail
umask 077

CONF=/etc/markcloud/backup-markcrm.conf
RAIZ=/srv/markcloud/markcrm
[[ ! -f "$CONF" ]] || . "$CONF"
dias="${BACKUP_RETENCAO_DIAS:-7}"
destino="${BACKUP_DESTINO:-}"
[[ "$dias" =~ ^[1-9][0-9]{0,2}$ ]] || { echo "Retenção inválida." >&2; exit 1; }
if [[ -n "$destino" && ! "$destino" =~ ^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+:/[^[:space:]]*/$ ]]; then
  echo "Destino de backup inválido." >&2
  exit 1
fi

exec 8>/run/lock/markcloud-backup.lock
flock -n 8 || { echo "Já há um backup em execução." >&2; exit 1; }
falhas=0
for cliente in "$RAIZ/tenants"/*/tenant.env; do
  [ -f "$cliente" ] || continue
  slug="$(basename "$(dirname "$cliente")")"
  # O backup e as mudanças no cliente usam a mesma trava através do markctl.
  if ! markctl backup "$slug"; then
    falhas=1
    continue
  fi

  pasta="$RAIZ/backups/$slug"
  if [ -n "$destino" ] && ! timeout 30m rsync -a --chmod=D700,F600 \
      -e 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes' \
      --include='*.tar.zst' --exclude='*' -- "$pasta/" "${destino}${slug}/" >/dev/null 2>&1; then
    echo "Falha no envio da cópia de $slug. Retenção local adiada para este cliente." >&2
    falhas=1
    continue
  fi
done

# Também expira cópias de clientes removidos. Exportações manuais e finais ficam em exports/.
# Se um backup ou envio falhou, as cópias anteriores ficam disponíveis para nova tentativa.
if [ "$falhas" -eq 0 ]; then
  find "$RAIZ/backups" -mindepth 2 -maxdepth 2 -type f -name '*.tar.zst' -mmin "+$((dias * 1440))" -delete
fi
exit "$falhas"
