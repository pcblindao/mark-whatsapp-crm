# Estudo: pesquisa de empresas em redes sociais para a Prospecção com IA do Mark CRM

Versão: 2026-12-11. Todas as páginas foram consultadas em 2026-12-11 (a "data de consulta" de cada fato é essa, salvo indicação). Isto é PESQUISA, não parecer jurídico: termos de uso e leis precisam de validação por advogado antes de o Marcos decidir. Nada foi raspado, nenhum login foi feito, nenhuma conta foi criada: só leitura de páginas públicas de documentação e a ferramenta de busca. Complementa o `playbook-pesquisa-ia.md` (fontes de CNPJ, diretórios e APIs abertas).

Convenção: FATO = li na página citada (ou o trecho veio de resultado de busca da página oficial). SUPOSIÇÃO = minha inferência. NÃO VERIFICADO = não consegui confirmar. Observação de método: as páginas passam por um modelo resumidor da ferramenta de leitura; citações literais podem ter pequenas imprecisões, e algumas páginas (termos do Instagram, termos do Google Maps Platform) só devolveram o título. Onde isso aconteceu está dito.

---

## 0. Resumo em 8 linhas

1. Nenhuma rede social oferece API oficial que liste empresas por segmento e cidade e devolva telefone/WhatsApp: o Instagram (Business Discovery) só lê UMA conta cujo @ já se conhece e não devolve telefone; o Facebook (Pages Search) devolve só id, nome, link e endereço e o uso de marketing é limitado a dado agregado; LinkedIn, TikTok e a Meta Content Library são fechados a parceiros ou a pesquisadores sem fins lucrativos.
2. A única API oficial que realmente faz "segmento + cidade" com telefone e site é o Google Places API (Text Search): 20 resultados por página, 60 por consulta, ~US$ 35 por 1.000 requisições com telefone/site; mas os termos do Google proíbem "copiar e salvar nomes e endereços" fora do serviço, então guardar o resultado no CRM é um problema a resolver ANTES de implementar.
3. A busca na web com filtro de domínio funciona sem login e hoje rendeu: perfis do Instagram com WhatsApp/telefone na bio (10 de 10 padarias de Santo André com perfil achado), páginas do Facebook com telefone e endereço (10 clínicas em Campinas), páginas /company do LinkedIn (misturadas com perfis de pessoas, que devem ser descartados) e quase nada útil no TikTok. É a camada mais segura e já cabe no playbook.
4. Usar a sessão logada do cliente com automação é proibido pelos termos de Meta ("meios automatizados", mesmo logado, art. 3.2.3), LinkedIn (extensões, plugins e agentes de IA nomeados), TikTok e Google; o risco real documentado é restrição ou banimento da conta do cliente e, para quem vende a ferramenta, ação judicial (Meta e LinkedIn processaram empresas de raspagem em 2021-2025; não achei processo contra usuário final).
5. Existe um modo "assistido" menos arriscado: o cliente navega, clica num botão da extensão e a IA lê só a página aberta naquele clique (1 perfil por clique, sem automação). Nenhuma rede declara que isso é permitido; para o LinkedIn a regra escrita é explícita contra extensões que copiam dados. Ainda mais seguro e sem extensão: o cliente cola o link ou o texto da bio e a IA estrutura.
6. Provedores pagos legítimos existem (Brave Search API, Hunter, Apollo, Lusha, Econodata, Speedio, CNPJá, SerpApi, Outscraper), mas os que "raspam" Google ou redes (SerpApi, Serper, Outscraper) carregam o risco jurídico das plataformas (o Google processou a SerpApi em dez/2025); nenhum fornecedor teve conformidade com a LGPD confirmada por fonte oficial nesta pesquisa.
7. LGPD e WhatsApp: contato empresarial é mais seguro que pessoa física, mas bio de dentista, MEI e telefone de dono continuam dado pessoal (base provável: legítimo interesse, com teste documentado e descadastro); e a política do WhatsApp Business exige opt-in antes de mensagem iniciada pela empresa, então prospecção fria por WhatsApp oficial viola a política e arrisca a conta.
8. Recomendação: implementar primeiro (1) busca filtrada por domínio e (2) "cole o link/texto", depois provedores pagos com a chave do próprio cliente, depois Google Places (se a questão de armazenamento for resolvida) e Instagram Business Discovery (depende de App Review da Meta); extensão assistida só como opção avançada, opt-in, sem LinkedIn; NUNCA login automático, raspagem em volume, senha ou cookie guardados.

---

## 1. Tabela comparativa por plataforma

"Serve para prospecção" = serve para ACHAR empresas por segmento + cidade (descoberta), não só para ler uma conta já conhecida.

| Plataforma | Caminho oficial | Exige login | Serve para prospecção | Custo | Risco |
|---|---|---|---|---|---|
| Instagram | API Business Discovery (Instagram Graph API): lê conta profissional por @ exato; devolve bio, site, seguidores, qtd. de posts; sem telefone/e-mail. Hashtag Search exige Instagram Public Content Access + verificação do negócio | Sim (OAuth do cliente com conta Business/Creator ligada a Página; app com Advanced Access, App Review e verificação do negócio) | Não para descoberta (só @ conhecido). Hashtag Search devolve posts, limite de 30 hashtags por 7 dias, casos de uso listados não incluem prospecção | Sem tarifa publicada na documentação lida (limites de taxa NÃO verificados) | Baixo se aprovado; risco é a reprovação no App Review |
| Facebook | Pages Search (`/pages/search`) com Page Public Metadata Access ou Page Public Content Access | Não para o app (token de app), mas exige App Review + verificação do negócio | Marginal: devolve id, nome, link, endereço; sem telefone/site/e-mail documentados; uso de marketing só com dado agregado/anonimizado | Sem tarifa; exige contratos adicionais em alguns casos | Médio (uso para lista de leads pode ser negado/violar a regra de dado agregado) |
| LinkedIn | APIs com aprovação: Organization Lookup (por ID, vanity name), Sales Navigator (SNAP, só parceiros), Marketing. Abertas só: Sign in e Share | Sim (OAuth 3 pernas; parcerias aprovadas pelo LinkedIn) | Não: Organization Lookup consulta empresa conhecida; não há busca por segmento+cidade nas APIs abertas | Parcerias sob contrato (valor NÃO verificado) | Alto se automatizar fora da API (extensões e agentes de IA proibidos, regra escrita) |
| TikTok | Research API (só pesquisador sem fins lucrativos); Display/Business APIs não servem para achar empresas | Sim (conta de desenvolvedor + aprovação de projeto) | Não (comercial excluído da Research API) | Gratuito para quem qualifica; n/a para o Mark | Alto fora da API (termos proíbem script/automação) |
| YouTube | YouTube Data API v3: `search.list` + `channels.list` (descrição do canal até 1.000 caracteres, país) | Não (chave de API) | Parcial: acha canais por palavra-chave e região; pouco útil para comércio local; e-mail da aba "Sobre" não aparece no recurso documentado | Gratuito dentro da cota diária (10.000 unidades; custo do `search.list` com leituras divergentes, ver 2.5) | Baixo se usar só a API e respeitar a política (30 dias de cache, sem raspagem) |
| Google Meu Negócio / Places | Places API (New) Text Search (descoberta, devolve telefone e site no campo Enterprise). Google Business Profile APIs só para perfis que você administra | Não (chave de API do Google Cloud) | SIM: segmento + cidade, até 60 resultados por consulta | Pago: Text Search Enterprise US$ 35/1.000 requisições (1.000 grátis/mês); Pro US$ 32 (5.000 grátis) sem telefone/site | Médio: termos proíbem copiar/salvar nomes e endereços e pré-carregar/indexar conteúdo; só o place ID pode ficar guardado |
| Busca na web com filtro de domínio | Resultados indexados (ferramenta de busca da IA do cliente) | Não | SIM como descoberta, com rendimento variável | Embutido no custo da IA do cliente | Baixo se ler só o trecho do resultado e não abrir/raspar a rede |

