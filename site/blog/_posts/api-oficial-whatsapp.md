---
titulo: Como conectar a API oficial do WhatsApp (Cloud API da Meta) ao Mark CRM
descricao: Passo a passo com prints para criar o app na Meta, gerar o token permanente, pegar a chave secreta e ligar o número oficial no Mark CRM.
categoria: Primeiros passos
categoria_extra: Conversas
formato: Aula passo a passo
data: 2026-12-11
imagem: api-oficial
alt: Exemplo fictício com as três etapas da API oficial: app na Meta, token permanente e conexão no Mark CRM.
capa: API oficial | do WhatsApp
relacionados: primeiro-acesso-whatsapp, custo-ia-whatsapp
---
A API oficial do WhatsApp (também chamada de **Cloud API**) é a conexão direta com a Meta, sem QR Code e sem depender do celular ligado. Ela é indicada para empresas que querem mais estabilidade, enviar modelos de mensagem aprovados e ter um número verificado. Antes de começar, tenha em mãos: um **Portfólio empresarial** (antigo Gerenciador de Negócios) com acesso de administrador, o número que será usado e um cartão para a cobrança das conversas pela Meta. Os prints abaixo usam uma conta real com nomes, números e IDs escondidos.

**Atenção:** um número ligado à API oficial deixa de funcionar no aplicativo do WhatsApp do celular. Se você quer continuar usando o app no dia a dia, use a conexão por QR Code ou separe um número só para a API.

## 1. Crie o app na Meta for Developers

Entre em **developers.facebook.com**, abra **Meus apps** e clique em **Criar app**. Dê um nome (ele aparece só para você), escolha o Portfólio empresarial da empresa e, na lista de casos de uso, marque **Conectar-se com clientes pelo WhatsApp**. Ao terminar, o caso de uso aparece na página **Casos de uso** do app.

![Casos de uso do app na Meta, com a opção Conectar-se com clientes pelo WhatsApp.](prints/01-casos-de-uso.webp)

## 2. Faça um teste com o número gratuito da Meta

Clique em **Personalizar** no caso de uso do WhatsApp. Na **Etapa 1 – Experimente**, a Meta oferece um número de teste gratuito. Clique em **Reivindicar número de teste**, cadastre o seu celular como destinatário e envie a mensagem de exemplo. Assim você confirma que o app está funcionando antes de mexer no número da empresa.

![Etapa 1 do WhatsApp na Meta, com o botão Reivindicar número de teste.](prints/02-etapa1-numero-teste.webp)

## 3. Abra a configuração de produção

Ainda no caso de uso, abra a **Etapa 2 – Produção**. Ela tem quatro tarefas: **Configurar webhooks**, **Registre seu número de telefone do WhatsApp**, **Pagamento** e **Enviar mensagem**. Vamos fazer cada uma nos próximos passos. Deixe os webhooks para o final: o Mark CRM liga o recebimento por você.

![Etapa 2 de produção com as quatro tarefas: webhooks, número, pagamento e envio.](prints/03-etapa2-producao.webp)

## 4. Adicione o número da sua empresa

Abra **Registre seu número de telefone do WhatsApp** e clique em **Adicionar número de telefone**. Informe o nome de exibição (o nome que o cliente vê, que precisa combinar com a sua empresa), a categoria e o número. A Meta envia um código por SMS ou ligação para confirmar. Depois disso, a tela mostra o **ID do número de telefone** e o **ID da conta do WhatsApp Business**. Anote os dois: eles vão para o Mark CRM.

![Tarefa Registre seu número de telefone do WhatsApp com o botão Adicionar número de telefone.](prints/06-adicionar-numero.webp)

## 5. Cadastre a forma de pagamento

Na tarefa **Pagamento**, adicione um cartão de crédito à conta do WhatsApp Business. A Meta cobra por conversa iniciada com modelos de mensagem, conforme a tabela de preços dela para o Brasil. Sem forma de pagamento, o número só consegue responder dentro da janela de 24 horas aberta pelo cliente.

## 6. Crie o usuário do sistema e gere o token permanente

O token de teste da Meta expira em poucas horas. Para o Mark CRM, use um **token permanente**. Entre em **business.facebook.com**, abra **Configurações** › **Usuários** › **Usuários do sistema** e clique em **Adicionar**. Crie um usuário com função de **Admin**. Depois, em **Atribuir ativos**, dê a ele acesso total ao app criado no passo 1 e à conta do WhatsApp.

