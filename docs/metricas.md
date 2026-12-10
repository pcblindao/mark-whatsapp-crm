# Métricas do Início

A tela **Início** começa vazia. Cada pessoa escolhe o que quer acompanhar numa galeria separada por tema (Atendimento, Tarefas do dia, Vendas/CRM, Financeiro, Automações/Cadências) ou usa **Usar sugestão padrão**. Depois, **+ Adicionar ao Início** abre a mesma galeria (com modelos prontos e **Criar métrica personalizada**) e **Organizar** move (arrastando ou pelo teclado), redimensiona e esconde itens. Cada bloco tem um **?** com a explicação e um menu **⋯** (Editar, Ocultar, Mover para frente/trás, largura e altura). O Início tem vários **quadros** (abas); cada um tem os próprios blocos.

O navegador nunca manda SQL. Ele escolhe nomes de um catálogo fechado: fonte, medida, campo, filtros, período, agrupamento e visual. O servidor (`painel/metricas.py`) confere cada nome, lê os dados só para leitura e faz a conta em Python.

## Medidas

| Medida | O que faz | Campo |
|---|---|---|
| `contagem` | Quantas linhas | não usa |
| `distintos` | Quantos valores diferentes (ex.: conversas diferentes) | categoria |
| `soma`, `media`, `mediana`, `minimo`, `maximo` | Conta sobre um número, valor em R$ ou tempo | número, dinheiro ou duração |
| `percentual` | Parte ÷ total × 100. A parte é um filtro extra (`parte`) e a resposta traz `base` e `parte` | não usa |

Filtros: até 5, com `igual`, `diferente`, `contem`, `maior` e `menor`. Em campos de tempo (duração), o valor do filtro vai em **minutos**.

Períodos: `hoje`, `ontem`, `7d`, `30d`, `90d`, `mes`, `mes_passado`, `ano`, `tudo` e `personalizado` (`de`/`ate`, até 366 dias). Com `comparar`, o resultado traz `anterior`, que é o período anterior de mesmo tamanho. Em `mes`, `mes_passado` e `ano`, o período anterior é o mês ou o ano anterior.

Agrupar (`agrupar_por`): por tempo (`dia`, `semana`, `mes`, `hora`, `dia_semana`) ou por qualquer campo de categoria. No agrupamento por categoria, ficam as maiores (10, ou o `limite` pedido, de 1 a 50) e o resto vira "Outros". `acumulado` soma os pontos ao longo do tempo e só vale para `contagem` e `soma` agrupadas por dia, semana ou mês.

Quando a fonte não tem nenhum registro, a resposta vem com `sem_dados: true` e `valor: null`. O Início mostra "sem dados", não 0.

## Fontes de dados

"Área" é a área de permissão (Usuários e funções) exigida para usar a fonte. **Conta** quer dizer que a fonte é calculada no número escolhido (Número 1, Número 2...). **Empresa** quer dizer que a fonte é a mesma para todos os números.