---

## 2. Resposta 1: caminhos oficiais e permitidos, por plataforma

### 2.1 Instagram (Meta)

FATO, consultado 2026-12-11:
- Business Discovery "get basic metadata and metrics about other Instagram professional accounts"; o exemplo é `business_discovery.username(...)`, ou seja, só por @ exato. A página não documenta busca por palavra-chave, segmento ou cidade. Mídia não pode ser aberta diretamente (GET em IG Media falha por permissão). Contas com restrição de idade não retornam. https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery
- Campos públicos do nó IG User (tabela marcada "Public"): `alt_text`, `biography`, `followers_count`, `id`, `media_count`, `username`, `website`. Nenhum campo de telefone, e-mail, endereço ou botão de contato está listado. https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user
- Permissões listadas na referência do endpoint: `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement` (e `ads_management`/`ads_read` quando o token vem de papel concedido via Business Manager). A chamada é feita "na conta Instagram Business ou Creator que está consultando". https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery
- Standard Access só vale para quem tem papel no app; para servir contas que você não controla é preciso Advanced Access, que exige App Review por permissão e verificação do negócio. https://developers.facebook.com/docs/graph-api/overview/access-levels e https://developers.facebook.com/docs/instagram-platform/app-review (frase da página: "I am a Tech Provider and my app serves multiple businesses" exige App Review).
- Hashtag Search: exige App Review do recurso Instagram Public Content Access e `instagram_basic`, e "business verification". Máximo de 30 hashtags únicas por conta em janela móvel de 7 dias. Casos de uso listados na página do recurso: campanhas de hashtag, sentimento da marca, concursos, atendimento ao cliente (prospecção NÃO aparece). https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/hashtag-search e https://developers.facebook.com/docs/features-reference/instagram-public-content-access
- Se Business Discovery serve para prospecção: SUPOSIÇÃO, serve para ENRIQUECER um @ que outra fonte (busca web, colagem do cliente) já trouxe: confirma que é conta profissional, traz bio (que pode conter telefone/WhatsApp em texto), site, seguidores e quantidade de posts. Não descobre empresas.
- Divergência: a página de guia diz que o recurso está disponível para "Instagram API with Facebook Login" e (numa leitura) também "Unified Login"; a página de referência diz só Facebook Login. Tratar como Facebook Login até conferir.
- NÃO VERIFICADO: limites de taxa do endpoint; se a Meta aprova "prospecção de empresas" como caso de uso de Business Discovery.

### 2.2 Facebook (Páginas)

FATO:
- Pages Search (`GET /pages/search?q=...&fields=id,name,link,location`) devolve `id`, `name`, `link`, `location` (cidade, país, lat/long, estado, rua, CEP), `is_eligible_for_branded_content`, `is_unclaimed`, `verification_status`. Telefone, site e e-mail não estão na tabela de campos. Sem login do usuário, exige token de app com o recurso Page Public Metadata Access (ou Page Public Content Access para "análise competitiva"). https://developers.facebook.com/docs/pages-api/search-pages
- Page Public Metadata Access: exige App Review e verificação do negócio; usos permitidos: analisar engajamento de Páginas públicas (curtidas, seguidores) e "agregar informações públicas 'sobre' de várias páginas"; uso para marketing/publicidade só com informação "agregada e desidentificada ou anonimizada", sem reidentificar. O recurso foi "superseded" pelo Page Public Content Access (PPCA). https://developers.facebook.com/docs/features-reference/page-public-metadata-access
- Page Public Content Access (PPCA): exige App Review, verificação do negócio e possivelmente contratos; dados legíveis: metadados do negócio, posts e comentários públicos; uso permitido: "analisar e/ou exibir posts e engajamento" de Páginas. https://developers.facebook.com/docs/features-reference/page-public-content-access/
- Conclusão (inferência): o caminho oficial não foi desenhado para montar lista de contatos para abordagem; a regra do "dado agregado/anonimizado" para marketing é um obstáculo direto.
- A Meta Content Library existe, mas a elegibilidade é para instituições acadêmicas e sem fins lucrativos; "uma empresa cujo único objetivo é gerar lucro" não qualifica, e não se pode baixar/exportar os dados. https://developers.facebook.com/docs/content-library-and-api/get-access e resultado de busca da página oficial. Não serve para o Mark.

### 2.3 LinkedIn

FATO:
- "Most permissions and partner programs require explicit approval from LinkedIn. Open Permissions are the only permissions that are available to all developers": Sign in with LinkedIn (nome, headline, foto, e-mail do PRÓPRIO usuário) e Share on LinkedIn (publicar). Marketing (Advertising API) exige aprovação; Sales Navigator Application Platform (SNAP) exige ser parceiro aprovado (`r_sales_nav_profiles` dá perfis públicos "casados" a partir de dados de CRM, para parceiros); Compliance fechado. https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access
- Organization Lookup: consulta empresa por ID, vanity name ou (descontinuado) domínio de e-mail; exige OAuth de 3 pernas; para empresas que o usuário não administra devolve só `id`, `name`, `localizedName`, `localizedWebsite`, `vanityName`, `logoV2`, `locations` (a amostra de `locations` inclui endereço e `phoneNumber1`), `primaryOrganizationType`. Sem curingas nem lógica booleana; não existe busca por segmento+cidade nessa API. https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/organization-lookup-api
- Existe uma página "Company Search" citada pela documentação, que NÃO abri; NÃO VERIFICADO se ela serve para listar empresas e quem pode usar.
- SUPOSIÇÃO: para um SaaS pequeno, aprovação em programa de parceiro LinkedIn (Marketing, SNAP) é improvável e lenta; não tratar como caminho de curto prazo.

### 2.4 TikTok

FATO (via resultado de busca das páginas oficiais; as páginas não foram lidas inteiras): a Research API é para pesquisadores qualificados que atuam sem fins lucrativos; a conta de desenvolvedor sozinha não dá acesso; exige aplicação, aprovação por projeto e aprovação ética da instituição. https://developers.tiktok.com/products/research-api e https://developers.tiktok.com/doc/research-api-faq (a versão em chinês do FAQ responde "não" para elegibilidade comercial, segundo o resumo da busca). Não serve ao Mark. As APIs Display/Content/Business não foram lidas; NÃO VERIFICADO se alguma serve para achar empresas (SUPOSIÇÃO: não).

