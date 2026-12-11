
# Cobrança mensal do Mark CRM

**Recomendação: Asaas.** Uma assinatura mensal gera faturas pagáveis com Pix, boleto ou cartão, conforme a conta. Quem escolhe cartão autoriza na página do Asaas a cobrança automática das próximas mensalidades. [Formas de pagamento das assinaturas](https://central.ajuda.asaas.com/hc/pt-br/articles/54672181332379-Quais-s%C3%A3o-as-formas-de-pagamento-dispon%C3%ADveis-para-cobran%C3%A7as-por-assinatura)

## Comparação no Brasil

Tarifas públicas consultadas em **10/12/2026**, antes de condições negociadas, antecipação e serviços opcionais.

| Provedor | Pix | Boleto | Cartão de crédito | Fontes |
| --- | --- | --- | --- | --- |
| Asaas | R$ 1,99 por cobrança recebida | R$ 1,99 por boleto recebido | R$ 0,49 + 2,99% por mensalidade no crédito à vista. Cartão automático após autorização. | [Preços oficiais](https://www.asaas.com/precos-e-taxas) · [Assinaturas](https://central.ajuda.asaas.com/hc/pt-br/articles/54672181332379-Quais-s%C3%A3o-as-formas-de-pagamento-dispon%C3%ADveis-para-cobran%C3%A7as-por-assinatura) |
| Mercado Pago | A API de Assinaturas lista Pix. O Link de pagamento divulga 0,99% para Pix. | A API de Assinaturas lista boleto. O Link de pagamento divulga 3,99% para boleto. | A página de Planos de assinatura lista 4,49% no crédito à vista com recebimento na hora e 3,99% em 30 dias. | [API de Assinaturas](https://www.mercadopago.com.br/developers/pt/docs/subscriptions/overview) · [Tarifas dos Planos](https://www.mercadopago.com.br/ferramentas-para-vender/assinaturas) · [Tarifas do Link](https://www.mercadopago.com.br/ferramentas-para-vender/link-de-pagamento) |
| Stripe | 1,19% por Pix avulso. A conta brasileira oferece Pix em pagamentos únicos. | R$ 3,45 por boleto pago, com suporte a fatura recorrente. | Payments divulga 3,99% + R$ 0,39 no cartão nacional. A página de Billing exibe 3,99% + R$ 0,50 para processamento de cartão. Billing cobra 0,7% do volume faturado nas assinaturas. | [Payments](https://stripe.com/br/payments/pricing) · [Billing](https://stripe.com/br/billing/pricing) · [Pix](https://support.stripe.com/questions/how-to-enable-pix-as-a-payment-method-in-brazil?locale=pt-BR) · [Boleto](https://docs.stripe.com/payments/boleto) |

- **Asaas.** Nos primeiros 90 dias, contas elegíveis pagam R$ 0,99 por Pix ou boleto recebido e R$ 0,49 + 1,99% por cobrança mensal no crédito à vista. [Regulamento da promoção](https://central.ajuda.asaas.com/hc/pt-br/articles/32095332785947-Regulamento-Promo%C3%A7%C3%A3o-3-meses-de-taxas-reduzidas)
- **Mercado Pago.** As páginas do produto e da API descrevem meios diferentes. A página de Planos cita cartão e saldo e divulga 3,99% em 30 dias para os meios disponíveis. Confirme na conta a disponibilidade de Pix e boleto e as tarifas aplicadas na API. [Planos de assinatura](https://www.mercadopago.com.br/ferramentas-para-vender/assinaturas) · [API de Assinaturas](https://www.mercadopago.com.br/developers/pt/docs/subscriptions/overview)
- **Pix Automático.** A integração emite uma fatura mensal pagável com Pix. A opção de débito automático no banco depende da elegibilidade e da autorização do pagador. [Condições do Asaas](https://central.ajuda.asaas.com/hc/pt-br/articles/41909130716187-Como-funciona-o-Pix-Autom%C3%A1tico-para-cobran%C3%A7as)

O Asaas reúne os três meios numa fatura e oferece taxas padrão menores no boleto e no cartão para o plano de R$ 97, segundo as referências acima. O preço do Mark CRM vem de [planos.json](../planos.json), com R$ 47 por WhatsApp adicional e R$ 29,90 por bloco extra de 10 GB. Três WhatsApps e dois blocos custam **R$ 250,80 por mês**.

## Como fica para o cliente

1. Escolhe **Assinar**, confere o valor e abre a fatura do Asaas.
2. Paga cada fatura por Pix ou boleto, ou autoriza a cobrança automática com cartão na primeira fatura.
3. Se o teste grátis de 24 horas acabar antes do pagamento, o cadastro bloqueia o acesso. Quando o Asaas confirma o primeiro pagamento, o serviço registra a saída do teste e reativa a conta.
4. Nas mensalidades, a carência padrão é de cinco dias corridos completos após o vencimento. Se a fatura vence dia 10, a suspensão pode ocorrer a partir do dia 16, no horário de Brasília.
5. Ao quitar as faturas que provocaram a suspensão e os demais atrasos fora da carência, o acesso volta. A cobrança aguarda o status recebido no Pix e aceita confirmado ou recebido no boleto e no cartão.

## Teste local

Use Python 3.11 ou superior. Os testes usam dados fictícios e simulam a API do Asaas e o comando da VPS.

~~~bash
python3 -B -m unittest discover -s saas/cobranca -v
python3 -B saas/cobranca/criar_assinatura.py firma-teste \
  --cliente-asaas cus_ficticio --plano essencial \
  --numeros 3 --armazenamento-extra 2
~~~

O script mostra uma prévia por padrão. No Sandbox do Asaas, use credenciais de teste, cadastre um pagador fictício e adicione `--enviar` com o ID desse pagador e um slug já provisionado no Mark CRM. O primeiro vencimento é hoje por padrão. Use `--vencimento AAAA-MM-DD` para agendar. `--meio ESCOLHER` abre as opções habilitadas no Asaas. `--meio BOLETO` ou `--meio PIX` restringe a opção. `--teste` converte um teste grátis no primeiro pagamento.

## O que o dono precisa configurar

1. Abra e valide a conta Asaas da MarkCloud quando decidir ativar a cobrança. Habilite os meios de pagamento e cadastre uma chave Pix para oferecer QR Pix na fatura de boleto. Use primeiro o Sandbox com credenciais próprias e cliente fictício. [Autenticação](https://docs.asaas.com/docs/autentica%C3%A7%C3%A3o-1) · [Opções da assinatura](https://central.ajuda.asaas.com/hc/pt-br/articles/54672181332379-Quais-s%C3%A3o-as-formas-de-pagamento-dispon%C3%ADveis-para-cobran%C3%A7as-por-assinatura)
2. Crie um webhook HTTPS no painel do Asaas, gere o token e selecione os eventos abaixo. O Asaas envia o segredo compartilhado em `asaas-access-token`. O serviço confere esse cabeçalho, grava o aviso sem duplicar e consulta os pagamentos em segundo plano. [Configuração do webhook](https://docs.asaas.com/docs/criar-novo-webhook-pela-aplicacao-web) · [Eventos de pagamento](https://docs.asaas.com/docs/webhook-para-cobrancas)
3. Configure a VPS. No Sandbox, confira checkout, pagamento, carência, suspensão e reativação simuladas. Em produção, use outra chave, outro token e a URL de produção. Após a validação, habilite `COBRANCA_AMBIENTE=producao` e `COBRANCA_SIMULACAO=0`.

~~~text
PAYMENT_CREATED
PAYMENT_UPDATED
PAYMENT_OVERDUE
PAYMENT_CONFIRMED
PAYMENT_RECEIVED
PAYMENT_DUNNING_RECEIVED
PAYMENT_DELETED
PAYMENT_RESTORED
PAYMENT_REFUNDED
~~~

## Como ligar na VPS

Salve os segredos em `/etc/markcloud/cobranca.conf`, fora do repositório, com leitura só para root e o grupo da cobrança. O programa lê linhas literais `CHAVE=valor` sem aspas e aceita sobrescrever valores por variáveis de ambiente. Use tokens distintos para o webhook e o cadastro. A chave da API fica com a cobrança.

~~~ini
COBRANCA_AMBIENTE=sandbox
COBRANCA_SIMULACAO=1
COBRANCA_CARENCIA_DIAS=5
COBRANCA_DB=/var/lib/markcloud-cobranca/cobranca.db
COBRANCA_BIND=127.0.0.1
COBRANCA_PORTA=8787
COBRANCA_SUDO=1
COBRANCA_MARKCTL=/usr/local/bin/markctl-cobranca
ASAAS_API_KEY=
ASAAS_WEBHOOK_TOKEN=
COBRANCA_CHECKOUT_TOKEN=
COBRANCA_GESTAO_TOKEN=
~~~

Instale a pasta em `/opt/markcloud/saas/cobranca`, com `planos.json` na pasta acima. Configure Python, `tzdata` e o `markctl` da VPS. Crie o usuário e grupo dedicados `markcloud-cobranca` com leitura da configuração e de `/srv/markcloud/apps/markcrm/registro.tsv`. Se os caminhos mudarem, ajuste `COBRANCA_PLANOS`, `COBRANCA_REGISTRO` ou `COBRANCA_MARKCTL`. Crie `/etc/systemd/system/markcloud-cobranca.service`:

~~~ini
[Unit]
Description=Webhook e cobrança mensal do Mark CRM
After=network-online.target docker.service
Wants=network-online.target

[Service]
User=markcloud-cobranca
Group=markcloud-cobranca
StateDirectory=markcloud-cobranca
StateDirectoryMode=0750
UMask=0077
ExecStart=/usr/bin/python3 -B /opt/markcloud/saas/cobranca/servico.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
~~~

Em modo real com o cadastro, instale o wrapper `saas/cadastro/markctl-cobranca` conforme o [contrato do cadastro](../cadastro/INTEGRACAO.md). Ele encaminha a reativação com a origem de cobrança para aplicar o plano pago. Autorize as duas ações pelo `visudo` (sudo 1.9.10 ou superior) e mantenha os executáveis sob controle de root.

~~~sudoers
markcloud-cobranca ALL=(root) NOPASSWD: /usr/local/bin/markctl-cobranca ^(suspender|reativar) [a-z][a-z0-9-]{2,30}$
~~~

Execute `sudo systemctl daemon-reload` e `sudo systemctl enable --now markcloud-cobranca`. Veja o serviço com `systemctl status markcloud-cobranca` e os registros com `journalctl -u markcloud-cobranca`. Rode o script de criação com o mesmo usuário de serviço para compartilhar o SQLite. O arquivo recebe um sufixo por ambiente e modo, como `cobranca-sandbox-simulacao.db` ou `cobranca-producao.db`. Faça backup do banco de produção, que guarda os vínculos e o estado das suspensões.

**Caddy.** Como o Caddy roda na rede Docker `edge`, ele alcança o host pelo IP do gateway da rede, mostrado por `docker network inspect edge`. Configure `COBRANCA_BIND` com esse IP e restrinja a porta no firewall à rede privada. Em um domínio HTTPS próprio para webhook, encaminhe só `POST /webhooks/asaas`. Exemplo de bloco dentro do domínio:

~~~caddyfile
@asaas {
    method POST
    path /webhooks/asaas
}
handle @asaas {
    request_body {
        max_size 64KiB
    }
    reverse_proxy {$COBRANCA_GATEWAY}:8787 {
        request_buffers 65KiB
    }
}
handle {
    respond 404
}
~~~

Defina `COBRANCA_GATEWAY` no ambiente do container Caddy ou substitua a variável pelo IP do gateway. Confira o recebimento no painel do Asaas. As rotas `/interno/*` ficam na rede privada. [IPs oficiais do Asaas](https://docs.asaas.com/docs/ips-oficiais-do-asaas) · [Opções do Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

## Integração com cadastro e markctl

**Botão Assinar.** Use a URL privada configurável do serviço. O backend do cadastro chama `POST /interno/checkout` com `Content-Type: application/json` e `X-MarkCloud-Token`. Valide a sessão ou o acesso à tela do cliente, confirme o aceite da mensalidade e use slug, plano e adicionais do cadastro. Envie ao navegador só a URL da fatura.

~~~json
{
  "slug": "firma-teste",
  "plano": "essencial",
  "numeros": 1,
  "armazenamento_extra": 0,
  "teste": true,
  "cliente_asaas": "cus_ficticio"
}
~~~

`armazenamento_extra` conta blocos de 10 GB e `numeros` conta todos os WhatsApps. `teste` vem do cadastro. `meio` aceita `ESCOLHER`, `BOLETO` ou `PIX`. `vencimento` é opcional, no formato `AAAA-MM-DD`. Se faltar o ID Asaas, envie `pagador` com `nome`, `cpf_cnpj` e `email` opcional no lugar de `cliente_asaas`. O Asaas recebe os dados do pagador. O SQLite da cobrança grava os identificadores.

Cliques repetidos reaproveitam a assinatura. Um `200` retorna `slug`, `assinatura`, `valor_mensal` e `url_pagamento`. Quando a URL é `null`, já há pagamento e nenhuma fatura aberta. `409` indica pedido divergente, cliente ainda não provisionado ou fatura em preparação. Para erro de comunicação, consulte novamente o mesmo slug.

**Saída do teste.** Consulte `POST /interno/status` com os mesmos cabeçalhos e o corpo `{"slug":"firma-teste"}`. O retorno `{"teste_convertido":true}` indica que a cobrança confirmou o primeiro pagamento e gravou a conversão. A marca fica disponível se o `markctl` precisar repetir a reativação. O cadastro pode registrar a saída na própria base a partir desse resultado. Para expirar um teste, consulte o status e execute a suspensão dentro da mesma trava da cobrança, usando `flock -x /var/lib/markcloud-cobranca/markctl.lock`. Inicialize esse arquivo com acesso aos dois serviços via grupo. Se o serviço de cobrança estiver indisponível, reagende a expiração. Assim, pagamento e bloqueio de fim de teste não sobrescrevem um ao outro.

**Ganchos do markctl.** Conclua `markctl novo` com os valores do catálogo antes de abrir o checkout. A cobrança chama `markctl suspender <slug>` e `markctl reativar <slug>`. `markctl uso` mostra o consumo. Se outra automação alterar o estado de um cliente, use a mesma trava. A cobrança lê `ativo` e `suspenso` na coluna `estado` do registro.

**Exclusão do teste.** O verificador consulta `POST /interno/status` com `{"slug":"firma-teste","verificar_exclusao":true}` sob a trava compartilhada do `markctl`. Só pode excluir quando receber `{"teste_convertido":false,"exclusao_autorizada":true}`. O status comum continua retornando apenas `teste_convertido`. A conferência final protege pagamentos confirmados ou em processamento e adia a exclusão se o Asaas estiver indisponível ou se uma criação anterior estiver sem confirmação.

Quando o encerramento começa, o checkout fica bloqueado para aquele slug, inclusive após reinício. A cobrança cancela a assinatura e confere se sobraram faturas abertas. Se o pedido permitia boleto, aguarda dois dias bancários completos pela compensação de um pagamento iniciado antes da baixa. Nos demais casos, aguarda pelo menos 15 segundos antes de conferir novamente. Testes sem pedido podem ser liberados sem recorrer ao Asaas. Se a exclusão local falhar, consulte novamente o mesmo slug. A produção em simulação não autoriza exclusão nem cancela assinaturas. [Remoção da assinatura](https://docs.asaas.com/reference/remover-assinatura) · [Prazos de confirmação](https://central.ajuda.asaas.com/hc/pt-br/articles/56350666127771-O-que-fazer-quando-o-cliente-pagou-uma-cobran%C3%A7a-mas-o-pagamento-n%C3%A3o-consta-no-Asaas) · [Calendário bancário](https://www.bcb.gov.br/estabilidadefinanceira/exibenormativo?numero=4880&tipo=RESOLU%C3%87%C3%83O+CMN)

## Gestão privada da matriz

Configure `COBRANCA_GESTAO_TOKEN` com pelo menos 32 caracteres e use a mesma chave no backend da matriz. Use uma chave própria para a gestão, diferente das chaves do checkout, do webhook e da API do Asaas. Mantenha as três rotas na rede privada. O navegador fala com a matriz, que valida a sessão e as permissões do operador antes de chamar a cobrança. Sem a chave configurada, as rotas ficam desativadas.

Envie `POST` com `Content-Type: application/json` e `X-MarkCloud-Token`. Os exemplos usam um slug fictício.

| Rota | Corpo JSON | Resposta HTTP 200 |
| --- | --- | --- |
| `/interno/gestao/status` | `{"slug":"firma-teste"}` | Situação, plano e adicionais, pagamento confirmado e vencimentos. |
| `/interno/gestao/plano` | `{"slug":"firma-teste","plano":"essencial","numeros":3,"armazenamento_extra":2}` | Plano confirmado na cobrança e valor mensal calculado pelo catálogo. |
| `/interno/gestao/cancelar` | `{"slug":"firma-teste","confirmar":"firma-teste"}` | Situação do cancelamento e a decisão sobre a exclusão local. |

**Consultar.** `estado` pode ser `sem_assinatura`, `criacao_pendente`, `aguardando_pagamento`, `ativa`, `inadimplente`, `inativa`, `expirada`, `encerramento_teste`, `cancelamento_pendente` ou `cancelada`. `pagamento_confirmado` indica que a conta já teve pagamento reconhecido. `assinatura` e `alteracao_pendente` são `null` ou objetos com `plano`, `numeros`, `armazenamento_extra` e `valor_mensal` em reais, como `"250.80"`. `vencimentos` lista as faturas pendentes já emitidas com data de hoje ou posterior, como `[{"data":"2027-01-15","valor":"97.00"}]`. `proximo_vencimento` traz a data da próxima cobrança a gerar, quando informada pelo Asaas. Consulte sob demanda ao abrir o detalhe do cliente. [Consulta de assinatura](https://docs.asaas.com/reference/recuperar-uma-unica-assinatura) · [Listagem de faturas](https://docs.asaas.com/reference/listar-cobrancas-de-uma-assinatura)

**Alterar plano.** Passe todos os valores desejados. `numeros` é o total de WhatsApps e `armazenamento_extra` é o total de blocos extras de 10 GB. A mudança exige pagamento confirmado e, para contas de teste, a primeira ativação paga concluída. O retorno inclui `assinatura` e `aplicacao: "proximas_faturas_a_gerar"`. A atualização vale para as faturas geradas depois da mudança e preserva as já emitidas. Se a resposta ficar inconclusiva, reenvie os mesmos valores para confirmar a alteração pendente. A aplicação dos novos limites no painel é responsabilidade da matriz, após a confirmação da cobrança. No cartão, uma alteração de valor pode exigir tokenização habilitada na conta Asaas. [Atualização da assinatura](https://docs.asaas.com/reference/atualizar-assinatura-existente)

**Cancelar antes de excluir.** A matriz confirma a ação com o operador e envia `confirmar` com o mesmo slug. O pedido bloqueia novo checkout e alteração de plano. `estado: "cancelamento_pendente"` exige repetir o mesmo POST. Se `repetir_a_partir_de` trouxer um número, ele indica o primeiro instante de conferência em segundos Unix. Aguarde o provedor encerrar a assinatura e as faturas abertas. O histórico de pagamentos fica no Asaas. A conferência leva pelo menos 15 segundos, ou dois dias bancários completos quando o pedido pode ter boleto. Pagamentos, estornos e disputas em processamento adiam a conclusão. A matriz só pode excluir localmente quando receber `exclusao_autorizada: true` e `simulacao: false`. Se a exclusão local falhar, o mesmo POST confirma o cancelamento novamente. [Remoção da assinatura](https://docs.asaas.com/reference/remover-assinatura) · [Eventos das cobranças](https://docs.asaas.com/docs/webhook-para-cobrancas)

Os três retornos incluem `slug` e `simulacao`. Na simulação, use a base isolada de cobrança. As rotas de gestão operam só no SQLite, sem consultar o Asaas. O status não inventa vencimentos e o cancelamento simulado sempre retorna `exclusao_autorizada: false`.

| HTTP | Como a matriz deve tratar |
| --- | --- |
| `400` | Revise os dados da solicitação. |
| `403` / `404` | Confira a chave privada ou se a rota está habilitada. |
| `409` | Há outra operação em curso, o pedido diverge ou a conta ainda não está apta. Exiba a mensagem devolvida pela cobrança. |
| `502` / `503` | A confirmação está indisponível. Consulte novamente ou repita o mesmo pedido. Aguarde a confirmação antes de aplicar o plano no painel ou excluir. |

## Acompanhamento

- O webhook responde depois de gravar o sinal no SQLite. O serviço confere os pagamentos vinculados ao cliente e à assinatura, inclusive quando a carência termina. Reenvios do mesmo evento e pagamentos antigos não causam reativações indevidas.
- Se a criação de cadastro ou assinatura terminar sem resposta, consulte a referência `markcloud-markcrm-<slug>` no Asaas. A próxima solicitação recupera o registro encontrado. Se o Asaas confirmar que nada foi criado, pare o serviço para evitar outro pedido durante a conferência e execute `criar_assinatura.py <slug> --liberar-pendente` como o usuário da cobrança. O comando consulta o Asaas e libera apenas a tentativa local. Depois, religue o serviço e reabra o checkout. Apagar ou estornar uma fatura pendente não registra uma quitação.
- Rode uma única instância por banco. Durante a homologação, confira os registros do serviço e o painel de webhooks, além do acesso do cliente após as mudanças de estado.
