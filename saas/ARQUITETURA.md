# Arquitetura da VPS MarkCloud

O Caddy recebe o tráfego da internet e encaminha cada domínio ao produto certo. Cada cliente do Mark CRM tem um container, uma rede Docker e dados próprios. A VPS, o disco e o Caddy são compartilhados.

```mermaid
flowchart LR
    Internet --> Caddy["Caddy · HTTPS"]
    Caddy --> Site["Site público do Mark CRM"]
    Caddy --> ClienteA["Rede e container do cliente A"]
    Caddy --> ClienteB["Rede e container do cliente B"]
    Caddy --> Produto["Rede do outro produto"]
    ClienteA --> Backup["Cópias separadas por cliente"]
    ClienteB --> Backup
```

## Quantos clientes cabem

- **Comece com 2 clientes ativos de uso leve**, com 1 WhatsApp cada, na VPS de 1 vCPU e 3,8 GiB de RAM. A conta é de até 1 GiB de RAM e 0,5 CPU por cliente. Os dois tetos de CPU somam uma CPU inteira, então picos simultâneos podem deixar o painel lento. A estimativa precisa de teste com o uso real. O cliente de teste conta nesse limite enquanto estiver ativo.
- **Reserve espaço para o servidor e os backups.** A VPS tem 2 GiB de swap, usados como margem para o sistema. Cada container do CRM tem limite combinado de RAM e swap de 1 GiB. Espaço de disco do plano é uma referência comercial. Confira o consumo e as cópias com `markctl uso` e `markctl status`.
- **Suba para 2 vCPU/8 GiB** antes de ativar o terceiro cliente ou se, no horário de pico, houver CPU acima de 70% por 15 minutos, menos de 768 MiB de RAM disponíveis com frequência ou lentidão percebida. Reavalie `MAX_TENANTS` em `/etc/markcloud/markcrm.conf` após medir o novo servidor. O status avisa com disco a partir de 80%.
- **Separe em duas VPS** quando outro produto for importante o suficiente para precisar de manutenção independente ou quando um cliente concentrar a carga. Mova o cliente junto com os dados, configuração e domínio. Valide a restauração e o login antes de mudar o DNS.

## Pastas e HTTPS

```text
/srv/markcloud/
  edge/                        Caddy, regras por produto e lista de domínios autorizados
  markcrm/
    site/                      arquivos públicos, montados no Caddy só para leitura
    tenants/<slug>/            Compose, configuração privada e dados do cliente
    backups/<slug>/            cópias diárias
    exports/                   exportações manuais e finais
    releases/  logs/  templates/  registro.tsv
  <outro-produto>/             instalação própria
```

O site usa `crm.markcloud.com.br` e os clientes usam `<slug>.crm.markcloud.com.br`. O Caddy emite o certificado de um cliente quando o navegador entra no endereço pela primeira vez. Antes de emitir, ele consulta um endpoint interno que confere o domínio completo registrado pelo `markctl` na pasta `edge/tls-allowed/`. O DNS precisa apontar para a VPS, com 80 e 443 acessíveis. A página provisória em `https://crm.189-24-18-60.sslip.io` segue em `sites/markcrm/_provisorio.caddy` durante a ativação do domínio. [HTTPS sob demanda do Caddy](https://caddyserver.com/docs/automatic-https)

Cada produto tem um arquivo em `edge/produtos/`, que importa `sites/<produto>/*.caddy`. As redes dedicadas do CRM são `mk-<slug>`. O Caddy é conectado a essas redes e à rede `edge`. Em uma recriação, `markctl caddy-reiniciar` reconecta as redes do CRM. Outros produtos podem usar a mesma infraestrutura seguindo [Produto novo](PRODUTO_NOVO.md).

## Segurança e acompanhamento

- UFW nas portas TCP 22, 80 e 443. SSH aceita chave, com Fail2ban para tentativas repetidas. O Ubuntu instala correções automaticamente e deixa o reinício para uma janela de manutenção. Confira a necessidade de reinício em `/var/run/reboot-required`. [Atualizações automáticas do Ubuntu](https://ubuntu.com/server/docs/how-to/software/automatic-updates/)
- Apenas o Caddy publica portas de containers. Cada CRM roda como usuário sem privilégios adicionais, com limite de processos. Credenciais do cliente e configurações privadas ficam no servidor com permissão `0600`.
- Os logs dos containers têm até três arquivos de 10 MiB cada. O `logrotate` gira o log do `markctl` e conserva sete rotações. [Rotação de logs no Docker](https://docs.docker.com/engine/logging/configure/)
- `markctl status` mostra saúde do Caddy e dos clientes, disco, RAM e swap. A checagem roda a cada cinco minutos e registra o resultado no servidor. `markctl uso` detalha o consumo por cliente.

## Backups

O agendamento roda às 03h de Brasília. Para cada cliente, salva dados, configuração e Compose em um `.tar.zst` privado, com retenção local de sete dias. O container é desligado durante a cópia e volta em seguida para manter os bancos SQLite consistentes. A duração cresce com a quantidade de dados. O envio externo começa desligado. Configure o destino em `/etc/markcloud/backup-markcrm.conf` depois de escolher onde guardar as cópias. O [guia de operação](README.md) descreve a verificação e restauração.
