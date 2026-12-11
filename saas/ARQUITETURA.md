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
- **Reserve espaço para o servidor e os backups.** A VPS tem 2 GiB de swap para o sistema. O Essencial e o teste têm teto de 1 GiB por cliente. A matriz com dois números tem teto de 2 GiB. Espaço de disco do plano é uma referência comercial. Confira o consumo e as cópias com `markctl uso` e `markctl status`.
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

O site e os clientes usam `crm.markcloud.com.br`. Em `/entrar/`, o roteador consulta um índice protegido que associa os logins às contas. A senha é validada pelo painel da conta. O navegador recebe um cookie assinado e o Caddy consulta o roteador antes de encaminhar ao painel. O endereço de entrada do painel é `/app/`. Quando as mesmas credenciais dão acesso a mais de uma conta, a pessoa escolhe entre as contas autorizadas. Novas contas usam o domínio oficial. Os endereços anteriores são retirados após validação, e `whatsapp.mktcommarcos.com.br` continua compatível com as integrações da matriz migrada.

Cada produto tem um arquivo em `edge/produtos/`, que importa `sites/<produto>/*.caddy`. As redes dedicadas do CRM são `mk-<slug>`. O Caddy é conectado a essas redes e à rede `edge`. Em uma recriação, `markctl caddy-reiniciar` reconecta as redes do CRM. Outros produtos podem usar a mesma infraestrutura seguindo [Produto novo](PRODUTO_NOVO.md).

## Segurança e acompanhamento

- UFW nas portas TCP 22, 80 e 443. SSH aceita chave, com Fail2ban para tentativas repetidas. O Ubuntu instala correções automaticamente e deixa o reinício para uma janela de manutenção. Confira a necessidade de reinício em `/var/run/reboot-required`. [Atualizações automáticas do Ubuntu](https://ubuntu.com/server/docs/how-to/software/automatic-updates/)
- Apenas o Caddy publica portas de containers. Cada CRM roda como usuário sem privilégios adicionais, com limite de processos. Credenciais do cliente e configurações privadas ficam no servidor com permissão `0600`.
- Os logs dos containers têm até três arquivos de 10 MiB cada. O `logrotate` gira o log do `markctl` e conserva sete rotações. [Rotação de logs no Docker](https://docs.docker.com/engine/logging/configure/)
- O domínio oficial envia HSTS por um ano. O navegador conserva a obrigação de usar HTTPS para esse endereço. [Cabeçalhos no Caddy](https://caddyserver.com/docs/caddyfile/directives/header)
- Cada contêiner do CRM usa o usuário 10001, limite de 512 processos e capabilities removidas. O host reaplica a cada minuto o teto por cliente de 64 MiB/s de leitura e 32 MiB/s de escrita. O disco atual é ext4 sem quota de projeto, por isso o armazenamento em GB segue acompanhado pelo catálogo. A quota rígida de espaço exige uma mudança planejada no sistema de arquivos.

### Capacidade observada na KVM 1

Com os dois clientes ativos e os dois números da matriz conectados, a leitura de 10 de dezembro registrou cerca de 2,7 GiB de RAM disponível, 303 MiB no contêiner da matriz e 103 MiB no cliente de teste. O disco tinha cerca de 24 GiB livres. Essa leitura mede a operação naquele momento. Durante os testes de cadastro, o cliente fictício antigo foi suspenso para liberar a única vaga usada pela homologação.

O limite continua em dois clientes ativos, com as duas vagas ocupadas. Um terceiro cliente com teto de 1 GiB somaria aos tetos de 2 GiB da matriz e 1 GiB do teste mais memória do que a VPS tem antes de reservar espaço para o sistema. A VPS tem uma CPU e a matriz usa dois números. Use os históricos do catálogo para reavaliar com atividade real e reserve espaço para a cópia diária antes de elevar o limite.
- `markctl status` mostra saúde do Caddy e dos clientes, disco, RAM e swap. A checagem roda a cada cinco minutos e registra o resultado no servidor. `markctl uso` detalha o consumo por cliente.

## Backups

O agendamento roda às 03h de Brasília. Para cada cliente, salva dados, configuração e Compose em um `.tar.zst` privado. O painel continua atendendo. Cada base SQLite é copiada por uma transação de leitura e passa por uma verificação de integridade. Arquivos como mídia são copiados enquanto o aplicativo está em uso e podem refletir um instante diferente da base. A cópia só aparece na pasta final depois de o arquivo compactado passar na verificação. O envio externo começa desligado. Configure o destino em `/etc/markcloud/backup-markcrm.conf` depois de escolher onde guardar as cópias. O [guia de operação](README.md) descreve a verificação e restauração.

O encerramento definitivo do teste retira o painel e as cópias locais isoladas daquele pedido. Cópias compartilhadas e snapshots que ainda contenham dados de uma conta excluída devem sair da rotação em no máximo 30 dias. A Hostinger mantém os dois backups semanais mais recentes e informa que um snapshot manual vence em um dia. Identificadores de teste protegidos por chave expiram 12 meses após o encerramento. [Cópias e snapshots da Hostinger](https://www.hostinger.com/support/1583232-how-to-back-up-or-restore-a-vps-at-hostinger/)

A cópia final da migração da matriz fica em `backups/migracao-producao/`, com checksum próprio. O backup operacional da matriz também guarda o Compose adicional e a configuração privada dos seis serviços.

Com o volume atual da matriz, cada cópia diária ocupa cerca de 3,6 GB. O padrão local conserva três dias. A rodada registra falhas e publica o horário da última cópia no catálogo privado da matriz. Quando o envio externo for configurado, valide também a retenção no destino.