### 2.5 YouTube

FATO:
- `search.list` aceita `q`, `regionCode`, `relevanceLanguage`, `maxResults`, `pageToken`; devolve `items[]` com paginação. https://developers.google.com/youtube/v3/docs/search/list
- Recurso `channels`: `snippet.description` (máx. 1.000 caracteres), `brandingSettings.channel.description`, `keywords`, `country`. A página não lista campo de e-mail comercial da aba "Sobre". https://developers.google.com/youtube/v3/docs/channels
- Cota: padrão 10.000 unidades/dia. Leituras divergentes sobre o custo do `search.list`: a página de cota foi resumida como "1 unidade" e "limite próprio de 100 chamadas/dia", enquanto a busca indicou "100 unidades por chamada". NÃO VERIFICADO qual vale; planejar para ~100 buscas/dia por projeto. https://developers.google.com/youtube/v3/determine_quota_cost
- Política do desenvolvedor: não raspar (III.E.6, "must not... directly or indirectly, scrape"); dados armazenados devem ser apagados ou atualizados em até 30 dias (III.E.4.c); "não ameaçar, enviar spam, surpreender ou assediar" (III.I.11). https://developers.google.com/youtube/terms/developer-policies
- Utilidade para o Mark: baixa para comércio local; serve para segmentos que vivem de vídeo (clínicas, escolas, criadores) e como fonte de URL/descrição de canal já conhecido.

### 2.6 Google Meu Negócio / Places

