#!/usr/bin/env bash
set -euo pipefail
umask 077
[ "$(id -u)" -eq 0 ] || { echo "Execute como root." >&2; exit 1; }

SAAS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/srv/markcloud/markcrm
EDGE=/srv/markcloud/edge
CADASTRO=/etc/markcloud/cadastro.conf
COBRANCA=/etc/markcloud/cobranca.conf
DADOS_CADASTRO=/var/lib/markcloud-cadastro
DADOS_COBRANCA=/var/lib/markcloud-cobranca

if [ -e "$CADASTRO" ] && ! grep -Fxq CADASTRO_SIMULACAO=1 "$CADASTRO"; then
  echo "O cadastro já tem configuração fora do modo de simulação." >&2
  exit 1
fi
if [ -e "$COBRANCA" ] && ! grep -Fxq COBRANCA_OFFLINE=1 "$COBRANCA"; then
  echo "A cobrança já tem configuração fora da simulação local." >&2
  exit 1
fi
command -v setfacl >/dev/null || apt-get install -y --no-install-recommends acl

for usuario in markcloud-cadastro markcloud-cobranca; do
  if ! id "$usuario" >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$usuario"
  fi
done

bash "$SAAS/host/instalar-markcrm.sh"
install -d -m 755 /opt/markcloud/{cadastro,saas/cobranca}
install -d -m 700 -o markcloud-cadastro -g markcloud-cadastro "$DADOS_CADASTRO" "$DADOS_CADASTRO/correio"
install -d -m 755 -o markcloud-cadastro -g markcloud-cadastro "$EDGE/cadastro-run"
install -d -m 700 -o markcloud-cobranca -g markcloud-cobranca "$DADOS_COBRANCA"

if [ ! -e "$DADOS_CADASTRO/cadastro.sqlite3" ]; then
  install -m 600 -o markcloud-cadastro -g markcloud-cadastro /dev/null "$DADOS_CADASTRO/cadastro.sqlite3"
fi
if [ ! -e "$DADOS_COBRANCA/markctl.lock" ]; then
  install -m 600 -o markcloud-cobranca -g markcloud-cobranca /dev/null "$DADOS_COBRANCA/markctl.lock"
fi
setfacl -m u:markcloud-cadastro:--x "$APP/tenants"

if [ ! -e "$APP/registro.tsv" ]; then
  printf 'slug\tcriado_em\tplano\temail\tempresa\tversao\testado\tnumeros\tarmaz_extra_10gb\tmensal\n' > "$APP/registro.tsv"
fi
chgrp markcloud-cobranca "$APP/registro.tsv"
chmod 640 "$APP/registro.tsv"

if [ -f "$COBRANCA" ]; then
  token="$(sed -n 's/^COBRANCA_CHECKOUT_TOKEN=//p' "$COBRANCA")"
elif [ -f "$CADASTRO" ]; then
  token="$(sed -n 's/^COBRANCA_CHECKOUT_TOKEN=//p' "$CADASTRO")"
else
  token="$(openssl rand -hex 32)"
fi
[[ "$token" =~ ^[a-f0-9]{64}$ ]] || { echo "Token interno da simulação inválido." >&2; exit 1; }

if [ ! -e "$COBRANCA" ]; then
  cat > "$COBRANCA" <<CONF
COBRANCA_AMBIENTE=sandbox
COBRANCA_SIMULACAO=1
COBRANCA_OFFLINE=1
COBRANCA_DB=$DADOS_COBRANCA/cobranca.db
COBRANCA_REGISTRO=$APP/registro.tsv
COBRANCA_BIND=127.0.0.1
COBRANCA_PORTA=8787
COBRANCA_SUDO=0
COBRANCA_MARKCTL=/usr/local/bin/markctl-cobranca
ASAAS_API_KEY=
ASAAS_WEBHOOK_TOKEN=$(openssl rand -hex 32)
COBRANCA_CHECKOUT_TOKEN=$token
CONF
fi
if [ ! -e "$CADASTRO" ]; then
  cat > "$CADASTRO" <<CONF
CADASTRO_CHAVE=$(openssl rand -hex 32)
CADASTRO_SIMULACAO=1
CADASTRO_SIMULACAO_TOKEN=$(openssl rand -hex 32)
BASE_DOMAIN=crm.markcloud.com.br
CADASTRO_COBRANCA_URL=http://127.0.0.1:8787
CADASTRO_TRAVA_COBRANCA=$DADOS_COBRANCA/markctl.lock
COBRANCA_CHECKOUT_TOKEN=$token
CADASTRO_MAX_TESTES=1
CADASTRO_EXCLUSAO_DIAS=7
TERMOS_VERSAO=simulacao
PRIVACIDADE_VERSAO=simulacao
CONF
fi
chmod 600 "$CADASTRO" "$COBRANCA"

install -m 644 "$SAAS"/cadastro/*.py "$SAAS/cadastro/schema.sql" /opt/markcloud/cadastro/
install -m 644 "$SAAS/cobranca/cobranca.py" /opt/markcloud/saas/cobranca/
install -m 644 "$SAAS/planos.json" /opt/markcloud/saas/planos.json
install -m 755 "$SAAS/cadastro/markctl-cobranca" /usr/local/bin/markctl-cobranca
install -m 644 "$SAAS"/cadastro/systemd/* "$SAAS/cobranca/markcloud-cobranca.service" /etc/systemd/system/
install -m 644 "$SAAS/edge/errors/teste-expirado.html" "$EDGE/errors/"
install -m 644 "$SAAS/edge/cadastro.caddy" "$EDGE/markcrm-http/"

if [ -f /etc/systemd/system/markcloud-entrada.service ]; then
  install -d -m 755 /etc/systemd/system/markcloud-entrada.service.d /etc/systemd/system/markcloud-cadastro.service.d
  install -m 644 "$SAAS/entrada/cadastro.conf" /etc/systemd/system/markcloud-entrada.service.d/cadastro.conf
  install -m 644 "$SAAS/cadastro/systemd-entrada.conf" /etc/systemd/system/markcloud-cadastro.service.d/entrada.conf
fi
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/markcloud-cadastro-* /etc/systemd/system/markcloud-cadastro.service \
  /etc/systemd/system/markcloud-cobranca.service
systemctl enable markcloud-cobranca.service markcloud-cadastro.service markcloud-cadastro-fila.service \
  markcloud-cadastro-verificar.timer
systemctl restart markcloud-cobranca.service markcloud-cadastro.service markcloud-cadastro-fila.service \
  markcloud-cadastro-verificar.timer
if systemctl is-active --quiet markcloud-entrada.service; then
  systemctl restart markcloud-entrada.service
fi
for _ in $(seq 1 20); do
  [ ! -S "$EDGE/cadastro-run/cadastro.sock" ] || break
  sleep 1
done
[ -S "$EDGE/cadastro-run/cadastro.sock" ]
docker exec caddy caddy validate --config /etc/caddy/Caddyfile
docker exec caddy caddy reload --config /etc/caddy/Caddyfile

SITE_SRC="$(dirname "$SAAS")/site"
install -d -m 755 "$APP/site"/{cadastro,planos,assets}
install -m 644 "$SITE_SRC/cadastro/index.html" "$APP/site/cadastro/index.html"
install -m 644 "$SITE_SRC/planos/index.html" "$APP/site/planos/index.html"
install -m 644 "$SITE_SRC"/assets/cadastro* "$APP/site/assets/"
install -m 644 "$SITE_SRC/index.html" "$APP/site/index.html"
echo "Cadastro e cobrança instalados em simulação local."
