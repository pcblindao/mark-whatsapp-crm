# Cadastro e teste de 24 horas do Mark CRM

O site confirma o e-mail e a fila cria a conta no plano Grátis. Ao concluir, a API retorna `estado: "gratis"` e o link de entrada. A conta tem 1 usuário, 500 contatos, 500.000.000 bytes de armazenamento, 1 agenda e 1 número de WhatsApp. Inclui CRM e IA com a conta do cliente e não expira nem passa pelo checkout. O limite de capacidade do host continua valendo.

Pedidos do cadastro feitos antes da atualização seguem o fluxo de 24 horas abaixo. Os contratos Essencial existentes continuam com as condições de antes. Publique o cadastro junto com o site que reconhece `gratis` e com a matriz de limites que mantém a franquia após sincronizar, conta contatos e agendas e aplica os módulos contratados.

## Ganchos para juntar

### Infraestrutura e painel

1. Instale `saas/planos.json` pelo fluxo existente. O `markctl novo` grava a franquia inicial do plano `gratis` em `/data/quota-plano.json` antes de subir o painel. O registro usa `plano=gratis` e `mensal=0.00`. Para pedidos antigos, `teste` mantém os recursos originais do Essencial, incluindo 1 WhatsApp, 5 GiB, 1 GB de memória e 0,5 CPU.

2. Use `markctl novo <slug> --plano gratis --cadastro-stdin` para os novos cadastros. `--plano teste` segue aceito para pedidos anteriores. A fila entrega uma linha JSON em stdin com `pedido` (64 hex), `email`, `empresa`, `nome` e `senha_hash`. Preserve a forma de criação manual. Valide os campos, trate os valores como dados ao gerar Compose e o arquivo de ambiente e configure o acesso inicial usando o hash em formato PBKDF2 do painel. A rotina atual em painel/server.py usa MARK_ADMIN_SENHA_INICIAL, então o painel precisa aceitar o hash no bootstrap. Grave-o diretamente no armazenamento de credenciais do painel ou use uma entrada de bootstrap protegida, removida após uso. A senha em texto nunca chega ao markctl. A fila apaga o hash do SQLite após a criação.

   Vincule o slug a `pedido` antes de provisionar. Em caso de repetição, conclua ou confirme a mesma criação sem sobrescrever credenciais. Recuse slugs pertencentes a outro pedido ou a um cadastro manual. O comando só deve retornar sucesso com os recursos de teste aplicados e o painel pronto. Durante a inicialização, confira o login pela rede interna do contêiner.

3. No site ativo de cada conta em teste, coloque o `forward_auth` de cadastro.caddy.example antes de rotear para o painel. Use o slug validado e fixo em X-Cadastro-Conta. Novas conexões são negadas a partir de trial_expira_em. O timer para o contêiner no próximo ciclo de cinco minutos em condições normais. A configuração de teste limita cada WebSocket a cinco minutos para forçar nova checagem na reconexão, inclusive durante uma falha da cobrança. O acesso fica fechado se a API ficar indisponível. Contas manuais mantêm o roteamento normal.

4. Suporte `markctl suspender <slug> --motivo teste-expirado`. Use o fluxo existente de suspensão e, para esse motivo, reescreva a resposta para /teste-expirado.html. Instale o arquivo novo em /srv/markcloud/edge/errors/. Use Cache-Control no-store e retorne sucesso somente após parar o contêiner e aplicar a configuração do Caddy. A chamada repetida deve concluir a mesma suspensão.

5. Suporte `markctl preparar-assinatura <slug> --plano essencial --numeros N --armazenamento-extra N`. A cobrança atual confere `plano`, `numeros` e `armaz_extra_10gb` em registro.tsv antes de criar a fatura. Prepare esses três valores e a mensalidade no registro e guarde os dados desejados em um registro privado da conta. Preserve a coluna `estado` do registro, o plano efetivo do contêiner, a quota e o prazo em SQLite. Aceite a repetição com os mesmos parâmetros. Durante o teste, trate tenant.env e os limites instalados como fonte do plano efetivo.

