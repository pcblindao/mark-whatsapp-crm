#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v docker >/dev/null || { echo 'Instale Docker Engine: https://docs.docker.com/engine/install/'; exit 1; }
docker compose version >/dev/null || { echo 'Instale o plugin Docker Compose.'; exit 1; }
docker info >/dev/null
if [ ! -f .env ]; then (umask 077; cp .env.example .env); fi
# Chave que assina os webhooks: gerada uma única vez, só nesta instalação.
if ! grep -Eq '^PANEL_WEBHOOK_MASTER_KEY=.{32,}' .env; then
  chave="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
  sed -i '/^PANEL_WEBHOOK_MASTER_KEY=/d' .env
  printf '\nPANEL_WEBHOOK_MASTER_KEY=%s\n' "$chave" >> .env
fi
# E-mail de acesso: o login do painel pede e-mail e senha.
if ! grep -Eq '^PAINEL_LOGIN_EMAIL=.+@.+' .env; then
  email="${PAINEL_LOGIN_EMAIL:-}"
  if [ -z "$email" ] && [ -t 0 ]; then read -r -p 'E-mail para entrar no painel: ' email; fi
  [[ "$email" =~ ^[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ ]] || {
    echo 'Informe um e-mail válido: PAINEL_LOGIN_EMAIL=voce@seudominio.com bash install.sh'; exit 1; }
  sed -i '/^PAINEL_LOGIN_EMAIL=/d' .env
  printf '\nPAINEL_LOGIN_EMAIL=%s\n' "$email" >> .env
fi
docker compose config --quiet
docker compose up -d --build
echo 'Mark WhatsApp CRM iniciado. Consulte "docker compose logs" e o README.'
echo 'Acesso inicial por túnel SSH: ssh -L 8780:127.0.0.1:8780 usuario@IP_DA_VPS'
echo 'Abra https://localhost:8780. Senha: docker compose exec crm cat /data/WhatsApp-Assistente/painel/ACESSO.txt'
