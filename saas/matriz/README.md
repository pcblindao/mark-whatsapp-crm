# Conta matriz do Mark CRM

Cada instalação tem uma conta matriz. Escolha o endereço da matriz no primeiro
provisionamento e use a conta existente quando migrar uma instalação. O cadastro público sempre cria contas comuns. No Docker individual, a conta
inicial já é a matriz e o catálogo começa vazio.

O item **SaaS** aparece no menu lateral quando o dono entra na conta matriz
e abre a página de gestão em `/saas`.
O catálogo reúne todas as contas do registro de operação, incluindo as criadas
pelo site e por outros canais. A lista tem busca, filtros e um resumo de contas e
receita estimada. A estimativa soma os valores mensais das contas ativas no
registro. Abra **Detalhes** para ver contato, plano, uso do disco, teste,
exclusão prevista, cobrança e histórico. As ações de criar, abrir, suspender e
reativar também ficam no menu SaaS.

No login único, **Abrir painel** envia para a entrada central da conta escolhida.
Use as credenciais autorizadas naquela conta. Para retornar à matriz, volte à
tela de entrada e entre com o login da matriz. As credenciais iniciais das contas
criadas manualmente ficam com o responsável pelo servidor, pelo fluxo do markctl.

## Verificação em duas etapas e auditoria

Em **Meu perfil**, cada pessoa pode configurar o aplicativo autenticador. No
portal da Gestão, a mesma opção fica disponível para quem entra com um usuário
individual. Após ativar, guarde os códigos de recuperação exibidos uma vez e
entre de novo. Ativar ou desativar a proteção encerra as sessões anteriores.
Só depois de configurar o aplicativo, o dono da matriz pode ligar a exigência
em **SaaS › Auditoria › Verificação em duas etapas**. Essa opção começa desligada.

No SaaS, a confirmação vale por 10 minutos na sessão atual. Use o código do
aplicativo ou, se a verificação estiver desligada, a senha. O código do aplicativo
já usado na entrada ou em outra etapa precisa passar para o próximo antes de
ser aceito. A aba **Auditoria** mostra as 100 últimas operações, com operador,
conta, data, ação e resultado. A exportação só roda com a conta suspensa e o
arquivo fica no servidor para retirada pelo responsável autorizado.

O painel guarda estado e auditoria no volume persistente em
`seguranca-mfa.db`. Por padrão, cria `seguranca-mfa.key` com acesso restrito.
Para guardar a chave separada do volume, monte um arquivo com uma chave
Fernet legível para o usuário do painel e configure `MARK_MFA_KEY_FILE` desde a
primeira ativação. A recuperação precisa do banco e da chave correspondente.
Mantenha cópias protegidas dos dois.

Publique a imagem do painel com as dependências atualizadas, a entrada central
(`saas/entrada/servico.py`, `site/entrar/index.html` e `site/assets/entrada.js`)
e o serviço de operações da matriz em conjunto. Valide o cadastro do fator,
a entrada central, a recuperação e uma operação simulada antes de ligar a
exigência na matriz.

## Chamados de suporte

No menu **Mais** do painel, clientes e equipe abrem um chamado com assunto,
descrição e, se quiserem, um print. O menu fica fora da área da conversa para
não cobrir a seta de fim, o microfone ou a lista. Antes de anexar, o painel avisa
que o print pode mostrar conversas e deixa conferir ou remover a imagem.

  Os chamados e prints são guardados na matriz. Na aba **Suporte** da página `/saas`, o dono
configura o WhatsApp que receberá os avisos e consulta o texto, os dados técnicos
e o print. Informe o número com código do país. Para que o envio automático seja
aceito, o número precisa estar disponível para a conta WhatsApp da matriz, de
acordo com a validação de destinatários do painel. Chamados não são descartados
se o WhatsApp estiver indisponível; a aba mostra quando o aviso está pendente.

O encaminhamento central pede uma sessão ativa na entrada única e envia o chamado
diretamente ao contêiner da matriz. O instalador da matriz publica essa rota no
Caddy. Cada conta pode abrir até três chamados por minuto; cada print tem limite
de 2 MB e o pedido completo, de 3 MB. Os testes automatizados usam um notificador
simulado e nunca enviam mensagens reais.

## Ligar na instalação

Depois de construir e registrar a primeira imagem Mark CRM, prepare a matriz
antes de abrir o cadastro ao público.

```bash
# Nova instalação. Use o e-mail de login do responsável.
sudo bash saas/matriz/instalar.sh --criar admin@example.invalid

# Instalação existente. Use o slug da conta matriz já provisionada.
sudo bash saas/matriz/instalar.sh matriz
```

O instalador identifica a matriz em /etc/markcloud/markcrm-matriz.conf, publica
o catálogo em /srv/markcloud/markcrm/matriz/catalogo e configura o volume
somente para leitura. O serviço de operações usa um socket Unix privado nesse
volume, disponível somente na matriz. O Caddy encaminha a rota do painel
/api/saas/clientes com a sessão normal. A aplicação verifica o dono e a origem da
requisição. O socket interno fica fora das rotas públicas.