| Fonte | O que é | Área | Data usada no período | Campos |
|---|---|---|---|---|
| `mensagens` | Mensagens recebidas e enviadas no WhatsApp do número | conversas, conta | data da mensagem | direção, tipo de conversa, mídia, conversa |
| `respostas` | Cada vez que uma conversa de trabalho que esperava foi respondida. Conta só das 8h às 20h | conversas, conta | hora da resposta | tempo (duração), conversa, tipo de conversa |
| `contatos_novos` | Contatos cuja primeira mensagem caiu no período | conversas, conta | primeira mensagem | conversa |
| `conversas` | Situação atual da lista de conversas | conversas, conta | — (agora) | tipo, esperando, espera (duração), não lidas, etiqueta, arquivada, silenciada, fixada, status da ficha, conversa |
| `comprovantes` | Possíveis comprovantes de pagamento (Pago?) | conversas, conta | hora do comprovante | conferido, tipo, conversa |
| `fichas` | Fichas de clientes das conversas | contatos, conta | — | status, plano, valor (R$), vencimento, empresa |
| `agendadas` | Mensagens agendadas | conversas, conta | horário programado | status, conversa |
| `lembretes` | Lembretes "sem resposta" ativos | conversas, conta | — | vencido, conversa |
| `cadencias` | Cadências de acompanhamento | automações, conta | criada em | status, passos enviados, passos |
| `automacoes` | Execuções de automações | automações, conta | quando rodou | automação, gatilho, resultado, passos |
| `campanhas` | Envios de campanhas | campanhas, conta | data do envio | campanha, status |
| `atendimentos` | Uma linha por conversa que recebeu mensagem no período. Resolvida = respondida depois ou marcada como resolvida | conversas, conta | última mensagem recebida | resolvida, situação, tipo de conversa, conversa |
| `crm_oportunidades` | Negócios do funil do CRM (sem os arquivados) | crm, conta | criada em | etapa, funil, situação (Aberta/Ganha/Perdida), responsável, motivo de perda, valor (R$) |
| `crm_clientes` | Clientes do CRM | crm, conta | cadastrado em | origem, responsável, empresa |
| `crm_tarefas` | Tarefas do CRM | crm, conta | criada em | concluída, atrasada, prioridade, responsável |
| `crm_propostas` | Propostas comerciais | crm, conta | criada em | status, valor (R$) |
| `reunioes` | Reuniões da agenda (cada pessoa vê as agendas que pode ver) | livre, conta | início | status, agenda, duração |
| `agentes` | O que os agentes de atendimento fizeram com cada mensagem | gestor, conta | hora | agente, status, respondeu |
| `ia_uso` | Chamadas à IA por recurso e provedor, sem conteúdo de conversa | ia (gestão), conta | dia | recurso, provedor, chamadas, sucessos, tokens de entrada e saída |
| `financeiro` | Contas a pagar e receber | financeiro, empresa | vencimento | tipo, situação, atrasado, categoria, valor, baixado |
| `financeiro_baixas` | Dinheiro que entrou ou saiu de verdade (baixas) | financeiro, empresa | data do pagamento | tipo, forma, categoria, valor |
| `estoque_produtos` | Produtos em estoque agora | estoque, empresa | — | categoria, depósito, ativo, abaixo do mínimo, saldo, preço, valor em estoque |
| `estoque_movimentos` | Entradas e saídas de estoque | estoque, empresa | data do movimento | direção, tipo, motivo, produto, quantidade |
| `notas_fiscais` | Notas fiscais (NF-e, NFC-e, NFS-e) | nota fiscal, empresa | emissão | tipo, situação, total |
| `conteudo` | Calendário de conteúdo do Marketing (cada pessoa vê o seu) | campanhas, empresa | data planejada | canal, formato, status |

A lista completa, com os rótulos e as opções de cada campo, vem de `GET /api/metricas/catalogo`.

### Fontes que ficaram de fora

- **Anúncios e redes sociais (Meta, Google, LinkedIn)**: os números vêm de APIs externas, ao vivo. Calcular métrica a partir deles faria uma chamada externa a cada card.
- **Relatórios salvos e conexões do Marketing, mapas mentais**: são configurações, não registros que se contem.
- **Eventos do WhatsApp oficial e webhooks de integrações**: não ficam guardados de forma que dê para contar por período.
- **Velocidade de vendas** e **entregues/lidas de campanha**: o CRM não guarda o histórico de mudança de etapa, e as campanhas não guardam a confirmação de entrega e leitura. Os modelos prontos correspondentes não foram criados.

## Modelos prontos

Primeiro passo de **+ Nova métrica**. O Início testa cada modelo antes e esconde os que não têm dados ou que a pessoa não pode ver.

| Modelo | Configuração |
|---|---|
| Conversas por dia | `mensagens`, conversas diferentes recebidas, 30 dias, por dia, comparando com o período anterior (linha) |
| Tempo de primeira resposta | `respostas`, mediana do tempo, 30 dias, por dia, comparando (linha) |
| Atendimento resolvido | `atendimentos`, percentual com parte `resolvida = Sim`, 30 dias, por dia |
| Funil de vendas | `crm_oportunidades` abertas por etapa: quantidade e valor somado (dois cards de barras) |
| Conversão do funil | `crm_oportunidades`, percentual com parte `situacao = Ganha`, 90 dias, mostrando a base |
| Receita recebida no mês | `financeiro_baixas` do tipo Recebimento, soma do valor, este mês, acumulado. Nunca usa o valor do funil |

## API

