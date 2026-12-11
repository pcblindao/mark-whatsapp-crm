# Métricas privadas da matriz

O painel lista clientes usando `GET /api/saas/clientes`, com sessão de dono da matriz. A API aceita contas registradas pelo `markctl`, incluindo as do cadastro público. O serviço de catálogo atualiza a lista quando o registro muda e pelo timer. Contas excluídas deixam o catálogo.

## Encaixar na página SaaS

No handler da página autenticada, insira `painel/saas_metricas.html` no HTML antes do script que inicia a página. Calcule a política de segurança de conteúdo depois de compor o HTML, para incluir o script do componente. Use os tokens de cor do painel. `saas_matriz.autoriza_pagina` aceita a mesma sessão usada pela API.

```html
<div id="saas-uso-cliente"></div>
<div id="saas-servidor"></div>
<!-- SAAS_METRICAS -->
```

```js
MarkSaasMetricas.servidor(document.getElementById('saas-servidor'), catalogo);
MarkSaasMetricas.cliente(document.getElementById('saas-uso-cliente'), cliente, catalogo.servidor);
```

Chame a primeira função após atualizar o catálogo. Chame a segunda ao abrir ou atualizar o detalhe do cliente. O argumento `cliente` vem de `catalogo.clientes` e pode ser `null` quando nenhum cliente estiver selecionado. A seção Servidor tem a âncora `#servidor`.

O catálogo fornece `criado_em`, `fim_teste`, `proxima_cobranca`, `whatsapp_conectados`, `whatsapp_contratados`, `usuarios`, `mensagens_7d`, `mensagens_30d`, `contatos`, `disco_usado_bytes`, `disco_limite_bytes` e `ultimo_acesso` por cliente. O resumo traz `ativos`, `testes`, `inadimplentes`, `cancelados`, `receita_centavos`, `disco_usado_bytes` e `discos_medidos`. A receita estimada soma o preço de catálogo das contas ativas. A próxima cobrança vem da consulta privada à cobrança quando configurada no host.

## Coleta

- A publicação lê o registro sob a trava do `markctl`. A cada cinco minutos por conta, o host executa uma sonda curta com o usuário do próprio contêiner. A sonda consulta somente os serviços locais e os bancos SQLite com acesso de leitura, e retorna contagens e horários. Mensagens usam os últimos 7 e 30 dias do calendário de Brasília. Contatos incluem as agendas local e do WhatsApp, agrupadas pelos identificadores disponíveis. Usuários incluem o dono e os perfis habilitados. Último acesso usa o login do dono e a última atividade registrada da equipe.
- A coleta de disco parte da pasta de dados da conta no host. Em contas suspensas, o catálogo pode exibir a última leitura de atividade, com seu horário. Valores indisponíveis aparecem como traço. O preço e o limite de armazenamento vêm de `templates/planos.json`.
- O coletor de infraestrutura publica `servidor.json` no volume da matriz, ao lado de `clientes.json`. A API autoriza a requisição antes de abrir o arquivo e aceita apenas os campos numéricos do contrato para CPU, carga, RAM, swap, disco, rede, capacidade, backups e histórico. As métricas por contêiner e os backups individuais são limitados aos clientes do catálogo. A capacidade emite alerta a partir de 75% e marca ocupação crítica a partir de 90%. A rede exibe totais acumulados em bytes.
- A tela de detalhe usa exclusivamente as métricas agregadas. O catálogo não inclui texto de mensagens, nomes de contatos, credenciais ou metadados de conexão dos WhatsApps.

## Verificação local

```sh
python -B -m unittest tests.test_saas_matriz
python -B saas/matriz/preview.py
```

Abra a prévia em `http://127.0.0.1:8871/saas`. O servidor de prévia usa dados fictícios e não consulta a VPS nem o Asaas.
