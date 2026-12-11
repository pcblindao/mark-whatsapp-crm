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

### Geocodificar o recorte da Receita na importação

Baixe a edição pública do CNEFE 2022 do **mesmo município** e passe o ZIP municipal ou o CSV UTF-8 descompactado. O segundo argumento de `--cnefe` é o código de sete dígitos **do IBGE**. No exemplo de Campinas, a Receita usa `6291` e o IBGE usa `3509502`. [Microdados municipais do CNEFE](https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/Municipio/)

```sh
python -B painel/prospeccao.py campinas-estabelecimentos.csv catalogo-cnpj.db \
  --edicao 2026-11-14 --receita campinas-empresas.csv cnaes.csv 6291 Campinas SP \
  --cnefe 3509502_CAMPINAS.zip 3509502
```

A carga funciona com arquivos locais. Cruza CEP, tipo e nome do logradouro e número, incluindo seu sufixo. A ficha recebe somente as coordenadas e `localizacao_fonte`, que indica a precisão. Um cruzamento com endereço cadastrado no CNEFE identifica o local do endereço da Receita, que pode ser fiscal ou residencial e pode ter mudado desde as edições das fontes. [Nota de uso do CNEFE](https://www.ibge.gov.br/biblioteca/visualizacao/livros/liv102089.pdf) · [Níveis de localização do CNEFE](https://www.ibge.gov.br/biblioteca/visualizacao/livros/liv102091.pdf#page=20)

- **Endereço** usa pontos do CNEFE nos níveis 1 e 2. Candidatos para a mesma chave com dispersão acima de 100 m seguem para a aproximação.
- **Endereço estimado ou face de quadra** preservam os níveis 3 e 4 do IBGE quando a chave coincide.
- **CEP aproximado** usa a média dos pontos de endereço do mesmo CEP dentro do município, inclusive quando o número está ausente ou o cruzamento é ambíguo.
- **Localidade ou setor aproximado** usa o ponto publicado pelo IBGE quando há cruzamento de endereço nesses níveis, ou a média dos pontos da localidade quando o bairro da Receita coincide com ela.
- **Município aproximado** é o último recurso, calculado pela média dos pontos de endereço do município. Empresas com essa precisão aparecem no mapa da busca por cidade e ficam fora do filtro por raio, pois o pino não indica a distância até a empresa.

O raio usa a distância em linha reta a partir do ponto escolhido no mapa. Coordenadas de CEP, localidade, setor e face de quadra dão distâncias aproximadas. Para conferir a cobertura antes de instalar, rode `SELECT localizacao_fonte, count(*) FROM empresas GROUP BY localizacao_fonte;` no SQLite. O importador preserva o catálogo anterior se encontrar entradas inválidas. Os catálogos antigos e a opção de CSV com coordenadas próprias continuam compatíveis.

Credite a Receita pelos dados cadastrais e o IBGE/CNEFE pelas posições derivadas dos microdados públicos de endereços. Preserve a distinção de precisão ao exibir o mapa. A política federal prevê o cruzamento e o uso dos dados abertos com crédito à fonte. [Nota metodológica do CNEFE](https://www.ibge.gov.br/biblioteca/visualizacao/livros/liv102091.pdf) · [Política de Dados Abertos](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2016/decreto/d8777.htm)

O mapa base usa MapLibre e OpenFreeMap, com dados e atribuição do OpenStreetMap. [OpenFreeMap](https://openfreemap.org/)

No piloto de Campinas, o recorte de `Estabelecimentos1.zip` da Receita de novembro de 2026 contém 9.698 estabelecimentos ativos. O importador atribuiu um par de coordenadas a todos eles. Foram 5.798 cruzamentos no nível de endereço (59,79%) e 159 pontos com precisão apenas de município (1,64%). A medição usa a classificação do cruzamento, sem verificação de campo. Comparado à malha municipal do IBGE, um pino aproximado por CEP caiu cerca de 195 m além da divisa. [Dados públicos do CNPJ](https://arquivos.receitafederal.gov.br/index.php/s/YggdBLfdninEJX9) · [Malhas do IBGE](https://servicodados.ibge.gov.br/api/docs/malhas?versao=3)

## Catálogo completo do ABC paulista

A edição cadastral de 14/11/2026 foi identificada pelo nome interno dos arquivos da Receita. A carga leu os dez ZIPs de Estabelecimentos, os dez de Empresas, CNAEs e Municípios da mesma edição. O recorte mantém matrizes e filiais com situação ativa. As coordenadas foram calculadas com os ZIPs municipais do CNEFE 2022. Os códigos de município estão abaixo. [Espelho dos ZIPs da Receita](https://dados-abertos-rf-cnpj.casadosdados.com.br/arquivos/2026-11-16/) · [Microdados do IBGE](https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/Arquivos_CNEFE/CSV/Municipio/35_SP/)

| Município | Receita | IBGE | Estabelecimentos ativos | Precisão de endereço |
| --- | --- | --- | ---: | ---: |
| Diadema | 6377 | 3513801 | 54.552 | 61,16% |
| Mauá | 6689 | 3529401 | 49.912 | 66,26% |
| Ribeirão Pires | 6967 | 3543303 | 15.666 | 66,93% |
| Rio Grande da Serra | 6983 | 3544103 | 4.248 | 31,07% |
| Santo André | 7057 | 3547809 | 130.837 | 76,76% |
| São Bernardo do Campo | 7075 | 3548708 | 136.535 | 51,78% |
| São Caetano do Sul | 7077 | 3548807 | 41.129 | 75,71% |
| **Total ABC** | | | **432.879** | **64,80%** |

Todos receberam coordenadas, incluindo 766 pontos aproximados em nível municipal. O arquivo do ABC tem 222.777.344 bytes. A carga local levou 333,45 segundos, incluindo o recorte dos arquivos nacionais, além do download. Campinas completa tem 234.693 estabelecimentos ativos, 60,04% no nível de endereço e 117.895.168 bytes. A cobertura mede o resultado do cruzamento com o IBGE.

Para juntar dois recortes da mesma edição com municípios distintos, copie o catálogo do ABC para um arquivo novo. Abra essa cópia no SQLite e anexe Campinas completa somente para leitura. O SQLite rejeita CNPJs duplicados pela chave primária. Se houver divergência de edição ou de esquema, regenere os recortes a partir da mesma fonte antes de unir.

~~~sql
ATTACH DATABASE 'file:catalogo-cnpj-campinas-completo.db?mode=ro' AS campinas;
SELECT DISTINCT edicao FROM main.empresas;
SELECT DISTINCT edicao FROM campinas.empresas;
BEGIN;
INSERT INTO main.empresas SELECT * FROM campinas.empresas;
COMMIT;
DETACH DATABASE campinas;
PRAGMA integrity_check;
SELECT count(*) FROM main.empresas;
~~~

A contagem esperada para os dois recortes desta edição juntos é **667.572**. Depois de verificar a contagem e o resultado 'ok', use a cópia validada como catálogo da conta.

## Pesquisar empresas com IA

Em **Prospecção > IA pesquisar**, descreva o segmento, a região e o contato que procura. A pesquisa usa o provedor escolhido pela conta em **Integrações**. A tela mostra as consultas, as fontes em análise, a validação dos CNPJs e os lotes concluídos. A ficha e o resultado trazem um link para a fonte. Abra **Pesquisas salvas** para reabrir resultados, renomear ou apagar uma pesquisa. Salvar um estabelecimento na carteira é uma ação separada e aplica a cota de contatos do plano. Continuar em Conversas exige a permissão de contato já usada pelo módulo.

- **OpenAI por chave** usa a Responses API com a ferramenta 'web_search', incluindo as fontes retornadas. A ferramenta pode abrir páginas nos modelos de raciocínio compatíveis do provedor. [Documentação da OpenAI](https://developers.openai.com/api/docs/guides/tools-web-search)
- **Claude por chave** usa Messages com 'web_search_20250305' e 'web_fetch_20250910'. Essas versões básicas mantêm limites explícitos de uso e aceitam o modelo compatível selecionado em Integrações. Se a chave ou o modelo recusar as ferramentas, a tela explica onde conferir a conexão. [Busca do Claude](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) · [Leitura de páginas do Claude](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- **Kimi (Moonshot AI) por chave** usa Chat Completions para planejar e extrair os dados. O painel executa a ferramenta oficial Web Search Pro em até duas consultas por rodada e passa ao modelo os trechos com suas URLs. A empresa só entra no lote se a URL da fonte constar da resposta da ferramenta. Este fluxo usa o endpoint internacional `https://api.moonshot.ai/v1`, configurável com `PAINEL_KIMI_BASE_URL`. Os modelos disponíveis são `kimi-k3.1-pro` (padrão), `kimi-k3.1-pro-highspeed` e `kimi-k3`. [Chat Completions](https://platform.kimi.ai/docs/api/chat) · [Web Search Pro](https://platform.kimi.ai/docs/api/tools-search-pro) · [Modelos](https://platform.kimi.ai/docs/models)
- **Conta OpenAI via Codex, Conta Claude e Qwen** usam a IA para interpretar o pedido e consultar o catálogo, com aviso na tela. O Codex CLI tem busca web, mas a integração atual não estabelece o mesmo limite de chamadas e a mesma trilha verificável de URLs que as APIs de pesquisa. O modo web com OpenAI, Claude ou Kimi por chave funciona em uma conta sem o catálogo. [Configuração de busca do Codex](https://developers.openai.com/codex/config-reference/)
- **CNPJ e endereços** passam pelo catálogo, cache e consultas pontuais à Minha Receita, BrasilAPI e CNPJá Open. BrasilAPI oferece redundância para a mesma base da Minha Receita. Inativos são descartados. O CNPJá Open serve à validação e o módulo guarda apenas o resultado da confirmação com a fonte e a data. O cache positivo dos outros provedores dura 30 dias e uma ausência confirmada por todas as fontes dura 7 dias. CNPJ numérico e alfanumérico passam pelo cálculo dos dígitos verificadores. O cache filtra a lista de campos e exclui sócios, CPF em nomes e caixas pessoais de e-mail. [Minha Receita](https://docs.minhareceita.org/) · [BrasilAPI](https://github.com/BrasilAPI/BrasilAPI#termos-de-uso) · [Limites do CNPJá Open](https://cnpja.com/docs/api/migration/cnpja-open)
- **Pinos** reaproveitam o CNEFE por cruzamento com o catálogo existente. Se o endereço não puder ser localizado e a empresa informar um município conhecido, a sede municipal do IBGE recebe um pino identificado como aproximado. Sem localização disponível, a empresa permanece na lista. As consultas aos provedores e CNPJs partem do painel. A política de segurança do navegador continua com as mesmas origens.
- **Limites e tempo** usam o volume da conta. Por padrão, 5 pesquisas por dia, 40 por mês, 40 chamadas externas por pesquisa, até 3 rodadas, até 2.500 tokens de saída por rodada e prazo de 100 segundos. Configure os três primeiros tetos por conta com 'PAINEL_PROSPECCAO_IA_DIA', 'PAINEL_PROSPECCAO_IA_MES' e 'PAINEL_PROSPECCAO_IA_CHAMADAS' (até 40). Cancelar preserva lotes já salvos e interrompe a busca local. Uma consulta já entregue ao provedor pode ser cobrada. Cada conta guarda seu histórico, cache de CNPJ e cotas no próprio banco.

Para experimentar o Kimi, crie a chave em **API Keys** na plataforma Kimi API internacional. A documentação informa recarga inicial mínima de **US$ 1**. No Mark CRM, escolha **Integrações de IA > Kimi**, cole a chave, teste a conexão, selecione Kimi em **IA em uso** e salve. O teste de conexão valida a geração de texto. Em **Prospecção > IA pesquisar**, faça uma busca curta para validar a pesquisa web da conta. A Moonshot cobra o uso do modelo por tokens e as buscas com resultado por chamada. [Criar chave](https://platform.kimi.ai/console/api-keys) · [Recarga e limites](https://platform.kimi.ai/docs/pricing/limits) · [Preços da busca](https://platform.kimi.ai/docs/pricing/websearch)


## Uso

- O mapa agrupa pinos próximos e amplia o grupo quando você o abre. A lista inclui empresas sem localização e o rodapé do mapa indica a cobertura da página.
- Quando a busca por cidade não tem pinos, o painel usa a sede municipal como referência de enquadramento. `painel/prospeccao_cidades.csv` reúne as categorias Cidade e Distrito Estadual de Fernando de Noronha do Censo Demográfico 2022. O arquivo usa os campos `SIGLA_UF`, `NM_MUN`, `LONG_LOCAL` e `LAT_LOCALI` e remove linhas iguais. As referências municipais servem para posicionar a câmera do mapa. Os pinos e o filtro de raio usam as coordenadas de cada empresa. [Localidades do Brasil, IBGE](https://www.ibge.gov.br/estatisticas/sociais/populacao/27385-localidades.html) · [Arquivo de origem](https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/localidades/Localidades_do_Brasil/2022/Localidades_Brasil_shp.zip)
- Salve empresas para acompanhar as situações **Novo**, **Contatado**, **Respondeu** e **Descartado**. A carteira é compartilhada dentro da conta. O bloqueio vale pelo CNPJ e pelo telefone registrado.
- Para continuar em Conversas, salve a empresa e registre como ela aceitou receber mensagens. O painel reutiliza uma conversa oficial que já esteja no histórico e, quando não encontra uma, tenta abrir o contato pelo número QR ativo. Para abrir um primeiro contato por uma linha oficial sem histórico, o módulo ainda depende de um fluxo específico para iniciar conversas oficiais.
- Clique em **Criar oportunidade no CRM** para abrir a ficha vinculada no CRM principal. Tentativas repetidas abrem a mesma oportunidade. Quando o contato já está no CRM o painel reutiliza a ficha e a oportunidade ativa identificada. A oportunidade nova recebe o usuário autenticado como responsável.
- A IA usa a conexão já configurada no painel. Revise os filtros sugeridos, a nota e seu motivo e o rascunho gerado.
- Na matriz, ao incluir Prospecção no plano, preencha as cotas mensais se houver. Cada página de busca concluída conta uma consulta. Cada nova empresa salva com telefone ou e-mail conta um contato. Alterar situação, bloquear contato ou salvar novamente não consome cota adicional. As cotas ficam no arquivo comercial já distribuído aos volumes.