| Rota | Uso |
|---|---|
| `GET /api/metricas/catalogo` | Fontes, medidas, períodos, visuais, modelos e limites que a pessoa pode usar |
| `POST /api/metricas/calcular/<fonte>` | Calcula uma métrica. Corpo: a configuração (`{"fonte": "...", "medida": "...", ...}`) |
| `GET /api/metricas/painel` | Arrumação do Início desta pessoa (ou a padrão) |
| `POST /api/metricas/painel` | `{"acao": "salvar", "quadros": [{"id","nome","cards"}], "ativo": "id"}`, `{"acao": "salvar", "cards": [...]}` (troca os cards do quadro aberto, formato antigo), `{"acao": "salvar", "ativo": "id"}` (só lembra o quadro aberto) ou `{"acao": "restaurar"}` |

O painel só usa GET e POST. Por isso, o "PUT" da arrumação é o `POST` com `acao`.

Cada card salvo tem `id`, `tipo` (`padrao` ou `metrica`), `titulo`, `oculto` e a posição na lista. Os cards do tipo `metrica` também têm `config`, `visual` (`numero`, `linha`, `barras`, `pizza`, `lista`) e `tamanho` (`p`, `m`, `g`). Os cards `padrao` são os que o Início já mostrava (esperando, não lidas, recebidas, enviadas, lembretes, Pago?, cadências). Eles continuam sendo calculados pelo próprio Início, e a arrumação só muda a ordem e a visibilidade deles. Cada card também aceita `largura` (1 a 4 colunas) e `altura` (`c`, `n`, `a`); sem eles vale o tamanho de sempre. Limites: 12 quadros, 40 cards por quadro, nome do quadro com até 30 letras (caracteres de controle e `<` `>` são removidos).

Itens `padrao` têm `forma` `card` (número no topo) ou `bloco` (seção inteira: fila, tempos, ranking, relatório, rascunhos, comprovantes, sem resposta, agendadas, campanhas, avisos de cadências, atalhos). Cards ficam numa faixa no topo; blocos ficam numa grade de 2 colunas (1 coluna em tela estreita). O catálogo traz `padrao` com `chave`, `titulo`, `tema`, `forma` e `descricao`, e a lista `temas`.

O `GET /api/metricas/painel` devolve `quadros` (lista de `id`, `nome`, `cards`), `ativo` (o último quadro aberto), `cards` (os do quadro aberto, para clientes antigos), `configurado`, `padrao`, `sugestao` e `atualizado`. Quem nunca salvou recebe `configurado: false` e `cards: []`, e o Início mostra a galeria de boas-vindas. `sugestao` é a arrumação recomendada para a função da pessoa. Cada arrumação salva guarda `versao`; arrumações antigas (sem versão 2) ganham os blocos novos no fim, visíveis, para nada sumir. Uma arrumação salva antes dos quadros (só `cards`) vira o quadro `principal`, chamado "Principal", na leitura. `restaurar` apaga todos os quadros e volta ao começo vazio.

Exemplo de cálculo:

```json
POST /api/metricas/calcular/crm_oportunidades
{"fonte": "crm_oportunidades", "medida": "percentual",
 "parte": [{"campo": "situacao", "op": "igual", "valor": "Ganha"}], "periodo": "90d"}
```

## Permissões, números e limites

- A portaria (`acessos.py`) confere a área da fonte pela rota `/api/metricas/calcular/<fonte>`. Quem não tem acesso à área recebe 403, e a fonte não aparece no catálogo.
- O CRM respeita o escopo da função. Quem vê "só o dele" conta só os próprios clientes, negócios, tarefas e propostas. Fontes assim (CRM e reuniões), para pessoas com escopo restrito, funcionam só no número principal por enquanto. Nos outros números elas respondem 403 com uma explicação.
- **Multiconta**: catálogo, arrumação e fontes da empresa ficam no painel central. As fontes de conta são encaminhadas ao processo do número escolhido no seletor (Número 2 etc.).
- **Arrumação**: cada pessoa tem a sua, guardada em `painel/metricas_painel.json`. Cards de áreas a que a pessoa perdeu acesso ficam guardados, mas não aparecem.
- **Custo**: resultados ficam em cache por 60 segundos. No máximo 3 cálculos rodam ao mesmo tempo. Cada cálculo lê até 200 mil linhas. Acima disso, o resultado sai marcado como parcial. Um gráfico por tempo tem até 400 pontos.