A configuração pertence à instalação. Uma nova execução com o mesmo slug
atualiza os arquivos sem reiniciar o painel. Se o serviço de operações já
estiver ativo, reinicie-o quando a matriz não tiver operações em andamento. Para uma conta já criada, recrie
somente a matriz com a imagem atualizada. O login único é o padrão. Em uma
instalação antiga com subdomínios, a opção entrada_unica pode ser false no
arquivo da matriz até migrar a entrada central.

Confira o menu com o login de dono e confira que ele não aparece para uma conta
comum nem para um gestor da equipe.

No instalador, encaixe essas etapas depois que a imagem e a primeira conta
estiverem disponíveis. Reuse o arquivo de configuração existente nas
atualizações. O serviço lê o registro com o mesmo bloqueio usado pelo markctl
e publica nome, código, plano, estado, exclusão prevista e valor mensal. A ficha
com dados pessoais é consultada pelo socket sob demanda. O uso de disco mede o
volume de dados da conta, e o histórico usa as datas do cadastro e as operações
registradas pelo markctl. Contato e WhatsApp aparecem quando constam no cadastro.
O WhatsApp informado antes desta versão existia apenas em formato irreversível.
A lista se atualiza imediatamente
após uma operação da matriz ou uma gravação no registro da instalação. O timer
atualiza estados que mudam fora do registro, como vencimentos e cancelamentos,
em até 30 segundos. O
serviço usa os mesmos comandos de criação e operação do markctl. Para reativar
uma conta que ainda está em teste, ele consulta a vigência no cadastro. O
bloqueio por teste vencido é resolvido pela cobrança.

O link central usa `/entrar/?conta=<slug>`. A entrada valida as credenciais
somente na conta escolhida quando o link informa esse código. A aba **Servidor**
da página SaaS usa as métricas locais disponíveis no catálogo.

## Cobrança e manutenção

Em instalações com cobrança, habilite as rotas privadas de gestão da cobrança
com `COBRANCA_GESTAO_TOKEN` no arquivo `/etc/markcloud/cobranca.conf`. O serviço
da matriz lê esse arquivo no host e usa o mesmo token pelo loopback. A próxima
fatura e os vencimentos vêm da consulta sob demanda da cobrança. A base SQLite
local serve de alternativa de leitura quando a rota de gestão ainda não está
habilitada. Se a instalação usar nomes de arquivo fora do padrão, preencha
`banco_cobranca` no JSON da matriz com o caminho absoluto da base selecionada.

No fim de cada linha de Clientes, o botão de ações permite editar a empresa e o e-mail de contato no registro administrativo. O login do painel é gerenciado separadamente. Contas manuais sem cobrança podem ter um vencimento informado pela matriz. Contas de teste ou com assinatura mostram o prazo do cadastro ou da cobrança. A opção **Alterar plano e limites** mantém o fluxo de confirmação da assinatura descrito abaixo.

**Pausar** e **Bloquear** suspendem o contêiner do cliente e preservam os dados. O motivo administrativo fica em `suspensao-matriz`. O bloqueio mostra um aviso de regularização na rota do cliente. Na entrada única, uma sessão existente recebe o aviso após a atualização do índice. A opção **Reativar** verifica o teste e a cobrança antes de restabelecer o acesso. O serviço da matriz registra horário UTC, dono, matriz, cliente, ação e resultado no journal da unidade de operações.

A exclusão administrativa está disponível para contas manuais suspensas sem
cadastro comercial ou assinatura. Exige digitar o código da conta e exige sucesso do backup diário antes de preservar também a
exportação final do markctl. As contas de teste mantêm o encerramento do verificador.
A exclusão de uma conta com assinatura exige primeiro suspender a conta e
solicitar o cancelamento pelo detalhe. Repita a confirmação quando a cobrança
indicar o próximo horário. O markctl só exclui após a autorização da cobrança
fora da simulação.

O menu disponibiliza alterações de planos quando o comando idempotente
`markctl alterar-plano <slug> --plano essencial --numeros N --armazenamento-extra N`
aparece na ajuda do markctl. Configure `alterar_plano: false` para desabilitar
essa ação. O comando preserva os dados e o estado de suspensão. Para contas
faturadas, a matriz altera primeiro a assinatura e só aplica os limites no CRM
após receber a confirmação do provedor. Se a aplicação local falhar, repita o
mesmo conjunto de adicionais.
## Métricas do servidor

O timer `markcloud-markcrm-metricas.timer` coleta os dados a cada cinco minutos. O arquivo privado `servidor.json` fica ao lado do catálogo e é montado somente na matriz. Ele inclui CPU, carga, memória, swap, disco, rede, uso por cliente e horário das cópias locais e externas. Horários usam Unix em segundos e medidas de tamanho usam bytes. O histórico contém pontos a cada 15 minutos nas últimas 24 horas e a cada hora nos últimos sete dias.

