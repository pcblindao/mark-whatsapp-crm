# Mesma imagem para matriz, conta2 e clientes

## Inventário

`markctl inventario --repo /caminho/do/clone --ref origin/main` lista cada
contêiner do CRM, inclusive parados e entradas do registro sem contêiner.
Mostra a referência efetivamente usada pelo Docker, o ID imutável local da
imagem, os digests de repositório quando disponíveis e a versão declarada
no painel. Compara o código que o serviço usa com o Git, ignorando CRLF em
arquivos de texto e preservando os bytes dos arquivos binários. O JSON
mostra correspondência por arquivo e por painel. O escopo é a união dos
arquivos rastreados nas referências consultadas em `painel/`, mais o
marcador de versão gerado pela imagem. O marcador é exibido separadamente
do resultado da comparação. O comando inclui a revisão atual do clone e
tenta resolver as revisões sugeridas pela tag, pelo marcador e pelo rótulo
OCI. Use `--ref` repetidamente para consultar outras versões locais.

O comando só consulta o Docker e o Git local. Para disponibilizá-lo no
host após integração, instale o `markctl` e
`saas/host/inventario.py` em `/usr/local/bin` e `/usr/local/lib/markcrm`
respectivamente. A instalação desses dois arquivos não exige reiniciar
os serviços. O inventário contém nomes internos de instâncias.

## Como ler o resultado do inventário

Antes da troca, compare cada painel com a versão de destino e separe os
arquivos em três grupos:

- **Conteúdo anterior encontrado no Git:** compatível com atraso de versão.
- **Ausentes:** recursos que o painel ainda não recebeu.
- **Diferença sem equivalente encontrado:** pode ser um ajuste feito direto
  no servidor. Revise cada arquivo no ensaio antes de decidir o que deve
  entrar no código comum.

O marcador de versão do painel pode não corresponder ao código em uso.
Confie na comparação dos arquivos. Os diretórios e bancos de cada conta
são distintos.

## Roteiro de troca

### Atualização dos painéis pelos volumes

Na matriz que ainda usa a imagem legada, publique `iniciar.py` no
diretório `migracao-runtime` após conferir os dois painéis persistidos.
Substitua o arquivo atomicamente, preservando o dono e as permissões.
O arquivo fica na montagem do contêiner e entra em uso na próxima
inicialização. Os painéis continuam sendo publicados nos seus próprios
volumes. Use o mesmo inicializador se precisar repor arquivos de painel.

### Troca para a imagem unificada

1. **Um artefato.** Após integrar as mudanças, gere a imagem uma vez para
   o commit aprovado. Use uma tag imutável e o rótulo
   `org.opencontainers.image.revision` com o commit completo. Registre o
   ID retornado por `docker image inspect -f '{{.Id}}' "mark-crm:$VERSAO"`.
   Use esse ID nas etapas seguintes.
2. **Ensaio.** Em ambiente isolado, teste login das duas contas, permissões,
   mídia, configuração do painel e uma troca seguida de retorno. Com bases
   SQLite de ensaio, verifique que a ponte anterior ainda reabre os bancos
   depois da ponte nova. Use números de teste para reconexão e mensagens.
   Evite iniciar duas pontes com a mesma sessão. Se houver migração
   incompatível, prepare recuperação de dados e reconciliação dos eventos
   antes de aprovar a troca.
3. **Piloto.** Rode o modo `clientes` com apenas o slug do piloto. Confirme
   login, WhatsApp, leitura de conversas e a imagem no inventário. O
   comando delega ao `markctl atualizar` com retorno e manifesto habilitados.
4. **Matriz e conta2.** Depois de o responsável pela operação aprovar a janela, rode
   `planejar` e então `aplicar` para a matriz. O script exige o layout e
   os arquivos do runtime legado inspecionados. Gera uma cópia prévia,
   guarda separadamente o código dos dois painéis e recria o contêiner. A
   imagem passa a fornecer o código para os dois painéis e os binários
   das duas pontes. Cada ponte continua na sua pasta e no seu banco de
   sessão existente. O script espera o login em 8780 e 8781 e compara as
   sessões e as conexões QR com o estado anterior. Depois confira os dois
   painéis, Caddy, conta escolhida, filas e tráfego com números autorizados.
5. **Demais clientes ativos.** Repita o modo `clientes` com os slugs
   aprovados, em lotes pequenos. A primeira falha interrompe o lote.
   Mantenha clientes suspensos parados e atualize-os na reativação.
   Atualize a versão padrão de novos clientes depois da promoção e corra o
   inventário novamente.

```bash
FERRAMENTA=saas/matriz/migracao/unificar-imagem.py
sudo python3 "$FERRAMENTA" clientes "$MATRIZ" --cliente "$PILOTO" --versao "$VERSAO" --id "$ID" --confirmar "$MATRIZ"
sudo python3 "$FERRAMENTA" planejar "$MATRIZ" --versao "$VERSAO" --id "$ID"
sudo python3 "$FERRAMENTA" aplicar "$MATRIZ" --versao "$VERSAO" --id "$ID" --confirmar "$MATRIZ"
sudo python3 "$FERRAMENTA" clientes "$MATRIZ" --cliente "$CLIENTE" --versao "$VERSAO" --id "$ID" --confirmar "$MATRIZ"
```

Rode o script com os arquivos `worker.py`, `iniciar.py` e `iniciar-unificado.py` do
mesmo checkout, no mesmo diretório. A revisão de permissão e a aprovação da
janela são responsabilidade de quem opera a publicação.

**Retorno.** O script tenta retornar automaticamente se a recriação da
matriz ou as checagens falharem. Há também o modo `voltar` com o registro
privado da tentativa. Ele repõe a tag, os arquivos dos dois painéis e a
ponte legada. A inicialização de retorno preserva os arquivos restaurados
em vez de sobrescrevê-los com a imagem antiga. O runtime original fica
guardado. Os bancos e sessões continuam nos volumes. Se os dados mudaram
de forma incompatível, avalie o backup e as mensagens novas antes de
restaurá-los.

```bash
sudo python3 "$FERRAMENTA" voltar "$MATRIZ" --registro "$REGISTRO_DA_TROCA" --confirmar "$MATRIZ"
```

**Janela estimada, sem medição em produção.** Reserve 15 minutos depois do
backup e da preparação. Estime 1 a 3 minutos de indisponibilidade para
recriar a matriz e reconectar as pontes QR. A espera por prontidão usa até
três minutos por tentativa, mais a duração da recriação e das chamadas em
andamento. Uma tentativa com retorno pode consumir 5 a 10 minutos. O
backup roda antes da pausa. Cronometre o ensaio para ajustar a janela.
