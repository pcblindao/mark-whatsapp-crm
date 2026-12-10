# Cadastro e teste de 24 horas do Mark CRM

O site confirma o e-mail, a fila cria o cliente e o prazo começa quando o painel responde. A API Python usa SQLite e um socket Unix. O verificador envia avisos e suspende testes vencidos. A cobrança Asaas confirma o pagamento e aciona o markctl para reativar.

## Ganchos para juntar

### Infraestrutura e painel

1. Acrescente este objeto na raiz do saas/planos.json e instale o catálogo pelo fluxo existente.

   ~~~json
   "teste": {
     "nome": "Teste de 24 horas",
     "preco_mensal": 0.00,
     "numeros_incluidos": 1,
     "disco_gb": 1,
     "mem_limit": "512m",
     "cpus": "0.25"
   }
   ~~~

   Confira o arranque do release com esses recursos. O Compose atual aplica memória e CPU. O campo MARK_DISCO_GB é metadado. Para aplicar o limite de 1 GB, configure uma quota no volume do cliente e amplie-a quando o plano pago entrar em vigor.

2. Suporte `markctl novo <slug> --plano teste --cadastro-stdin`. A fila entrega uma linha JSON em stdin com `pedido` (64 hex), `email`, `empresa`, `nome` e `senha_hash`. Preserve a forma de criação manual. Valide os campos, trate os valores como dados ao gerar Compose e o arquivo de ambiente e configure o acesso inicial usando o hash em formato PBKDF2 do painel. A rotina atual em painel/server.py usa MARK_ADMIN_SENHA_INICIAL, então o painel precisa aceitar o hash no bootstrap. Grave-o diretamente no armazenamento de credenciais do painel ou use uma entrada de bootstrap protegida, removida após uso. A senha em texto nunca chega ao markctl. A fila apaga o hash do SQLite após a criação.

   Vincule o slug a `pedido` antes de provisionar. Em caso de repetição, conclua ou confirme a mesma criação sem sobrescrever credenciais. Recuse slugs pertencentes a outro pedido ou a um cadastro manual. O comando só deve retornar sucesso com os recursos de teste aplicados e o painel pronto. Durante a inicialização, confira o login pela rede interna do contêiner.

3. No site ativo de cada conta deste fluxo, coloque o `forward_auth` de cadastro.caddy.example antes de rotear para o painel. Use o slug validado e fixo em X-Cadastro-Conta. Novas conexões são negadas a partir de trial_expira_em. O timer para o contêiner no próximo ciclo de cinco minutos em condições normais. A configuração de teste limita cada WebSocket a cinco minutos para forçar nova checagem na reconexão, inclusive durante uma falha da cobrança. O acesso fica fechado se a API ficar indisponível. Contas manuais mantêm o roteamento normal.

4. Suporte `markctl suspender <slug> --motivo teste-expirado`. Use o fluxo existente de suspensão e, para esse motivo, reescreva a resposta para /teste-expirado.html. Instale o arquivo novo em /srv/markcloud/edge/errors/. Use Cache-Control no-store e retorne sucesso somente após parar o contêiner e aplicar a configuração do Caddy. A chamada repetida deve concluir a mesma suspensão.

5. Suporte `markctl preparar-assinatura <slug> --plano essencial --numeros N --armazenamento-extra N`. A cobrança atual confere `plano`, `numeros` e `armaz_extra_10gb` em registro.tsv antes de criar a fatura. Prepare esses três valores e a mensalidade no registro e guarde os dados desejados em um registro privado da conta. Preserve a coluna `estado` do registro, o plano efetivo do contêiner, a quota e o prazo em SQLite. Aceite a repetição com os mesmos parâmetros. Durante o teste, trate tenant.env e os limites instalados como fonte do plano efetivo.

