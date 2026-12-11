# Sistema de design do Mark CRM

Proposta para aproximar Conversas, CRM, Contatos, Agenda, Configurações e SaaS das convenções que o painel já usa. O primeiro ajuste deve garantir que as ações principais sejam legíveis no tema escuro e que reuniões possam ser abertas pelo teclado.

O painel define os temas em `:root`, em `[data-tema=escuro]` e na preferência de cor do sistema. O CRM integrado recebe a preferência do painel e repete a paleta dentro do quadro. O SaaS herda as variáveis do painel. Use esses nomes como referência para os próximos componentes. Veja o [painel](../painel/index.html), o [CRM](../painel/crm_modulo.tpl) e o [SaaS](../painel/saas.html).

## Inventário

A contagem reúne os tratamentos listados na amostra, com modificadores incluídos quando têm aparência ou função própria. Configurações e Agenda estão no arquivo do painel.

| Família | Variações na amostra | Onde aparecem |
| --- | ---: | --- |
| Botão | 9 | Painel com `.pill`, `.pill.prim`, `.ic-bt` e `.bt`. CRM com `.btn` e `.btn.primary`. SaaS com `.botao`, `.botao.prim` e `.saas-discreto`. |
| Campo de texto | 4 | Busca de Contatos, edição de Contatos com `.agenda-campo`, formulário do CRM e controles do SaaS. |
| Seletor | 5 | Contatos com `.sel-pill` de 32 px e `.sel-pill.peq` de 28 px, Configurações com `.cfg-lin select`, filtros do CRM com 38 px e controles do SaaS. |
| Navegação e abas | 4 | Menu principal, menu de Configurações, navegação do CRM e `.saas-tabs`. |
| Cartão | 4 | Oportunidade `.card`, métrica `.metric` do CRM, cartão de reunião e `.cartao` do SaaS. |
| Janela sobreposta | 4 | `#dlg2` compacto, `#dlg2.cfg-full`, diálogo do CRM e diálogos do SaaS. |
| Aviso flutuante | 5 | Painel com `.toast`, `.toast.erro`, `.toast.ok` e `.toast.acao`. CRM com `.toast`. |
| Tabela | 2 | `.table-wrap` do CRM e `.saas-tabela`, que se reorganiza no celular. |
| Lista | 3 | Lista de Conversas, lista de Contatos e cartões de reuniões na Agenda. |
| Selo | 4 | `.oficial-marca` em Conversas, `.tag` do CRM, selo de situação da Agenda e `.marca-situacao` no SaaS. |
| Estado vazio | 4 | `.vazio` do painel, `.empty` do CRM, texto na lista de reuniões e `#saas-estado`. |

Os estilos repetem 8, 10, 12, 14 e 16 px em margens e áreas internas. Os raios variam entre 7, 8, 10, 12 e 16 px. Os rótulos de controles vão de 11,5 a 14 px. Os seletores de Contatos têm 28 e 32 px e o botão principal tem 34 px. O seletor de filtro do CRM chega a 38 px e o rodapé do WhatsApp oficial já usa 44 px. Esses são bons pontos para medir a padronização.

## Variáveis compartilhadas

Os valores atuais do painel estão na tabela. `--sobre-verde` e `--foco` são nomes propostos. O verde de marca permanece como base.

| Uso | Variável | Claro | Escuro |
| --- | --- | --- | --- |
| Fundo externo | `--bg` | `#eae6df` | `#0c1317` |
| Fundo de conteúdo | `--fundo-conv` | `#efeae2` | `#0b141a` |
| Superfície | `--painel` | `#ffffff` | `#111b21` |
| Superfície elevada | `--ele` | `#ffffff` | `#202c33` |
| Seleção e fundo suave | `--sel` | `#f0f2f5` | `#2a3942` |
| Borda decorativa | `--borda` | `#e1e4e7` | `#222d34` |
| Texto | `--texto` | `#111b21` | `#e9edef` |
| Texto de apoio | `--sub` | `#5a6872` | `#97a7b1` |
| Ação principal | `--verde` | `#008069` | `#00a884` |
| Texto da ação principal | `--sobre-verde` | `#ffffff` | `var(--fundo-conv)` |
| Sucesso | `--ok-txt` | `#047857` | `#25d366` |
| Atenção | `--amb-txt` | `#8a5a00` | `#ffc24d` |
| Perigo | `--err-txt` | `#c5221f` | `#f15c6d` |
| Link | `--link` | `#027eb5` | `#53bdeb` |
| Foco | `--foco` | `var(--verde)` | `var(--verde)` |

