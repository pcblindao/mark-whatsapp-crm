#!/usr/bin/env bash
# Instala/atualiza o produto Mark CRM na VPS (apos bootstrap-vps.sh). Idempotente.
# Uso: sudo bash saas/host/instalar-markcrm.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Execute como root (sudo)." >&2
  exit 1
fi

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAAS="$(dirname "$AQUI")"
APP=/srv/markcloud/markcrm
LEGADO=/srv/markcloud/apps/markcrm
EDGE=/srv/markcloud/edge
SITES="$EDGE/sites/markcrm"

[ -f "$EDGE/compose.yaml" ] || { echo "Rode antes: sudo bash saas/host/bootstrap-vps.sh" >&2; exit 1; }

echo "==> Diretorios do Mark CRM"
install -d -m 755 "$APP" "$APP/site" "$SITES" /etc/markcloud
# Os Compose antigos ainda podem apontar para o caminho anterior dos dados.
if [ -d "$LEGADO" ]; then
  for nome in tenants releases logs exports templates registro.tsv; do
    if [ -e "$LEGADO/$nome" ] && [ ! -L "$LEGADO/$nome" ]; then
      [ ! -e "$APP/$nome" ] || { echo "Migração ambígua para $nome." >&2; exit 1; }
      mv "$LEGADO/$nome" "$APP/$nome"
      ln -s "../../markcrm/$nome" "$LEGADO/$nome"
    fi
  done
fi
install -d -m 700 "$APP"/{tenants,logs,exports,backups} /etc/markcloud
chmod 755 /etc/markcloud
install -d -m 755 "$APP"/{releases,templates}

echo "==> /etc/markcloud/markcrm.conf"
if [ ! -f /etc/markcloud/markcrm.conf ]; then
  (umask 077; printf 'BASE_DOMAIN=crm.markcloud.com.br\n# PROVISIONAL_DOMAIN=189-24-18-60.sslip.io\n' > /etc/markcloud/markcrm.conf)
fi
chmod 600 /etc/markcloud/markcrm.conf
# shellcheck disable=SC1091
. /etc/markcloud/markcrm.conf
BASE_DOMAIN="${BASE_DOMAIN:-crm.markcloud.com.br}"

echo "==> Modelos e markctl"
install -m 644 "$SAAS/tenant/compose.tenant.yaml" "$APP/templates/compose.tenant.yaml"
install -m 644 "$SAAS/tenant/tenant.env.template" "$APP/templates/tenant.env.template"
install -m 644 "$SAAS/planos.json"                "$APP/templates/planos.json"
install -m 755 "$SAAS/bin/markctl" /usr/local/bin/markctl
install -d -m 755 /usr/local/lib/markcrm
install -m 644 "$AQUI"/{snapshot-markcrm,limitar-io}.py /usr/local/lib/markcrm/
install -m 755 "$AQUI/backup-markcrm.sh" /usr/local/sbin/backup-markcrm
if [ ! -f /etc/markcloud/backup-markcrm.conf ]; then
  install -m 600 "$AQUI/backup-markcrm.conf.example" /etc/markcloud/backup-markcrm.conf
fi
chmod 600 /etc/markcloud/backup-markcrm.conf
install -m 644 "$AQUI/markcloud-markcrm.logrotate" /etc/logrotate.d/markcloud-markcrm
install -m 644 "$AQUI"/systemd/markcloud-markcrm-* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now markcloud-markcrm-backup.timer markcloud-markcrm-status.timer markcloud-markcrm-io.timer

echo "==> Site de apresentacao ($BASE_DOMAIN)"
mkdir -p "$EDGE"/{produtos,markcrm-http}
printf 'import /etc/caddy/sites/markcrm/*.caddy\n' > "$EDGE/produtos/markcrm.caddy"

cat > "$SITES/_site.caddy" <<SITE
$BASE_DOMAIN {
	encode zstd gzip
	header Strict-Transport-Security "max-age=31536000"
	import /etc/caddy/sites/markcrm/_matriz-suporte.caddy
	import /etc/caddy/markcrm-http/*.caddy
	handle {
		root * /srv/apps/markcrm/site
		file_server
	}
}
SITE

# Arquivo vazio importado antes das rotas gerais. A matriz o preenche ao ser instalada.
install -m 644 /dev/null "$SITES/_matriz-suporte.caddy"

echo "==> Recarregando o Caddy"
if docker inspect -f '{{.State.Running}}' caddy 2>/dev/null | grep -q true; then
  docker exec caddy caddy reload --config /etc/caddy/Caddyfile
else
  docker compose --env-file /etc/markcloud/edge.conf -f "$EDGE/compose.yaml" up -d --wait
fi
/usr/local/bin/markctl sincronizar-rede

echo "Pronto. Coloque a pagina de apresentacao em $APP/site e crie clientes com: markctl novo"
