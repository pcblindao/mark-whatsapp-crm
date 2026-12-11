# E-mail de saída do MarkCloud

O MarkCloud terá apenas envio de mensagens, sem caixa de entrada. A própria VPS envia por Postfix e assina as mensagens com DKIM. Aplicações locais e containers autorizados usam o SMTP de submissão com autenticação. A conexão de submissão usa STARTTLS; o Postfix entrega para servidores externos por TCP/25.

## Estado verificado

- VPS `189.24.18.60`: teste de conexão de saída TCP/25 para um servidor SMTP externo conectou.
- DNS de `markcloud.com.br`: nameservers `nebula.dns-parking.com` e `aurora.dns-parking.com`, da Hostinger.
- Em `8.8.8.8`, o A, SPF e DKIM abaixo já respondem; o DMARC continua `v=DMARC1; p=reject`.
- O PTR ainda responde `srv2200325.hstgr.cloud`; a atualização para `mail.markcloud.com.br` está pendente.
- O domínio publica MX nulo (`0 .`), para declarar que não recebe mensagens.

## Registros para publicar na Hostinger

Publique estes registros na zona DNS de `markcloud.com.br`. Troque o SPF atual, sem criar um segundo. O DMARC já existe e deve permanecer único.

| Tipo | Nome | Valor |
| --- | --- | --- |
| A | `mail` | `189.24.18.60` |
| TXT | `@` | `v=spf1 ip4:189.24.18.60 -all` |
| TXT | `markcloud2026._domainkey` | `v=DKIM1; k=rsa; p=MIIBCgKCAQEAmrXGdfFa9kNRMCpKpQYySUQqwelHblQHC6To1xnIwdbxvcHW7bcKENIx9jg8OBlvShHfNVohNyLbyA4eeuqoCl3Vz4vR3pT5ry/QWdTZMC/J3EUYXLKvTLYInTQJrX3fbDk3Nx8wHKKwFSDCg3r23Sz19IfsuYneGfQBpU3jIMI0uhrOIRJQ/zMkcRghWLflRhsWZORNfBx/yHofHV0GX+YgVvJ3aUAcyXIMVoHVAmazzgCExN1QSmV2xRPK3oQXywb+VNXtbOAozpIYvMeZkB3UqkjO8WTQlu1KF3uZyGUwWfxVp8UPFYjJ75pIV0dT2Y+c9iVkYXS1FACswdMjGQIDAQAB` |
| TXT | `_dmarc` | manter `v=DMARC1; p=reject` |

Configure o PTR/reverso do IPv4 `189.24.18.60` na página da VPS na Hostinger para `mail.markcloud.com.br`. O nome do PTR deve resolver de volta para esse mesmo IPv4.

O MX nulo (`0 .`) declara corretamente que o domínio não recebe e-mail, mas tem uma ressalva: a [RFC 7505](https://www.rfc-editor.org/rfc/rfc7505.html#section-4.2) recomenda não publicar MX nulo em domínios usados no endereço `From` ou no remetente SMTP, pois alguns destinatários podem rejeitar a mensagem. Para manter `no-reply@markcloud.com.br` e reduzir esse risco sem caixa postal, a opção é publicar `MX @ prioridade 10 mail.markcloud.com.br.` e configurar um receptor SMTP que recuse imediatamente cada mensagem recebida, sem armazenar nem encaminhar. Isso abre a porta 25 de entrada somente para responder à rejeição; a submissão 587 continua restrita às redes locais/Docker e autenticada. Não publique esse MX antes de a rejeição estar configurada. Se nenhuma conexão SMTP de entrada for aceitável, mantenha o MX nulo e aceite que alguns destinatários podem rejeitar mensagens com esse domínio no remetente. Para os critérios do Gmail, o PTR e o A do hostname também precisam corresponder ao IP de envio ([requisitos de remetente](https://support.google.com/mail/answer/81126)).

A chave DKIM privada correspondente fica somente na VPS em `/etc/markcloud/dkim-mail-2026.private`, permissão `600`; não a copie para o repositório. O seletor DNS é `markcloud2026`.

## Configuração do SMTP para as aplicações

O arquivo `/etc/markcloud/smtp.conf`, permissão `600`, usa este formato:

```dotenv
SMTP_HOST=mail.markcloud.com.br
SMTP_PORT=587
SMTP_USER=markcloud-smtp
SMTP_PASSWORD=<senha forte gerada na VPS>
SMTP_FROM=no-reply@markcloud.com.br
SMTP_FROM_NAME=MarkCloud
```

O arquivo não deve ser versionado nem impresso em logs. O serviço de cadastro pode lê-lo via `LoadCredential=smtp.conf:/etc/markcloud/smtp.conf`. O `markctl novo` aplica as chaves `PAINEL_SMTP_*` aos novos tenants; `markctl atualizar <versao> <slug>` também as aplica ao tenant indicado. A submissão SMTP deve aceitar apenas loopback e redes Docker dos tenants, exigir autenticação e STARTTLS, e não publicar a porta 25 para conexões de entrada.

## Teste de entrega

Depois da propagação do PTR e da emissão de certificado TLS válido para `mail.markcloud.com.br`, envie uma única mensagem de teste para o endereço temporário exibido pelo [mail-tester](https://www.mail-tester.com/). A emissão do certificado requer validar o domínio; se o desafio DNS manual for usado, publique o TXT temporário informado pelo Certbot e remova-o após a emissão. Não use endereços de clientes. O teste do `markctl email-teste` usa o host, porta e credenciais em `/etc/markcloud/smtp.conf`; revise a pontuação e os resultados SPF, DKIM e DMARC no site.
