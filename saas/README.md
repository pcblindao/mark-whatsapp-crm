# Mark CRM como servico (SaaS) em uma VPS

Operacao de varios clientes em uma unica VPS Ubuntu 24.04 (1 vCPU, 4 GB) com Docker.
Cada cliente roda em um container proprio (`crm-<slug>`), em uma rede propria (`mk-<slug>`),
e e atendido em `https://<slug>.crm.markcloud.com.br` pelo Caddy, que emite um certificado
Let's Encrypt por host (desafio HTTP). O dominio `crm.markcloud.com.br` serve a pagina de
apresentacao (arquivos estaticos em `/srv/markcrm/site`).

Pre-requisitos: DNS curinga `*.crm.markcloud.com.br` e `crm.markcloud.com.br` apontando para a VPS;
portas 80 e 443 liberadas no provedor.

## 1. Preparar a VPS

```bash
git clone <repositorio> mark-crm && cd mark-crm
sudo bash saas/host/bootstrap-vps.sh
sudo nano /etc/markcrm.conf      # ajuste ACME_EMAIL (e BASE_DOMAIN, se for outro)
sudo markctl caddy-reiniciar
```

O script e idempotente: firewall (22, 80, 443), fail2ban, atualizacoes automaticas, swap de 2 GB,
Docker, `/srv/markcrm/{edge/sites,tenants,site,releases,logs}`, rede `edge`, `markctl` em
`/usr/local/bin` e o Caddy. Rode-o de novo apos atualizar o repositorio para reinstalar `markctl`
e os modelos. Copie a pagina de apresentacao para `/srv/markcrm/site`.

Importante: ao recriar o container `caddy` as conexoes com as redes `mk-*` se perdem;
`markctl caddy-reiniciar` (ou `markctl sincronizar-rede`) as refaz.

## 2. Construir a imagem

Na raiz do repositorio:

```bash
docker build -t mark-crm:<versao> --build-arg MARK_VERSION=<versao> .
echo <versao> | sudo tee /srv/markcrm/releases/atual   # versao usada em clientes novos (opcional)
```

Sem o arquivo `releases/atual`, `markctl novo` usa a maior versao encontrada em `mark-crm:*`.

## 3. Criar um cliente

```bash
sudo markctl novo acme --plano profissional --email dono@acme.example --empresa "Acme Ltda"
```

Slug: `^[a-z][a-z0-9-]{2,30}$`; reservados: admin www api status demo mail app suporte site.
O comando cria dados em `/srv/markcrm/tenants/<slug>/data` (uid 10001), gera `tenant.env` com chave
aleatoria e senha inicial, sobe o container, publica o site no Caddy, espera `/login` responder 200
e imprime URL, e-mail e senha inicial (entregue ao cliente por canal seguro; ele deve trocar a senha).
O arquivo `ACESSO.txt` e apagado. Registro em `/srv/markcrm/registro.tsv` e `logs/markctl.log`.

Planos (`saas/planos.json`): essencial (1g, 3 usuarios, 5 GB), profissional (1.6g, 10, 15 GB),
empresa (2.2g, 25, 40 GB). O limite de usuarios e de disco e informativo; o markctl aplica apenas
memoria e CPU.

## 4. Operacao

```bash
markctl listar
markctl uso                                  # docker stats + disco por cliente
markctl logs acme -n 300                     # ou -f
markctl suspender acme                       # para o container; o site mostra "Conta suspensa"
markctl reativar acme
markctl exportar acme                        # /srv/markcrm/exports/<slug>-<data>.tar.zst (para o container por instantes; --online evita)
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
