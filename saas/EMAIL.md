# E-mail de saída do MarkCloud

O MarkCloud terá apenas envio de mensagens, sem caixa de entrada. A própria VPS envia por Postfix e assina as mensagens com DKIM. Aplicações locais e containers autorizados usam o SMTP de submissão com autenticação. A conexão de submissão usa STARTTLS; o Postfix entrega para servidores externos por TCP/25.

## Estado verificado

- VPS `189.24.18.60`: teste de conexão de saída TCP/25 para um servidor SMTP externo conectou.
- DNS de `markcloud.com.br`: nameservers `nebula.dns-parking.com` e `aurora.dns-parking.com`, da Hostinger.
- Os autoritativos da Hostinger respondem o DKIM novo e `v=DMARC1; p=reject`; o verificador de propagação ainda encontrou resolvedores recursivos com respostas antigas.
- Os autoritativos reversos agora respondem `mail.markcloud.com.br`, mas alguns resolvedores recursivos ainda podem retornar `srv2200325.hstgr.cloud`.
- O domínio publica MX `10 mail.markcloud.com.br.`; não haverá caixa postal e o Postfix recusa os destinatários na porta 25.
- Postfix e OpenDKIM estão ativos. STARTTLS e autenticação SMTP local foram testados; o certificado de `mail.markcloud.com.br` valida corretamente. A porta 25 rejeitou um destinatário no teste, antes de aceitar qualquer mensagem.
- O arquivo `/etc/markcloud/smtp.conf` foi criado como `root:root`, modo `600`. O firewall permite a porta 25 para o listener de recusa e limita a porta 587 à rede Docker `172.16.0.0/12`.
- O `markctl email-teste` enviou uma mensagem de teste ao mail-tester; o resultado foi `10/10` e a página confirmou autenticação adequada. Esse teste cobre o SMTP, não o fluxo de confirmação de cadastro.

## Registros para publicar na Hostinger

Estes são os valores da zona DNS de `markcloud.com.br`. O A, SPF, MX, DKIM e DMARC já estão publicados no DNS autoritativo; alguns resolvedores ainda podem manter respostas antigas em cache.

| Tipo | Nome | Valor |
| --- | --- | --- |
| A | `mail` | `189.24.18.60` |
| MX | `@` | prioridade `10`, destino `mail.markcloud.com.br.` |
| TXT | `@` | `v=spf1 ip4:189.24.18.60 -all` |
| TXT | `markcloud2026._domainkey` | `v=DKIM1; h=sha256; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAoM3l0Md9Z5YWXknfMBzs29d1AXcRijC16Kwf2sFgrrqZETGbenscKWlZR/A4jxFdjqhDTY+BsMmqdONAlOm4ybb/fx0rhfaDjJVhanfUp2GTKb3iseTgwDQzYhVdUGI27TXZVf/dj+IuEnpZmDm06fJ1dEreGmAn2ppDB+8mAaTuwcpGZFRHWPZ68pt9swcK29xzilRfpSfRuwtQhUi/6CUxtd5UzhvfhEiPbIr5TBHLBAiryg2gA2BD3E6WKW+CJC7FrZR/FFX/Nuap9qOKEQxEInJ2s+MN6ow4/meguXINqk808Iz/vW378OvOxkzBa9CCsKN+l9G3KQ3iZg66JQIDAQAB` |
| TXT | `_dmarc` | `v=DMARC1; p=reject` |

Configure o PTR/reverso do IPv4 `189.24.18.60` na página da VPS na Hostinger para `mail.markcloud.com.br`. O nome do PTR deve resolver de volta para esse mesmo IPv4.

O domínio usa MX comum `10 mail.markcloud.com.br.` e não terá caixa postal. O Postfix da porta 25 recusa imediatamente qualquer destinatário, sem guardar ou encaminhar mensagens. Essa porta pública serve só para a recusa; a submissão na 587 fica limitada pela regra do firewall à rede Docker `172.16.0.0/12`, exige senha e STARTTLS. Para os critérios do Gmail, o PTR e o A do hostname também precisam apontar para o mesmo IP de envio ([requisitos de remetente](https://support.google.com/mail/answer/81126)).

A chave DKIM privada correspondente fica somente na VPS em `/etc/markcloud/dkim-mail-2026.private`, permissão `600`; não a copie para o repositório. O seletor DNS é `markcloud2026`.

## Configuração do SMTP para as aplicações

O arquivo `/etc/markcloud/smtp.conf`, permissão `600`, usa este formato:

```dotenv
SMTP_HOST=mail.markcloud.com.br
SMTP_PORT=587
SMTP_USER=markcloud-smtp@markcloud.com.br
SMTP_PASSWORD=<senha forte gerada na VPS>
SMTP_FROM=no-reply@markcloud.com.br
SMTP_FROM_NAME=MarkCloud
```

O arquivo não deve ser versionado nem impresso em logs. O serviço de cadastro pode lê-lo via `LoadCredential=smtp.conf:/etc/markcloud/smtp.conf`. O `markctl novo` aplica as chaves `PAINEL_SMTP_*` aos novos tenants; `markctl atualizar <versao> <slug>` também as aplica ao tenant indicado. A submissão SMTP na porta 587 fica limitada pela regra do firewall às redes Docker dos tenants, exige autenticação e STARTTLS. A porta pública 25 recusa imediatamente destinatários e não guarda nem encaminha mensagens.

## Teste de entrega

O certificado TLS válido já foi emitido. O teste SMTP foi feito com uma única mensagem para o endereço temporário exibido pelo [mail-tester](https://www.mail-tester.com/) e marcou `10/10`. Não use endereços de clientes. O comando `markctl email-teste <destino>` usa o host, a porta e as credenciais em `/etc/markcloud/smtp.conf`. O teste de SMTP não substitui a verificação do fluxo de confirmação do cadastro.
