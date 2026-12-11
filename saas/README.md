# Operação do Mark CRM na VPS

Veja [Arquitetura](ARQUITETURA.md) e [Produto novo](PRODUTO_NOVO.md).

## Instalar a infraestrutura e a imagem

Na VPS Ubuntu 24.04 acesse por SSH com uma chave já verificada. Execute na raiz do código:

```bash
sudo bash saas/host/bootstrap-vps.sh
sudo bash saas/host/instalar-markcrm.sh
versao="git-$(git rev-parse --short=12 HEAD)"
docker build -t "mark-crm:$versao" --build-arg "MARK_VERSION=$versao" .
printf '%s\n' "$versao" | sudo tee /srv/markcloud/markcrm/releases/atual
```

Também é possível enviar só o código aprovado com `git archive HEAD` e aplicar a mesma tag no servidor. O bootstrap preserva os volumes de certificados do Caddy. Coloque os arquivos do site em `/srv/markcloud/markcrm/site`. Configure o domínio do CRM em `/etc/markcloud/markcrm.conf`. Para e-mail, veja [E-mail do Mark CRM](EMAIL.md).

## Preparar a conta matriz

Depois de registrar a imagem, prepare a única conta matriz da instalação antes
de abrir o cadastro de clientes. Em uma instalação nova, use o e-mail de login
do responsável no comando abaixo. Em uma migração, use o slug da conta
existente no lugar de `--criar admin@example.invalid`.

```bash
sudo bash saas/matriz/instalar.sh --criar admin@example.invalid
```

Veja o [guia da conta matriz](matriz/README.md) para habilitar o menu Modo SaaS.

## Criar e acompanhar clientes

```bash
sudo markctl novo exemplo --plano essencial --email admin@example.invalid --empresa "Empresa Exemplo"
sudo markctl listar
sudo markctl status
sudo markctl uso
sudo markctl logs exemplo -n 100
```

O código do cliente começa com uma letra, tem de 3 a 31 caracteres, aceita letras minúsculas, números e hífens internos. A senha inicial fica em `/srv/markcloud/markcrm/tenants/<slug>/tenant.env` com acesso de root. Entregue as credenciais por um canal seguro e solicite a troca. Se quiser um endereço adicional de teste, preencha `PROVISIONAL_DOMAIN` na configuração e passe `--provisorio` ao criar o cliente.

O plano `essencial` inclui um WhatsApp e informa 5 GB de espaço. `--numeros N` registra o total de números e `--armazenamento-extra N` registra blocos adicionais de 10 GB. A mensalidade é calculada a partir de `planos.json`. Os limites técnicos do Compose são de memória, CPU e processos.

## Cota de disco e mídia

A matriz entrega a cota do cliente em bytes. O painel avisa a partir de 90%. Cada novo upload ou download de mídia precisa caber no espaço disponível, considerando o volume e os arquivos em transferência. Ao atingir 100%, mensagens de texto continuam funcionando. Bancos de mensagens e registros podem continuar crescendo.

Em **SaaS › Clientes › Ficha**, a matriz pode ativar a retenção digitando o código da conta. O padrão é desligado. Os prazos de 30, 90 e 180 dias se aplicam às cópias locais verificadas de fotos, áudios, vídeos e figurinhas recebidos pela ponte QR. A rotina verifica a idade da mensagem e do arquivo a cada hora. Documentos, histórico de conversas e backups são preservados.

Em **SaaS › Servidor**, o gráfico usa as medições diárias disponíveis dos últimos 30 dias. O ranking mostra quanto o disco de cada cliente cresceu entre a primeira e a última medição.

Os limites de trabalho são configuráveis no ambiente da conta.

| Variável | Padrão | Faixa |
| --- | ---: | ---: |
| `MARK_DOWNLOADS_SIMULTANEOS` | 2 downloads | 1 a 8 |
| `PAINEL_TRANSCRICAO_WORKERS` | 1 transcrição por painel de número | 1 a 4 |
| `PAINEL_TRANSCRICAO_FILA` | 2 transcrições aguardando | 0 a 12 |
| `PAINEL_CAMPANHA_WORKERS` | 1 envio de campanha por painel de número | 1 a 4 |

## Backup e recuperação

- Execute `sudo systemctl start markcloud-markcrm-backup.service` para uma rodada manual da rotina diária. Confira `systemctl list-timers 'markcloud-markcrm-*'` e `journalctl -u markcloud-markcrm-backup.service`.
- `markctl atualizar` faz uma cópia a quente antes de trocar a imagem. Em uma publicação manual, rode `sudo markctl backup <slug> --deploy` primeiro e publique após o sucesso. As cópias de publicação e seus arquivos SHA-256 ficam em `backups/<slug>/deploy/`. São mantidas até três cópias por conta por até 30 dias, além das diárias. O limite de quantidade pode ser ajustado com `BACKUP_DEPLOY_RETENCAO`.
- A cópia diária e a de publicação estimam o espaço para a cópia temporária e a compactação. Se faltar margem para manter 10 GiB livres, o comando aborta e preserva as cópias anteriores. Ajuste `BACKUP_ESPACO_LIVRE_GIB` em `/etc/markcloud/backup-markcrm.conf` para mudar a reserva.
- Use `markctl exportar <slug>` para uma cópia manual separada. A opção `--online` serve para coleta com o painel em funcionamento, com risco de bancos inconsistentes.
- Para conferir uma cópia, liste com `tar --zstd -tf ARQUIVO` e extraia em um diretório privado. Para restaurar em outro servidor, instale a estrutura e a mesma imagem, recrie o cliente com o mesmo slug, suspenda-o e restaure `data/` e `tenant.env`. Ajuste domínios à nova instalação, preserve UID/GID `10001` nos dados do aplicativo, mantenha `tenant.env` com `chmod 600` e reative. Faça o primeiro ensaio com o destino fora do tráfego público e sem sessões reais conectadas.
- Para envio externo, configure `BACKUP_DESTINO` com um destino SSH/rsync preparado com chave, host verificado e acesso restrito. Defina a retenção também no destino. A rotina envia os arquivos locais disponíveis e mantém cópias locais se houver falha no envio.

## Manutenção

```bash
sudo markctl suspender exemplo
sudo markctl reativar exemplo
sudo markctl atualizar git-COMMIT exemplo
sudo markctl atualizar git-COMMIT --todos
sudo markctl caddy-reiniciar
```

Construa a nova imagem antes de atualizar. Se o login deixar de responder após a troca, o `markctl` volta à imagem anterior. Para encerrar um cliente, suspenda-o e use `markctl excluir <slug> --confirmar <slug>`. O comando conserva uma exportação final.
