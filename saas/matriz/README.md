# Conta matriz do Mark CRM

Cada instalação tem uma conta matriz. Escolha o endereço da matriz no primeiro
provisionamento e use a conta existente quando migrar uma instalação. O cadastro público sempre cria contas comuns. No Docker individual, a conta
inicial já é a matriz e o catálogo começa vazio.

O item **Modo SaaS** aparece no menu lateral quando o dono entra na conta matriz.
O catálogo reúne todas as contas do registro de operação, incluindo as criadas
pelo site e por outros canais. O dono pode criar uma conta Essencial, suspender,
reativar e abrir o painel de cada conta ativa.

No login único, **Abrir painel** envia para a entrada central da conta escolhida.
Use as credenciais autorizadas naquela conta. Para retornar à matriz, volte à
tela de entrada e entre com o login da matriz. As credenciais iniciais das contas
criadas manualmente ficam com o responsável pelo servidor, pelo fluxo do markctl.

## Ligar na instalação

Depois de construir e registrar a primeira imagem Mark CRM, prepare a matriz
antes de abrir o cadastro ao público.

```bash
# Nova instalação. Use o e-mail de login do responsável.
sudo bash saas/matriz/instalar.sh --criar admin@example.invalid

# Instalação existente. Use o slug da conta matriz já provisionada.
sudo bash saas/matriz/instalar.sh matriz
```

O instalador identifica a matriz em /etc/markcloud/markcrm-matriz.conf, publica
o catálogo em /srv/markcloud/markcrm/matriz/catalogo e configura o volume
somente para leitura. O serviço de operações usa um socket Unix privado nesse
volume, disponível somente na matriz. O Caddy encaminha a rota do painel
/api/saas/clientes com a sessão normal. A aplicação verifica o dono e a origem da
requisição. O socket interno fica fora das rotas públicas.

A configuração pertence à instalação. Uma nova execução com o mesmo slug
atualiza os arquivos sem reiniciar o painel. Se o serviço de operações já
estiver ativo, reinicie-o quando a matriz não tiver operações em andamento. Para uma conta já criada, recrie
somente a matriz com a imagem atualizada. O login único é o padrão. Em uma
instalação antiga com subdomínios, a opção entrada_unica pode ser false no
arquivo da matriz até migrar a entrada central.

Confira o menu com o login de dono e confira que ele não aparece para uma conta
comum nem para um gestor da equipe.

No instalador, encaixe essas etapas depois que a imagem e a primeira conta
estiverem disponíveis. Reuse o arquivo de configuração existente nas
atualizações. O serviço lê o registro com o mesmo bloqueio usado pelo markctl
e publica apenas nome, código, plano e estado. A lista se atualiza imediatamente
após uma operação da matriz, ou em até 30 segundos para mudanças externas. O
serviço usa os mesmos comandos de criação e operação do markctl. Para reativar
uma conta que ainda está em teste, ele consulta a vigência no cadastro. O
bloqueio por teste vencido é resolvido pela cobrança.

O link central usa /entrar/?conta=<slug>. A entrada precisa respeitar esse
destino após a autenticação da conta. Ative o menu de operações junto com a
versão da entrada que dá suporte a esse endereço.