6. O arquivo markctl-cobranca adapta a chamada existente do reconciliador Asaas. Suporte `markctl reativar <slug> --origem cobranca` no markctl. Quando houver plano preparado, aplique os recursos pagos, preserve os dados, publique o painel e grave atomicamente em `tenants/<slug>/assinatura-ativa` uma linha com plano, número total de WhatsApps e blocos extras, separados por tabulação, por exemplo `essencial<TAB>3<TAB>2`. Grave a confirmação só depois de o painel estar pronto e de os limites entrarem em vigor. A reativação paga pode remover o forward_auth ao final do comando para devolver o acesso imediatamente. Renovações e contas sem plano preparado usam a reativação existente. Reative manualmente sem consumir o plano preparado, reservando a promoção para o reconciliador autorizado. Serialize outras operações automáticas ou manuais no mesmo lock da cobrança quando alterarem o estado ou o registro. O markctl chamado pelo reconciliador e pelo cadastro já roda sob essa trava.

7. Suporte `markctl excluir <slug> --confirmar <slug> --definitivo --pedido <id>` para testes encerrados. O modo manual atual gera uma exportação final. No modo definitivo, confira que a conta está suspensa, que pertence ao pedido informado e que a exclusão é autorizada para aquele teste. Remova os dados, a rota e o registro do cliente sem gerar exportação. Inclua no mesmo processo as exportações isoladas identificadas como pertencentes a esse pedido. Confirme com a infraestrutura como a política de snapshots compartilhados e backups externos trata esses dados. O comando deve poder ser repetido para o mesmo pedido após falhas parciais, preservando contas de outro pedido ou contas pagas. Registre a conclusão com o identificador do pedido e retorne sucesso só depois de completar a exclusão. Esse comando roda sob a trava compartilhada com a cobrança.

   O `markctl` exige que o pedido já esteja em `encerrando` na base do cadastro e consulta novamente a cobrança antes de remover os dados, inclusive após uma falha parcial. Se não houver confirmação atual ou se qualquer serviço estiver indisponível, a exclusão é adiada.

### Cobrança Asaas

- Configure a origem privada em CADASTRO_COBRANCA_URL, por exemplo `http://127.0.0.1:8787` se esse for o bind do processo. Use o mesmo COBRANCA_CHECKOUT_TOKEN em /etc/markcloud/cadastro.conf e /etc/markcloud/cobranca.conf. Mantenha /interno/checkout e /interno/status acessíveis apenas no host ou na rede privada configurada para a cobrança. O navegador recebe só a URL da fatura.
- O checkout confirma a conta pela sessão do cadastro ou por um link enviado ao e-mail comprovado. Solicita nome e CPF ou CNPJ do pagador, adicionais e aceite do valor. O backend converte WhatsApps adicionais em total, prepara o registro via fila e chama `POST /interno/checkout` com `plano=essencial`, `teste=true` e o pagador. Os dados do pagador não ficam na base do cadastro. O Asaas guarda a assinatura e a referência de pagamento. O primeiro pedido preserva os adicionais para novas tentativas. Para alterar um pedido já criado, siga o fluxo da cobrança.
- Configure COBRANCA_MARKCTL=/usr/local/bin/markctl-cobranca na cobrança. No sudoers, conceda ao usuário markcloud-cobranca as duas ações no wrapper conforme o exemplo abaixo. Use o arquivo de trava da cobrança em CADASTRO_TRAVA_COBRANCA. Faça a criação inicial do lock com o usuário da cobrança se ele ainda não existir. A permissão do diretório de dados da cobrança continua restrita.
- Antes de suspender uma conta com checkout preparado, o verificador toma a mesma trava e consulta `POST /interno/status`. Se a cobrança estiver indisponível, o verificador repete no próximo ciclo e o Caddy continua negando novos acessos após o vencimento. Quando a cobrança confirma o pagamento e assinatura-ativa corresponde ao pedido, o verificador cancela a exclusão em SQLite. Em Sandbox, a cobrança simula o markctl e não gera a confirmação do contêiner.
- Implemente a consulta final em `POST /interno/status` com `{"slug":"loja-ficticia","verificar_exclusao":true}`. Ela usa o mesmo esquema de autenticação. Para liberar a exclusão, confira a situação atual com o provedor, inclusive se a última conciliação ainda estiver pendente. Confirme que não há pagamento confirmado ou em processamento e encerre as faturas e cobranças do teste ainda abertas. Bloqueie novos checkouts para esse slug antes de devolver `{"teste_convertido":false,"exclusao_autorizada":true}`. Coordene com checkout e conciliação para que uma fatura não possa ser emitida ou paga depois dessa autorização. A operação precisa funcionar também para testes sem pedido e ser repetível se o markctl falhar.
- A consulta final é executada sob a trava compartilhada. Evite readquirir a mesma trava nessa rota; a conciliação continua usando-a e o checkout deve respeitar o encerramento confirmado pela rota. Em caso de pagamento, fatura incerta ou indisponibilidade, retorne um estado que impeça a exclusão. O status antigo contém apenas teste_convertido. O verificador aguarda o contrato novo em vez de apagar dados com base nesse status antigo.
- A assinatura fica indisponível na página de planos enquanto CADASTRO_COBRANCA_URL estiver vazia. A configuração da fatura e do webhook está no [manual da cobrança](../cobranca/README.md).

