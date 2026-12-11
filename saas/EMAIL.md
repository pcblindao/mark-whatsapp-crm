# E-mail de saída do MarkCloud

O MarkCloud terá apenas envio de mensagens, sem caixa de entrada. A própria VPS envia por Postfix e assina as mensagens com DKIM. Aplicações locais e containers autorizados usam o SMTP de submissão com autenticação. A conexão de submissão usa STARTTLS; o Postfix entrega para servidores externos por TCP/25.

## Estado verificado

- VPS `189.24.18.60`: teste de conexão de saída TCP/25 para um servidor SMTP externo conectou.
- DNS de `markcloud.com.br`: nameservers `nebula.dns-parking.com` e `aurora.dns-parking.com`, da Hostinger.
- O servidor autoritativo e `1.1.1.1` já respondem o DKIM novo e `v=DMARC1; p=reject`; `opendkim-testkey` retorna `key OK`. O `8.8.8.8` ainda mantém a chave DKIM antiga em cache. Espere o cache expirar antes do teste de entrega.
- O PTR ainda responde `srv2200325.hstgr.cloud`; a atualização para `mail.markcloud.com.br` está pendente.
- O domínio publica MX `10 mail.markcloud.com.br.`; não haverá caixa postal e o Postfix recusa os destinatários na porta 25.
- Postfix e OpenDKIM estão ativos. STARTTLS e autenticação SMTP local foram testados; o certificado de `mail.markcloud.com.br` valida corretamente. A porta 25 rejeitou um destinatário no teste, antes de aceitar qualquer mensagem.
- O arquivo `/etc/markcloud/smtp.conf` foi criado como `root:root`, modo `600`. O firewall permite a porta 25 para o listener de recusa e limita a porta 587 à rede Docker `172.16.0.0/12`.
- Nenhuma mensagem foi enviada ao mail-tester: o PTR público ainda é antigo e o cache do `8.8.8.8` conserva a chave DKIM anterior.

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

O arquivo não deve ser versionado nem impresso em logs. O serviço de cadastro pode lê-lo via `LoadCredential=smtp.conf:/etc/markcloud/smtp.conf`. O `markctl novo` aplica as chaves `PAINEL_SMTP_*` aos novos tenants; `markctl atualizar <versao> <slug>` também as aplica ao tenant indicado. A submissão SMTP deve aceitar apenas loopback e redes Docker dos tenants, exigir autenticação e STARTTLS, e não publicar a porta 25 para conexões de entrada.

## Teste de entrega

Depois de publicar e validar DKIM e DMARC e de o PTR responder `mail.markcloud.com.br`, envie uma única mensagem de teste para o endereço temporário exibido pelo [mail-tester](https://www.mail-tester.com/). O certificado TLS válido já foi emitido. Não use endereços de clientes. O teste do `markctl email-teste` usa o host, porta e credenciais em `/etc/markcloud/smtp.conf`; revise a pontuação e os resultados SPF, DKIM e DMARC no site.
