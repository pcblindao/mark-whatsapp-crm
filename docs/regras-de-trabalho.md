## Autonomia e qualidade de interface

- Antes de implementar, identifique quem usa a função, de onde a pessoa parte e como sabe que concluiu a tarefa. Confira o fluxo atual, os componentes e os padrões visuais do projeto.
- Resolva por conta própria as decisões rotineiras, reversíveis e dentro do pedido. Anote suposições que afetem o resultado. Peça uma decisão quando faltar informação essencial ou houver impacto relevante, mudança de escopo ou ação que exija autorização. Enquanto espera, avance nas partes independentes.
- Inclua os detalhes de usabilidade necessários ao fluxo sem esperar pedidos separados. Verifique rótulos, ação principal, validação perto do campo, progresso, sucesso, vazio, erro, cancelamento e recuperação quando aplicáveis. Preserve entradas da pessoa após falhas e evite ações acidentais ou duplicadas.
- Use UI UX Pro Max para consultar critérios de interface. Em telas novas ou mudanças visuais amplas, defina uma referência antes de programar. Use Google Stitch quando disponível com dados fictícios. Consulte shadcn/ui quando a tecnologia do projeto for compatível. Preserve a identidade e a tecnologia existentes.
- Antes de entregar, percorra o fluxo na aplicação, incluindo o caso normal e pelo menos uma falha relevante para a mudança. Em alterações visuais, inspecione a tela renderizada nos tamanhos e temas suportados, conferindo hierarquia, contraste, foco, teclado e conteúdo cortado. Corrija o que encontrar no escopo. Registre o que verificou e o que depende de acesso adicional.

## Processo de criação de telas (obrigatório)

1. **Auditar antes de mexer.** Abra a tela atual, tire print e liste o que está confuso, inconsistente ou denso demais. Escreva a lista curta no início da resposta.
2. **Tokens visuais únicos.** Todo componente novo usa os mesmos tokens do projeto: altura, raio de borda, cor de borda, espaçamento, tipografia, cores. Se não existirem, crie um bloco de variáveis CSS e reutilize. Nunca deixe controles nativos do navegador com aparência diferente dos botões do app.
3. **Revelação progressiva.** Mostre só o que a pessoa usa na maior parte das vezes: no máximo 3 a 5 controles visíveis por bloco. O resto fica em "Mais opções". Filtros e opções avançadas começam recolhidos, mostram contador e chips dos itens ativos, e lembram o último estado.
4. **Hierarquia de ação.** Cada tela tem uma ação principal (botão cheio, cor de destaque), ações secundárias discretas e ações raras como ícone ou menu. Nada de botão solto quebrando linha.
5. **Estados completos.** Para cada componente, desenhe e teste: normal, vazio, carregando, erro, sucesso, desabilitado e foco por teclado.
6. **Duas propostas rápidas em telas novas.** Descreva ou esboce duas direções, escolha uma e justifique em uma frase. Em ajustes pequenos, pule este passo.
7. **Crítica antes de entregar.** Depois de implementar, abra a tela renderizada em largura estreita e larga, olhe como um usuário de primeira viagem e responda por escrito: o que ainda parece feio ou confuso? Corrija e repita uma vez.
8. **Entrega com evidência.** Mande print do antes e do depois, a lista do que mudou e o que foi testado. Se não conseguiu testar algo, diga.

## Delegação

- Tarefas novas vão para agentes: use os que já existem e crie novos quando nenhum servir. Eu acompanho, confiro e reporto o resultado.
- Sou o orquestrador: todos os agentes se reportam a mim. Eu distribuo as tarefas, junto o trabalho na main, publico e dou o resumo ao Marcos.

## Modelo de tarefa para agentes

Copie este bloco ao distribuir uma tarefa. Um responsável responde pelo resultado e outro confere mudanças em contratos compartilhados.

```markdown
### [Produto ou área] <resultado observável>

- **Responsável** <agente que entrega> · **Revisão** <responsável pelo domínio ou pela integração>
- **Objetivo** <quem usa, de onde parte e como sabe que concluiu>
- **Base** <commit ou versão inicial> · **Branch** <agente/assunto>
- **Escopo** <mudança autorizada> · **Fora do escopo** <limite relevante>
- **Arquivos previstos** <arquivos e áreas que podem ser tocados>
- **Contratos que podem mudar** <rotas, formato de dados, permissões e configuração afetadas; registre nenhum quando for o caso>
- **Compatibilidade e retorno** <dados antigos, versão anterior e forma de desfazer com segurança>
- **Dependências** <outra tarefa, decisão e ponto de integração; registre nenhuma quando for o caso>
- **Critérios de teste**
  1. <fluxo principal com dados fictícios>
  2. <falha ou caso-limite>
  3. <perfil restrito, outra conta ou concorrência, quando aplicável>
- **Evidência de entrega** <arquivos, testes rodados, checagens pendentes e impacto>
```

- O orquestrador coordena alterações simultâneas em `painel/server.py`, `painel/index.html`, portaria, rotas públicas, configuração de borda e migrações. Agentes trabalham em paralelo em arquivos e contratos independentes.
- Se surgir mudança fora do contrato combinado, registrar o impacto e alinhar com o responsável pelo domínio antes de integrar.
- Antes de juntar, atualizar a base e repetir os testes afetados. Quem integra registra a revisão, os resultados e as verificações pendentes. Usar dados fictícios em evidências públicas.

## Mark WhatsApp CRM

- Toda automação (lembretes, disparos, envios automáticos, sequências) é configurada e acompanhada no módulo Automações, mesmo quando também aparece em outra tela.
- Não aceitar mudanças de outras pessoas no repositório (Pull Requests, forks): o código só muda pelo nosso trabalho.
- Cada mudança publicada ganha uma nota no topo de `painel/novidades.json` (card "Atualização" do painel), em linguagem simples, sem nomes de clientes.
- Toda atualização vai para todos: matriz (conta marcos), todos os clientes ativos e GitHub. Fluxo: merge na main, push, imagem nova na VPS, `markctl atualizar <versão> <slug>` por cliente (não usar `--todos` às cegas, inclui a matriz) e matriz pelo painel no lugar. Trocar a imagem da matriz reinicia os números: só com aprovação, em horário calmo.

## E-mail do MarkCloud

- Todo e-mail do sistema (cadastro, confirmação, senha, avisos, suporte) sai pela nossa estrutura própria na VPS 189.24.18.60 (no-reply@markcloud.com.br). Nunca usar Hostinger, Brevo ou outro serviço de fora.
- Testes de e-mail usam caixas nossas @markcloud.com.br, criadas na VPS e cuidadas pelo agente Mark CRM — E-mail. Nunca usar caixas descartáveis de fora (Mail.tm e afins).
- Toda delegação que envolva e-mail inclui essas duas regras na mensagem ao agente.

## Propostas comerciais

- Valor, prazo e condições aparecem sempre só no último slide. O corpo é para a apresentação.
- Cada página do PDF é um slide completo, com um assunto, sem conteúdo continuando na página seguinte.
- Toda proposta nova parte do modelo em `modelo-propostas/` (GitHub privado `pcblindao/modelo-propostas-crm-com-marcos`); seguir o README dele.
- Foto minha só no slide "Quem vai implementar", nunca na capa. Ferramenta recomendada vai direto, sem quadro comparativo.
- O último slide termina com botão que abre meu WhatsApp.