### Site e documentos

- Aponte o botão de cadastro do site principal para `/cadastro/`. Publique `site/cadastro/`, `site/planos/` e os arquivos `cadastro*` em `site/assets/` que reconhecem a conta Grátis.
- Publique os Termos 2.0 e a Política de Privacidade 1.0 em `site/legal/`. Mantenha as versões em `cadastro.conf` alinhadas com os arquivos publicados.
- O formulário gera o identificador interno pelo nome da empresa e acrescenta um número quando necessário. A entrada é sempre em `/entrar/` na origem configurada. Publique o cadastro e seus arquivos estáticos junto com a API e a entrada central.

## Como ligar no host após integrar os ganchos

### Simulação local na MarkCloud

Execute `sudo bash saas/host/bootstrap-vps.sh` se a montagem do socket ainda não estiver no Caddy. Depois execute `sudo bash saas/host/instalar-cadastro-simulacao.sh`. O roteiro instala as páginas e os serviços no domínio oficial, mantendo o blog e o domínio de reserva. A simulação usa cobrança em `127.0.0.1` e mantém mensagens fictícias em `/var/lib/markcloud-cadastro/correio/`. O formulário público informa que o cadastro abre em breve. Para testes autorizados, use o cabeçalho `X-MarkCloud-Homologacao` com a chave lida no arquivo privado do servidor e um endereço terminado em `.invalid`. `CADASTRO_MAX_TESTES` limita testes simultâneos, incluindo os que ainda estão sendo criados.

Para registrar uma quitação fictícia, um operador usa a rota privada `POST /interno/confirmar-simulacao` com o token local do webhook e o slug da assinatura simulada. No host, execute `markctl reativar <slug> --origem cobranca` e rode o serviço `markcloud-cadastro-verificar.service` para sincronizar o cadastro. A simulação permite provar a exclusão sem Asaas externo, revalidando o estado da assinatura na base local.

Quando o SMTP estiver aprovado e configurado, mantenha `/etc/markcloud/smtp.conf` como `0600` e entregue a configuração à API com um ajuste da unidade systemd `LoadCredential=smtp.conf:/etc/markcloud/smtp.conf`. Reinicie a API após alterar essa credencial. Com `CADASTRO_SIMULACAO=0`, o formulário abre automaticamente quando a configuração SMTP está legível, completa e usa `no-reply@markcloud.com.br`. Confirme a entrega na homologação antes de abrir cadastro público. O modo explícito `CADASTRO_SIMULACAO=1` continua reservado à operação com cobrança e correio fictícios. A cobrança real exige configuração e validação próprias. A exclusão de um teste em cobrança real permanece bloqueada até existir confirmação segura do provedor.

### Abertura do cadastro gratuito

Na VPS, rode `sudo bash saas/host/abrir-cadastro-manual.sh --verificar` para conferir a configuração sem abrir o cadastro. Depois do teste ponta a ponta e da autorização de publicação, use o mesmo comando com `--abrir`. A ativação requer uma vaga no host e Termos e Política de Privacidade publicados. Ela guarda a configuração anterior e habilita o e-mail de confirmação com Termos 2.0 e Política de Privacidade 1.0. O checkout legado é preservado quando já estava configurado em produção.

A equipe pode testar a criação no plano Grátis e a entrada sem assinatura antes de abrir o cadastro. A exclusão automática de testes legados continua exigindo confirmação da cobrança.

### Teste de ponta a ponta antes da abertura

Com os textos legais publicados e a equipe de testes pronta, execute `sudo bash saas/host/abrir-cadastro-manual.sh --abrir-teste` numa sessão interativa na VPS. Informe apenas uma caixa real de teste autorizada e acessível à equipe. O comando guarda a configuração anterior e grava o convite em um arquivo privado de leitura exclusiva do administrador. Entregue o convite fora de chats e registros. A janela permite cadastro real com checkout desligado e expira após uma hora, contada no servidor. O envio de e-mail fica limitado à caixa indicada, inclusive na fila e no verificador.

