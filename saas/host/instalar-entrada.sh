#!/usr/bin/env bash
set -euo pipefail
umask 077
[ "$(id -u)" -eq 0 ] || { echo "Execute como root." >&2; exit 1; }

SAAS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EDGE=/srv/markcloud/edge
APP=/srv/markcloud/markcrm
SITE="$APP/site"
CHAVE=/etc/markcloud/entrada.key

if ! id markcloud-entrada >/dev/null 2>&1; then
  useradd --system --user-group --no-create-home --shell /usr/sbin/nologin markcloud-entrada
fi
[ -f "$CHAVE" ] || openssl rand -hex 32 > "$CHAVE"
[ -f /etc/markcloud/entrada-cadastro.key ] || openssl rand -hex 32 > /etc/markcloud/entrada-cadastro.key
chmod 600 "$CHAVE" /etc/markcloud/entrada-cadastro.key
install -d -m 755 /opt/markcloud/entrada "$EDGE/markcrm-http"
install -d -m 750 -o root -g markcloud-entrada /var/lib/markcloud-entrada-indice
install -d -m 750 -o root -g markcloud-entrada /var/lib/markcloud-entrada-grants
install -d -m 750 -o markcloud-entrada -g markcloud-entrada "$EDGE/entrada-run" /var/lib/markcloud-entrada
install -m 644 "$SAAS"/entrada/*.py /opt/markcloud/entrada/
install -m 755 "$SAAS/bin/markctl" /usr/local/bin/markctl
install -D -m 644 "$SAAS/host/saude.py" /usr/local/lib/markcrm/saude.py
install -m 644 "$SAAS"/entrada/markcloud-entrada* /etc/systemd/system/
if [ -f /etc/systemd/system/markcloud-cadastro.service ]; then
  install -d -m 755 /etc/systemd/system/markcloud-entrada.service.d /etc/systemd/system/markcloud-cadastro.service.d
  install -m 644 "$SAAS/entrada/cadastro.conf" /etc/systemd/system/markcloud-entrada.service.d/cadastro.conf
  install -m 644 "$SAAS/cadastro/systemd-entrada.conf" /etc/systemd/system/markcloud-cadastro.service.d/entrada.conf
fi
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/markcloud-entrada*.service /etc/systemd/system/markcloud-entrada-indice.timer
systemctl start markcloud-entrada-indice.service
systemctl enable markcloud-entrada.service markcloud-entrada-indice.timer
systemctl restart markcloud-entrada.service markcloud-entrada-indice.timer
if [ -f /etc/systemd/system/markcloud-cadastro.service ]; then
  install -m 644 "$SAAS"/cadastro/*.py "$SAAS/cadastro/schema.sql" /opt/markcloud/cadastro/
  systemctl restart markcloud-cadastro.service markcloud-cadastro-fila.service
fi
for _ in $(seq 1 15); do
  [ ! -S "$EDGE/entrada-run/entrada.sock" ] || break
  sleep 1
done
[ -S "$EDGE/entrada-run/entrada.sock" ]

install -m 644 "$SAAS/edge/entrada.caddy" "$EDGE/markcrm-http/zz-entrada.caddy"
if ! docker exec caddy caddy validate --config /etc/caddy/Caddyfile; then
  rm -f "$EDGE/markcrm-http/zz-entrada.caddy"
  exit 1
fi
docker exec caddy caddy reload --config /etc/caddy/Caddyfile
install -d -m 755 "$SITE"/{entrar,assets}
install -m 644 "$(dirname "$SAAS")/site/entrar/index.html" "$SITE/entrar/index.html"
install -m 644 "$(dirname "$SAAS")/site/assets/entrada.js" "$SITE/assets/entrada.js"
install -m 644 "$(dirname "$SAAS")/site/assets/cadastro-whatsapp.js" "$SITE/assets/cadastro-whatsapp.js"
install -m 644 "$(dirname "$SAAS")/site/assets/cadastro.js" "$SITE/assets/cadastro.js"
echo "Entrada central publicada."
