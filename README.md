# Mark CRM

**WhatsApp, CRM, estoque e financeiro no seu próprio servidor.**

Criado por **Marcos Roberto**. Distribuição gratuita. A VPS, o domínio e os serviços de IA que você contratar têm custo próprio.

> **Projeto em melhoria constante.** Recursos são adicionados e ajustados com frequência. Faça [backup](#backup-e-atualização) antes de atualizar e leia as [limitações atuais](#limitações-atuais).

![Funil de vendas](docs/img/funil.jpg)

*As imagens desta página usam dados fictícios.*

## Sumário

- [O que o sistema faz](#o-que-o-sistema-faz)
- [Requisitos](#requisitos)
- [Onde hospedar](#onde-hospedar)
- [Instalação passo a passo](#instalação-passo-a-passo)
- [Domínio próprio com HTTPS](#domínio-próprio-com-https)
- [Configuração](#configuração)
- [Login com Facebook/Google/LinkedIn pela ponte central](#login-com-facebookgooglelinkedin-pela-ponte-central)
- [Evento Meta pela conversa](#evento-meta-pela-conversa)
- [Usuários de estoque e financeiro](#usuários-de-estoque-e-financeiro)
- [Inteligência artificial](#inteligência-artificial)
- [API e webhooks](#api-e-webhooks)
- [Backup e atualização](#backup-e-atualização)
- [Problemas comuns](#problemas-comuns)
- [Limitações atuais](#limitações-atuais)
- [Segurança e uso responsável](#segurança-e-uso-responsável)
- [Implementação sob medida](#implementação-sob-medida)
- [Autoria, créditos e licença](#autoria-créditos-e-licença)

## O que o sistema faz

### WhatsApp

- Conversas, grupos, contatos, arquivos, figurinhas e agenda de contatos.
- Nos números conectados por QR, Conversas mostra produtos de catálogo, fotos e vídeos de álbuns e o texto de listas, botões, modelos e eventos. Quando o formato ainda não é reconhecido, o painel deixa um aviso para abrir no celular.
- Etiquetas (manuais e por regras), favoritas, respostas rápidas e busca.
- Mensagens agendadas, rascunhos para aprovação e fila de downloads de documentos.
- Programação de mensagens em grupos, sequências de retorno e acompanhamento de orçamento. São envios automáticos: só funcionam quando você cria e liga.
- Indicadores de tempo de resposta, clientes esperando retorno e relatório do dia.
- **API oficial da Meta** (WhatsApp Business Platform), em *Configurações > Canais > WhatsApp*. Cadastre o número, teste a conexão e configure o endereço de recebimento por número ou conta. Em *Conversas*, leia mensagens, abra mídias e responda com texto ou modelo aprovado. Token e chave secreta ficam criptografados no servidor.
- **Marketing > Conexões com login**: botões *Entrar com Facebook / Google / LinkedIn* (OAuth 2.0) no lugar de colar token. O gestor cadastra o app de cada plataforma (ID e chave secreta, criptografados e mostrados só mascarados); o painel guarda o token de longa duração (Meta) ou o refresh token (Google). Endereço de retorno: `https://SEU-DOMINIO/marketing/oauth/retorno`. Google Ads exige token de desenvolvedor aprovado e tela de consentimento publicada; Meta exige Análise do app (`ads_read`); LinkedIn exige o produto Advertising API aprovado. Colar token manualmente continua disponível em *Avançado*.

Para manutenção de um número por QR, `BRIDGE_RECUPERAR_INDISPONIVEIS=1` habilita o pedido de uma cópia ao celular principal nos casos de indisponibilidade ou falha de leitura identificados pelo WhatsApp. A resposta depende do celular e do WhatsApp. Para cobrir uma lacuna recente, a rota interna `POST /api/history` da ponte aceita `before_id` com o ID de uma mensagem já gravada no mesmo chat, logo depois da lacuna. Ela pede até 50 mensagens anteriores a essa referência. O celular precisa estar conectado e ainda ter acesso ao histórico e à mídia.

### CRM

- Ficha do cliente ligada à conversa, com origem e responsável.
- Funil configurável: criar, renomear, ordenar e colorir etapas, arrastar oportunidades, registrar ganho, perda e motivo.
- Produtos e serviços; propostas com itens, desconto, validade, situação e impressão em PDF pelo navegador.
- Tarefas, atividades, relatórios, histórico, arquivamento com restauração, importação e exportação CSV.
- Campos personalizados (texto, número, data, lista, sim/não).

### Estoque

![Estoque](docs/img/estoque.jpg)

- Cadastro de produtos com SKU, unidade, depósito, categoria, fornecedor, código de barras, custo, preço e estoque mínimo.
- Entradas e saídas com motivo, sem permitir saldo negativo, e conferência de contagem física.
- Alerta de estoque mínimo, sugestão de reposição, valor em estoque a custo e histórico recente.

### Financeiro

![Financeiro](docs/img/financeiro.jpg)

- Contas a pagar e a receber, parcelamento em até 24 vezes e categorias.
- Baixa total ou parcial com data, forma de pagamento e observação.
- Vencidos, vencimentos em 7 dias, fluxo mensal previsto e realizado.
- Consulta por pergunta sobre estoque e financeiro, respondida com os dados cadastrados.

### Plataforma

- Login com e-mail e senha, recuperação de senha por e-mail (com o seu SMTP).
- Usuários com permissão separada para estoque e financeiro.
- Chaves de API por módulo e webhooks assinados.
- Log de atividades (Configurações > Log de atividades): quem fez o quê e quando, com busca, filtros e exportação em CSV, só para o gestor. Não guarda senhas, chaves nem o texto das mensagens; mantém 90 dias.
- Tema claro, escuro ou automático.

## Requisitos

| Item | Recomendação |
| --- | --- |
| Servidor | VPS Linux 64 bits (x86_64), por exemplo Ubuntu LTS |
| Programas | `git`, [Docker Engine](https://docs.docker.com/engine/install/) e o plugin [Docker Compose](https://docs.docker.com/compose/install/linux/) |
| Memória | 2 GB ou mais (a compilação consome bem mais que o uso diário) |
| Disco | 10 GB livres ou mais, além do espaço para as mídias das conversas |
| Rede | Internet liberada para compilar e para conectar ao WhatsApp |
| WhatsApp | Um celular com o número que será conectado |
| Domínio | Opcional, para acessar sem túnel SSH |

## Onde hospedar

Funciona em qualquer provedor de VPS. Se for contratar, use o meu link da **Hostinger**:

**https://www.hostinger.com/br?REFERRALCODE=1MARCOSROBE85**

É um link de indicação: você pode receber desconto e eu posso receber uma comissão, o que ajuda a manter o projeto. Escolha um plano **VPS** (não a hospedagem de sites) com Ubuntu LTS.

## Instalação passo a passo

A instalação individual começa com uma conta matriz, usada pelo dono do painel.
Em uma operação com vários clientes, o menu **Modo SaaS** da matriz mostra as
contas registradas em [uma mesma instalação](saas/matriz/README.md).

Os comandos abaixo são executados no servidor, conectado por SSH.

**1. Instale o Docker e o Compose** seguindo a [documentação oficial](https://docs.docker.com/engine/install/) da sua distribuição. Confira:

```bash
docker --version
docker compose version
```

**2. Baixe o projeto:**

```bash
git clone https://github.com/pcblindao/mark-whatsapp-crm.git
cd mark-whatsapp-crm
```

**3. Instale:**

```bash
bash install.sh
```

O instalador pergunta o **e-mail que você usará para entrar**, cria o arquivo `.env`, gera a chave dos webhooks e compila o sistema. A primeira compilação leva alguns minutos.

Sem terminal interativo, informe o e-mail no próprio comando:

```bash
PAINEL_LOGIN_EMAIL=voce@seudominio.com bash install.sh
```

**4. Veja a senha inicial:**

```bash
docker compose exec crm cat /data/WhatsApp-Assistente/painel/ACESSO.txt
```

**5. Abra o painel.** A porta 8780 só responde dentro do servidor. No **seu computador**, abra um túnel e deixe a janela aberta:

```bash
ssh -L 8780:127.0.0.1:8780 usuario@IP_DA_VPS
```

Acesse `https://localhost:8780`. O navegador avisa sobre o certificado, que é criado pelo próprio painel: clique em *Avançado* e *Continuar*. Entre com o e-mail e a senha.

**6. Conecte o WhatsApp:** clique em **Escanear QR code** e, no celular, abra *WhatsApp > Aparelhos conectados > Conectar um aparelho*. A sincronização do histórico depende do WhatsApp e pode demorar.

O CRM fica em `/crm` e o estoque e financeiro em `/gestao`.

**7. Troque a senha** em *Configurações > Acesso pela rede*, ou pelo terminal:

```bash
docker compose exec crm python /data/WhatsApp-Assistente/painel/server.py --nova-senha "SUA-SENHA-LONGA"
```

## Domínio próprio com HTTPS

1. Crie um registro DNS do tipo A apontando, por exemplo, `crm.seudominio.com` para o IP da VPS.
2. Edite o `.env`:

```ini
CRM_DOMAIN=crm.seudominio.com
CRM_PROXY_CONFIAVEL=1
```

3. Aplique: `docker compose up -d`
4. Coloque um proxy HTTPS na frente. Com o [Caddy](https://caddyserver.com/docs/install) instalado no servidor, o `/etc/caddy/Caddyfile` fica assim:

```caddy
crm.seudominio.com {
    reverse_proxy 127.0.0.1:8780 {
        flush_interval -1
    }
}
```

5. Recarregue: `sudo systemctl reload caddy`. Libere as portas 80 e 443 no firewall e **não** libere a 8780.

Outro proxy (Nginx, Nginx Proxy Manager, Traefik) também serve, desde que mantenha o cabeçalho `Host`, envie `X-Forwarded-For` e `X-Forwarded-Proto: https`, não use buffer (as atualizações são em tempo real) e aceite arquivos grandes se você for enviar anexos pelo painel.

Com `CRM_DOMAIN` preenchido, o painel passa a atender somente por esse endereço; o HTTPS é responsabilidade do proxy.

Marque `CRM_PROXY_CONFIAVEL=1` apenas quando o proxy for seu. Sem isso, a API não aceita chamadas pelo domínio.

## Configuração

Variáveis do arquivo `.env` (depois de alterar, rode `docker compose up -d`):

| Variável | Para que serve | Padrão |
| --- | --- | --- |
| `PAINEL_LOGIN_EMAIL` | E-mail de acesso, aplicado quando ainda não há um cadastrado | perguntado na instalação |
| `PANEL_WEBHOOK_MASTER_KEY` | Assina os webhooks. Não troque depois de criar webhooks | gerada na instalação |
| `CRM_DOMAIN` | Domínio público do painel | vazio (acesso por túnel) |
| `CRM_PROXY_CONFIAVEL` | `1` quando há um proxy HTTPS seu na frente | vazio |
| `CRM_PORT` | Porta no servidor. Se mudar, faça o túnel como `-L 8780:127.0.0.1:NOVA_PORTA` | `8780` |
| `TZ` | Fuso horário | `America/Sao_Paulo` |

Para trocar o e-mail de acesso depois:

```bash
docker compose exec crm python /data/WhatsApp-Assistente/painel/server.py --definir-email voce@seudominio.com
```

Pela própria tela de configurações você ajusta empresa, etapas do funil, campos personalizados, avisos, e-mail de recuperação (SMTP), integrações de IA e API.

## Login com Facebook/Google/LinkedIn pela ponte central

Cada instalação fica no próprio servidor e domínio, mas não precisa criar app na Meta, no Google ou no LinkedIn. Em *Marketing > Conexões*, o botão *Entrar com ...* usa o app do painel central quando a instalação não tem app próprio:

1. A instalação cria um pedido de uso único e manda a pessoa ao painel central (`/ponte/oauth/iniciar`), junto com o resumo (sha256) de um verificador que fica só na instalação.
2. O painel central leva a pessoa à plataforma com o endereço de retorno dele (`https://PAINEL-CENTRAL/marketing/oauth/retorno`, o único cadastrado nos apps), troca o código pelo acesso no próprio servidor e devolve a pessoa à instalação só com um código de resgate (vale 5 minutos, uma vez).
3. A instalação busca o acesso de servidor para servidor (`POST /ponte/oauth/resgatar`, com o verificador) e grava a conexão como no login direto.
4. Google e LinkedIn renovam o acesso pelo painel central (`POST /ponte/oauth/renovar`). O token da Meta dura cerca de 60 dias; depois disso, basta entrar de novo.

A chave secreta dos apps nunca sai do painel central e o token nunca passa pela barra de endereço do navegador. Quem preferir pode cadastrar o app próprio pelo link *Usar app próprio*; com app próprio, o login é direto, sem passar pela ponte.

| Variável | Para que serve | Padrão |
| --- | --- | --- |
| `MARK_PONTE_OAUTH` | `1` liga o papel de ponte (só no painel central, que tem os apps cadastrados em *Marketing > Conexões*) | vazio |
| `MARK_PONTE_OAUTH_URL` | Endereço do painel central usado como ponte. Vazio desliga a ponte nesta instalação | `https://whatsapp.mktcommarcos.com.br` |

## Evento Meta pela conversa

Com a Meta Ads conectada em *Marketing > Conexões*, a conversa ganha o botão *Evento Meta* no menu da direita. Ele envia à Meta o resultado da conversa (compra, lead qualificado, pedido criado etc.) pela Conversions API para mensagens (`action_source: business_messaging`, canal `whatsapp`), para melhorar a otimização dos anúncios de clique para o WhatsApp.

- Rotas: `GET /api/meta-eventos/status?chat=<id>` e `POST /api/meta-eventos/enviar` (`{chat, evento, valor, moeda, dataset}`). Permissão: área *Conversas* (ver para abrir, responder para enviar).
- O token é o da conexão Meta salva no servidor e nunca vai ao navegador. Para enviar eventos, o acesso conectado precisa poder usar o conjunto de dados (pixel), normalmente com `ads_management` ou `business_management`.
- O telefone vai só como resumo SHA-256 (dígitos com código do país). Quando o contato chegou por um anúncio, vai também o `ctwa_clid`: nos números por QR Code ele é lido da mensagem guardada pela ponte (`externalAdReply.ctwaClid`); na API oficial, do `referral.ctwa_clid` do webhook (a partir desta versão).
- Os conjuntos de dados são listados das contas de anúncios (`/adspixels`) ou das empresas (`/owned_pixels`); se nada aparecer, digite o ID. O último escolhido fica salvo.
- Cada envio fica registrado por conversa em `meta_eventos.db` (sem token). A versão da Graph API segue `MARK_META_GRAPH_VERSION`.

## Usuários de estoque e financeiro

Quem entra com o login principal é administrador. Para criar um usuário com acesso somente a estoque e/ou financeiro:

```bash
docker compose exec -w /data/WhatsApp-Assistente/painel crm \
  python manage_gestao_users.py maria '{"estoque":["write"],"financeiro":["read"]}'
```

O comando pede uma senha de pelo menos 12 caracteres. Permissões disponíveis: `read`, `write` e `admin`. O usuário entra em `/gestao`.

Para o restante do painel (WhatsApp, contatos, CRM, estoque, financeiro e demais áreas), o gestor também pode criar usuários individuais com login próprio e escolher uma função (como Gestor, Atendente, Vendedor, Financeiro, Estoque ou Somente leitura), definindo o nível de acesso por área, se a pessoa vê apenas os próprios clientes no CRM e quais números de WhatsApp pode usar.

## Métricas do Início

A tela **Início** mostra os números do dia em cards. Em **Personalizar**, cada pessoa muda a ordem, esconde cards ou volta ao padrão. Em **+ Nova métrica**, ela cria cards próprios a partir de modelos prontos (conversas por dia, tempo de primeira resposta, funil de vendas, receita recebida...) ou monta um do zero, passo a passo.

As métricas só usam dados que já estão no painel e respeitam as permissões de cada função. O catálogo de fontes, os limites e a API estão em [docs/metricas.md](docs/metricas.md).

## Inteligência artificial

Opcional. Serve para sugerir respostas, resumir e corrigir mensagens e responder perguntas sobre o seu atendimento. Nos agentes de atendimento, você escolhe entre o modo **revisão** (a IA cria um rascunho para alguém da equipe aprovar antes de enviar) e o modo **automático** (a IA envia a resposta diretamente na conversa quando o agente está ativo).

No painel, abra as integrações de IA e conecte um provedor com a **sua chave de API**: Claude (Anthropic), OpenAI ou Qwen (Alibaba). Cada provedor cobra pelo uso.

Você escolhe a **IA em uso** e uma **reserva**, usada automaticamente se a primeira falhar.

Ao usar a IA, trechos das conversas são enviados ao provedor escolhido. Avalie isso antes de ativar, especialmente quanto à LGPD.

O login com conta de assinatura (ChatGPT ou Claude) exige programas externos que a imagem Docker não inclui. A transcrição de áudios e a leitura de documentos anexados à IA também dependem de componentes que não vêm nesta instalação.

## API e webhooks

- **API REST** em `/api/v1/` para conversas, CRM, estoque e financeiro, com chaves por módulo (leitura ou escrita), válidas por 90 dias.
- **Webhooks** assinados com HMAC-SHA256: `conversas.sent`, `crm.updated`, `estoque.created`, `estoque.movement`, `financeiro.created` e `financeiro.settled`.

Crie chaves e webhooks em *Configurações > API e Webhooks*.

```bash
curl -H "Authorization: Bearer SUA_CHAVE" https://crm.seudominio.com/api/v1/estoque
```

Endereços, campos, exemplos e verificação de assinatura: **[documentação da API](docs/API.md)**.

## Backup e atualização

Todos os dados (conversas, sessão do WhatsApp, CRM, estoque, financeiro, senhas e chaves) ficam no volume `mark-whatsapp-crm_crm_data`. Guarde também o arquivo `.env`.

Backup, com o sistema parado:

```bash
docker compose stop
docker run --rm -v mark-whatsapp-crm_crm_data:/data -v "$PWD":/saida debian:bookworm-slim \
  tar -czf /saida/backup-crm.tar.gz -C /data .
docker compose start
```

Esse arquivo dá acesso ao seu WhatsApp: guarde em local seguro e não compartilhe.

Atualização, depois do backup:

```bash
git pull --ff-only
bash install.sh
```

**Nunca** use `docker compose down -v`: o `-v` apaga todos os dados.

## Problemas comuns

```bash
docker compose ps
docker compose logs --tail=100
docker compose exec crm tail -n 60 /data/painel-error.log
docker compose exec crm tail -n 60 /data/bridge.log
```

| Sintoma | O que conferir |
| --- | --- |
| A página não abre | O túnel SSH está aberto? O container aparece como `Up` em `docker compose ps`? |
| "Dados de acesso incorretos" | Confira o e-mail e a senha; após 5 erros, aguarde 15 minutos |
| Abre pelo túnel, mas não pelo domínio | `CRM_DOMAIN` igual ao endereço digitado e proxy enviando `Host` e `X-Forwarded-Proto` |
| API responde "requer HTTPS e proxy confiável" | `CRM_PROXY_CONFIAVEL=1` no `.env` |
| QR code expirou | Gere outro em **Escanear QR code** |

## Limitações atuais

- Uma empresa por instalação. Já existem usuários individuais com funções e permissões separadas por área (WhatsApp, CRM, estoque, financeiro e demais módulos), além de limite por número de WhatsApp.
- Estoque com um depósito por produto e quantidades inteiras; sem estorno de movimento nem ligação automática entre estoque e financeiro.
- Financeiro sem edição de lançamento, estorno de baixa, contas bancárias, recorrência ou exportação. Não substitui contabilidade nem emite nota fiscal.
- Webhooks de estoque e financeiro disparam para operações feitas pela API, não pelas telas.
- Números da API oficial da Meta permitem atendimento manual em Conversas. Texto livre fica disponível por 24 horas após a última mensagem do cliente. Depois desse prazo, use um modelo aprovado com campos de texto. Agentes de IA e automações usam os números conectados por QR Code.
- A instalação Docker configura **um** número. O uso de [vários números](docs/MULTI-CONTA.md) está em homologação e exige configuração manual.
- A instalação foi testada com Docker em Linux x86_64. Outras arquiteturas não foram verificadas.

## Segurança e uso responsável

- A conexão usa uma ponte não oficial baseada em [whatsmeow](https://github.com/tulir/whatsmeow), **sem afiliação ou aprovação da Meta**. O WhatsApp pode limitar ou banir números, principalmente em envios em massa ou para quem não pediu contato. O funcionamento depende do protocolo do WhatsApp e pode parar após mudanças dele.
- Envie mensagens apenas para quem autorizou e cumpra a LGPD.
- Mantenha a porta 8780 fechada para a internet, use senha longa e atualize o servidor.
- O software é fornecido sem garantias.

## Implementação sob medida

Quer ajuda para instalar, adaptar ao seu negócio, integrar com outro sistema pela API ou criar um recurso novo? Para uma **implementação sob medida**, [abra uma issue](https://github.com/pcblindao/mark-whatsapp-crm/issues/new) com o título **Implementação sob medida** e descreva o que precisa.

As issues também servem para relatar erros e enviar sugestões. Elas são **públicas**: não publique senhas, chaves, telefones, dados de clientes ou conversas.

## Autoria, créditos e licença

**Marcos Roberto**, criador do Mark CRM.

A ponte deriva do [whatsapp-mcp](https://github.com/lharries/whatsapp-mcp), de Luke Harries; a licença original está em [`licenses/whatsapp-mcp-MIT.txt`](licenses/whatsapp-mcp-MIT.txt). As dependências mantêm suas próprias licenças.

O código original do Mark CRM tem uso gratuito, conforme a [LICENSE](LICENSE).