![Tela Usuários do sistema nas configurações do negócio, com o botão Gerar token.](prints/08-usuarios-do-sistema.webp)

Com o usuário selecionado, clique em **Gerar token**, escolha o app, deixe a validade como **Nunca** e marque as permissões **whatsapp_business_management** e **whatsapp_business_messaging**. Copie o token na hora e guarde em local seguro: a Meta mostra ele uma única vez.

![Janela Gerar token, onde você escolhe o app, a validade e as permissões.](prints/09-gerar-token.webp)

## 7. Copie a chave secreta do app

Volte a **developers.facebook.com**, abra o app e vá em **Configurações do app** › **Básico**. Em **Chave Secreta do Aplicativo**, clique em **Mostrar**, confirme sua senha e copie. O Mark CRM usa essa chave para conferir que os avisos recebidos vieram mesmo da Meta. Aproveite para preencher **ícone do app** e **categoria**, que a Meta pede antes de liberar o app.

![Configurações do app, aba Básico, com a Chave Secreta do Aplicativo escondida e o botão Mostrar.](prints/07-chave-secreta-app.webp)

## 8. Conecte o número no Mark CRM

No Mark CRM, abra **Configurações** › **Canais** e, na parte da API oficial, clique em **Conectar um número da API oficial**. Preencha **Nome no painel** (por exemplo, Atendimento oficial), **ID do número de telefone**, **ID da conta WhatsApp Business**, **Token de acesso permanente** e **Chave secreta do app**. Clique em **Salvar e testar**: o painel confere os dados direto com a Meta. O token e a chave ficam guardados criptografados no servidor e não voltam para a tela.

![Formulário Conectar um número da API oficial no Mark CRM, com os cinco campos e o botão Salvar e testar.](prints/10-mark-crm-api-oficial.webp)

## 9. Ligue o recebimento de mensagens

No Mark CRM, no cartão do número que você acabou de salvar, abra **Recebimento de mensagens** e clique em **Ligar para este número**. O painel pede à Meta para entregar as mensagens desse número direto no Mark CRM, sem trocar o endereço padrão do app. Quando a Meta confirma, o cartão mostra **Endereço de recebimento configurado**. Se todos os números da conta vão ser atendidos pelo Mark CRM, use **Configurar para a conta inteira**.

![Cartão do número oficial no Mark CRM, com Recebimento de mensagens aberto e o botão Ligar para este número.](prints/12-recebimento-mark-crm.webp)

Para isso funcionar, o app precisa receber o campo **messages** na Meta. Na **Etapa 2**, abra **Configurar webhooks** e confira, na lista de campos, se **messages** está assinado. Ele é o que avisa quando chega mensagem nova ou muda o status de uma mensagem enviada.

![Lista de campos do webhook com o campo messages assinado.](prints/05-webhook-messages.webp)

## 10. Atenda pela tela Conversas

Pronto: as conversas do número oficial aparecem em **Conversas** com o selo **API oficial**. Dá para ler textos, fotos, áudios e documentos e acompanhar se cada resposta foi enviada, entregue ou lida. Pelas regras da Meta, você responde com texto livre por até **24 horas** depois da última mensagem do cliente; o painel mostra quanto tempo falta. Passado esse prazo, escolha um **modelo aprovado** e preencha os campos dele.

![Conversa pelo número oficial no Mark CRM, com o selo API oficial, mídias e o aviso do prazo de 24 horas para responder.](prints/11-conversa-oficial.webp)

## Dicas

- Nunca envie o token ou a chave secreta por WhatsApp ou e-mail. Cole direto no Mark CRM.
- Se o teste falhar, confira se o usuário do sistema tem acesso ao app **e** à conta do WhatsApp e se as duas permissões foram marcadas.
- Se o app já usa um webhook de outro sistema, não troque a URL de callback na Meta: isso desliga o outro sistema. O botão **Ligar para este número** resolve sem mexer nela.
- Agentes de IA e automações continuam usando os números conectados por QR Code. Nos números oficiais, o atendimento é feito por pessoas da equipe.
- Para atender muitos clientes com números próprios, a Meta pede verificação do negócio e acesso avançado às permissões do app. Fale com o suporte para saber o andamento.