Abra o convite em um navegador de teste sem sessão do CRM. Preencha os dados fictícios e use a caixa autorizada para confirmar, por código ou pelo link aberto no mesmo perfil do navegador. Confira se o painel da conta de teste abre e se o formulário segue fechado em outro perfil sem convite. O comando de verificação na abertura exercita o acesso privado e a recusa pública sem enviar e-mail.

Execute `sudo bash saas/host/abrir-cadastro-manual.sh --fechar-teste` ao terminar ou em caso de falha. O comando fecha o convite, restaura a simulação e reinicia apenas a API e a fila de cadastro. O fechamento não altera a conta criada. Registre o slug, faça backup e encerre essa conta com a autorização específica para liberar a vaga.

### Configuração para operação real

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

4. Confira em homologação com dados de teste autorizados: código, login com a senha escolhida, recursos do Essencial, bloqueio, avisos, pagamento, reativação e encerramento de um teste separado. CADASTRO_EXCLUSAO_DIAS define o prazo dos novos bloqueios. O verificador envia um e-mail no bloqueio e outro um dia antes da exclusão. Se o aviso final atrasar, a conta fica bloqueada por pelo menos mais 24 horas a partir do envio. Contas bloqueadas em versões anteriores usam a data de suspensão já registrada e também recebem o aviso final antes da exclusão.

   Após excluir o painel, o verificador apaga o cadastro pessoal do SQLite. Os três identificadores protegidos por chave permanecem por 12 meses para evitar repetição abusiva. A rotação das cópias e snapshots de contas encerradas é limitada a 30 dias.
5. Opcional: pixel da Meta na página e aviso da conversão ao CRM. As duas variáveis ficam fora do `cadastro.conf`, num arquivo lido só pela API. Depois de criar ou alterar, reinicie apenas a API.

   ~~~sh
   sudo install -o root -g markcloud-cadastro -m 0640 /dev/null /etc/markcloud/cadastro.env
   # CADASTRO_META_PIXEL_ID=123456789012345      só números; vazio = nada da Meta na página
   # CADASTRO_META_WEBHOOK_URL=https://crm.markcloud.com.br/gancho/<código>   automação com gatilho Webhook
   sudo systemctl restart markcloud-cadastro.service
   ~~~

   Sem o arquivo, ou com os valores vazios, a página não carrega nenhum script, cookie ou pedido da Meta, `GET /api/cadastro/config` não traz `meta_pixel_id` e nenhum aviso é enviado. O Caddy do cadastro não muda.

   **Origem da chegada.** Na abertura da página, `cadastro.js` guarda na sessão da aba o `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term` e o `fbclid` do endereço (vale o último endereço com marcações; uma volta ao formulário sem marcações mantém o anterior). No envio do formulário eles vão junto com os cookies `_fbc` e `_fbp`, se existirem no navegador, e com a `url` da página sem a consulta. Tudo isso ocupa no máximo 2 KB, dentro do limite de 4 KB da API. A API guarda a origem na coluna `origem` do cadastro e gera o `event_id` na hora (`meta_event_id`), reutilizado em todas as respostas e no aviso.

   **Pixel no navegador.** Só com `CADASTRO_META_PIXEL_ID` o script carrega `https://connect.facebook.net/en_US/fbevents.js`, inicia o pixel e marca a visita. Quando o e-mail é confirmado, pelo código ou pelo link, a resposta de `confirmar`, `confirmar-link` e `status` traz o `event_id`; a página marca `CompleteRegistration` com esse `eventID` uma única vez por evento. Pelo link do e-mail a página busca a configuração em paralelo, só para o pixel. O HTML estático não tem nada da Meta.

   **Aviso ao CRM.** Com `CADASTRO_META_WEBHOOK_URL`, a confirmação do e-mail dispara, depois de gravar, um POST em segundo plano (três tentativas, sem seguir redirecionamento) com `Idempotency-Key: <event_id>` e o JSON de `docs/meta-integracao.md`: `nome`, `telefone`, `email`, `origem` ("Cadastro no site"), `event_id`, os UTMs, `fbclid` e `url`; com o pixel configurado, também `meta_evento` "CompleteRegistration", `fbc`, `fbp`, `ip` (o IP da pessoa, do `X-Cadastro-IP` que o Caddy envia) e `user_agent`. Sem o pixel, `fbc`, `fbp`, `ip` e `user_agent` não saem. Uma falha do webhook nunca afeta o cadastro; o log registra só o tipo do erro, sem dados pessoais.

   **CSP.** Hoje o site `crm.markcloud.com.br` não envia Content-Security-Policy, então nada muda ao ligar o pixel. Se o site passar a enviar uma, a página do cadastro precisa de `script-src https://connect.facebook.net`, `connect-src https://www.facebook.com`, `img-src https://www.facebook.com` e `frame-src https://www.facebook.com` além do que já libera.

