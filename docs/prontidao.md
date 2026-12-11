# Prontidão dos números de WhatsApp

No host, `markctl saude` escreve um objeto JSON na saída padrão e um resumo por painel na saída de erro. Para a coleta por SSH a cada cinco minutos, use `markctl saude --json`. O código de saída é a maior gravidade entre os painéis. Uma falha de transporte SSH precisa de um alerta próprio no coletor externo.

| Sinal | Atenção (1) | Problema (2) |
| --- | --- | --- |
| QR desconectado, trabalho pendente na bridge ou atraso de campanha/webhook | 5 min | 15 min |
| Disco do sistema de arquivos que contém o volume | 85% | 95% |
| Bridge sem resposta | Primeira observação | 15 min observados |
| Painel sem resposta válida | | Após uma nova tentativa dentro do prazo |
| API oficial | Configuração pendente, teste com erro ou nenhum evento confirmado | |
| Falha parcial de leitura | Identifica a medição afetada | |

Com todos os sinais normais, o comando sai com 0. Exemplo fictício de resumo:

```text
matriz/principal  ok
matriz/conta2  problema  número ...1234 desconectado há 25 min
loja/principal  atenção  disco 90%
```

O host consulta `GET /api/prontidao` por `docker exec` nas contas ativas do registro. O modelo da matriz identifica o segundo processo na porta 8781. A porta principal é 8780. Até oito consultas rodam em paralelo com um prazo global de oito segundos para sondar. Contas que ultrapassam o prazo aparecem como problema. O comando só lê e não requer um agendador na VPS.

Cada painel informa os números QR configurados, o cadastro oficial e as filas de campanhas e webhooks do próprio processo. O painel principal pode incluir o QR da conta2 quando esse número também consta entre seus canais. `medido_em`, `desde` e `ultimo_evento` são horários Unix em segundos. Uma desconexão usa o horário da bridge quando disponível. Para uma bridge inacessível, a duração começa na primeira consulta que viu a falha. Essa memória é renovada com o processo do painel.

A atividade oficial é o último evento aceito para o número. Um longo intervalo sem tráfego, por si só, não gera alerta. A fila de campanha mede o atraso após o horário previsto. A fila de webhooks mede a espera até o laço retirar o item. Uma bridge atualizada fornece a idade do trabalho mais antigo em processamento e o horário do último evento de mensagem ou recibo. Se a bridge ainda não forneceu um evento, o painel usa a data da última mensagem gravada por ordem de inserção e identifica a fonte no JSON. Em bridges anteriores, a idade da fila fica `null`. Zero representa uma fila medida sem atraso. O percentual do disco reflete a ocupação do sistema de arquivos compartilhado.

## Instalação pelo responsável pela publicação

Os instaladores copiam `saas/bin/markctl` para `/usr/local/bin/markctl` e `saas/host/saude.py` para `/usr/local/lib/markcrm/saude.py`. Em um host existente, esses são os dois arquivos da mudança no host. A imagem e as duas cópias do painel da matriz precisam incluir `painel/saude.py` e o registro da rota em `server.py`. A telemetria adicional da bridge entra quando o responsável atualizar o binário em janela autorizada.

Por padrão, a rota aceita uma conexão direta de loopback com Host local. Para acesso por cabeçalho, o operador pode gerar uma chave aleatória de 32 bytes no host, fornecer seu valor hexadecimal como `MARK_SAUDE_CHAVE` no ambiente do painel e usar `X-Mark-Saude` sobre HTTPS. O comando por SSH funciona sem essa chave. A rota responde 403 para acesso externo sem a chave, 503 para problema e 200 para ok ou atenção. O corpo diferencia as três situações. `/api/vivo` continua sendo a verificação do processo.
