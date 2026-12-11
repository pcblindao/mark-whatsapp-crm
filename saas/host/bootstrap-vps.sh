#!/usr/bin/env bash
# Prepara Ubuntu 24.04 a partir de uma sessão SSH já validada com chave.
set -euo pipefail
umask 022
[ "$(id -u)" -eq 0 ] || { echo "Execute como root." >&2; exit 1; }

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAIZ=/srv/markcloud
EDGE="$RAIZ/edge"
SAAS="$(dirname "$AQUI")"
CONF=/etc/markcloud/edge.conf
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get install -y --no-install-recommends ufw fail2ban python3-systemd \
  unattended-upgrades ca-certificates curl zstd openssl python3 logrotate rsync

ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

cat > /etc/apt/apt.conf.d/20auto-upgrades <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT
printf 'Unattended-Upgrade::Automatic-Reboot "false";\n' > /etc/apt/apt.conf.d/52markcloud
systemctl enable --now apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service logrotate.timer

# O primeiro valor encontrado pelo sshd prevalece sobre o do cloud-init.
SSH_CONF=/etc/ssh/sshd_config.d/00-markcloud.conf
if [ ! -s /root/.ssh/authorized_keys ]; then
  echo "Cadastre e valide uma chave SSH para root antes de exigir acesso por chave." >&2
  exit 1
fi
anterior="$(mktemp)"
[ ! -f "$SSH_CONF" ] || cp -p "$SSH_CONF" "$anterior"
cat > "$SSH_CONF" <<'SSH'
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
PermitRootLogin prohibit-password
SSH
if ! sshd -t || ! sshd -T -C user=root,host=localhost,addr=127.0.0.1 | grep -Fxq 'authenticationmethods publickey'; then
  if [ -s "$anterior" ]; then cp -p "$anterior" "$SSH_CONF"; else rm -f "$SSH_CONF"; fi
  rm -f "$anterior"
  echo "A configuração de SSH não foi aplicada." >&2
  exit 1
fi
rm -f "$anterior"
systemctl reload ssh.service

cat > /etc/fail2ban/jail.d/markcloud.local <<'JAIL'
[sshd]
enabled = true
backend = systemd
bantime = 1h
findtime = 10m
maxretry = 5
JAIL
fail2ban-client -t
systemctl enable --now fail2ban.service
fail2ban-client reload >/dev/null

if [ -z "$(swapon --show --noheadings)" ]; then
  if [ ! -f /swapfile ]; then
    (umask 077; fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048)
    mkswap /swapfile
  fi
  chmod 600 /swapfile
  swapon /swapfile
fi
if swapon --show=NAME --noheadings --raw | grep -Fxq /swapfile; then
  grep -qE '^/swapfile[[:space:]]' /etc/fstab || printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
fi
printf 'vm.swappiness = 10\n' > /etc/sysctl.d/90-markcloud.conf
sysctl -p /etc/sysctl.d/90-markcloud.conf

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker
docker compose version >/dev/null
install -d -m 755 /etc/docker
DOCKER_CONF=/etc/docker/daemon.json
novo="$(mktemp /etc/docker/markcloud.XXXXXX)"
python3 - "$DOCKER_CONF" "$novo" <<'PY'
import json
from pathlib import Path
import sys

path, target = map(Path, sys.argv[1:])
config = json.loads(path.read_text()) if path.exists() else {}
required = {"log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "3"}}
if all(config.get(key) == value for key, value in required.items()):
    target.write_text("")
else:
    config.update(required)
    target.write_text(json.dumps(config, indent=2) + "\n")
PY
if [ -s "$novo" ]; then
  dockerd --validate --config-file "$novo"
  anterior="${novo}.anterior"
  [ ! -f "$DOCKER_CONF" ] || cp -p "$DOCKER_CONF" "$anterior"
  mv -f "$novo" "$DOCKER_CONF"
  if ! systemctl restart docker; then
    if [ -f "$anterior" ]; then mv -f "$anterior" "$DOCKER_CONF"; else rm -f "$DOCKER_CONF"; fi
    systemctl restart docker
    exit 1
  fi
  rm -f "$anterior"
else
  rm -f "$novo"
fi

install -d -m 755 "$EDGE"/{sites,produtos,errors,tls-allowed,markcrm-http} "$RAIZ/markcrm/site" /etc/markcloud
# Mantém o site disponível no caminho anterior até o Caddy novo subir.
if [ -d "$RAIZ/apps/markcrm/site" ] && [ ! -L "$RAIZ/apps/markcrm/site" ]; then
  rsync -a --ignore-existing "$RAIZ/apps/markcrm/site/" "$RAIZ/markcrm/site/"
fi
if [ -d "$EDGE/apps" ]; then
  find "$EDGE/apps" -maxdepth 1 -type f -name '*.caddy' -exec cp --update=none -t "$EDGE/produtos" {} +
fi

[ -f "$CONF" ] || install -m 600 /dev/null "$CONF"
chmod 600 "$CONF"
for volume in caddy_data caddy_config; do
  chave="${volume^^}_VOLUME"
  if ! grep -q "^$chave=" "$CONF"; then
    destino="/${volume#caddy_}"
    atual="$(docker inspect caddy --format '{{range .Mounts}}{{println .Destination .Name}}{{end}}' 2>/dev/null | awk -v d="$destino" '$1==d{print $2}' || true)"
    printf '%s=%s\n' "$chave" "${atual:-$volume}" >> "$CONF"
  fi
  nome="$(sed -n "s/^$chave=//p" "$CONF")"
  [[ "$nome" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || { echo "Volume Caddy inválido." >&2; exit 1; }
  docker volume create "$nome" >/dev/null
done

install -m 644 "$SAAS/edge/compose.yaml" "$EDGE/compose.yaml"
install -m 644 "$SAAS/edge/suspenso.html" "$EDGE/errors/suspenso.html"
docker network inspect edge >/dev/null 2>&1 || docker network create edge >/dev/null

compose=(docker compose --env-file "$CONF" -f "$EDGE/compose.yaml")
legado="$(docker inspect caddy --format '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null || true)"
anterior="$(mktemp)"
[ ! -f "$EDGE/Caddyfile" ] || cp -p "$EDGE/Caddyfile" "$anterior"
install -m 644 "$SAAS/edge/Caddyfile" "$EDGE/Caddyfile"
if ! "${compose[@]}" run --rm --no-deps caddy caddy adapt --config /etc/caddy/Caddyfile >/dev/null; then
  [ ! -s "$anterior" ] || cp -p "$anterior" "$EDGE/Caddyfile"
  rm -f "$anterior"
  exit 1
fi
if docker container inspect caddy >/dev/null 2>&1 && [ "$legado" != markcloud-edge ]; then
  docker rename caddy caddy-anterior
  docker stop caddy-anterior >/dev/null
  if ! "${compose[@]}" up -d --wait --wait-timeout 45; then
    "${compose[@]}" down
    cp -p "$anterior" "$EDGE/Caddyfile"
    docker rename caddy-anterior caddy
    docker start caddy >/dev/null
    rm -f "$anterior"
    exit 1
  fi
  docker rm caddy-anterior >/dev/null
else
  "${compose[@]}" up -d --wait --wait-timeout 45
fi
rm -f "$anterior"
for rede in $(docker network ls --format '{{.Name}}' | grep '^mk-' || true); do
  docker network connect "$rede" caddy 2>/dev/null || true
done
docker exec caddy caddy reload --config /etc/caddy/Caddyfile
echo "Host MarkCloud preparado."
