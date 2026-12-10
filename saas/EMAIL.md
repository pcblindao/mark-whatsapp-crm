# E-mail do Mark CRM

O Mark CRM envia mensagens pelo SMTP de um provedor externo. A VPS não hospeda servidor de e-mail. O padrão sugerido é Brevo; Resend e Hostinger também podem ser usados se a conta oferecer SMTP.

## Configurar Brevo

1. Crie uma conta em [Brevo](https://www.brevo.com/) e confirme o endereço de cadastro.
2. No painel, abra **Configurações > Remetentes, domínios e IPs > Domínios** e adicione `markcloud.com.br`.
3. Autentique o domínio. Se a opção automática estiver disponível, siga o assistente; caso contrário, copie para o DNS do domínio cada registro que a Brevo mostrar.
4. Cadastre/valide o remetente `nao-responda@markcloud.com.br` conforme as verificações da conta.
5. Em configurações SMTP, obtenha a chave SMTP (não use a chave da API). No arquivo de exemplo, informe usuário e chave.

Os nomes dos registros DNS e seus valores devem ser copiados do painel da Brevo, pois DKIM e o código de validação são específicos da conta. A configuração pode pedir:

- **SPF (TXT):** publique o valor indicado pelo provedor. Se já existir SPF no domínio, edite esse único registro para incluir o novo serviço; não crie outro SPF.
- **DKIM (TXT ou CNAME):** crie o nome e o valor exatamente como fornecidos no painel.
- **DMARC (TXT):** use o registro existente, se houver, e ajuste-o para incluir os serviços de envio autorizados. Mantenha apenas um registro DMARC. Comece com a política recomendada pelo provedor e só torne a política mais restrita após conferir relatórios.

A Brevo pode pedir um registro TXT de validação além de SPF, DKIM e DMARC. Preserve os registros enquanto usar o serviço e aguarde a propagação do DNS antes de validar novamente.

## Instalar no host

Copie `saas/host/smtp.conf.example` para `/etc/markcloud/smtp.conf`, preencha os dados da conta e restrinja a leitura:

```sh
sudo install -m 600 saas/host/smtp.conf.example /etc/markcloud/smtp.conf
sudoedit /etc/markcloud/smtp.conf
```

O `markctl novo` grava as configurações nos novos tenants. `markctl atualizar <versao> <slug>` também atualiza as configurações do tenant indicado; `--todos` aplica aos clientes ativos processados. A senha não é escrita no log. Depois de ajustar o arquivo, atualize os clientes para aplicar a mudança.

Para enviar uma mensagem de teste para um endereço informado:

```sh
sudo markctl email-teste destino@exemplo.com
```

A porta 587 usa STARTTLS. A porta 465 usa TLS desde o início da conexão. A porta 2525 pode ser usada quando suportada pelo provedor, mas o teste e o painel precisam oferecer o mesmo modo TLS.

## Alternativas

Resend e Hostinger são alternativas de SMTP externo. Crie/valide o domínio no serviço escolhido, publique os registros DNS que ele fornecer e preencha host, porta e credenciais SMTP em `/etc/markcloud/smtp.conf`. Os nomes dos registros e servidores variam conforme conta e produto; use os valores exibidos pelo provedor, sem copiar valores de outra conta.

Referência: [autenticar domínio na Brevo](https://help.brevo.com/hc/en-us/articles/12163873383186-Authenticate-your-domain-with-Brevo-Brevo-code-DKIM-DMARC) e [portas SMTP da Brevo](https://help.brevo.com/hc/en-us/articles/10905415650322-Which-SMTP-port-should-I-use-Port-587-465-or-2525).
