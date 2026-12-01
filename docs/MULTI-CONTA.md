# Vários números no mesmo painel (em homologação)

A instalação padrão configura **um** número. Usar mais de um exige configuração manual e ainda não é indicado para produção.

## Funcionamento

Cada número adicional precisa do seu próprio processo de ponte e de painel, com pasta de dados e portas separadas, escutando apenas em `127.0.0.1`. O painel principal encaminha as chamadas para a conta escolhida no seletor do topo.

No painel principal, as contas adicionais são informadas no `.env`:

```ini
PAINEL_ACCOUNT_BACKENDS_JSON={"conta-2":"http://127.0.0.1:8781"}
PAINEL_ACCOUNT_NAMES_JSON={"principal":"Número principal","conta-2":"Segundo número"}
```

Somente endereços locais são aceitos. Estoque e financeiro são da empresa e ficam sempre no painel principal.

## Limites

- A imagem Docker não provisiona o segundo par de processos automaticamente.
- A entrega real de mensagens por um segundo número ainda não foi homologada nesta distribuição.
