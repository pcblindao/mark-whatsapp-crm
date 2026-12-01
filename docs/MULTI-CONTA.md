# Múltiplos números no mesmo painel

O mesmo endereço do painel atende mais de um número. O seletor no topo troca a conta ativa e recarrega a página para limpar cartões, cache e pedidos da conta anterior. `+ Adicionar número` seleciona o segundo espaço e abre o QR.

## Funcionamento

O painel principal roteia chamadas `/api/*` por `X-WhatsApp-Account-ID` ou `account_id`. Os processos auxiliares só escutam em `127.0.0.1`. Uma conta desconhecida recebe 404; identificadores divergentes entre cabeçalho e URL recebem 409. Cada processo usa um banco de mensagens, sessão WhatsApp, CRM, transcrições e diretório de arquivos próprio. O armazenamento da conta principal nunca foi copiado para a segunda.

## Limites

A criação de um terceiro espaço exige provisionar outro par de processos e diretórios; o botão usa o espaço vazio já configurado. O pareamento efetivo depende de escanear o QR no telefone. O notificador e o transcritor em segundo plano continuam lendo somente a conta principal; a adaptação deles é uma tarefa separada. O envio de arquivo de 2 GB e a entrega real por um segundo número não foram testados.
