# Instagram, Messenger e TikTok em Conversas

## Onde entra na interface

Na aba **Conversas**, o seletor de canal fica acima da busca, perto do seletor atual de número. As opções são WhatsApp, Instagram, Messenger e TikTok. Ao trocar o canal, o seletor de conta mostra apenas os números, perfis ou Páginas daquele canal. A lista identifica o canal e a conta de origem de cada conversa. O envio usa a mesma conta que recebeu a mensagem.

Em **Configurações → Canais**, o administrador vê o estado de cada conta, pode conectar outra, renovar a autorização e desvincular. O operador só vê as contas liberadas para ele e tem o botão de responder quando possui a permissão correspondente. As contas seguem funcionando de forma independente dentro da instalação.

## Conexão por instalação

Cada instalação precisa de um endereço público HTTPS e de um aplicativo de integração aprovado. Há duas opções de distribuição.

- **Instalação independente.** Quem implanta registra o domínio e o endereço de retorno nos aplicativos de desenvolvedor, fornece as credenciais ao servidor, e o administrador conecta os perfis pelo painel. As credenciais de desenvolvedor ficam no serviço, fora do Git e do navegador.
- **Conectar com um clique.** Um aplicativo oficial do produto recebe as autorizações em um domínio central. Cada instalação é cadastrada no serviço central, recebe suas próprias autorizações e só enxerga as contas daquele cadastro. Essa opção exige um serviço de autorização compartilhado e a aprovação do aplicativo do produto nos provedores.

Em ambos os casos, o usuário autoriza a conta no site oficial e retorna ao CRM. A tela distingue aplicativo ausente, autorização necessária, conta conectada, acesso expirado e erro do provedor. Conexão disponível significa que o CRM confirmou a conta e a permissão de mensagens na API.

## O que cada plataforma exige

| Canal | Conta conectada | Liberação |
| --- | --- | --- |
| Instagram | Conta profissional Business ou Creator | Login do Instagram e permissão `instagram_business_manage_messages`. Para atender contas externas ao aplicativo, validar o acesso exigido pela Meta. [Conversas do Instagram](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/conversations-api) |
| Messenger | Página do Facebook | Login da Meta, token da Página e permissão `pages_messaging`. Para receber eventos, configurar a inscrição de mensagens da Página. [Envio no Messenger](https://developers.facebook.com/docs/messenger-platform/send-messages/), [Eventos de Páginas](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-pages/) |
| TikTok | Conta comercial elegível | Business Messaging API autorizada pelo TikTok, com os requisitos de segurança e privacidade exigidos pelo programa. No fluxo padrão de resposta, a API documenta o limite de até dez mensagens em 48 horas após o recebimento. [Preparar a integração](https://business-api.tiktok.com/portal/docs/business-messaging-api-get-started/v1.3), [Resposta e requisitos](https://business-api.tiktok.com/portal/docs/send-a-message-to-a-conversation/v1.3) |

## Integração com a caixa de entrada

O identificador de conversa usa canal, conta conectada e ID externo. A inscrição de eventos fica associada à instalação e à conta. O recebimento valida a assinatura do provedor e registra cada mensagem uma vez com o identificador do evento. A sincronização busca o histórico que a API disponibilizar. Ao responder, o CRM aplica a janela de atendimento e exibe o resultado aceito pelo provedor.

Para liberar cada canal, é necessário validar autorização, recebimento, resposta, repetição de evento, revogação e renovação. O teste de isolamento usa duas contas e confirma que usuários sem permissão para uma delas ficam sem acesso às suas mensagens. O WhatsApp continua usando sua ponte e mantém seu seletor de números.

O painel já tem a área **Configurações → Canais** e o seletor de conta do WhatsApp. Este documento define o encaixe dos canais sociais. A autorização e a troca de mensagens de Instagram, Messenger e TikTok exigem os respectivos conectores e a aprovação dos aplicativos antes da ativação.
