# Meta Ads no fluxo SaaS

## Experiência do cliente

1. Em **Marketing > Conexões**, o cliente clica em **Continuar com Facebook**.
2. A Meta abre o login e o consentimento. O cliente não informa ID do app, chave secreta ou URL.
3. Depois do retorno, o painel mostra a seleção de **BM**, **conta de anúncios** e **pixel/conjunto de dados**. A busca deve ser usada quando houver muitos itens.
4. O resumo mostra a conta escolhida e há as ações **Trocar conta/pixel** e **Desconectar**. Trocar refaz apenas a seleção dos recursos disponíveis para o mesmo acesso, sem novo segredo.
5. Estados esperados: carregando, vazio, erro, cancelamento, permissão negada com **Tentar de novo** e sucesso.

Quando o app central ainda não está configurado, o cliente vê **Conexão com a Meta em preparação**. O formulário técnico fica restrito à matriz.

## Configuração única da matriz

Em **Marketing > Conexões > Meta Ads > Configuração da plataforma (matriz)**, o administrador cadastra o aplicativo da Meta. O servidor já grava as credenciais com Fernet e devolve somente a máscara com os quatro últimos caracteres.

Não colocar credenciais em código, commit, print ou chat.

## Meta Developers

- App: aplicativo da Meta, App ID `ID_DO_APP_META`.
- URL oficial: `https://crm.markcloud.com.br/marketing/oauth/retorno`.
- URL legada durante a transição: `https://whatsapp.mktcommarcos.com.br/marketing/oauth/retorno`.
- Escopos mínimos: `ads_read` para contas, campanhas e métricas; `ads_management` para a ação de conversão; `business_management` para BMs, ativos e pixels/conjuntos de dados.
- Para o fluxo atual de Conversions API de mensagens, o código envia o evento ao pixel escolhido e usa `ads_management` ou `business_management`; não acrescentar permissões de WhatsApp Business, pois elas pertencem à API de mensagens e não são usadas por este envio.
- Pedir Análise do app para os três escopos quando o uso for por clientes externos. No pedido, explicar separadamente leitura de anúncios/métricas, escolha de ativos da BM e envio de Lead/Purchase com valor em R$.

## Validação local

Os testes usam respostas simuladas. Não executar login real nem enviar evento real à Meta.
