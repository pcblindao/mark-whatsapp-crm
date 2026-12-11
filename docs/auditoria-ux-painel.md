# Auditoria de UX do painel

A revisão da versão `690c56f` encontrou dois ajustes P1. O texto branco de ações no tema escuro tem contraste abaixo da meta e o calendário usa elementos clicáveis que não entram na navegação pelo teclado.

A auditoria avaliou código, textos e estilos de Conversas, CRM, Contatos, Agenda, Configurações e SaaS. As medidas e as interações descritas abaixo vêm das regras do código. Os fluxos autenticados, a experiência de toque e a ordem completa de foco precisam de conferência com dados fictícios antes da implementação.

## P1 · Impede acesso à ação ou à informação

| Tela e achado | Impacto | Ajuste e conferência |
| --- | --- | --- |
| **Conversas, CRM e Agenda.** `#oficial-rodape .pill.prim`, `.primary` e `#ag-btn-nova` combinam branco com `--verde`. A mesma combinação também aparece em `#dlg2-ok`. No escuro ela mede **3,03:1**. [Painel](../painel/index.html#L306) · [CRM](../painel/crm_modulo.tpl#L7) · [Agenda](../painel/index.html#L13697) | Rótulos como **Escolher modelo** e **Nova reunião** ficam difíceis de ler. | Aplicar o texto de ação por tema. Conferir 4,5:1 no estado normal e ao apontar. O SaaS já usa uma cor de texto que varia por tema nos botões dentro de `#saas-painel`. |
| **Agenda.** Blocos de reunião, itens de mês e o acesso a reuniões adicionais são `div` com clique. [Calendário](../painel/index.html#L13854) · [Ações](../painel/index.html#L13895) | Quem navega por teclado não chega a essas reuniões nas visões de dia, semana e mês. | Usar botões nas reuniões e no botão de itens adicionais. Dar nomes com hora e título e devolver o foco ao voltar da ficha. Conferir Tab, Enter e retorno nas três visões. |

## P2 · Aumenta esforço ou dificulta recuperar a tarefa

| Tela e achado | Impacto | Ajuste e conferência |
| --- | --- | --- |
| **Conversas.** A busca sem resultados informa o termo, sem ação de recuperação no estado. [Estados de Conversas](../painel/index.html#L2453) | Com busca e filtro ativos juntos, a pessoa precisa descobrir qual condição removeu as conversas. | Mostrar filtros ativos nesse estado e incluir **Limpar busca**. Preservar o filtro de leitura quando a ação limpar apenas o texto. |
| **Conversas.** A troca para modelo aprovado tira o campo de texto do rodapé quando o prazo acaba. A orientação tem `aria-live=off`. [Rodapé oficial](../painel/index.html#L1726) · [Prazo](../painel/index.html#L2167) | A ação que permite responder muda durante o atendimento. A mudança pode passar despercebida pelo teclado ou leitor de tela. | Anunciar uma vez a mudança de estado e manter o botão **Escolher modelo** junto da orientação. Testar o momento da virada com foco no campo. |
| **CRM.** A coluna do funil tem rolagem vertical própria, o quadro tem rolagem lateral e o cartão abre **Editar / mover** para mudar etapa sem arrastar. [Estilos do funil](../painel/crm_modulo.tpl#L8) · [Cartão](../painel/crm_modulo.tpl#L150) | No celular há mais gestos para localizar um cartão e movê-lo. A alternativa ao arraste fica dentro da edição. | Oferecer **Mover etapa** no cartão e testar uma coluna por vez no celular. Conferir oportunidade longa, última coluna e retorno do foco. |
| **Contatos.** O botão novo e o botão de atualizar medem 34 px. Os seletores compactos medem 28 ou 32 px. A escolha entre **Minha agenda**, **Todos os contatos** e **Vinculados ao CRM** fica em Mais filtros. [Estilos](../painel/index.html#L210) · [Filtros](../painel/index.html#L1657) | A densidade torna o toque menos preciso e o alcance da busca fica menos evidente. | Mostrar a lista ativa perto da busca. Usar alvos de 44 px no celular e manter filtros ativos e **Limpar filtros** acessíveis sem reabrir o painel. |
| **Agenda.** Criação de reunião, conexão ao Google e compartilhamento disputam espaço no cabeçalho. O vazio orienta a criar reunião apenas na visão de lista. [Cabeçalho](../painel/index.html#L13697) · [Vazio](../painel/index.html#L13882) | Na primeira visita, a pessoa precisa entender a conexão e descobrir como começar. | Dar destaque a **Nova reunião**. Mostrar o estado da conexão ao lado da ação correspondente. Oferecer **Nova reunião** também quando a visão de calendário estiver vazia. Conferir celular com e sem conexão. |
| **Configurações.** A tela reúne preferências deste aparelho, integrações e controles da conta. Há ações genéricas **Configurar** para integração e recuperação. [Preferências e integrações](../painel/index.html#L4847) | O alcance de uma mudança e o estado atual de cada opção ficam difíceis de reconhecer. | Identificar **Neste aparelho** e **Para a conta**. Mostrar conexão, erro ou falta de permissão na própria linha e usar botões com objeto, como **Configurar recuperação**. |
| **SaaS.** Os diálogos de suspensão e exclusão usam o mesmo tratamento principal em suas ações de confirmação. [Confirmações](../painel/saas.html#L348) | A aparência não ajuda a distinguir um bloqueio reversível de uma exclusão. | Aplicar ação de perigo à exclusão, com nome da conta e efeito visíveis. Manter o fluxo de identidade, cópia de segurança e confirmação já presente. Conferir o foco inicial e a leitura em celular. |
| **SaaS.** A lista distingue ausência total de clientes e ausência por filtro, mas o estado só oferece texto. [Lista de clientes](../painel/saas.html#L503) | Para recuperar uma busca sem resposta, o operador precisa voltar aos controles e descobrir o que limpar. | Mostrar **Limpar filtros** no vazio filtrado. Para lista nova, indicar a ação de cadastro disponível ao perfil. |

## P3 · Consistência

| Tela e achado | Ajuste e conferência |
| --- | --- |
| **Contatos e Agenda.** “Minha agenda” também identifica uma lista de contatos. [Contatos](../painel/index.html#L1668) · [Agenda](../painel/index.html#L13878) | Usar **Meus contatos** se descrever o mesmo conjunto. Reservar **Minha agenda** para reuniões. Conferir francês ou outros idiomas somente se o produto passar a oferecê-los. |
| **CRM e SaaS.** Cartões e tabelas usam escalas diferentes para nomes, valores e rótulos. [CRM](../painel/crm_modulo.tpl#L3) · [SaaS](../painel/saas.html#L35) | Usar 14 px no texto, 12 px nos rótulos e números alinhados em colunas. Conferir nome de empresa longo, valor alto e célula vazia. |
| **Configurações, Conversas e SaaS.** Alertas locais, avisos temporários e problemas de carregamento têm tratamentos diferentes. [Painel](../painel/index.html#L555) · [SaaS](../painel/saas.html#L238) | Usar texto persistente para falha que bloqueia a tarefa e aviso breve para sucesso simples. Manter a ação de tentativa próxima de onde ocorreu a falha. |

Consulte a [proposta de sistema de design](design-system.md) para os valores dos temas e as regras dos componentes.
