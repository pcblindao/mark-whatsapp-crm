# Arquitetura da MarkCloud (VPS)

## Para o dono (visao simples)

Uma unica VPS "markcloud" atende todos os produtos da marca. Na frente fica o **Caddy**,
um porteiro compartilhado: ele recebe todo o trafego da internet, cuida do cadeado HTTPS
(certificados gratuitos e automaticos) e entrega cada visitante ao produto certo.
Cada produto fica em sua propria pasta e cada cliente do Mark CRM roda em uma "caixa"
(container) separada: o que acontece com um cliente nao afeta os outros.

```mermaid
flowchart TB
  Internet((Internet)) --> UFW["VPS markcloud - firewall: so portas 22, 80, 443"]
  UFW --> Caddy["Caddy (edge compartilhado, HTTPS)"]
  Caddy --> Site["Mark CRM: site de apresentacao<br/>crm.markcloud.com.br"]
  Caddy --> C1["Mark CRM: cliente 1<br/>crm-slug1"]
  Caddy --> C2["Mark CRM: cliente 2<br/>crm-slug2"]
  Caddy --> CN["Mark CRM: cliente N"]
  Caddy -.-> Futuro["Produtos futuros<br/>(apps/produto + sites/produto)"]
```

Oferta comercial atual: **Plano Mark CRM 1 WhatsApp R$ 97/mes**; WhatsApp adicional
**+R$ 47/mes**; armazenamento adicional **+R$ 29,90/mes a cada 10 GB**.

### Como adicionar um novo produto (3 passos)

1. Crie a pasta `/srv/markcloud/apps/<produto>/` (com `site/` se tiver pagina estatica) e, se precisar, `/etc/markcloud/<produto>.conf`.
2. Suba o(s) container(s) do produto, ligados a rede `edge` (ou a uma rede propria que o Caddy tambem acesse), sem publicar portas.
3. Crie `/srv/markcloud/edge/sites/<produto>/<nome>.caddy` com o dominio e o `reverse_proxy` (ou `root * /srv/apps/<produto>/site` + `file_server`) e recarregue: `docker exec caddy caddy reload --config /etc/caddy/Caddyfile`.

Ideal: um script `saas/host/instalar-<produto>.sh` (como `instalar-markcrm.sh`) que faz tudo isso de forma repetivel.

### Capacidade

VPS de 1 vCPU / 4 GB: cerca de **4 a 6 clientes com 1 WhatsApp** cada (cada container usa ate 1 GB
e 0,5 CPU; ha 2 GB de swap como margem). Acompanhe com `markctl uso`. Caminho de upgrade:
subir a VPS (2 vCPU / 8 GB dobra a folga sem mudar nada, so reiniciar), depois separar produtos
ou clientes grandes em outra VPS com o mesmo bootstrap.

### Backups

`markctl exportar <slug>` gera um `.tar.zst` por cliente em `/srv/markcloud/apps/markcrm/exports/`
(para o container por instantes, para os bancos ficarem consistentes). Copie esses arquivos para
fora da VPS (outro servidor ou armazenamento de objetos) com frequencia, e ative tambem o
snapshot do provedor. Teste a restauracao de vez em quando.

### Seguranca

- Firewall `ufw` liberando apenas 22 (SSH), 80 e 443; `fail2ban` e atualizacoes automaticas ligados.
- Nenhuma porta de container e publicada: so o Caddy escuta na internet.
- Cada cliente tem rede propria (`mk-<slug>`), dados proprios, senha e chave aleatorias; containers sem privilegios (`cap_drop: ALL`).

## Secao tecnica

```
/etc/markcloud/edge.conf          ACME_EMAIL
/etc/markcloud/markcrm.conf       BASE_DOMAIN=crm.markcloud.com.br
/srv/markcloud/
  edge/                           compose project "markcloud-edge", container "caddy", rede "edge"
    compose.yaml  Caddyfile       (import produtos/*.caddy -> cada um importa sites/<produto>/*.caddy)
    errors/suspenso.html          pagina compartilhada de conta suspensa
    sites/<produto>/*.caddy       um subdiretorio por produto
  apps/                           montado no Caddy como /srv/apps (somente leitura)
    markcrm/
      tenants/<slug>/             compose.yaml, tenant.env, data/
      site/  releases/  logs/  exports/  templates/  registro.tsv
```

- Host generico: `sudo bash saas/host/bootstrap-vps.sh` (pacotes, ufw, swap, Docker, rede `edge`, Caddy).
- Produto: `sudo bash saas/host/instalar-markcrm.sh` (pastas, `markcrm.conf`, `markctl`, modelos, `sites/markcrm/_site.caddy`, reload). Ambos idempotentes.
- Tenants: container `crm-<slug>`, rede `mk-<slug>`, label `markcloud.app=markcrm`. O `markctl` grava `sites/markcrm/<slug>.caddy` e o Caddy e conectado a cada `mk-<slug>` (`markctl sincronizar-rede` apos recriar o Caddy).
- Planos/precos em `saas/planos.json`; `markctl novo` aceita `--numeros N` e `--armazenamento-extra N` (blocos de 10 GB), grava no `registro.tsv` e em `tenant.env` e calcula a mensalidade.
