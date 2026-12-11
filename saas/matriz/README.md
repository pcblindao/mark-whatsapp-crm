# Conta matriz do Mark CRM

Cada instalação tem uma conta matriz. Escolha o endereço da matriz no primeiro
provisionamento e use a conta existente quando migrar uma instalação. O cadastro público sempre cria contas comuns. No Docker individual, a conta
inicial já é a matriz e o catálogo começa vazio.

O item **Modo SaaS** aparece no menu lateral quando o dono entra na conta matriz.
O catálogo reúne as contas do registro de operação, sejam de cadastro público,
de criação manual ou de outro canal que provisiona pelo markctl. A matriz
permanece aberta quando o operador abre o painel de um cliente, e cada painel
continua exigindo suas próprias permissões de acesso.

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
somente para leitura. A configuração pertence à instalação. Uma nova execução
com o mesmo slug atualiza os arquivos. Para uma conta já criada, recrie somente
a matriz com a imagem que contém o menu Modo SaaS. A configuração do catálogo
não reinicia o painel.

Confira o menu com o login de dono e confira que ele não aparece para uma conta
comum nem para um gestor da equipe.

No instalador, encaixe essas etapas depois que a imagem e a primeira conta
estiverem disponíveis. Reuse o arquivo de configuração existente nas
atualizações. O serviço lê o registro com o mesmo bloqueio usado pelo markctl
e publica apenas nome, endereço, plano e estado. A lista se atualiza em até
30 segundos depois de provisionar uma conta.
