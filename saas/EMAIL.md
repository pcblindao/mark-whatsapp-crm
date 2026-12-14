# E-mail de saída do MarkCloud

O MarkCloud usa a VPS para enviar e-mail por Postfix, com DKIM e STARTTLS. Não há caixa geral para receber e-mails. Aplicações e containers autorizados enviam pelo SMTP autenticado na porta 587, e o Postfix entrega mensagens externas por TCP/25.

## Registros DNS

Publique os registros abaixo na zona DNS do seu domínio (por exemplo, `exemplo.com.br`):

| Tipo | Nome | Valor |
| --- | --- | --- |
| A | `mail` | `IP_DA_VPS` |
| MX | `@` | prioridade `10`, destino `mail.exemplo.com.br.` |
| TXT | `@` | `v=spf1 ip4:IP_DA_VPS -all` |
| TXT | `SELETOR._domainkey` | `v=DKIM1; h=sha256; k=rsa; p=CHAVE_PUBLICA_DKIM` |
| TXT | `_dmarc` | `v=DMARC1; p=reject` |

Configure o PTR/reverso do IPv4 `IP_DA_VPS` no painel do seu provedor de VPS para `mail.exemplo.com.br`. O nome do PTR deve resolver de volta para esse mesmo IPv4.

O Postfix não deve fazer relay de entrada na porta 25. A submissão na porta 587 fica limitada pelo firewall à rede Docker (por exemplo, `172.16.0.0/12`), exige senha e STARTTLS. Para os critérios do Gmail, o PTR e o registro A do hostname precisam apontar para o mesmo IP de envio ([requisitos de remetente](https://support.google.com/mail/answer/81126)).

A chave DKIM privada correspondente fica somente na VPS (com permissão `600`); nunca a copie para o repositório.

## Configuração do SMTP para as aplicações

O arquivo `/etc/markcloud/smtp.conf`, permissão `600`, usa este formato (veja também `saas/host/smtp.conf.example`):

```dotenv
SMTP_HOST=mail.exemplo.com.br
SMTP_PORT=587
SMTP_USER=smtp@exemplo.com.br
SMTP_PASSWORD=<senha forte gerada na VPS>
SMTP_FROM=no-reply@exemplo.com.br
SMTP_FROM_NAME=SuaEmpresa
```

O arquivo não deve ser versionado nem impresso em logs. O serviço de cadastro lê a credencial via `LoadCredential=smtp.conf:/etc/markcloud/smtp.conf` quando opera em modo real. O comando `markctl novo` aplica as chaves `PAINEL_SMTP_*` aos novos tenants; `markctl atualizar <versão> <slug>` também as aplica ao tenant indicado.

## Teste de entrega

Depois de configurar o DNS, o PTR e o arquivo `/etc/markcloud/smtp.conf`, valide o envio com o comando:

```bash
markctl email-teste destino@exemplo.com.br
```

Use apenas endereços de teste autorizados durante a homologação. O teste de SMTP não substitui a verificação completa do fluxo de confirmação de cadastro antes de abrir o ambiente ao público.