A capacidade exibida respeita o limite de clientes da configuração. A estimativa usa 1 GiB de RAM por novo cliente e reserva 768 MiB livres para o sistema. Ela indica zero vagas quando o disco ou a CPU atinge 85%. O cálculo nunca eleva o limite configurado.

## Ponte OAuth no domínio oficial

1. Confirme no painel de cada provedor ativo que `https://crm.markcloud.com.br/marketing/oauth/retorno` está autorizado. Mantenha o endereço anterior autorizado durante a transição. Um login iniciado imediatamente antes da troca pode precisar ser aberto de novo.
2. Guarde em diretório privado do host a imagem em uso, a configuração do Caddy e o arquivo `migracao-runtime/ambiente.json` da matriz, que contém segredos. Instale a imagem com o retorno para `/app/`. Prepare `../edge/ponte-oauth.caddy.template` com o upstream fixo do painel principal da matriz e o `Host` aceito por ele. Instale como `markcrm-http/ponte-oauth.caddy` fora do repositório. Confira a ordem antes de `zz-entrada.caddy` na configuração adaptada, valide e recarregue o Caddy.
3. No arquivo de ambiente da migração, configure `MARK_PONTE_OAUTH_URL=https://crm.markcloud.com.br` em `painel` e em `painel-conta2`. Mantenha `MARK_PONTE_OAUTH=1` no painel principal, que atende a ponte. Reinicie somente esses dois processos se a imagem já estiver em uso.
4. Confira o valor nos dois processos, a saúde dos painéis, `GET /ponte/oauth/status` com HTTP 200 e o retorno com um estado fictício `ponte.*` recusado com HTTP 400. `/app/` sem sessão deve redirecionar para `/entrar/`. Retornos que pertencem a uma conta seguem o roteamento da sessão. A rota legada continua disponível durante a transição.
5. Para voltar, restaure a imagem e as configurações guardadas, recarregue o Caddy, reinicie os painéis afetados e confira a ponte no endereço anterior.

## Planos comerciais

O dono da matriz abre **SaaS → Planos** para precificar as funções e os adicionais
por número de WhatsApp ou GiB. O catálogo inicial em `painel/saas_catalogo.json`
acompanha o painel. Os preços começam em zero. Preços, planos e vínculos ficam
no arquivo SQLite `saas-planos.db` do volume privado `BRIDGE_STORE` da matriz.
Inclua esse banco nas cópias dos dados da matriz.

Crie um plano, marque seus módulos e informe um preço fixo mensal ou deixe o
campo vazio para somar as funções. Em **Clientes**, abra a empresa e use
**Escolher plano** para registrar o plano e as quantidades adicionais. A
mensalidade soma a base e os adicionais. Mudanças de preço valem imediatamente
para a estimativa dos clientes vinculados. A receita do topo considera as contas
ativas e usa o valor do registro operacional enquanto a conta estiver sem plano
comercial. O registro de cobrança e o provisionamento seguem seus fluxos próprios.

### Limites de usuários, WhatsApp e armazenamento

Ao salvar, o painel pede ao serviço de operações pelo socket privado que distribua os limites. No host, `quotas.py` lê a revisão já gravada no SQLite e confere o slug e a data de criação no registro de clientes. Ele troca atomicamente o arquivo `tenants/<slug>/data/quota-plano.json`, disponível no painel como `/data/quota-plano.json`. O arquivo contém os limites da conta e, quando confirmada na ficha, a política de retenção de mídia recebida.

O painel conta o dono, as pessoas ativas e os logins próprios da Gestão. Os perfis internos que a Gestão cria para pessoas de Acessos contam uma única vez. Para WhatsApp, o limite soma números incluídos e adicionais registrados para o cliente. Cada cadastro oficial e cada ponte QR vinculada ocupam uma vaga, inclusive quando o aparelho está desconectado. Um pareamento em andamento reserva a vaga até terminar ou ser cancelado.

Um limite menor preserva quem já tem acesso e permite reconectar um aparelho vinculado. Uma quantidade em branco no plano antigo deixa aquele recurso livre. Desvincular o plano comercial remove seus limites de usuários e WhatsApp. A cota de disco volta à base operacional do cliente. A matriz fica fora da distribuição.

Para disponibilizar a versão, o host precisa do serviço de operações atualizado, do script `quotas.py` e das unidades `markcloud-markcrm-quotas.service` e `.timer` previstas em `instalar.sh`. Os painéis dos clientes precisam conter a validação desta versão. Se a entrega imediata falhar, o painel avisa que salvou e o timer tenta novamente a cada 30 segundos. O timer também distribui planos que já existiam quando a versão foi instalada. Nenhuma troca de plano exige reinício.

O bloqueio por módulo ou função continua reservado a uma etapa futura.
