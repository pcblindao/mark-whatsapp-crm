# API e webhooks

## Chaves

Crie em *Configurações > API e Webhooks*. Cada chave tem um nome e, por módulo (`conversas`, `crm`, `estoque`, `financeiro`), permissão de leitura ou de escrita (escrita inclui leitura).

- A chave começa com `wa_live_`, aparece **uma única vez** e expira em **90 dias**.
- Pode ser revogada a qualquer momento. Limite de 100 chaves ativas.

## Acesso

Base: `https://crm.seudominio.com/api/v1`

- Chamadas de fora do servidor exigem HTTPS. Pelo domínio, configure `CRM_DOMAIN` e `CRM_PROXY_CONFIAVEL=1` (veja o [README](../README.md#domínio-próprio-com-https)).
- Toda chamada leva `Authorization: Bearer SUA_CHAVE`.
- Chamadas `POST` levam também:

| Cabeçalho | Valor |
| --- | --- |
| `Content-Type` | `application/json` |
| `Origin` | o mesmo endereço do painel, ex.: `https://crm.seudominio.com` |
| `X-Painel` | `1` |

- Corpo de até 256 KB, com `Content-Length`.
- Limites: 120 chamadas por minuto por chave; 30 envios de mensagem por minuto; várias tentativas com chave inválida bloqueiam temporariamente.
- Valores em dinheiro são inteiros em **centavos**. Datas no formato `AAAA-MM-DD`.

Erros respondem `{"success": false, "erro": "..."}` com o código HTTP correspondente (400, 401, 403, 404, 413, 429, 500).

## Rotas

| Método | Rota | Permissão |
| --- | --- | --- |
| GET | `/conversas` | conversas: leitura |
| GET | `/conversas/mensagens?jid=...&limit=200&before=...` | conversas: leitura |
| POST | `/conversas` | conversas: escrita |
| GET | `/crm` | crm: leitura |
| POST | `/crm` | crm: escrita |
| GET | `/estoque` | estoque: leitura |
| POST | `/estoque` | estoque: escrita |
| GET | `/financeiro` | financeiro: leitura |
| POST | `/financeiro` | financeiro: escrita |

### Exemplo de chamada POST

```bash
curl -X POST https://crm.seudominio.com/api/v1/estoque \
  -H "Authorization: Bearer SUA_CHAVE" \
  -H "Origin: https://crm.seudominio.com" \
  -H "X-Painel: 1" \
  -H "Content-Type: application/json" \
  -d '{"action":"move","product_id":1,"delta":-2,"reason":"Venda"}'
```

### Conversas

Enviar uma mensagem de texto para uma conversa que já existe (o `jid` vem de `GET /conversas`):

```json
{"jid": "IDENTIFICADOR_DA_CONVERSA", "texto": "Olá!"}
```

### CRM

`entidade` pode ser `clientes`, `oportunidades`, `tarefas`, `produtos`, `propostas`, `atividades` ou `equipe`. Sem `id`, cria; com `id`, altera. `acao` aceita `salvar` (padrão), `arquivar` e `restaurar`.

```json
{"entidade": "clientes", "acao": "salvar", "nome": "Cliente Exemplo"}
```

```json
{"entidade": "oportunidades", "titulo": "Plano anual", "cliente_id": "ID_DO_CLIENTE", "valor_centavos": 480000, "etapa": "Novo"}
```

A resposta de `GET /crm` traz os registros de cada entidade, as etapas e o histórico.

### Estoque

Cadastrar produto (`name`, `unit`, `warehouse` e `sku` obrigatórios):

```json
{"action": "product", "sku": "CAF-001", "name": "Café 1 kg", "unit": "un", "warehouse": "Principal",
 "minimum": 4, "cost_cents": 3900, "price_cents": 6490}
```

Entrada (`delta` positivo) ou saída (negativo):

```json
{"action": "move", "product_id": 1, "delta": 10, "reason": "Compra"}
```

Contagem física:

```json
{"action": "adjust", "product_id": 1, "counted": 22, "reason": "Inventário"}
```

Alterar o cadastro usa `"action": "product_update"` com `product_id` e todos os campos do produto.

### Financeiro

Lançamento (`kind`: `receivable` a receber ou `payable` a pagar; `installments` de 1 a 24, dividindo o total):

```json
{"action": "entry", "kind": "receivable", "description": "Projeto", "party": "Cliente Exemplo",
 "amount_cents": 250000, "due_date": "2030-01-10", "installments": 2, "category": "Serviços"}
```

Baixa total ou parcial:

```json
{"action": "settle", "entry_id": 1, "amount_cents": 125000, "paid_on": "2026-01-10", "method": "Pix"}
```

O cancelamento de lançamentos exige permissão de administrador e é feito pelo painel, não por chave de API.

## Webhooks

Crie na mesma tela, informando nome, URL e eventos. A URL precisa ser **HTTPS na porta 443**, pública, sem parâmetros nem credenciais. Limite de 20 webhooks ativos.

| Evento | Quando dispara | `data` |
| --- | --- | --- |
| `conversas.sent` | mensagem enviada pelo painel ou pela API | `{}` |
| `crm.updated` | registro do CRM salvo | `{"id": ...}` |
| `estoque.created` | produto criado pela API | `{"id": ...}` |
| `estoque.movement` | movimento ou alteração de produto pela API | `{"id": ...}` |
| `financeiro.created` | lançamento criado pela API | `{"id": ...}` |
| `financeiro.settled` | baixa registrada pela API | `{"id": ...}` |

Corpo enviado por `POST`:

```json
{"id": "identificador-do-aviso", "event": "crm.updated", "created_at": 1700000000, "data": {"id": "..."}}
```

Os avisos não carregam conteúdo de mensagens nem números. Consulte a API se precisar dos detalhes.

O cabeçalho `X-Webhook-Event-Id` repete o `id` do corpo assinado. O valor e o corpo permanecem iguais nas novas tentativas e no reenvio manual. Depois de verificar a assinatura, registre o `id` junto com o processamento no sistema de destino. Se já recebeu o mesmo aviso, responda `2xx` sem aplicar a mudança de novo. Isso também vale quando o primeiro pedido foi processado, mas a resposta se perdeu.

O painel guarda os avisos em disco e considera a entrega confirmada quando o destino responde `2xx`. Após uma falha, tenta novamente em 1 minuto, 5 minutos, 30 minutos, 2 horas e 6 horas. Depois de seis tentativas sem confirmação, o aviso aparece em **Configurações > API e Webhooks > Avisos com falha definitiva**. Use **Reenviar** para colocar o mesmo aviso na fila e abrir um novo ciclo de tentativas. A tela também mostra as tentativas recentes.

### Disparar uma automação de fora do painel

Envie `POST` com um objeto JSON de até 32 KB ao endereço `/gancho/<código>` mostrado no gatilho **Webhook** da automação. Guarde esse endereço como senha. O painel responde `200` depois de guardar o pedido em disco, ou se ele já estiver registrado. O código `429` indica limite de pedidos e `503` indica fila temporariamente indisponível.

No domínio compartilhado (`crm.markcloud.com.br`) o endereço leva o código da empresa: `/<empresa>/gancho/<código>` (o WhatsApp oficial usa `/<empresa>/webhook/whatsapp/<código>`). A tela da automação já mostra o endereço certo. Detalhes e instalação na borda em `docs/meta-integracao.md`.

Envie um `Idempotency-Key` único por evento e repita a mesma chave quando reenviar o mesmo pedido. O painel também aceita `X-Webhook-Event-Id` e guarda a chave por 30 dias. Sem chave, objetos JSON iguais recebidos pela mesma automação em até 5 minutos são tratados como repetição. Para disparar duas vezes com o mesmo corpo, use duas chaves diferentes.

Quando o corpo também traz `meta_evento` (`Lead` ou `CompleteRegistration`) e o envio está ligado em **Marketing > Conexões > Pixel e eventos**, o painel avisa a Meta pelo servidor (Conversions API) em segundo plano; a resposta do webhook não muda. Veja os campos e o trecho para a página em [meta-integracao.md](meta-integracao.md).

Se uma ação da automação foi interrompida após começar, o histórico mostra que o efeito precisa ser confirmado. O painel retoma o restante sem executar essa ação de novo.

### Verificar a assinatura

O cabeçalho `X-Webhook-Signature` traz `sha256=` seguido do HMAC-SHA256 do corpo bruto. A chave é o **segredo de assinatura** exibido na criação, decodificado de Base64 URL:

```python
import base64, hashlib, hmac

def assinatura_valida(segredo: str, corpo: bytes, cabecalho: str) -> bool:
    chave = base64.urlsafe_b64decode(segredo + "=" * (-len(segredo) % 4))
    esperado = "sha256=" + hmac.new(chave, corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecalho or "")
```
