#!/usr/bin/env bash
# Depois de instalar a infraestrutura e publicar uma imagem, prepare a única matriz.
set -euo pipefail
umask 077
[ "$(id -u)" = 0 ] || { echo "Execute com sudo." >&2; exit 1; }
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || {
  echo "Uso: instalar.sh <slug-existente> ou instalar.sh --criar <email-do-dono>" >&2; exit 1;
}
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP=/srv/markcloud/markcrm
CONFIG=/etc/markcloud/markcrm-matriz.conf
MONTAGEM="$APP/matriz/catalogo"
[ -f /etc/markcloud/markcrm.conf ] || { echo "Instale antes o Mark CRM." >&2; exit 1; }
. /etc/markcloud/markcrm.conf
DOMINIO="${BASE_DOMAIN:-crm.markcloud.com.br}"
exec 9>/run/lock/markcloud-markcrm-matriz.lock
flock 9

if [ "$1" = --criar ]; then
  [ "$#" = 2 ] || { echo "Informe o e-mail do dono da matriz." >&2; exit 1; }
  SLUG=matriz
  [ ! -e "$CONFIG" ] || { echo "A instalação já tem uma matriz. Use o slug existente." >&2; exit 1; }
  [ ! -e "$APP/tenants/$SLUG" ] || { echo "A conta matriz já existe. Informe seu slug." >&2; exit 1; }
  markctl novo "$SLUG" --plano essencial --empresa "Conta matriz" --email "$2"
else
  [ "$#" = 1 ] || { echo "Informe somente o slug da matriz existente." >&2; exit 1; }
  SLUG="$1"
fi
[[ "$SLUG" =~ ^[a-z][a-z0-9-]{1,29}[a-z0-9]$ ]] || { echo "Slug inválido." >&2; exit 1; }
TENANT="$APP/tenants/$SLUG"
[ -f "$TENANT/tenant.env" ] && [ -f "$TENANT/compose.yaml" ] || {
  echo "A conta escolhida precisa estar provisionada." >&2; exit 1;
}

install -d -m 755 /usr/local/lib/markcrm/matriz
install -d -o root -g 10001 -m 0750 "$MONTAGEM"
install -d -m 755 /srv/markcloud/edge/sites/markcrm
[ -f /srv/markcloud/edge/sites/markcrm/_matriz-suporte.caddy ] || {
  echo "Rode instalar-markcrm.sh para preparar a rota do suporte." >&2; exit 1;
}
install -m 644 "$AQUI"/{publicar,operacoes,dados_matriz,cobranca_matriz,metricas,sonda}.py "$AQUI/../cadastro/regras.py" /usr/local/lib/markcrm/matriz/
install -m 644 "$AQUI"/markcloud-markcrm-matriz.{service,timer,path} "$AQUI"/markcloud-markcrm-matriz-operacoes.service /etc/systemd/system/
install -m 644 "$AQUI"/markcloud-markcrm-metricas.{service,timer} /etc/systemd/system/
python3 - "$SLUG" "$DOMINIO" "$CONFIG" "$TENANT" "$MONTAGEM" <<'PY'
import json
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, "/usr/local/lib/markcrm/matriz")
import publicar as publicador
slug, dominio, config, raiz, montagem = sys.argv[1:]
config, raiz = Path(config), Path(raiz)
anterior = publicador.carregar_config(config) if config.is_file() else {}
if anterior and anterior["matriz"] != slug:
    raise SystemExit("A instalação já tem outra conta matriz.")
publicador.catalogo(publicador.APP / "registro.tsv", slug, dominio)

def atomico(path, texto):
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as arquivo:
            temporario = Path(arquivo.name)
            os.fchmod(arquivo.fileno(), path.stat().st_mode & 0o777 if path.exists() else 0o600)
            arquivo.write(texto)
        temporario.replace(path)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)

compose = raiz / "compose.yaml"
conteudo = compose.read_text(encoding="utf-8")
destino = "/run/markcrm-matriz"
if destino not in conteudo:
    marcador = "      - ./data:/data"
    if conteudo.count(marcador) != 1:
        raise SystemExit("O Compose da conta precisa do volume da matriz.")
    conteudo = conteudo.replace(marcador, marcador + "\n      - ${MARK_SAAS_MATRIZ_CATALOGO}:" + destino + ":ro")
    atomico(compose, conteudo)

env = raiz / "tenant.env"
prefixo = "MARK_SAAS_MATRIZ_CATALOGO="
linhas = [linha for linha in env.read_text(encoding="utf-8").splitlines() if not linha.startswith(prefixo)]
linhas.append(prefixo + montagem)
atomico(env, "\n".join(linhas) + "\n")
atual = {"matriz": slug, "dominio": dominio, "entrada_unica": anterior.get("entrada_unica", True)}
if isinstance(anterior.get("alterar_plano"), bool):
    atual["alterar_plano"] = anterior["alterar_plano"]
if anterior.get("banco_cobranca"):
    atual["banco_cobranca"] = str(anterior["banco_cobranca"])
atomico(config, json.dumps(atual) + "\n")
PY
python3 - "$SLUG" "$DOMINIO" "$AQUI" <<'PY'
import os
import sys
from pathlib import Path
slug, dominio, origem = sys.argv[1:]
modelo = Path(origem).parent / "edge" / "matriz-suporte.caddy"
destino = Path("/srv/markcloud/edge/sites/markcrm/_matriz-suporte.caddy")
texto = modelo.read_text(encoding="utf-8")
texto = texto.replace("@@MATRIX_CONTAINER@@", "crm-" + slug).replace("@@MATRIX_DOMAIN@@", dominio)
temporario = destino.with_suffix(".caddy.tmp")
temporario.write_text(texto, encoding="utf-8")
os.chmod(temporario, 0o644)
temporario.replace(destino)
PY
systemctl daemon-reload
systemctl start markcloud-markcrm-matriz.service
systemctl enable --now markcloud-markcrm-matriz.timer markcloud-markcrm-matriz.path markcloud-markcrm-matriz-operacoes.service markcloud-markcrm-metricas.timer
if docker inspect -f '{{.State.Running}}' caddy 2>/dev/null | grep -q true; then
  docker exec caddy caddy validate --config /etc/caddy/Caddyfile
  docker exec caddy caddy reload --config /etc/caddy/Caddyfile
fi
echo "Catálogo da matriz preparado. Recrie somente a conta matriz com a imagem que contém o menu Modo SaaS."
