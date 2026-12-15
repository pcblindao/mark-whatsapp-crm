---
titulo: Como criar uma automação de lembrete de retorno
descricao: Monte um fluxo que avisa no painel quando uma conversa de orçamento fica esperando resposta.
categoria: Automações
formato: Aula passo a passo
data: 2026-12-10
imagem: automacao
alt: Fluxo fictício com gatilho de cliente sem resposta, condição de etiqueta e aviso no painel.
capa: Automatize | seus lembretes
relacionados: organizar-conversas, agenda-financeiro
---
Neste exemplo, o painel avisa a equipe quando um cliente passa 24 horas sem responder a um orçamento. O aviso ajuda a equipe a lembrar do retorno.

## 1. Crie um fluxo do zero

Abra **Automações** e entre em **Fluxos**. Clique em **Criar fluxo** e escolha **Começar do zero**. Use um nome como **Retorno de orçamento**.

## 2. Escolha quando o aviso deve acontecer

Em **QUANDO**, selecione **Cliente sem resposta há X horas** e coloque **24**. Em **SE**, escolha **Etiqueta da conversa** e use a etiqueta **Orçamento enviado**. Marque uma conversa de teste com essa etiqueta antes de testar.

## 3. Adicione o aviso no painel

No caminho **Sim** da condição, adicione **Avisar no painel**. Escreva um texto curto, como **Confira se já é hora de retomar o orçamento**. Assim, a equipe sabe o que precisa revisar.

## 4. Teste e confira o histórico

Use **Testar com uma conversa** e escolha um contato de teste. Confira se o fluxo segue o caminho esperado. Salve e ligue o fluxo quando estiver satisfeito. Depois, acompanhe os registros em **Histórico deste fluxo**.

## Dicas

- Para marcar uma única mensagem enviada, abra a setinha da mensagem e escolha **Lembrar se não responder**.
- Para avisar um cliente antes de uma reunião, use **Automações** e abra **Lembretes de reunião**.
