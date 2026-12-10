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
APP=/srv/markcloud/apps/markcrm
EDGE=/srv/markcloud/edge
SITES="$EDGE/sites/markcrm"

[ -f "$EDGE/compose.yaml" ] || { echo "Rode antes: sudo bash saas/host/bootstrap-vps.sh" >&2; exit 1; }

echo "==> Diretorios do Mark CRM"
mkdir -p "$APP"/{tenants,site,releases,logs,exports,templates} "$SITES" /etc/markcloud
chmod 755 "$APP"
chmod 700 "$APP/tenants" "$APP/exports"

echo "==> /etc/markcloud/markcrm.conf"
if [ ! -f /etc/markcloud/markcrm.conf ]; then
  echo 'BASE_DOMAIN=crm.markcloud.com.br' > /etc/markcloud/markcrm.conf
  chmod 640 /etc/markcloud/markcrm.conf
fi
# shellcheck disable=SC1091
. /etc/markcloud/markcrm.conf
BASE_DOMAIN="${BASE_DOMAIN:-crm.markcloud.com.br}"

echo "==> Modelos e markctl"
install -m 644 "$SAAS/tenant/compose.tenant.yaml" "$APP/templates/compose.tenant.yaml"
install -m 644 "$SAAS/tenant/tenant.env.template" "$APP/templates/tenant.env.template"
install -m 644 "$SAAS/planos.json"                "$APP/templates/planos.json"
install -m 755 "$SAAS/bin/markctl" /usr/local/bin/markctl

echo "==> Site de apresentacao ($BASE_DOMAIN)"
mkdir -p "$EDGE/produtos"
printf 'import /etc/caddy/sites/markcrm/*.caddy\n' > "$EDGE/produtos/markcrm.caddy"

cat > "$SITES/_site.caddy" <<SITE
$BASE_DOMAIN {
	encode zstd gzip
	root * /srv/apps/markcrm/site
	file_server
}
SITE

echo "==> Recarregando o Caddy"
if docker inspect -f '{{.State.Running}}' caddy 2>/dev/null | grep -q true; then
  docker exec caddy caddy reload --config /etc/caddy/Caddyfile
else
  docker compose -f "$EDGE/compose.yaml" up -d
fi
/usr/local/bin/markctl sincronizar-rede || true

echo "Pronto. Coloque a pagina de apresentacao em $APP/site e crie clientes com: markctl novo"