O painel usa o login único de `crm.markcloud.com.br/entrar/`. Depois de validar o e-mail por código ou link, a página mostra a preparação e aguarda até 100 segundos nesta tentativa. Quando o painel estiver pronto, `POST /api/cadastro/entrar` valida a prova do e-mail e pede uma sessão assinada a `POST /interno/entrada-cadastro` pelo socket do roteador. A concessão de uso único vincula a conta ao pedido, e o navegador recebe o cookie do login único antes de abrir `/app/`. Se a preparação passar do prazo da tela, o cadastro envia o link da entrada central em texto e HTML, e a pessoa pode conferir novamente. A fila também envia o link nas boas-vindas quando a conta estiver pronta, inclusive se o navegador for fechado. A senha do cadastro chega ao painel como hash e a concessão inicial tem 15 minutos de validade.

Para um cliente já no Essencial, a operação administrativa da matriz ou a cobrança após confirmar o pagamento pode chamar `markctl alterar-plano <slug> --plano essencial --numeros N --armazenamento-extra N`. Os números incluem o WhatsApp do plano. O armazenamento extra usa blocos de 10 GB. O comando atualiza o registro, a configuração e os limites de CPU e RAM sem recriar o contêiner. A suspensão é preservada. O primeiro pagamento de uma conta em teste continua passando por `preparar-assinatura` e `reativar --origem cobranca`.

O formulário bloqueia preenchimento do campo isca e limita tentativas por IP e envios por e-mail. O e-mail de confirmação inclui um código de seis dígitos com cinco tentativas e um link com chave de alta entropia. A confirmação vence em 15 minutos. Após confirmação, a prova para acompanhar a preparação e abrir o painel por esse link dura mais 15 minutos. O link usa um fragmento que a página remove antes de confirmar por POST. O reenvio espera 60 segundos e trocar e-mail ou reenviar substitui o código e o link anteriores. IPs, e-mails e cadastros têm limites separados. Cadastros sem confirmação são liberados após 24 horas. O WhatsApp é normalizado em E.164 usando os dados de países do libphonenumber publicados em `dados_telefone.py`, também usados para as máscaras da página. O número serve à deduplicação e à ficha privada da conta na matriz. Ao encerrar a conta, permanece apenas o identificador protegido previsto na retenção.

A fila envia boas-vindas depois de o painel estar pronto, com o prazo de 24 horas, o login central e o WhatsApp do suporte. Erros transitórios de SMTP reenfileiram o envio sem criar o painel outra vez. Os avisos de bloqueio e de exclusão saem pelo verificador com o link da assinatura. Esses e-mails são enviados em texto e HTML. Uma falha entre o aceite SMTP e a gravação do aviso pode provocar um segundo envio.

O provisionamento usa `markctl novo` para criar a instalação isolada e gravar a conta no registro acompanhado pela matriz. O serviço `markcloud-markcrm-matriz.path` atualiza o catálogo sempre que o registro muda. O timer mantém o catálogo em sincronia com o cadastro e com os estados de cobrança.

A política de senha vale na criação e na troca de credenciais. O painel instalado separadamente recebe sua cópia do mesmo módulo `politica_senha.py`. Os testes verificam que as cópias são idênticas. O código de confirmação tem limite de cinco tentativas por cadastro dentro de 15 minutos, inclusive entre reenvios.

## Verificação local

~~~sh
python -B -m unittest discover -s saas/cadastro/tests -t saas/cadastro -v
python -B -m unittest discover -s saas/cobranca -v
~~~

Os testes usam dados fictícios e simulam SMTP, markctl e o Asaas. O exemplo do Caddy segue a documentação do [forward_auth](https://caddyserver.com/docs/caddyfile/directives/forward_auth) e do [proxy por socket Unix](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).
