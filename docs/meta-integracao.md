# Pixel da Meta + Conversions API (Lead e CompleteRegistration)

O CRM avisa a Meta, **pelo servidor**, quando alguém deixa um contato (`Lead`) ou termina um cadastro (`CompleteRegistration`). Com o evento vindo do servidor, o anúncio otimiza por esse resultado mesmo quando o navegador da pessoa bloqueia o pixel.

## Onde fica

**Marketing › Conexões › seção "Pixel e eventos"** (arquivo `painel/meta_integracao.py`).

- **Status**: conectado ou não e qual pixel está em uso (o mesmo escolhido na conexão Meta Ads em "Trocar conta/pixel").
- **Enviar para a Meta os eventos Lead e CompleteRegistration**: liga ou desliga o envio. Vem **desligado** por padrão; é por instância.
- **Código de teste (opcional)**: enquanto estiver preenchido, tudo vai para a aba "Testar eventos" do Gerenciador de Eventos da Meta. Depois de testar, apague e salve.
- **Endereço do site (opcional)**: usado como `event_source_url` quando a página não manda `url` no webhook.
- **Enviar evento de teste**: só com o código de teste preenchido. Manda um evento com dados fictícios e mostra o resultado (ok ou o erro da Meta).
- **Últimos envios**: data, evento e ok/erro (com a mensagem de erro, quando há). "Desconectar pixel" para de enviar e esquece o pixel desta seção; a conexão Meta e os relatórios continuam.

Só quem tem **Configurações nível 3** altera (como nas conexões); quem vê Conexões também vê a seção.

## Pré-requisitos

1. Conexão **Meta Ads** em Conexões, com BM, conta e pixel escolhidos. O token precisa de `ads_management` e de acesso ao pixel/conjunto de dados (a mesma conexão dos relatórios serve; nenhum token novo é guardado).
2. Uma automação com o gatilho **Webhook** (módulo Automações ativo): é o endereço `POST /gancho/<código>` que a página chama. O evento vai para a Meta só quando o corpo traz `meta_evento`; o fluxo da automação roda em paralelo, como sempre.

## Campos que a página manda no webhook

`POST /gancho/<código>` com JSON de até 32 KB:

| Campo | Obrigatório | Uso |
| --- | --- | --- |
| `meta_evento` | sim | `Lead` ou `CompleteRegistration` (sem diferenciar maiúsculas). Outro valor é ignorado e aparece como erro em "Últimos envios". |
| `event_id` | recomendado | O **mesmo eventID usado no pixel** da página: com o mesmo ID a Meta conta uma vez só. Sem ele (ou com espaços, ou mais de 100 caracteres) o CRM gera um, e a Meta pode contar em dobro. Um `event_id` já enviado não é enviado de novo. |
| `telefone` / `email` | pelo menos um identificador | Vão para a Meta em SHA-256 (e-mail em minúsculas e sem espaços; telefone só com dígitos e código do país). |
| `fbclid` ou `fbc` | recomendado | `fbc` é o cookie `_fbc`. Sem ele, o CRM monta `fb.1.<horário>.<fbclid>` a partir do `fbclid` da URL. |
| `fbp` | recomendado | Cookie `_fbp` da página. |
| `url` | recomendado | Endereço da página onde a conversão aconteceu (`event_source_url`). Sem ele, vale o "Endereço do site" da configuração. |
| `ip` / `user_agent` | quando o servidor da página chama | IP e navegador da pessoa. Quando o próprio navegador da pessoa chama o webhook (trecho abaixo), podem ficar de fora: o CRM usa os do pedido. |
| `nome`, `mensagem`, `empresa`, `valor` etc. | opcional | Os campos do gatilho Webhook das Automações, para o fluxo criar o contato. |

Envie também o cabeçalho `Idempotency-Key` com o mesmo `event_id` quando a página chamar pelo servidor: a fila do webhook também despreza a repetição.

## Trecho para a landing page

O pixel marca o evento com um `eventID` único e, no mesmo envio do formulário, a página chama o webhook com **o mesmo `eventID`**. É isso que impede a contagem em dobro.