6. O arquivo markctl-cobranca adapta a chamada existente do reconciliador Asaas. Suporte `markctl reativar <slug> --origem cobranca` no markctl. Quando houver plano preparado, aplique os recursos pagos, preserve os dados, publique o painel e grave atomicamente em `tenants/<slug>/assinatura-ativa` uma linha com plano, número total de WhatsApps e blocos extras, separados por tabulação, por exemplo `essencial<TAB>3<TAB>2`. Grave a confirmação só depois de o painel estar pronto e de os limites entrarem em vigor. A reativação paga pode remover o forward_auth ao final do comando para devolver o acesso imediatamente. Renovações e contas sem plano preparado usam a reativação existente. Reative manualmente sem consumir o plano preparado, reservando a promoção para o reconciliador autorizado. Serialize outras operações automáticas ou manuais no mesmo lock da cobrança quando alterarem o estado ou o registro. O markctl chamado pelo reconciliador e pelo cadastro já roda sob essa trava.

### Cobrança Asaas

- Configure a origem privada em CADASTRO_COBRANCA_URL, por exemplo `http://127.0.0.1:8787` se esse for o bind do processo. Use o mesmo COBRANCA_CHECKOUT_TOKEN em /etc/markcloud/cadastro.conf e /etc/markcloud/cobranca.conf. Mantenha /interno/checkout e /interno/status acessíveis apenas no host ou na rede privada configurada para a cobrança. O navegador recebe só a URL da fatura.
- O checkout confirma a conta pela sessão do cadastro ou por um link enviado ao e-mail comprovado. Solicita nome e CPF ou CNPJ do pagador, adicionais e aceite do valor. O backend converte WhatsApps adicionais em total, prepara o registro via fila e chama `POST /interno/checkout` com `plano=essencial`, `teste=true` e o pagador. Os dados do pagador não ficam na base do cadastro. O Asaas guarda a assinatura e a referência de pagamento. O primeiro pedido preserva os adicionais para novas tentativas. Para alterar um pedido já criado, siga o fluxo da cobrança.
- Configure COBRANCA_MARKCTL=/usr/local/bin/markctl-cobranca na cobrança. No sudoers, conceda ao usuário markcloud-cobranca as duas ações no wrapper conforme o exemplo abaixo. Use o arquivo de trava da cobrança em CADASTRO_TRAVA_COBRANCA. Faça a criação inicial do lock com o usuário da cobrança se ele ainda não existir. A permissão do diretório de dados da cobrança continua restrita.
- Antes de suspender uma conta com checkout preparado, o verificador toma a mesma trava e consulta `POST /interno/status`. Se a cobrança estiver indisponível, o verificador repete no próximo ciclo e o Caddy continua negando novos acessos após o vencimento. Se o primeiro pagamento estiver confirmado, a suspensão e a exclusão ficam impedidas. Quando o arquivo assinatura-ativa corresponder ao pedido, o verificador limpa o prazo e a marca de exclusão em SQLite. Em Sandbox, a cobrança simula o markctl e, por isso, não gera essa confirmação do contêiner.
- A assinatura fica indisponível na página de planos enquanto CADASTRO_COBRANCA_URL estiver vazia. A configuração da fatura e do webhook está no [manual da cobrança](../cobranca/README.md).

### Site e documentos

- Aponte o botão de teste do site principal para /cadastro/. Publique site/cadastro/, site/planos/ e os arquivos novos cadastro* em site/assets/.
- Publique saas/legal/termos.md e saas/legal/privacidade.md em site/legal/. Preencha os campos pendentes dos documentos e confirme a descrição do teste e da retenção antes de abrir o cadastro. Mantenha as versões em cadastro.conf alinhadas com os arquivos publicados.
- O endereço público das páginas e do suporte usa crm.markcloud.com.br. Para homologação em outro domínio, ajuste o sufixo exibido, a origem dos recursos da tela de erro e a validação do endereço de acesso no JavaScript.

## Como ligar no host após integrar os ganchos

