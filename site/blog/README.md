# Blog do Mark CRM

O blog fica em `/blog/`. Os textos editáveis estão em `_posts/`. O gerador monta todas as páginas, as ilustrações, as capas SVG, o sitemap e o feed RSS usando apenas a biblioteca padrão do Python 3.

## Adicionar um artigo

1. Duplique um arquivo de `_posts/`. Use um nome como `criar-respostas-rapidas.md`, com letras minúsculas e hífens. O nome vira o endereço do artigo.
2. Entre as linhas `---`, preencha `titulo`, `descricao`, `categoria`, `formato` (um dos valores de `FORMATOS` em `_gerador/gerar.py`), `data` (`AAAA-MM-DD`), `imagem`, `alt`, `capa` e `relacionados`. Separe os nomes dos artigos relacionados por vírgula, sem `.md`. Em `capa`, escreva um título curto em 2 ou 3 linhas separadas por `|`. Se o artigo couber em duas categorias, use `categoria_extra`.
3. Escreva uma introdução e os passos com títulos como `## 1. Abra Configurações`, numerados em sequência. Termine com `## Dicas`. O gerador aceita parágrafos, listas com `- ` e negrito com `**`.
   Para artigos com vídeo, adicione `video` com o ID do YouTube. A capa continua usando a ilustração cadastrada em `imagem`. Escreva as seções com títulos `##` livres. O player abre quando a pessoa clica na miniatura do vídeo.
4. Confira nomes, permissões e limites em `painel/guia_ferramenta.md` e `painel/novidades.json`. Cadastre a ilustração em `_gerador/ilustracoes.py` e descreva o que ela mostra em `alt`. Use somente dados fictícios na demonstração.
5. Na raiz do repositório, rode:

   ```powershell
   python -B site/blog/_gerador/gerar.py
   python -B site/blog/_gerador/exportar_capas.py
   python -m http.server 8765 --bind 127.0.0.1 --directory site
   ```

   A exportação usa o Chrome headless para gravar as versões WebP e JPG de 1200 × 630 em `capas/`. Use `--chrome` para indicar o executável se ele não estiver no local padrão.

6. Abra [o blog local](http://127.0.0.1:8765/blog/), confira o artigo, o sumário e os links e inclua os arquivos gerados junto com as fontes no commit. Se renomear ou retirar um artigo, confira também o diretório HTML antigo e as referências nos outros textos.
7. Na publicação, sirva `site/` como raiz e disponibilize as páginas, as ilustrações, as capas, o CSS, o JS, o [sitemap](https://crm.markcloud.com.br/blog/sitemap.xml) e o [feed RSS](https://crm.markcloud.com.br/blog/rss.xml). O blog usa `/assets/` para a identidade visual e `/cadastro/` para o teste grátis. Mantenha os diretórios cujo nome começa com `_` e os arquivos Markdown fora dos arquivos públicos.

As capturas locais em `_preview/` mostram o índice e um tutorial representativo. Os demais tutoriais usam o mesmo modelo de página.