O texto branco no verde de ação mede 4,89:1 no claro e 3,03:1 no escuro. Com o texto escuro proposto para o botão no tema escuro, a relação sobe para 6,14:1. O texto de apoio em `--painel` mede 5,74:1 no claro e 7,05:1 no escuro. Sucesso, atenção e perigo também passam de 4,5:1 sobre essa superfície. O link claro mede 4,51:1 sobre branco. Confira sua cor sobre qualquer outra superfície antes de reutilizá-la. A borda decorativa é sutil. Onde o contorno for o único limite visível de um controle, use uma borda com contraste suficiente. [WCAG 2.2, contraste mínimo](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)

| Decisão | Valores | Aplicação |
| --- | --- | --- |
| Espaçamento | 4, 8, 12, 16, 24, 32 e 48 px | 4 entre rótulo e campo, 8 entre ações, 12 entre campos, 16 dentro de cartões, 24 a 48 entre regiões. |
| Tipografia | 12, 14, 16, 20 e 28 px. Pesos 400, 600 e 700. | Auxiliar, corpo, destaque, subtítulo e título. Use a fonte atual do painel. |
| Cantos | 6, 10 e 999 px | Controle, cartão ou janela e pílula. |
| Altura de controle | 40 px no computador e 44 px no celular | Mesmo tamanho visual para botão, campo e seletor da mesma barra. Garanta 44 × 44 px para ações de ícone no celular. |
| Elevação | 0, `0 1px 2px #0002` e `0 12px 32px #0004` | Superfície comum, aviso flutuante e diálogo. |

## Componentes base

| Componente | Variações e comportamento | Exemplo |
| --- | --- | --- |
| Botão | Primário, secundário, discreto e perigo. Mostre uma ação primária por região. Preserve o tamanho enquanto executa. Desabilite cliques repetidos e explique indisponibilidade junto ao botão. | **Nova reunião**, **Voltar**, **Atualizar lista**, **Excluir conta**. |
| Campo e seletor | Rótulo visível, ajuda curta e erro junto ao campo. Mantenha o rótulo quando houver texto digitado. Aplique um foco de 2 px e verifique contraste nos dois temas. | **Cidade** com exemplo “Campinas”. |
| Abas e pílulas | Aba muda a seção. Pílula filtra a lista e mostra seleção com texto, relevo ou contorno. A ordem de foco acompanha a ordem visual. | **Clientes** e **Planos** no SaaS. **Com e-mail** em Contatos. |
| Cartão | Cabeçalho, detalhe e ação contextual. Hierarquia igual para cartões do mesmo tipo. Permita quebrar linhas longas. | Oportunidade com nome, valor e etapa. |
| Diálogo | Título, conteúdo e ações. Foco retorna à origem ao fechar. Em ações críticas, mostre nome da conta e efeito e comece pelo botão de voltar. | **Suspender acesso** com efeito e confirmação. |
| Aviso flutuante | Sucesso breve e aviso com ação. Erro importante fica junto da origem até a pessoa agir. Presente estado e feedback também em texto. | “Empresa salva.” ou “Falha ao carregar. Tentar novamente”. |
| Lista e tabela | Use títulos de coluna claros. No celular, converta linhas em cartões com rótulos. Preserve filtros, posição e foco ao voltar de uma ficha. | Clientes com **Plano**, **Situação** e **Ficha**. |
| Selo | Use texto curto com cor de apoio. Diferencie situação de identificação do canal. | **Bloqueado** e **WhatsApp oficial**. |
| Estado da tela | Primeiro uso com ação, lista sem resultado com recuperação, carregamento com texto, erro com tentativa, perfil sem acesso com orientação. | “Nenhum contato com esses filtros. Limpar filtros”. |

## Sequência proposta

1. Corrigir os pares de contraste conhecidos e dar acesso por teclado às reuniões.
2. Usar a Prospecção como referência de lista, filtros, ficha e mensagens de estado. Aplicar as medidas comuns primeiro em Contatos, depois em Agenda.
3. Padronizar o rodapé de Conversas e as ações equivalentes na ficha do CRM. Levar o padrão de diálogo e confirmação para Configurações e SaaS.
4. Conferir cada mudança em 1440 × 900 e 390 × 844, nos dois temas, pelo teclado e por toque. Incluir textos longos e os estados inicial, vazio, carregando, falha e acesso restrito. Checar foco ao abrir e voltar, nomes acessíveis, contraste e alinhamento de campo e botão.

A ordem detalhada e os pontos de partida estão na [auditoria de UX do painel](auditoria-ux-painel.md).