1. Instale Python 3.10 ou mais recente e o utilitário setfacl. Na primeira instalação, crie o usuário de sistema e coloque os arquivos nos locais abaixo. O usuário da API fica sem acesso de escrita aos executáveis.

   ~~~sh
   sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin markcloud-cadastro
   sudo install -d -m 0755 /opt/markcloud/cadastro
   sudo install -m 0644 saas/cadastro/*.py saas/cadastro/schema.sql /opt/markcloud/cadastro/
   sudo install -m 0755 saas/cadastro/markctl-cobranca /usr/local/bin/markctl-cobranca
   sudo install -m 0644 saas/cadastro/systemd/* /etc/systemd/system/
   sudo install -d -m 0770 -o markcloud-cadastro -g markcloud-cadastro /var/lib/markcloud-cadastro
   sudo install -d -m 0755 -o markcloud-cadastro -g markcloud-cadastro /srv/markcloud/apps/markcrm/cadastro-run
   sudo install -m 0644 saas/edge/errors/teste-expirado.html /srv/markcloud/edge/errors/
   sudo setfacl -m u:markcloud-cadastro:--x /srv/markcloud/apps/markcrm/tenants
   ~~~

   A API precisa atravessar tenants somente para verificar se um slug existe. Reaplique a ACL se o instalador do CRM redefinir as permissões. O Caddy padrão do repositório monta os apps em /srv/apps. Se o contêiner usar UID não root, dê acesso ao socket pelo GID de markcloud-cadastro.

   ~~~sudoers
   markcloud-cobranca ALL=(root) NOPASSWD: /usr/local/bin/markctl-cobranca ^(suspender|reativar) [a-z][a-z0-9-]{2,30}$
   ~~~

2. Na primeira instalação, copie cadastro.conf.example para /etc/markcloud/cadastro.conf com dono root, grupo markcloud-cadastro e modo 0640. Gere a chave com `openssl rand -hex 32` e grave-a no arquivo. Preserve a chave junto ao backup protegido da base do cadastro para manter a deduplicação de WhatsApps e os tokens existentes. Deixe /etc/markcloud/smtp.conf com as credenciais e dê leitura ao usuário da API por grupo ou ACL. O serviço SMTP usa STARTTLS ou TLS na porta 465.

3. Mescle cadastro.caddy.example ao site CRM, mantenha um fallback para os arquivos estáticos e preserve /interno/acesso fora das rotas públicas. Com CDN na frente do domínio, configure os proxies confiáveis no Caddy e use {client_ip} no lugar de {remote_host}. Depois de instalar os ganchos, o catálogo, as páginas e o SMTP, habilite as unidades e valide o Caddy.

   ~~~sh
   sudo systemctl daemon-reload
   sudo systemctl enable --now markcloud-cadastro.service markcloud-cadastro-fila.service markcloud-cadastro-verificar.timer
   sudo docker exec caddy caddy validate --config /etc/caddy/Caddyfile
   sudo docker exec caddy caddy reload --config /etc/caddy/Caddyfile
   ~~~

4. Confira em homologação com dados de teste autorizados: código, login com a senha escolhida, alerta, bloqueio, adicionais, fatura Sandbox e reativação. No SQLite em /var/lib/markcloud-cadastro/cadastro.sqlite3, a lista operacional contém os slugs em estado = 'bloqueado' com marcado_exclusao_em preenchido. A marca é feita 15 dias depois do vencimento quando a conta continua bloqueada. Qualquer exclusão futura precisa revalidar o estado da conta no momento da ação.

O CAPTCHA é uma soma de uso único vinculada ao IP e válida por cinco minutos. A confirmação oferece cinco tentativas em 15 minutos. IPs e e-mails têm limites separados. O número de WhatsApp é usado para deduplicar sem enviar SMS. Uma falha entre o aceite SMTP e a gravação do aviso pode provocar um segundo envio.

## Verificação local

~~~sh
python -B -m unittest discover -s saas/cadastro/tests -v
python -B -m unittest discover -s saas/cobranca -v
~~~

Os testes usam dados fictícios e simulam SMTP, markctl e o Asaas. O exemplo do Caddy segue a documentação do [forward_auth](https://caddyserver.com/docs/caddyfile/directives/forward_auth) e do [proxy por socket Unix](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).
