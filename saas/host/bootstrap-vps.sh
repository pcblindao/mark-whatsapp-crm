#!/usr/bin/env bash
# Prepara uma VPS Ubuntu 24.04 da MarkCloud (host generico + Caddy compartilhado). Idempotente.
# Nao instala nenhum produto: use saas/host/instalar-<produto>.sh depois.
# Uso: sudo bash saas/host/bootstrap-vps.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Execute como root (sudo)." >&2
  exit 1
fi

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAAS="$(dirname "$AQUI")"
RAIZ=/srv/markcloud
EDGE=/srv/markcloud/edge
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
mkdir -p "$EDGE"/{sites,produtos,errors} "$RAIZ/apps" /etc/markcloud
chmod 755 /srv/markcloud "$EDGE" "$RAIZ/apps"

echo "==> /etc/markcloud/edge.conf"
if [ ! -f /etc/markcloud/edge.conf ]; then
  echo 'ACME_EMAIL=troque-este-email@example.com' > /etc/markcloud/edge.conf
  chmod 640 /etc/markcloud/edge.conf
fi
if grep -q 'example.com' /etc/markcloud/edge.conf; then
  echo "AVISO: edite ACME_EMAIL em /etc/markcloud/edge.conf e rode: docker compose -p markcloud-edge -f $EDGE/compose.yaml up -d --force-recreate"
fi

echo "==> Arquivos do edge"
install -m 644 "$SAAS/edge/compose.yaml"  "$EDGE/compose.yaml"
install -m 644 "$SAAS/edge/Caddyfile"     "$EDGE/Caddyfile"
install -m 644 "$SAAS/edge/suspenso.html" "$EDGE/errors/suspenso.html"

echo "==> Rede edge e Caddy"
docker network inspect edge >/dev/null 2>&1 || docker network create edge
docker compose -f "$EDGE/compose.yaml" up -d
# Reconecta o Caddy as redes de produtos (mk-*), se existirem.
for n in $(docker network ls --format '{{.Name}}' | grep '^mk-' || true); do
  docker network connect "$n" caddy 2>/dev/null || true
done

echo "Pronto. Edge compartilhado em $EDGE. Instale produtos com, por exemplo: sudo bash saas/host/instalar-markcrm.sh"