```html
<script>
  // Pixel base, como já está na página.
  fbq('init', 'PIXEL_ID');

  // No envio do formulário (ex.: botão "Quero que me liguem"):
  function avisarCrm() {
    const eventID = crypto.randomUUID();                       // o mesmo ID para o pixel e para o servidor
    fbq('track', 'Lead', {}, { eventID });
    const cookie = n => (document.cookie.match(new RegExp('(?:^|; )' + n + '=([^;]*)')) || [])[1] || '';
    fetch('https://SEU-CRM/gancho/CODIGO_DO_WEBHOOK', {
      method: 'POST',
      mode: 'no-cors',                                         // o navegador entrega e não espera resposta
      headers: { 'Content-Type': 'text/plain' },               // evita a pré-checagem CORS; o CRM lê o JSON do mesmo jeito
      body: JSON.stringify({
        meta_evento: 'Lead',                                   // ou "CompleteRegistration"
        event_id: eventID,
        nome: document.getElementById('nome').value,
        telefone: document.getElementById('telefone').value,
        email: document.getElementById('email').value,
        fbclid: new URLSearchParams(location.search).get('fbclid') || '',
        fbc: cookie('_fbc'),
        fbp: cookie('_fbp'),
        url: location.href
      })
    });
  }
</script>
```

Chamando pelo navegador, o IP e o navegador da pessoa são os do pedido; não precisam ir no corpo. Se a página chamar o webhook **pelo servidor** dela, mande também `ip` e `user_agent` da pessoa e o cabeçalho `Idempotency-Key: <eventID>`.

Para `CompleteRegistration` (fim de cadastro), troque `meta_evento` e o nome do evento do pixel no mesmo esquema.

## Como o envio funciona

- O webhook só enfileira o evento e responde `200` na hora; o envio à Meta roda em segundo plano, um por vez, sem travar o webhook nem o fluxo da automação.
- Antes de enviar, o CRM grava o `event_id` no banco da instância (`marketing_relatorios.db`, tabela `meta_pixel_envios`). Um `event_id` repetido é desprezado. Os últimos 2.000 envios ficam guardados para a tela.
- O token da conexão vai só no cabeçalho `Authorization: Bearer` do pedido à Meta; nunca aparece na tela, no log nem na mensagem de erro (que é filtrada antes de guardar). A tela guarda só data, evento, status e erro.
- Erro da Meta (token vencido, pixel sem permissão, evento recusado) fica registrado como erro e não quebra o webhook. **Não há reenvio automático**: o mesmo `event_id` não tenta de novo; corrija a causa e mande a próxima conversão normalmente.
- Com a chave desligada, nada sai e nada é guardado.

## Testes

`python3 -B -m unittest tests.test_meta_integracao` usa um `pedir` falso: nenhum evento real vai para a Meta.

## Webhooks no endereço compartilhado (crm.markcloud.com.br)

No domínio compartilhado todo caminho passa pelo login, então o webhook das Automações e o do WhatsApp oficial (a Meta não faz login) caíam na tela de entrada. Cada empresa agora tem endereços públicos próprios, com o código da empresa na frente:

- `POST https://crm.markcloud.com.br/<empresa>/gancho/<código>` (Automações, até 32 KB)
- `GET|POST https://crm.markcloud.com.br/<empresa>/webhook/whatsapp/<código>` (WhatsApp oficial, até 512 KB; o GET é a verificação da Meta)

A borda (`saas/edge/entrada.caddy`) pergunta ao serviço de entrada (`/interno/webhook-rota`) qual contêiner atende a empresa pelo índice local (como no `/mcp/<empresa>`; conta bloqueada, inexistente ou com teste fechado recebe 404), tira cookies e credenciais do visitante e entrega ao painel o caminho antigo (`/gancho/<código>`, `/webhook/whatsapp/<código>`), com a consulta, `Idempotency-Key`, `X-Webhook-Event-Id` e `X-Hub-Signature-256`. O painel continua conferindo o código, a assinatura e o limite por minuto. Matriz, subdomínio próprio e os endereços antigos seguem iguais.

A tela de Automações mostra o endereço com o código da empresa quando o painel é aberto pelo domínio compartilhado (`gancho_origem` em `GET /api/automacoes`); o cadastro do WhatsApp oficial usa o mesmo prefixo. Para publicar: instalar `saas/edge/entrada.caddy` e recarregar o Caddy, reiniciar o serviço de entrada (`saas/entrada/servico.py`) e atualizar o painel das empresas. Endereços de webhook já cadastrados na Meta só mudam se a pessoa refizer o cadastro.