FATO:
- Places API (New) Text Search: devolve `places[]` conforme a máscara de campos (obrigatória); `nationalPhoneNumber`, `internationalPhoneNumber` e `websiteUri` estão no nível Enterprise; `displayName`, `formattedAddress`, `location` no Pro; `pageSize` 1 a 20; "máximo de 60 resultados em todas as páginas" (sujeito a mudança); a lista pode não ser consistente entre pedidos idênticos. https://developers.google.com/maps/documentation/places/web-service/text-search
- Preços (página de preços, sem data na página): Text Search Pro US$ 32 por 1.000 (5.000 grátis/mês, até 100 mil); Text Search Enterprise US$ 35 por 1.000 (1.000 grátis/mês); Enterprise + Atmosphere US$ 40 por 1.000. Cálculo (SUPOSIÇÃO): 60 empresas com telefone e site = 3 requisições = cerca de US$ 0,105. https://developers.google.com/maps/billing-and-pricing/pricing
- Termos e política: "Don't export, extract, or scrape Google Maps Content for use outside the Services"; "don't pre-fetch, index, store, or redistribute Google Maps Content outside the Services"; a página lista "copy and save business names, addresses, or user reviews" como restrito; place ID pode ser guardado indefinidamente; latitude/longitude só por até 30 dias corridos; atribuição obrigatória. https://developers.google.com/maps/documentation/places/web-service/policies
- Os termos do usuário final do Maps (Seção 2.4) proíbem usar o Google Maps para criar ou aumentar um conjunto de dados "incluindo ... business listings database, mailing list, or telemarketing list" para serviço substituto/semelhante ao Google Maps, e (2.3) baixar em massa. https://www.google.com/help/terms_maps/ (aplica-se ao produto Maps, não necessariamente à API; mostra a intenção do Google).
- Os termos de serviço do Google Maps Platform (https://cloud.google.com/maps-platform/terms) e os Service Specific Terms só devolveram o título na leitura: o texto literal da seção 3.2.3 NÃO foi lido diretamente (só pela página de política acima).
- Google Business Profile APIs: não servem para prospecção. Aprovação exigida (solicitações analisadas em até 14 dias; perfil verificado e ativo há 60+ dias; é possível administrar perfis de clientes) e "você não pode consultar dados de um perfil ao qual não tem acesso". https://developers.google.com/my-business/content/prereqs e https://developers.google.com/my-business/content/faq (via resultado de busca).
- Conclusão: Places é o único caminho oficial que descobre empresas por segmento+cidade COM telefone e site. O obstáculo é jurídico: a leitura literal da política impede transformar o resultado em base própria do CRM. Resolver antes (ver Camada 4 e decisões).

---

## 3. Resposta 2: o que a busca na web permite sem login

### 3.1 O que testei hoje (2026-12-11) com a ferramenta de busca

A ferramenta de busca do ambiente (resultados resumidos por modelo) respondeu assim:

| Consulta | Resultado |
|---|---|
| Filtro de domínio instagram.com + "padaria Santo André SP whatsapp pedidos" | 10 resultados, todos perfis `instagram.com/<usuário>/` (9 padarias reais e 1 hospedagem); o resumo apontou WhatsApp/telefone na bio em 8 deles, horário em vários; 1 sem número no trecho |
| Filtro facebook.com + "clínica odontológica Campinas SP telefone" | 10 páginas `facebook.com/<página>` de clínicas, todas com telefone no resumo, 1 com WhatsApp, endereço na maioria |
| Filtro linkedin.com + "oficina mecânica Curitiba empresa" | Mistura de `/company/` (indústrias e algumas oficinas, com endereço e faixa de funcionários) e `/in/` (perfis de PESSOAS, que devem ser descartados); sem telefone/WhatsApp |
| Filtro tiktok.com e youtube.com + "restaurante Campinas" | Só vídeos de criadores locais (`tiktok.com/@grandecampinas/...`); telefones aparecem na legenda do criador, não na bio do restaurante; rendimento ruim para prospecção |

Observações:
- O operador `site:` escrito dentro da consulta NÃO funcionou nesta ferramenta (devolveu diretórios e notícias, sem instagram.com). O que funcionou foi o parâmetro de filtro de domínio da ferramenta. Isso depende do fornecedor da busca (Claude, OpenAI, outro). SUPOSIÇÃO: o playbook deve instruir "use o filtro de domínio da ferramenta; se não houver, o `site:` pode não funcionar".
- Campos que apareceram: nome do perfil, bio com telefone ou WhatsApp (muitas vezes só em texto, sem link `wa.me`), horário, bairro/cidade na bio, link do site, endereço (Facebook, LinkedIn), faixa de funcionários (LinkedIn).
- Isso é amostra pequena (1 consulta por rede, 1 modelo de busca) e o conteúdo vem resumido por modelo: telefone e WhatsApp precisam ser conferidos no trecho original antes de entrar no CRM.

### 3.2 Limites e termos

- Os termos da Meta proíbem coleta automatizada de dados dos Produtos sem permissão prévia (ver 4.1). A busca na web NÃO é o usuário acessando a Meta: quem varre é o buscador; a IA do cliente lê o trecho do resultado. Isso é a leitura mais segura (SUPOSIÇÃO; nenhuma rede declara expressamente que "ler o trecho de resultado de busca" é permitido).
- O risco aumenta no passo seguinte: ABRIR a página do perfil com ferramenta de leitura de URL já é acesso automatizado ao site da Meta/LinkedIn. O playbook já proíbe navegar essas redes; manter.
- O que ainda pode limitar a busca: perfis privados ou sem indexação não aparecem; Instagram, Facebook e LinkedIn pedem login ao abrir páginas, e a ferramenta de leitura geralmente é bloqueada; resultados desatualizados; resumos imprecisos.
- Provedores de busca: a Bing Search API foi aposentada em 11/08/2025 e a Google Custom Search JSON API está fechada a novos clientes e termina em 01/01/2027 (https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement e https://brave.com/learn/google-api-shutdown/). Raspar a página de resultados do Google tem risco: o Google processou a SerpApi em dezembro de 2025 (DMCA, anticircunvenção) (https://blog.google/technology/safety-security/serpapi-lawsuit/); sem decisão encontrada no momento da consulta. Alternativa oficial independente: Brave Search API (ver Resposta 4).

---

## 4. Resposta 3: modelo "usuário logado"

### 4.1 O que os termos dizem (literal quando consegui ler)

- Meta/Facebook, Termos de Serviço, seção 3.2, item 3 (em português): "Você não pode acessar ou coletar dados dos nossos Produtos usando meios automatizados (sem nossa permissão prévia) ou tentar acessar dados que não tenha permissão para acessar"; a página de coleta automatizada da Meta acrescenta que isso vale "regardless of whether such automated access or collection is undertaken while logged-in to a Facebook account", que "Platform APIs are the only allowable means to access data programmatically, unless you have our prior written permission" e que usar "scripts, HTTP libraries" para automatizar acesso é violação mesmo se não intencional ou malsucedido. Consequências: "Podemos remover ou restringir o acesso a conteúdo..." e "suspender ou desabilitar sua conta". https://www.facebook.com/terms.php e https://developers.facebook.com/documentation/development/terms-and-policies/automated-data-collection (a página de coleta automatizada NÃO menciona extensões de navegador).
- Instagram: o texto dos termos do Instagram não pôde ser lido (a página só devolveu "Help Center"). Por citação em resultado de busca de documentos reproduzidos, o trecho seria: "You can't attempt to create accounts or access or collect information in unauthorized ways. This includes creating accounts or collecting information in an automated way without our express permission." NÃO VERIFICADO na fonte oficial. A Central de Ajuda do Instagram descreve raspagem não autorizada como automação que viola os termos e diz que a conta pode ser restringida (https://help.instagram.com/740480200552298, só via resultado de busca).
- LinkedIn, Contrato de Usuário 8.2 (Don'ts): proíbe "software, devices, scripts, robots or any other means" para raspar ou copiar os serviços, incluindo "crawlers, browser plugins and add-ons or any other technology", e "bots or other unauthorized automated methods". https://www.linkedin.com/legal/user-agreement. A Central de Ajuda "Prohibited software and extensions" diz que não permite software de terceiros, incluindo agentes de IA, que "copy data, modify the appearance of, or automate activity on LinkedIn's website", que o uso pode causar "degraded user experience, restricted functionality, or account restriction", e que APIs oficiais e fluxos de parceiro autorizados são permitidos. https://www.linkedin.com/help/linkedin/answer/a1341387 e https://www.linkedin.com/help/linkedin/answer/90586
- TikTok, Termos de Serviço, seção 5: proíbe "use automated scripts to collect information from or otherwise interact with the Services", "bypass any measures we may use to prevent or restrict access" e uso comercial sem consentimento escrito. https://www.tiktok.com/legal/page/row/terms-of-service/en
- Google (Maps/Places): ver 2.6. YouTube: não raspar (2.5).

### 4.2 Isso é permitido?

- Automação (cliques em massa, navegação programada, extensão que percorre perfis, agente de IA que dirige o navegador logado): NÃO permitida por nenhum dos termos acima. Para o LinkedIn a regra cita expressamente extensões e agentes de IA.
- "Assistido" (a pessoa navega, a IA lê o que ela está vendo): FATO: nenhum termo lido autoriza expressamente; SUPOSIÇÃO: é a forma de menor risco porque não há volume nem automação de ações, mas continua sendo "coletar dados dos Produtos" por software de terceiros. Para o LinkedIn, a regra escrita ("browser plugins ... that scrape, modify the appearance of, or automate activity", "copy data") tende a cobrir até a extensão assistida. Para Meta e TikTok a redação é "meios automatizados/scripts automatizados": uma leitura 1 a 1, disparada por clique humano, é defensável mas NÃO confirmada pelas plataformas.

### 4.3 Risco real

- Conta do cliente: restrição ou desativação. FATO: Meta diz que pode suspender ou desabilitar a conta; LinkedIn diz que pode restringir a conta e que a restrição é revertida após remover a ferramenta, quando o aviso informa. A frequência real de banimento por extensão assistida de baixo volume: NÃO verificado (as fontes achadas sobre gatilhos são de fornecedores de automação, não confiáveis).
- Ação judicial: FATO: a Meta processou empresas de raspagem (Social Data Trading, 2021; Octopus, 2022; Voyager Labs, 2023; BrandTotal/Unimania, resolvido em 2022 com injunção permanente) e o LinkedIn processou Proxycurl (jan/2025, encerrou com injunção permanente) e ProAPIs (out/2025, pendente em dez/2025; acusação de milhões de contas falsas). Todos eram empresas de raspagem em escala, geralmente com contas falsas. Não achei, nesta pesquisa, processo contra usuário final comum (NÃO verificado que não exista). Fontes: https://about.fb.com/news/2022/07/actions-against-scraping-for-hire/, https://news.linkedin.com/2025/linkedin-takes-legal-action-to-defend-member-privacy, https://techcrunch.com/2024/02/26/meta-drops-lawsuit-against-web-scraping-firm-bright-data-that-sold-millions-of-instagram-records/.
- A decisão Meta contra Bright Data (jan/2024, tribunal federal da Califórnia) afirmou que os termos da Meta não alcançam raspagem SEM login de dados públicos; Meta desistiu da ação. Isso NÃO ajuda no modelo logado (que é exatamente o que os termos cobrem), é de outra jurisdição e não vale no Brasil. https://techcrunch.com/2024/01/24/court-rules-in-favor-of-a-web-scraper-bright-data-which-meta-had-used-and-then-sued
- Risco para o Mark (SUPOSIÇÃO): se o Mark distribuir uma extensão que lê Instagram/Facebook/LinkedIn, ele passa a ser quem fornece a ferramenta; isso pode prejudicar o app Meta em análise (a Meta revisa uso de dados e conduta do desenvolvedor), motivar retirada da Chrome Web Store ou notificação das plataformas. Não verifiquei nenhum caso concreto.

### 4.4 Como funcionaria no Mark CRM (versão assistida e segura)

Opção A, sem extensão: "Cole o link ou o texto". O cliente cola no Mark o link do perfil ou o texto da bio que ele mesmo está vendo; a IA estrutura (nome, segmento, cidade, telefone, WhatsApp, site) e checa o site da empresa. Zero automação em rede social; risco ao cliente igual ao de copiar e colar manualmente.

Opção B, extensão de navegador (Chrome, Manifest V3), apenas se o Marcos decidir:
- A extensão só age quando a pessoa clica no ícone ou atalho (permissão `activeTab`: acesso temporário à aba ativa, "quando o usuário invoca a extensão", revogado quando navega ou fecha a aba; https://developer.chrome.com/docs/extensions/develop/concepts/activeTab). Sem permissão de hosts amplos, sem `cookies`, sem `history`, sem content script permanente.
- Lê SÓ o texto visível da página aberta (nome do perfil, bio, link, cidade, botões de contato) e envia ao Mark para pré-preencher uma ficha de empresa; a pessoa revisa e confirma ("Salvar no Mark").
- Registra no Mark: URL da página, data e hora, quem clicou; marca `origem: captura_assistida`.
- Limite de ritmo no próprio produto (ex.: no máximo algumas dezenas de capturas por hora por usuário, valor a definir) e aviso na tela de que a rede pode restringir contas que usem ferramentas externas.
- Política da Chrome Web Store: divulgação clara dentro da interface da extensão e declaração de "uso limitado" de dados do usuário (https://developer.chrome.com/docs/webstore/program-policies/limited-use).
- Desativada por padrão para LinkedIn.

O que a extensão NUNCA faria:
- Login automático, receber ou guardar senha, token, cookie ou sessão da rede social.
- Abrir perfis sozinha, rolar a página, paginar, seguir links, visitar listas de resultados, ler seguidores, curtidas ou comentários.
- Rodar em segundo plano, em horário agendado ou sem o clique da pessoa; mais de um perfil por clique.
- Seguir, curtir, comentar, enviar mensagem, convidar ou pedir conexão.
- Capturar perfis de pessoas físicas (perfis pessoais, `/in/` do LinkedIn, perfis sem sinal de negócio).
- Enviar dados capturados de um cliente a outro cliente ou revender.
- Usar um "agente de IA que dirige o navegador" do cliente para fazer isso em lote.

---

## 5. Resposta 4: provedores terceirizados (pagos marcados com [PAGO])

Preços de fornecedores vêm de páginas oficiais quando indicado; senão, de comparativos de terceiros (marcados "terceiro", com conflito entre fontes). Moedas como publicadas. Conformidade com termos das redes e LGPD: em nenhum caso achei declaração oficial verificável; tudo aqui é NÃO VERIFICADO salvo nota.

| Provedor | O que entrega | Preço (aprox.) | Brasil | Termos das redes e LGPD |
|---|---|---|---|---|
| Google Places API [PAGO por uso] | Busca por segmento+cidade, telefone, site, endereço | US$ 35 por 1.000 requisições (Text Search Enterprise), 1.000 grátis/mês; US$ 32 por 1.000 sem telefone/site (5.000 grátis). Página oficial | Cobre Brasil (SUPOSIÇÃO; cobertura não medida) | É a fonte oficial, mas com limite de armazenamento (2.6) |
| Brave Search API [PAGO] | Busca web independente (para a IA achar perfis e sites), com API oficial | US$ 5 por 1.000 requisições no plano Search; US$ 4 por 1.000 no plano Answers + tokens; US$ 5 de crédito mensal; guardar resultados exige plano com "storage rights" (fontes divergem: o lançamento falava em US$ 3). Páginas oficiais da Brave via busca | Genérico | Não concede direitos sobre conteúdo de terceiros; nada sobre Meta/LinkedIn |
| Serper.dev [PAGO] | Resultados do Google (inclui Maps e Places) via API | 2.500 consultas grátis; US$ 0,30 a 1,00 por 1.000 (terceiros, conflito sobre créditos por consulta) | Sim | Raspa o Google; mesmo tipo de risco do processo Google x SerpApi (NÃO há ação contra a Serper que eu tenha achado) |
| SerpApi [PAGO] | Idem; "Legal Shield" de até US$ 2 milhões de cobertura nos planos a partir de US$ 150/mês | Grátis 250 buscas/mês; US$ 25 (1.000), 75 (5.000), 150 (15.000), 275 (30.000) por mês. Página oficial | Sim | O Google processou a SerpApi em dez/2025 (DMCA). Risco de dependência |
| Outscraper [PAGO] | Extração de Google Maps (empresas, telefone, site, e-mail por enriquecimento) | Primeiros 500 registros grátis; US$ 3 por 1.000 até 100 mil; US$ 1 por 1.000 depois; telefone extra US$ 5 por 1.000 (terceiros e página oficial via busca) | Sim | Raspagem do Google Maps (contraria os termos do Google); termos próprios e LGPD NÃO verificados |
| Apollo [PAGO] | Base global de contatos e e-mails; extensão para LinkedIn | Plano gratuito sem limite de tempo; pago a partir de cerca de US$ 49 por usuário por mês no anual (terceiros; página oficial não lista valor) | Considerada a mais forte entre as globais para Brasil, mas não nativa em CNPJ (terceiros) | O LinkedIn removeu a página da Apollo e da Seamless.ai em março/2025, com foco nas extensões (MarTech, motivo oficial não publicado); a Apollo continua operando |
| Lusha [PAGO] | Contatos (telefone, e-mail) via extensão e base | Cerca de US$ 37 a 50 por mês por assento (terceiros) | Forte onde o uso de LinkedIn é alto, incluindo Brasil (alegação de fornecedor concorrente) | Declara certificações GDPR/CCPA/SOC 2 (via comparativo); LGPD NÃO verificada |
| Hunter [PAGO] | E-mails por domínio (empresa já conhecida) | Grátis: 50 créditos/mês. Starter US$ 49/mês (US$ 34 no anual), 2.000 créditos; Growth US$ 149/mês, 10.000. Página oficial | Genérico, útil para domínios .com.br | LGPD NÃO verificada |
| Snov.io [PAGO] | E-mails e fluxos de prospecção | Cerca de US$ 49,90 por usuário por mês com 400 créditos (comparativo difícil de ler) | Genérico | Tem página própria de LGPD (https://snov.io/br/lgpd), conteúdo não analisado |
| Econodata [PAGO] | Base brasileira por CNPJ (alega mais de 26 milhões de empresas ativas), filtros, contatos de decisores, integração com CRMs | Proposta com especialista, sem tabela pública; um texto de imprensa cita ticket médio de R$ 500 por cliente (plano não identificado) | Nativa Brasil | Sem declaração verificável de LGPD; avaliações de usuários criticam preço e contatos não validados |
| Speedio [PAGO] | Base brasileira com filtros, telefones e WhatsApp de empresas | Entrada de R$ 719/mês (300 consultas e 300 exportações) segundo comparativo de concorrente; outra fonte lista R$ 1.149/mês. Página oficial não encontrada | Nativa Brasil | Um concorrente afirma legítimo interesse como base; não é fonte independente |
| CNPJá [PAGO] | CNPJ com API, consulta por CNPJ; plataforma com pesquisa de empresas | Free R$ 0 (100 consultas em tempo real/mês); Pro R$ 50/mês (5.000 consultas); Enterprise sob contrato (página oficial via busca) | Nativa Brasil | Dado da Receita; os termos de uso não foram lidos (403 no playbook); filtros por CNAE/município na API: NÃO confirmado |
| Casa dos Dados | Consulta/listas por CNPJ | NÃO verificado | Nativa Brasil | NÃO verificado |

Nota (FATO): provedores de raspagem de Google/Meta/LinkedIn podem cumprir a "lei" em alguns países, mas descumprem os termos das plataformas. Para o Mark, integrar um deles significa que o cliente (ou o Mark) fica exposto a esse risco. A recomendação é só integrar provedores que usam fonte oficial ou licenciada, e deixar a chave e o contrato com o cliente.

---

## 6. Resposta 5: LGPD e comunicação (pesquisa, não parecer jurídico)

### 6.1 Pessoa física x contato empresarial

- A LGPD protege dados de pessoa natural. Razão social, CNPJ, endereço comercial e telefone da empresa não são dado pessoal por si, mas: nome de MEI/empresário individual com CPF na razão social, bio de profissional liberal ("Dra. Fulana, dentista"), WhatsApp celular do dono e e-mail pessoal são dado pessoal. A regra do playbook (não guardar CPF, sócios, e-mail pessoal) continua válida e deve valer também para redes sociais: guardar só página/perfil de NEGÓCIO e contato comercial publicado pela própria empresa.
- LGPD art. 7º, § 3º: "O tratamento de dados pessoais cujo acesso é público deve considerar a finalidade, a boa-fé e o interesse público que justificaram sua disponibilização." Art. 7º, § 4º: dispensa o consentimento para dados "tornados manifestamente públicos pelo titular, resguardados os direitos do titular e os princípios previstos nesta Lei." https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm
- Leitura do § 3º (SUPOSIÇÃO): estar na bio do Instagram do negócio não autoriza qualquer uso; a finalidade original (cliente contatar a loja) é diferente de formar lista de prospecção. Por isso o Guia Orientativo de legítimo interesse da ANPD (fev/2024, com modelo de teste no anexo) é relevante: exige finalidade legítima e concreta, necessidade, expectativas do titular e salvaguardas (transparência, descadastro). Art. 10 lista "apoio e promoção de atividades do controlador" como situação concreta, "respeitadas as legítimas expectativas" do titular. https://www.gov.br/anpd/pt-br/assuntos/documentos-e-publicacoes/guia_lgpd_final.pdf (via resultado de busca) e https://www.mattosfilho.com.br/unico/anpd-legitimo-interesse-lgpd/. Os resultados não trouxeram orientação específica da ANPD para prospecção B2B por redes sociais (NÃO verificado).
- Descadastro: art. 18, § 2º, permite ao titular se opor a tratamento feito com dispensa de consentimento. Implicação de produto: botão e canal de descadastro, lista de supressão por contato e por empresa, registro de origem do dado (URL e data) e da base legal (legítimo interesse + teste de balanceamento documentado), e informar o titular na primeira abordagem.
- Papéis: SUPOSIÇÃO: o cliente costuma ser o controlador e o Mark o operador; o Mark deve poder provar origem e permitir exclusão. Validar com advogado.

### 6.2 WhatsApp: mensagem não solicitada

- FATO: política do WhatsApp Business: "You may only contact people on WhatsApp if (a) they have given you their mobile phone number or username ..." e a empresa deve ter opt-in; o método de opt-in é de responsabilidade da empresa; a política manda respeitar pedidos de bloqueio/parada; o WhatsApp pode "restringir ou remover seu acesso" e limitar o volume de mensagens se houver feedback negativo. https://whatsappbusiness.com/pt-br/policy/ (versão em português, via redirecionamento de business.whatsapp.com/policy).
- FATO: documentação do desenvolvedor: "before messaging people on WhatsApp, businesses are required to obtain opt-in permission"; o opt-in deve declarar claramente o nome da empresa e que a pessoa quer receber mensagens; exemplos: SMS, site, telefone (IVR), pessoalmente ou em papel. https://developers.facebook.com/docs/whatsapp/overview/getting-opt-in
- FATO: Termos do WhatsApp (app comum): proíbem "bulk messaging, auto-messaging, auto-dialing", uso "non-personal" sem autorização e criação de contas por meios automatizados; podem desativar ou suspender a conta. https://www.whatsapp.com/legal/terms-of-service. Termos da Plataforma Business: empresa deve honrar pedidos de parar/opt-out, dar avisos de dados; responsabilidade da empresa por suas obrigações legais. https://www.whatsapp.com/legal/WhatsApp-Terms-for-WhatsApp-Business-Platform
- Consequência para o Mark: telefone/WhatsApp de empresa achado na bio ou em diretório NÃO é opt-in. Mensagem fria por API oficial viola a política (SUPOSIÇÃO de leitura: "contatar quem forneceu o número e deu opt-in"). Caminhos mais seguros: ligação, e-mail comercial, formulário do site, anúncio click-to-WhatsApp, ou primeiro contato humano individual, e só depois opt-in registrado. O produto deve marcar contatos prospectados como `sem_opt_in` e bloquear envio em massa e modelos (templates) para eles.
- NÃO VERIFICADO: regras brasileiras de telemarketing e consumidor (Anatel, Procon/CDC, eventual código de autorregulação) para contato por telefone/e-mail; não pesquisei.

---

## 7. Resposta 6: recomendação final, em camadas

Ordem: da mais segura e simples à mais ambiciosa. Esforço = para a equipe do Mark. Custo = quem paga. A camada 0 já existe (dump da Receita + busca web + sites, no playbook).

### Camada 1. Busca filtrada por domínio, só trechos (Instagram, Facebook, LinkedIn /company, TikTok, YouTube)
- O que é: a IA do cliente usa a ferramenta de busca com filtro de domínio (`instagram.com`, `facebook.com`, `linkedin.com/company`) e lê SÓ o título e trecho do resultado; não abre a página. Extrai nome, cidade, bio, telefone, WhatsApp, link do site; registra a URL como fonte.
- Regras novas para o playbook: descartar `linkedin.com/in/` e perfis pessoais; no TikTok, só perfil de negócio (os resultados de hoje foram vídeos de criadores, baixo rendimento); confirmar WhatsApp/telefone conferindo o site da empresa ou o trecho; marcar `whatsapp: provavel`, `opt_in: nao`.
- Esforço: baixo (instrução, 2 campos novos de fonte, regras de descarte). Risco: baixo. Custo: já embutido na IA do cliente. Depende de: a ferramenta de busca do cliente ter filtro de domínio (testado hoje; o `site:` no texto não funcionou).
- Decisão do Marcos: aprovar a regra "não abrir a página da rede" (mantém o que o playbook já diz).

### Camada 2. "Cole o link ou o texto" + conferência no site da empresa
- O que é: a pessoa cola o @ ou link do perfil, ou o texto da bio, e a IA estrutura a ficha, busca o site oficial e preenche CNPJ (agregadores, rodapé do site) e contatos; mantém fonte e data.
- Esforço: baixo. Risco: muito baixo (a pessoa copia e cola; sem automação). Custo: só IA.
- Decisão: onde colocar na interface (aba "Adicionar por link").

### Camada 3. Provedores pagos com a chave do próprio cliente (BYOK) [PAGO]
- O que é: o cliente cola a chave de um provedor com fonte oficial ou licenciada: Brave Search API (busca estável quando a ferramenta de busca da IA é fraca), Hunter/Apollo (e-mail comercial por domínio), Econodata/Speedio/CNPJá (listas brasileiras por CNPJ), por contrato do cliente.
- Esforço: médio (conectores, limites, tratamento de erro, medição de custo). Risco: baixo a médio (depende de cada contrato; LGPD do fornecedor é do cliente verificar). Custo: por cliente (US$ 5 por 1.000 buscas na Brave; assinatura mensal nos demais).
- Não integrar provedores que raspam Google/redes (SerpApi, Serper, Outscraper) como padrão.
- Decisão: quais 1 ou 2 conectores priorizar; se o Mark revende ou só conecta a chave do cliente.

### Camada 4. Google Places API (descoberta por segmento+cidade com telefone e site) [PAGO por uso]
- O que é: busca estruturada "padaria em Santo André" com até 60 resultados por consulta, telefone, site, endereço.
- Problema a resolver antes: a política do Google proíbe copiar e salvar nomes e endereços e pré-carregar/indexar; só place ID pode ficar guardado; lat/long 30 dias. Duas saídas: (a) pedir confirmação por escrito ao Google ou parecer jurídico sobre o uso de armazenamento no CRM do cliente (NÃO verificado se existe exceção para "lead que o usuário escolheu salvar"); (b) desenho conservador: exibir os candidatos na hora, guardar só o place ID e buscar o contato de novo quando a pessoa abrir a empresa, e usar o site da empresa como fonte primária do telefone que entra no CRM.
- Esforço: médio. Risco: médio (termos). Custo: cerca de US$ 0,105 por 60 empresas com telefone e site (cálculo sobre a tabela oficial) e 1.000 chamadas grátis/mês no nível Enterprise; por cliente, com chave própria do cliente (cobrança direta do Google) ou do Mark repassada.
- Decisão: chave do Mark ou do cliente; aceitar o desenho conservador.

### Camada 5. Instagram Business Discovery via app da Meta (enriquecimento de @ conhecido)
- O que é: o cliente conecta a conta Instagram Business ou Creator (ligada a uma Página do Facebook) por login com Facebook; o Mark consulta `business_discovery.username(@alvo)` e traz bio, site, seguidores e contagem de posts, para confirmar que é conta profissional e preencher o site. Não descobre empresas e não devolve telefone (o telefone, quando existe, só aparece se estiver escrito na bio).
- Depende da Meta: Advanced Access para `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement`; App Review com vídeo e caso de uso; verificação do negócio. Cada cliente precisa ter conta profissional e autorizar (atrito alto: muitos clientes não têm).
- Pode usar o mesmo app "MKT PAINEL"? FATO local: o rascunho `C:\Users\Usuario\OpenBot\Shared\mark-crm\analise-app-meta.md` mostra o MKT PAINEL (App ID 1642054630161815) pedindo `ads_read`, `ads_management` e `business_management` e diz expressamente para NÃO pedir `pages_read_engagement` agora; o status no arquivo é "preparação interna, não enviado à Meta" e não menciona permissões de WhatsApp. Isso diverge do que o Marcos descreveu (app em processo de liberação para a API oficial do WhatsApp); a divergência precisa ser conferida. SUPOSIÇÃO: tecnicamente um app pode ter vários produtos, mas misturar um pedido de Instagram/Páginas com a análise em andamento pode atrasar ou ser rejeitado (a própria Meta recomenda pedir só o que o fluxo usa, segundo o rascunho). Recomendo submeter Instagram em outra rodada, depois da aprovação atual, ou em app separado; NÃO verificado se a verificação do negócio é compartilhada entre apps do mesmo portfólio (SUPOSIÇÃO: sim, por negócio).
- Esforço: alto. Risco: médio (reprovação; a Meta pode considerar o uso fora do propósito dos dados). Custo: sem tarifa documentada; custo é de desenvolvimento e suporte.
- Decisão: vale o esforço para enriquecer só @ conhecidos? Meu palpite: não antes das camadas 1 a 4.

### Camada 6. Captura assistida pelo navegador (extensão) — opcional, desligada por padrão
- O que é: Opção B da seção 4.4. Só Instagram e Facebook (LinkedIn desligado). Exige termo de aceite do cliente: ele reconhece que as redes proíbem automação e que a conta é dele.
- Esforço: médio a alto (extensão MV3, revisão da Chrome Web Store, política de privacidade e de "uso limitado", suporte). Risco: médio a alto para a conta do cliente e para a reputação do Mark; não há autorização expressa das redes. Custo: desenvolvimento.
- Decisão: oferecer ou não. Alternativa de menor risco: ficar só na Camada 2 (colar).

### O que NÃO fazer
- Login automático nas redes, guardar senha, cookie ou token de sessão do cliente; "agente de IA com navegador" percorrendo perfis, buscas ou listas em nome do cliente.
- Raspagem em volume (de Instagram, Facebook, LinkedIn, TikTok, Google Maps); contas falsas; proxies; contornar captcha, bloqueio ou limite.
- Abrir páginas de perfil com ferramenta de leitura de URL; listar seguidores, curtidas ou comentários.
- Integrar raspadores de Google Maps ou redes como padrão do produto.
- Usar Meta Content Library, Research API do TikTok ou APIs de parceiros LinkedIn sem elegibilidade (não se qualifica; risco de violar o contrato).
- Guardar dado de pessoa física (perfis pessoais, `/in/`, CPF, sócios); misturar dados de clientes diferentes.
- Disparar mensagem em massa de WhatsApp para contatos prospectados sem opt-in.

---

## 8. Decisões que dependem do Marcos

1. Aprovar o plano em camadas e a ordem (1, 2, 3, 4, 5, 6) e se a Camada 6 (extensão) existe ou não.
2. Camada 4: quem paga o Google Places (chave do Mark ou do cliente) e aceitar o desenho conservador ou pedir confirmação ao Google/advogado antes de guardar nomes e endereços.
3. Camada 5: abrir ou não pedido de Instagram na Meta; reutilizar o MKT PAINEL ou criar app separado; conferir o status real do app (WhatsApp ou Ads) já que o rascunho local diverge do que foi dito.
4. Camada 3: quais provedores conectar primeiro e se o Mark só conecta a chave do cliente ou também revende.
5. Política de contato: prospecção por WhatsApp só com opt-in (bloquear modelos e disparo em massa para contatos prospectados) e quais canais alternativos oferecer (ligação, e-mail comercial, formulário).
6. LGPD: contratar parecer jurídico (base legal, teste de legítimo interesse modelo, aviso na primeira abordagem, lista de supressão, papéis controlador/operador).
7. Aceite de termos do cliente na ativação da Prospecção por IA (responsabilidade por uso de redes e por contato).

---

## 9. URLs consultadas (todas em 2026-12-11)

Meta, Instagram e Facebook
- https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery
- https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery
- https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user
- https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/hashtag-search
- https://developers.facebook.com/docs/features-reference/instagram-public-content-access
- https://developers.facebook.com/docs/instagram-platform/app-review
- https://developers.facebook.com/docs/graph-api/overview/access-levels
- https://developers.facebook.com/docs/pages-api/overview
- https://developers.facebook.com/docs/pages-api/search-pages
- https://developers.facebook.com/docs/features-reference/page-public-metadata-access
- https://developers.facebook.com/docs/features-reference/page-public-content-access/
- https://developers.facebook.com/documentation/development/terms-and-policies/automated-data-collection
- https://developers.facebook.com/terms (Meta Platform Terms, em português)
- https://www.facebook.com/terms.php (Termos de Serviço da Meta, em português)
- https://developers.facebook.com/docs/content-library-and-api/get-access
- https://about.fb.com/news/2022/07/actions-against-scraping-for-hire/
- https://techcrunch.com/2024/01/24/court-rules-in-favor-of-a-web-scraper-bright-data-which-meta-had-used-and-then-sued e https://techcrunch.com/2024/02/26/meta-drops-lawsuit-against-web-scraping-firm-bright-data-that-sold-millions-of-instagram-records/
- https://help.instagram.com/740480200552298 e https://help.instagram.com/581066165581870 (só título na leitura; texto dos termos NÃO lido)

LinkedIn
- https://learn.microsoft.com/en-us/linkedin/
- https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/organization-lookup-api
- https://www.linkedin.com/legal/user-agreement
- https://www.linkedin.com/help/linkedin/answer/a1341387
- https://www.linkedin.com/help/linkedin/answer/90586
- https://news.linkedin.com/2025/linkedin-takes-legal-action-to-defend-member-privacy
- https://martech.org/a-pair-of-lead-gen-providers-have-disappeared-from-linkedin/ (via busca)

TikTok e YouTube
- https://developers.tiktok.com/products/research-api e https://developers.tiktok.com/doc/research-api-faq (via busca)
- https://www.tiktok.com/legal/page/row/terms-of-service/en
- https://developers.google.com/youtube/v3/docs/search/list
- https://developers.google.com/youtube/v3/docs/channels
- https://developers.google.com/youtube/v3/determine_quota_cost
- https://developers.google.com/youtube/terms/developer-policies

Google (Places, Maps, Business Profile, busca)
- https://developers.google.com/maps/documentation/places/web-service/text-search
- https://developers.google.com/maps/billing-and-pricing/pricing
- https://developers.google.com/maps/documentation/places/web-service/policies
- https://cloud.google.com/maps-platform/terms e https://cloud.google.com/maps-platform/terms/maps-service-terms (só título; NÃO lidos)
- https://www.google.com/help/terms_maps/
- https://developers.google.com/my-business/content/prereqs e https://developers.google.com/my-business/content/faq (via busca)
- https://blog.google/technology/safety-security/serpapi-lawsuit/ (via busca)
- https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement e https://brave.com/learn/google-api-shutdown/ (via busca)

Provedores
- https://serpapi.com/pricing, https://hunter.io/pricing, https://www.apollo.io/pricing, https://serper.dev
- Resultados de busca: Brave Search API (https://api-dashboard.search.brave.com/documentation/pricing), Outscraper (https://outscraper.com/pricing/), Econodata (https://econodata.com.br/prospectar-planos-e-precos), Speedio (comparativos em https://www.socialhub.pro/alternativa-speedio/ e https://www.b2bstack.com.br/), CNPJá (https://cnpja.com/pricing), Snov.io LGPD (https://snov.io/br/lgpd), comparativos de Apollo/Lusha em https://syncgtm.com/blog/best-b2b-database-brazil e https://resources.rework.com/pt/tools/sales-intelligence/lusha-vs-apollo

LGPD, WhatsApp e navegador
- https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm (lido até o caractere 100.000 de 125.310)
- https://www.gov.br/anpd/pt-br/assuntos/documentos-e-publicacoes/guia_lgpd_final.pdf e https://www.mattosfilho.com.br/unico/anpd-legitimo-interesse-lgpd/ (via busca)
- https://whatsappbusiness.com/pt-br/policy/
- https://developers.facebook.com/docs/whatsapp/overview/getting-opt-in
- https://www.whatsapp.com/legal/terms-of-service e https://www.whatsapp.com/legal/WhatsApp-Terms-for-WhatsApp-Business-Platform
- https://developer.chrome.com/docs/extensions/develop/concepts/activeTab
- https://developer.chrome.com/docs/webstore/program-policies/limited-use (via busca)

Interno
- C:\Users\Usuario\OpenBot\Shared\Prospeccao\playbook-pesquisa-ia.md
- C:\Users\Usuario\OpenBot\Shared\mark-crm\analise-app-meta.md

---

## 10. Não verificado

- Texto literal dos termos de uso do Instagram (a página só devolveu "Help Center"); a frase sobre "automated way without our express permission" veio de resultado de busca de cópia/exibit judicial.
- Texto literal da seção 3.2.3 dos termos do Google Maps Platform e dos Service Specific Terms (leitura devolveu só título); usei a página de política da Places API e os termos do Maps para o usuário final. Se existe cláusula específica sobre lead generation: não achei.
- Se o Google permite guardar no CRM do cliente um contato que o usuário escolheu salvar a partir do Places (a leitura literal diz que não; exceção NÃO encontrada).
- Limites de taxa do Business Discovery e se a Meta aprova prospecção como caso de uso; se um mesmo app pode somar Instagram sem atrasar a análise atual; se a verificação do negócio já feita serve para outro app.
- Qual é o status real do MKT PAINEL (o rascunho local é de Ads e "não enviado"; o Marcos falou em API oficial do WhatsApp).
- Página "Company Search" do LinkedIn e se alguma API pública de busca de empresas existe para parceiros aprovados.
- APIs do TikTok além da Research API (Display, Business); termos de comércio (Commercial Terms) do TikTok.
- Custo real e cota do `search.list` do YouTube (leituras divergentes: 1 ou 100 unidades) e existência de e-mail de contato de canal na API.
- Valor das parcerias LinkedIn e tarifa de qualquer API de rede social; Serper, Brave e Apollo: preços vêm de terceiros e podem estar desatualizados; Speedio sem página oficial lida; Econodata sem tabela pública; Casa dos Dados não pesquisada.
- Conformidade LGPD de cada provedor pago e de cada termo de uso do fornecedor (Outscraper, Serper, Lusha, Apollo): nenhuma declaração oficial lida.
- Se há processo de Meta ou LinkedIn contra usuário final de extensão (não achei; busca limitada a 2021 a 2025 para a Meta e a casos de empresas); frequência real de banimento de contas por extensão assistida de baixo volume.
- Se o Google concluiu o caso contra a SerpApi (sem decisão no que li).
- Rendimento das buscas filtradas: amostra de 1 consulta por rede, em 1 ferramenta; resultados resumidos por modelo (números de telefone e WhatsApp não foram conferidos no original e não foram copiados para este documento).
- Regras brasileiras de telemarketing e de consumidor (Anatel, CDC, Procon, autorregulação) para telefone e e-mail; orientação específica da ANPD sobre prospecção B2B e sobre dados tornados públicos (apenas a agenda regulatória, sem texto final).
- Texto da LGPD além do caractere 100.000 da página (artigos fora dos citados não foram lidos).
