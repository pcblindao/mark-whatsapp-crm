# Prospecção

O módulo abre em `/?modulo=prospeccao`. A conta consulta um catálogo de estabelecimentos ativos da Receita e guarda a carteira separadamente. Em **Configurações > Acessos**, conceda Prospecção à função do operador. Criar oportunidade, iniciar conversa e usar IA também exigem acesso a esses módulos.

## Carregar o catálogo piloto

Use um recorte autorizado de uma cidade. Prepare o SQLite fora do painel e instale-o como `catalogo-cnpj.db` junto de `server.py` no volume da conta, ou indique seu caminho com `PAINEL_PROSPECCAO_CATALOGO`. O painel abre o catálogo em modo somente leitura. Se várias contas usarem o mesmo catálogo, cada painel pode receber a mesma cópia montada em modo somente leitura. A carteira, o bloqueio de contato e as cotas continuam no volume de cada conta.

Para dados já preparados, o importador lê CSV UTF-8 com ponto e vírgula. O cabeçalho inclui `cnpj;nome;cnae;segmento;cidade;uf;porte;abertura`. Use `micro`, `pequena`, `demais` ou vazio no porte. O campo `abertura` aceita data ISO ou vazio. Campos opcionais são `endereco;telefone;email;site;lat;lon;localizacao_fonte`. Preencha as duas coordenadas e cite a fonte quando houver localização. A coluna de site pode ser preenchida a partir de uma fonte compatível com o uso comercial.

```sh
python -B painel/prospeccao.py recorte.csv catalogo-cnpj.db --edicao AAAA-MM-DD
```

Para os recortes locais sem cabeçalho no layout da Receita, informe os arquivos de Estabelecimentos, Empresas e CNAEs da mesma edição. Nesse modo, a ferramenta filtra pela UF e pelo código de município **da Receita**, usa o CNAE principal e escolhe o primeiro telefone válido. Os argumentos a seguir são nomes ilustrativos. Consulte o arquivo de municípios da edição para trocar o código e o nome da cidade. [Layout oficial do CNPJ](https://www.gov.br/receitafederal/dados/cnpj-metadados.pdf)

```sh
python -B painel/prospeccao.py estabelecimentos.csv catalogo-cnpj.db \
  --edicao AAAA-MM-DD --receita empresas.csv cnaes.csv CODIGO_RFB "Cidade piloto" SP
```

O importador preserva o catálogo anterior se encontrar dados inválidos. O recorte nativo fornece endereços. Para usar mapa e raio, faça a carga com um CSV preparado que inclua coordenadas de fonte autorizada. Os dados sem coordenadas continuam pesquisáveis pelos demais filtros. O raio mede a distância em linha reta a partir do centro escolhido no mapa. O mapa base usa MapLibre e OpenFreeMap com dados do OpenStreetMap e atribuição no mapa. [OpenFreeMap](https://openfreemap.org/)

## Uso

- O mapa agrupa pinos próximos e amplia o grupo quando você o abre. A lista inclui empresas sem localização e o rodapé do mapa indica a cobertura da página.
- Quando a busca por cidade não tem pinos, o painel usa a sede municipal como referência de enquadramento. `painel/prospeccao_cidades.csv` reúne as categorias Cidade e Distrito Estadual de Fernando de Noronha do Censo Demográfico 2022. O arquivo usa os campos `SIGLA_UF`, `NM_MUN`, `LONG_LOCAL` e `LAT_LOCALI` e remove linhas iguais. As referências municipais servem para posicionar a câmera do mapa. Os pinos e o filtro de raio usam as coordenadas de cada empresa. [Localidades do Brasil, IBGE](https://www.ibge.gov.br/estatisticas/sociais/populacao/27385-localidades.html) · [Arquivo de origem](https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/localidades/Localidades_do_Brasil/2022/Localidades_Brasil_shp.zip)
- Salve empresas para acompanhar as situações **Novo**, **Contatado**, **Respondeu** e **Descartado**. A carteira é compartilhada dentro da conta. O bloqueio vale pelo CNPJ e pelo telefone registrado.
- Para continuar em Conversas, salve a empresa e registre como ela aceitou receber mensagens. O painel reutiliza uma conversa oficial que já esteja no histórico e, quando não encontra uma, tenta abrir o contato pelo número QR ativo. Para abrir um primeiro contato por uma linha oficial sem histórico, o módulo ainda depende de um fluxo específico para iniciar conversas oficiais.
- Clique em **Criar oportunidade no CRM** para abrir a ficha vinculada no CRM principal. Tentativas repetidas abrem a mesma oportunidade. Quando o contato já está no CRM o painel reutiliza a ficha e a oportunidade ativa identificada. A oportunidade nova recebe o usuário autenticado como responsável.
- A IA usa a conexão já configurada no painel. Revise os filtros sugeridos, a nota e seu motivo e o rascunho gerado.
- Na matriz, ao incluir Prospecção no plano, preencha as cotas mensais se houver. Cada página de busca concluída conta uma consulta. Cada nova empresa salva com telefone ou e-mail conta um contato. Alterar situação, bloquear contato ou salvar novamente não consome cota adicional. As cotas ficam no arquivo comercial já distribuído aos volumes.
