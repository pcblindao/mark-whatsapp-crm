# Mark CRM como servico (SaaS) em uma VPS

Veja `saas/ARQUITETURA.md` para o desenho geral. A VPS (Ubuntu 24.04, Docker) e da marca MarkCloud:
o Caddy (`/srv/markcloud/edge`) e infraestrutura compartilhada e cada produto fica isolado em
`/srv/markcloud/apps/<produto>`. O Mark CRM roda um container por cliente (`crm-<slug>`, rede
`mk-<slug>`, label `markcloud.app=markcrm`) em `https://<slug>.crm.markcloud.com.br`; o dominio
`crm.markcloud.com.br` serve a pagina de apresentacao (`/srv/markcloud/apps/markcrm/site`).

Pre-requisitos: DNS curinga `*.crm.markcloud.com.br` e `crm.markcloud.com.br` apontando para a VPS;
portas 80 e 443 liberadas no provedor.

## 1. Preparar a VPS

```bash
git clone <repositorio> mark-crm && cd mark-crm
sudo bash saas/host/bootstrap-vps.sh      # host generico + Caddy compartilhado
sudo nano /etc/markcloud/edge.conf         # ajuste ACME_EMAIL
sudo docker compose -p markcloud-edge -f /srv/markcloud/edge/compose.yaml up -d --force-recreate
sudo bash saas/host/instalar-markcrm.sh    # produto Mark CRM: pastas, markctl, site
```

Os dois scripts sao idempotentes; rode-os de novo apos atualizar o repositorio. Configuracoes:
`/etc/markcloud/edge.conf` (ACME_EMAIL) e `/etc/markcloud/markcrm.conf` (BASE_DOMAIN).
Copie a pagina de apresentacao para `/srv/markcloud/apps/markcrm/site`.

Importante: ao recriar o container `caddy` as conexoes com as redes `mk-*` se perdem;
`markctl caddy-reiniciar` (ou `markctl sincronizar-rede`) as refaz.

## 2. Construir a imagem

Na raiz do repositorio:

```bash
docker build -t mark-crm:<versao> --build-arg MARK_VERSION=<versao> .
echo <versao> | sudo tee /srv/markcloud/apps/markcrm/releases/atual   # versao usada em clientes novos (opcional)
```

Sem o arquivo `releases/atual`, `markctl novo` usa a maior versao encontrada em `mark-crm:*`.

## 3. Criar um cliente

```bash
sudo markctl novo acme --plano essencial --email dono@acme.example --empresa "Acme Ltda" \
  [--numeros 2] [--armazenamento-extra 1]
```

Slug: `^[a-z][a-z0-9-]{2,30}$`; reservados: admin www api status demo mail app suporte site.
O comando cria dados em `/srv/markcloud/apps/markcrm/tenants/<slug>/data` (uid 10001), gera `tenant.env` com chave
aleatoria e senha inicial, sobe o container, publica o site no Caddy, espera `/login` responder 200
e imprime URL, e-mail e senha inicial (entregue ao cliente por canal seguro; ele deve trocar a senha).
O arquivo `ACESSO.txt` e apagado. Registro em `/srv/markcloud/apps/markcrm/registro.tsv` e `logs/markctl.log`.

Oferta (`saas/planos.json`): Plano Mark CRM 1 WhatsApp (`essencial`) R$ 97,00/mes (1 numero, 5 GB,
1g de memoria); WhatsApp adicional +R$ 47,00/mes (`--numeros N` = total de numeros); armazenamento
adicional +R$ 29,90/mes a cada 10 GB (`--armazenamento-extra N` = blocos de 10 GB). O `markctl`
registra numeros, armazenamento extra e mensalidade em `registro.tsv` e `tenant.env`; aplica
apenas memoria e CPU do plano (numeros e disco sao informativos).

## 4. Operacao

```bash
markctl listar
markctl uso                                  # docker stats + disco por cliente
markctl logs acme -n 300                     # ou -f
markctl suspender acme                       # para o container; o site mostra "Conta suspensa"
markctl reativar acme
markctl exportar acme                        # /srv/markcloud/apps/markcrm/exports/<slug>-<data>.tar.zst (para o container por instantes; --online evita)
markctl excluir acme --confirmar acme        # so se estiver suspenso; gera uma exportacao final antes
```

Faca `exportar` periodicamente e copie os arquivos para fora da VPS.

## 5. Atualizar

```bash
docker build -t mark-crm:1.2.0 --build-arg MARK_VERSION=1.2.0 .
sudo markctl atualizar 1.2.0 demo            # teste primeiro na demo
sudo markctl atualizar 1.2.0 acme
sudo markctl atualizar 1.2.0 --todos         # demo primeiro, depois os demais ativos
```

Se o `/login` nao responder apos a troca, o cliente volta automaticamente para a versao anterior.

## Observacoes

- Os containers rodam com `cap_drop: ALL`, `no-new-privileges`, `pids_limit: 512`, memoria e CPU por plano.
  O `cap_drop: ALL` e seguro porque a imagem ja roda como usuario `crm` (uid 10001) e `deploy/start.py`
  nao faz chown nem troca de usuario; o supervisord nao precisa de capabilities.
- Nenhuma porta de cliente e publicada no host; so o Caddy escuta em 80/443.
- `PAINEL_PROXY_CONFIAVEL` vem de `tenant.env.template` (`172.16.0.0/12`, faixa padrao do Docker);
  confira o formato aceito pelo painel.
- `PAINEL_BACKUP_INTERNO=0`: o backup e feito pelo host com `markctl exportar`.
