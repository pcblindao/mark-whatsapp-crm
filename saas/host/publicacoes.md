# Publicações por cliente

`markctl atualizar <versão> <slug>` cria o manifesto privado em
`/srv/markcloud/markcrm/releases/publicacoes/<slug>/<tentativa>/manifesto.json`.
Ele registra a versão e o ID SHA-256 da imagem, os digests de repositório
quando disponíveis, os arquivos Compose aplicados com seus hashes, as datas
em UTC e o caminho da cópia prévia. A cópia continua sujeita à retenção
configurada no host.

Se a troca falhar, o `markctl` restaura o Compose base e o `tenant.env`
anteriores, sobe o contêiner e repete a espera pelo `/login`. Também confere
o ID da imagem em execução. O retorno do comando continua sendo erro porque
a atualização falhou, mesmo quando o manifesto registra `retorno_pronto`.

Se o manifesto indicar `retorno_falhou` ou permanecer `em_andamento` após
interrupção, use o diretório privado da tentativa para conferir o estado
real do contêiner e recuperar os arquivos anteriores. Nessa situação pode
haver um `tenant.env` privado com credenciais. Os volumes de dados continuam
em uso. Restaure dados da cópia somente após avaliar migrações e mensagens
recebidas depois da publicação.
