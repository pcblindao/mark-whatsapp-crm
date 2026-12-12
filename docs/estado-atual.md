# Estado atual do Mark CRM / MarkCloud (12/12/2026)

Guia para continuar o trabalho de outra máquina.

## No ar (https://crm.markcloud.com.br)
- Login único em `/entrar/`, painel em `/app/`. Sem subdomínio por cliente.
- Cadastro na home (seção `#comece`), **ainda fechado ao público**. Só abrir (`--abrir`) depois que os Testes aprovarem o teste completo.
- SaaS dentro do painel (menu "SaaS", só para a matriz).
- Conexão Meta: botão "Continuar com Facebook" → BM → conta de anúncios → pixel. Eventos de conversão vão para o pixel salvo.
- O assistente de IA "Pergunte sobre esta conversa" funciona de novo (ChatGPT só na matriz).

## Prospecção (11/12, noite) - publicada em matriz, Padaria e GitHub (git-d6ee0b1)
- **Mapa grande** com busca, filtros e lista lateral. Funciona no celular com alternância Mapa/Lista.
- **Catálogo da Receita só na matriz:** `catalogo-cnpj.db` com 667.572 empresas ativas e coordenadas (Campinas e Grande ABC, edição 2026-11-14). Os clientes **ainda não têm** catálogo (334 MB por conta; o Arquiteto pode desenhar um catálogo compartilhado). O arquivo não vai para o GitHub (`*.db`). Cópia local em `Shared/Prospeccao/catalogo-cnpj-completo.db` (SHA-256 prefixo 4dd951573680cd3b) e backup do antigo na VPS em `/root/backup-catalogo-marcos-20261211-1735`.
- **"IA pesquisar":** a IA da conta pesquisa na web, valida o CNPJ (catálogo, cache, Minha Receita, BrasilAPI, open.cnpja), mostra os pinos no mapa com os passos ao vivo e salva as pesquisas por conta. Módulos: `painel/prospeccao_web.py`, `prospeccao_cnpj.py`, `prospeccao_pesquisas.py`. Limites padrão: 5 pesquisas por dia e 40 por mês.
- **Provedores com busca na web:** OpenAI (chave de API), Claude (chave de API) e **Kimi (Moonshot AI, novo)**. Conta OpenAI via Codex, Conta Claude e Qwen só usam o catálogo da Receita.
- **Kimi:** chave em https://platform.kimi.ai/console/api-keys (saldo mínimo de US$1). Modelo padrão `kimi-k3.1-pro`. **Nunca foi testado com chave real nem custo real.**
- Playbooks: `docs/prospeccao-playbook-pesquisa-ia.md` (como qualquer IA repete o processo) e `docs/prospeccao-estudo-redes-sociais.md` (Instagram, Facebook, LinkedIn, Google: o que é permitido).
- **Decisões do Marcos pendentes:** ordem das camadas de redes sociais (recomendado: busca filtrada por domínio primeiro), Google Places (custo e termos), parecer jurídico LGPD/opt-in de WhatsApp, onde baixar o dump mensal da Receita (estado de SP inteiro dá ~7 a 10 GB e não cabe na VPS), cotas comerciais (50/25 piloto, 300/150 comercial).

## Em andamento
- **Menu lateral escuro e nomes sem corte** (commit `87affee`): publicado e conferido no ar em 11/12.
- **Meta:** o endereço de retorno `https://crm.markcloud.com.br/marketing/oauth/retorno` já está cadastrado no app MKT PAINEL. Falta o Marcos colar **uma vez** o ID do app (1642054630161815) e a chave secreta em Marketing › Conexões › Meta Ads › "Configuração da plataforma". Depois disso, testar o login. Se o app exigir `config_id` (Login do Facebook para Empresas), ajustar `painel/marketing_oauth.py`.
- **Revisão Meta:** a Análise do app (ads_read, ads_management, business_management) é necessária para os clientes.

## Última sessão (11/12, fim da tarde)
- Menu lateral: o fundo era branco fixo e os nomes saíam cortados. Corrigido (87affee) e publicado na matriz e na Padaria.
- Disco da VPS: com aprovação do Marcos, foi apagada só a cópia de deploy das 11:42. A cópia das 12:07 foi testada e continua guardada. Hoje há 18,2 GiB livres (62% de uso). Os backups novos 122115 e 122204 foram conferidos.
- Meta: o endereço de retorno do CRM novo foi cadastrado no app MKT PAINEL e conferido. A página com a chave do app ficou aberta no navegador do OpenBot. Falta o Marcos copiar a chave e colar no CRM.
- O Marcos vai continuar de outra máquina.

## Sessão de 12/12 (publicado e conferido)
- **Login persistente** (`baaf0e8`) na matriz: sessão de 30 dias renovada com o uso, limite de 400 dias. `/entrar/` com sessão ativa abre direto em `/app/`. Falta conferir no ar o botão Sair em várias abas.
- **Número 2** atualizado para o mesmo código do painel principal. As bases foram preservadas, nenhuma mensagem saiu na partida e as pontes não reiniciaram. O `novidades.json` de lá tem duas notas próprias (menu escuro e conexão Meta Ads): preservar nas próximas publicações.
- **Reinício da matriz** não troca mais o painel pelo código antigo da imagem. Recriar o contêiner ainda perde a biblioteca `qrcode`, necessária para o MFA.
- **WhatsApp principal desconectado** às 12:07:15 (device_removed), antes da publicação. Reconectar pelo QR code.
- **Backup diário** falhou em 12/12 por falta de espaço. O manual das 11:53 está verificado. É preciso liberar cerca de 3,5 GiB antes das 03:00 de 13/12.
- **Antes de abrir o cadastro:** corrigir o `cadastro-verificar`, que falha com ValueError ao avisar uma conta bloqueada.

## Pendências
1. Testes: confirmar o cadastro pelo link, o menu corrigido e o `/saas` como dono. Depois disso, abrir o cadastro.
2. Bugs pequenos:
   - O nome do perfil deve ser o nome digitado no cadastro.
   - A nota de novidades aparece para os clientes.
   - O QR mostra "expira em 0:04" logo ao abrir.
3. Disco da VPS: guardar só 1 cópia de deploy e criar um backup externo (o Marcos escolhe o destino).
4. O widget de WhatsApp do site (branch `wt-site-widget`) aguarda a aprovação do Marcos.
5. Cobrança automática: o plano ainda não foi decidido.
6. Upgrade da VPS: mostrar o preço antes. Não comprar sem aprovação.

## Regras que continuam valendo
- VPS: 189.24.18.60. Nunca mexer em 37.148.133.142.
- Deploy:
  - Fazer backup antes.
  - Reiniciar só o painel, sem tocar nos processos do WhatsApp.
  - Colocar uma nota em `painel/novidades.json`.
  - `MARK_META_MOCK` nunca deve existir em produção.
- E-mail do sistema: só pela nossa VPS (no-reply@markcloud.com.br). Testes de e-mail usam só caixas @markcloud.com.br.
- Nada de segredos, e-mail do dono ou nomes reais de clientes no repositório.
- Não aceitar Pull Requests de terceiros.

## Testes
- SaaS: `python -B -m unittest tests.test_saas_matriz tests.test_saas_env tests.test_saas_suporte`
- Meta: `python -B -m unittest tests.test_meta_saas tests.test_marketing_oauth tests.test_ponte_oauth`
- Cadastro: `python -B -m unittest discover -s saas/cadastro/tests -t saas/cadastro`
