#!/usr/bin/env bash
# Prepara uma VPS Ubuntu 24.04 para hospedar clientes do Mark CRM. Idempotente.
# Uso: sudo bash saas/host/bootstrap-vps.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Execute como root (sudo)." >&2
  exit 1
fi

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAAS="$(dirname "$AQUI")"
RAIZ=/srv/markcrm
export DEBIAN_FRONTEND=noninteractive

echo "==> Pacotes base"
apt-get update -y
apt-get install -y --no-install-recommends ufw fail2ban unattended-upgrades ca-certificates curl zstd openssl python3

echo "==> Firewall"
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "==> fail2ban e atualizacoes automaticas"
systemctl enable --now fail2ban
echo 'APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";' > /etc/apt/apt.conf.d/20auto-upgrades
systemctl enable --now unattended-upgrades

echo "==> Swap de 2 GB"
if [ -z "$(swapon --show --noheadings)" ]; then
  if [ ! -f /swapfile ]; then
    fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
    chmod 600 /swapfile
    mkswap /swapfile
  fi
  swapon /swapfile
fi
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

echo "==> Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker
docker compose version >/dev/null

echo "==> Diretorios"
mkdir -p "$RAIZ"/{edge/sites,tenants,site,releases,logs,templates,exports}
chmod 755 "$RAIZ"
chmod 700 "$RAIZ/tenants" "$RAIZ/exports"

echo "==> /etc/markcrm.conf"
if [ ! -f /etc/markcrm.conf ]; then
  cat > /etc/markcrm.conf <<'CONF'
BASE_DOMAIN=crm.markcloud.com.br
ACME_EMAIL=troque-este-email@example.com
CONF
  chmod 640 /etc/markcrm.conf
  echo "AVISO: edite ACME_EMAIL em /etc/markcrm.conf antes de usar em producao."
fi

echo "==> Arquivos do edge, modelos e markctl"
install -m 644 "$SAAS/edge/compose.yaml"  "$RAIZ/edge/compose.yaml"
install -m 644 "$SAAS/edge/Caddyfile"     "$RAIZ/edge/Caddyfile"
install -m 644 "$SAAS/edge/suspenso.html" "$RAIZ/edge/suspenso.html"
install -m 644 "$SAAS/tenant/compose.tenant.yaml"  "$RAIZ/templates/compose.tenant.yaml"
install -m 644 "$SAAS/tenant/tenant.env.template"  "$RAIZ/templates/tenant.env.template"
install -m 644 "$SAAS/planos.json"                 "$RAIZ/templates/planos.json"
install -m 755 "$SAAS/bin/markctl" /usr/local/bin/markctl

echo "==> Rede edge e Caddy"
docker network inspect edge >/dev/null 2>&1 || docker network create edge
if grep -q 'example.com' /etc/markcrm.conf; then
  echo "AVISO: ACME_EMAIL ainda e o placeholder; o Caddy sobe, mas ajuste e rode 'markctl caddy-reiniciar'."
fi
docker compose -f "$RAIZ/edge/compose.yaml" up -d
/usr/local/bin/markctl sincronizar-rede || true

echo "Pronto. Coloque a pagina de apresentacao em $RAIZ/site e crie clientes com: markctl novo"
