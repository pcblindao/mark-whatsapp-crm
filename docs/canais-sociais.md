# Instagram, Messenger e TikTok em Conversas

## Onde entra na interface

Na aba **Conversas**, clique em **Instagram, Messenger e TikTok** abaixo do seletor de números. A caixa de entrada social permite alternar o canal e a conta autorizada. O envio usa a mesma conta selecionada para abrir a conversa. A consulta é atualizada enquanto a tela está em uso.

Em **Configurações → Canais → Instagram, Messenger e TikTok**, o administrador pode autorizar e desvincular contas. Os tokens ficam criptografados no servidor. Cada login do painel acessa as contas que vinculou. A distribuição de uma conta social à equipe por permissões individuais requer uma etapa adicional.

## Conexão por instalação

Cada instalação precisa de um endereço público HTTPS e de um aplicativo de integração aprovado. Há duas opções de distribuição.

- **Instalação independente.** Quem implanta registra o domínio e o endereço de retorno nos aplicativos de desenvolvedor, fornece as credenciais ao servidor, e o administrador conecta os perfis pelo painel. As credenciais de desenvolvedor ficam no serviço, fora do Git e do navegador.
- **Conectar com um clique.** Um aplicativo oficial do produto recebe as autorizações em um domínio central. Cada instalação é cadastrada no serviço central, recebe suas próprias autorizações e só enxerga as contas daquele cadastro. Essa opção exige um serviço de autorização compartilhado e a aprovação do aplicativo do produto nos provedores.

Em ambos os casos, o usuário autoriza a conta no site oficial e retorna ao CRM. A tela distingue aplicativo ausente, autorização necessária, conta conectada, acesso expirado e erro do provedor. Conexão disponível significa que o CRM confirmou a conta e a permissão de mensagens na API.

### Configuração disponível nesta versão

Defina `MARK_SOCIAL_PUBLIC_URL` com a origem pública HTTPS da instalação e cadastre nela o endereço de retorno `<origem>/social/retorno`. Configure `MARK_INSTAGRAM_APP_ID` e `MARK_INSTAGRAM_APP_SECRET` para Instagram. Para Messenger, use `MARK_MESSENGER_APP_ID`, `MARK_MESSENGER_APP_SECRET` e, em aplicativos com Facebook Login for Business, `MARK_MESSENGER_CONFIG_ID`. Para TikTok, defina `MARK_TIKTOK_APP_ID`, `MARK_TIKTOK_APP_SECRET` e `MARK_TIKTOK_AUTHORIZE_URL`, o endereço de autorização do titular gerado no portal empresarial. O Compose passa essas opções a partir do arquivo `.env`.

## O que cada plataforma exige

| Canal | Conta conectada | Liberação |
| --- | --- | --- |
| Instagram | Conta profissional Business ou Creator | Login do Instagram e permissão `instagram_business_manage_messages`. Para atender contas externas ao aplicativo, validar o acesso exigido pela Meta. [Conversas do Instagram](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/conversations-api) |
| Messenger | Página do Facebook | Login da Meta, token da Página e permissão `pages_messaging`. Para receber eventos, configurar a inscrição de mensagens da Página. [Envio no Messenger](https://developers.facebook.com/docs/messenger-platform/send-messages/), [Eventos de Páginas](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-pages/) |
| TikTok | Conta comercial elegível | Business Messaging API autorizada pelo TikTok, com os requisitos de segurança e privacidade exigidos pelo programa. No fluxo padrão de resposta, a API documenta o limite de até dez mensagens em 48 horas após o recebimento. [Preparar a integração](https://business-api.tiktok.com/portal/docs/business-messaging-api-get-started/v1.3), [Resposta e requisitos](https://business-api.tiktok.com/portal/docs/send-a-message-to-a-conversation/v1.3) |

## Integração com a caixa de entrada

O identificador de conversa usa canal, conta conectada e ID externo. Nesta versão, a tela consulta as conversas e mensagens recentes diretamente no provedor e envia respostas em texto. As restrições de janela são aplicadas pelos provedores e o painel mostra falhas de envio. Uma etapa posterior pode adicionar caixa unificada, histórico local, mídias e eventos em tempo real. Nesse caso, os eventos precisam de assinatura verificada e deduplicação pelo identificador do provedor.

Para liberar cada canal, é necessário validar autorização, recebimento, resposta, repetição de evento, revogação e renovação. O teste de isolamento usa duas contas e confirma que usuários sem permissão para uma delas ficam sem acesso às suas mensagens. O WhatsApp continua usando sua ponte e mantém seu seletor de números.

A ativação na prática depende dos aplicativos aprovados e de pelo menos uma conta elegível por plataforma para validar autorização, consulta e resposta com a API real.
