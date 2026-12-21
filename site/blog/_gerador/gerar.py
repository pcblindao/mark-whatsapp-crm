"""Gera o blog estático com a biblioteca padrão do Python."""
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from email.utils import format_datetime
from html import escape
import json
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree as ET

from capas import HEIGHT, WIDTH, cover
from ilustracoes import PANELS, illustration

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://crm.markcloud.com.br/blog/"
ORIGIN = "https://crm.markcloud.com.br"
CHANNEL = "https://www.youtube.com/@crmcommarcos"
AUTHOR = "Marcos Roberto"
CATEGORIES = ("Primeiros passos", "Conversas", "Funil", "IA", "Automações",
              "Agenda", "Financeiro", "Estoque", "CRM", "Marketing")
FORMATOS = ("Review de ferramenta", "Vídeo explicativo", "Aula passo a passo", "Case real",
           "Opinião e tendências", "Comparativo", "Erros comuns e checklist",
           "Perguntas e respostas", "Novidades do Mark CRM")
FIRST = "primeiro-acesso-whatsapp"
SUPPORT = ("https://wa.me/5511970530923?"
           "text=Ol%C3%A1%2C%20preciso%20de%20suporte%20no%20Mark%20CRM")
TITLE = "Blog do Mark CRM"
DESCRIPTION = "Aprenda a usar o Mark CRM, do primeiro acesso à rotina de atendimento, vendas e financeiro."
THEME = """try {
  const theme = localStorage.getItem("mark-crm-blog-tema");
  if (theme === "claro" || theme === "escuro") document.documentElement.dataset.tema = theme;
} catch {}"""
WHATSAPP_ICON = ('<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
                 '<path d="M20.5 3.5A11.9 11.9 0 0 0 1.8 17.8L.2 23.8l6.1-1.6A11.9 11.9 0 0 0 20.5 3.5ZM12 21.6a9.9 9.9 0 0 1-5-1.4l-.4-.2-3.6.9.9-3.5-.2-.4A9.9 9.9 0 1 1 12 21.6Zm5.4-7.4c-.3-.2-1.8-.9-2-.9-.3-.1-.5-.2-.7.1l-.9 1c-.2.2-.3.2-.6.1a8 8 0 0 1-2.3-1.4 8.2 8.2 0 0 1-1.5-1.9c-.2-.3 0-.4.1-.6l.4-.5.3-.5c.1-.2 0-.3 0-.5l-.9-2.1c-.2-.5-.5-.5-.7-.5h-.5c-.2 0-.5.1-.8.4-.3.3-1 1-1 2.4s1 2.9 1.1 3.1c.2.2 2 3.2 4.9 4.4l1.6.6c.7.2 1.3.1 1.8.1.5-.1 1.8-.7 2-1.4.3-.6.3-1.2.2-1.3 0-.1-.2-.2-.5-.4Z"/></svg>')


def slugify(value):
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def inline(value):
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escape(value))


def strip_markdown(value):
    value = re.sub(r"!\[.+?\]\(prints/[^)]+\)", "", value)
    return re.sub(r"\s+", " ", value.replace("**", "")).strip()


PRINT = re.compile(r"!\[(.+?)\]\((prints/[a-z0-9-]+\.(?:webp|png|jpg))\)")


def paragraphs(value):
    output = []
    for paragraph in value.strip().split("\n\n"):
        lines = paragraph.splitlines()
        shot = PRINT.fullmatch(paragraph.strip())
        if shot:
            output.append(f'<figure class="tutorial-print"><a href="{shot[2]}" target="_blank" rel="noopener" '
                          f'title="Abrir o print em tamanho real"><img src="{shot[2]}" alt="{escape(shot[1])}" '
                          f'loading="lazy" decoding="async"></a><figcaption>{escape(shot[1])} '
                          f'Clique na imagem para ampliar.</figcaption></figure>')
        elif lines and all(line.startswith("- ") for line in lines):
            output.append("<ul>" + "".join(f"<li>{inline(line[2:])}</li>" for line in lines) + "</ul>")
        elif lines:
            output.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(output)


@dataclass(frozen=True)
class Section:
    title: str
    body: str

    @property
    def id(self):
        return slugify(self.title)


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    description: str
    categories: tuple
    formato: str
    published: date
    image: str
    alt: str
    video: str
    cover_lines: tuple
    related: tuple
    introduction: str
    sections: tuple
    minutes: int

    @property
    def cover_url(self):
        return f"{BASE}capas/{self.slug}.jpg"

    @property
    def url(self):
        return f"{BASE}{self.slug}/"


def read_post(path):
    source = path.read_text(encoding="utf-8")
    _, header, body = source.split("---\n", 2)
    info = dict(line.split(": ", 1) for line in header.splitlines())
    chunks = re.split(r"^## (.+)\n", body, flags=re.M)
    sections = tuple(Section(t, b.strip()) for t, b in zip(chunks[1::2], chunks[2::2]))
    categories = (info["categoria"],)
    if "categoria_extra" in info:
        categories += (info["categoria_extra"],)
    if info.get("formato") not in FORMATOS:
        raise ValueError(f"{path.name}: formato ausente ou desconhecido.")
    video = info.get("video", "")
    numbers = [re.match(r"(\d+)\. ", section.title) for section in sections[:-1]]
    if video:
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video) or len(sections) < 2:
            raise ValueError(f"{path.name}: informe o ID do vídeo e pelo menos duas seções.")
    elif (len(sections) < 3 or sections[-1].title != "Dicas" or
          any(not n or int(n[1]) != i for i, n in enumerate(numbers, 1))):
        raise ValueError(f"{path.name}: numere os passos em sequência e termine com ## Dicas.")
    if info.get("imagem") not in PANELS or not info.get("alt"):
        raise ValueError(f"{path.name}: informe uma ilustração cadastrada e sua descrição.")
    if any(category not in CATEGORIES for category in categories):
        raise ValueError(f"{path.name}: categoria desconhecida.")
    if not chunks[0].strip() or any(not s.body for s in sections) or path.stem != slugify(path.stem):
        raise ValueError(f"{path.name}: introdução, passos ou nome do arquivo inválidos.")
    cover_lines = tuple(line.strip() for line in info.get("capa", "").split("|"))
    if not 2 <= len(cover_lines) <= 3 or any(not line for line in cover_lines):
        raise ValueError(f"{path.name}: informe 2 ou 3 linhas de capa, separadas por |.")
    words = len(strip_markdown(body).split())
    return Post(path.stem, info["titulo"], info["descricao"], categories, info["formato"],
                date.fromisoformat(info["data"]), info["imagem"], info["alt"], video, cover_lines,
                tuple(item.strip() for item in info["relacionados"].split(",")),
                chunks[0].strip(), sections, max(1, (words + 179) // 180))


def write(path, value):
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(value.rstrip() + "\n", encoding="utf-8", newline="\n")


def cover_image(post, prefix, *, decorative=True, eager=False):
    alt = "" if decorative else escape(post.alt)
    loading = 'fetchpriority="high"' if eager else 'loading="lazy"'
    stem = f"{prefix}capas/{post.slug}"
    return (f'<picture><source srcset="{stem}.webp" type="image/webp">'
            f'<img src="{stem}.jpg" alt="{alt}" width="{WIDTH}" height="{HEIGHT}" {loading}></picture>')


def tutorial_illustration(post):
    return (f'<figure class="tutorial-illustration">'
            f'<img src="../ilustracoes/{post.image}.svg" alt="{escape(post.alt)}" '
            'width="680" height="352" loading="lazy">'
            '<figcaption>Ilustração com dados fictícios.</figcaption></figure>')


def author_box():
    return f"""<aside class="author" aria-label="Sobre o autor">
  <span class="initials" aria-hidden="true">MR</span>
  <div><h2>{AUTHOR}</h2><p>Criador do canal <a href="{CHANNEL}">CRM com Marcos</a>, sobre CRM e marketing.</p></div>
</aside>"""


def video_embed(post):
    return f"""<figure class="article-video">
  <div class="video-slot">
    <button type="button" class="video-play" data-video="{post.video}" data-title="{escape(post.title)}" hidden>
      <img src="https://i.ytimg.com/vi/{post.video}/hqdefault.jpg" alt="" width="480" height="360" loading="lazy">
      <span><span aria-hidden="true">▶</span> Reproduzir vídeo</span>
    </button>
  </div>
  <figcaption><a href="https://www.youtube.com/watch?v={post.video}">Assistir no YouTube</a></figcaption>
</figure>"""


def cta():
    return ('<aside class="cta"><p>Implante IA na sua empresa com o Mark CRM</p>'
            '<a href="https://wa.me/5511970530923?text=Quero%20implantar%20IA%20na%20minha%20empresa" '
            'target="_blank" rel="noopener noreferrer">Quero implantar IA na minha empresa</a></aside>')


def page(title, description, url, prefix, body, post=None):
    title = escape(title)
    description = escape(description)
    site_assets = prefix + "../assets/"
    schema = ""
    og_image = ORIGIN + "/assets/logo.png"
    og_alt = "Logotipo do Mark CRM"
    og_dimensions = ""
    if post:
        og_image, og_alt = post.cover_url, escape(post.alt)
        og_dimensions = (
            f'<meta property="og:image:width" content="{WIDTH}">\n'
            f'<meta property="og:image:height" content="{HEIGHT}">\n'
            '<meta property="og:image:type" content="image/jpeg">'
        )
        common = {"name": post.title, "description": post.description, "image": post.cover_url}
        structured = {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "Article", "@id": url + "#artigo", "headline": post.title,
                 **common, "mainEntityOfPage": url, "datePublished": post.published.isoformat(),
                 "inLanguage": "pt-BR", "articleSection": list(post.categories),
                 "author": {"@type": "Person", "name": AUTHOR, "url": CHANNEL},
                 "publisher": {"@type": "Organization", "name": "Mark CRM",
                               "logo": {"@type": "ImageObject", "url": ORIGIN + "/assets/logo.png"}}},
            ],
        }
        if not post.video:
            structured["@graph"].append({
                "@type": "HowTo", "@id": url + "#como-fazer", **common, "inLanguage": "pt-BR",
                "step": [{"@type": "HowToStep", "position": i,
                          "name": section.title.split(". ", 1)[1],
                          "text": strip_markdown(section.body), "url": url + "#" + section.id}
                         for i, section in enumerate(post.sections[:-1], 1)],
            })
        schema = ('<script type="application/ld+json">' +
                  json.dumps(structured, ensure_ascii=False).replace("<", "\\u003c") + "</script>")
    og_type = "article" if post else "website"
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{og_type}">
<meta property="og:locale" content="pt_BR">
<meta property="og:site_name" content="Mark CRM">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:alt" content="{og_alt}">
{og_dimensions}
<link rel="alternate" type="application/rss+xml" title="{TITLE}" href="{prefix}rss.xml">
<link rel="icon" href="{site_assets}favicon.svg" type="image/svg+xml">
<script>{THEME}</script>
<link rel="stylesheet" href="{site_assets}tokens.css">
<link rel="stylesheet" href="{prefix}blog.css">
<script src="{prefix}blog.js" defer></script>
{schema}
</head>
<body>
<div class="page-shell">
<a class="skip" href="#conteudo">Ir para o conteúdo</a>
<header class="site-head">
  <div class="wrap bar">
    <a class="logo" href="{prefix}../" aria-label="Página do Mark CRM">
      <img class="logo-light" src="{site_assets}logo-escuro.svg" alt="Mark CRM" width="250" height="64">
      <img class="logo-dark" src="{site_assets}logo-claro.svg" alt="Mark CRM" width="250" height="64">
    </a>
    <nav aria-label="Menu do blog">
      <a href="{prefix or './'}">Blog</a>
      <button class="theme" id="tema" type="button" aria-pressed="false" aria-label="Tema escuro" title="Alternar tema">☾</button>
    </nav>
  </div>
</header>
{body}
<footer class="footer"><div class="wrap"><span>Mark CRM by MarkCloud</span><a href="{prefix}rss.xml">Assinar via RSS</a></div></footer>
</div>
<div class="support-dock"><a class="support" href="{escape(SUPPORT)}" target="_blank" rel="noopener noreferrer" aria-label="Falar com o suporte no WhatsApp"><span class="support-inner">{WHATSAPP_ICON} Suporte</span></a></div>
</body>
</html>"""


def card(post):
    categories = "|".join(post.categories)
    labels = " · ".join(post.categories)
    return f"""<article class="card" data-categorias="{escape(categories)}" data-formato="{escape(post.formato)}">
<a href="{post.slug}/">{cover_image(post, "")}<div class="card-body">
<div class="classificacao"><p class="tag">{escape(labels)}</p><span class="formato">{escape(post.formato)}</span></div><h2>{escape(post.title)}</h2>
<p>{escape(post.description)}</p><p class="meta">{post.minutes} min de leitura</p>
</div></a></article>"""


def home(posts, featured):
    buttons = ['<button type="button" aria-pressed="true" data-categoria="">Todas</button>']
    buttons += [f'<button type="button" aria-pressed="false" data-categoria="{c}">{c}</button>'
                for c in CATEGORIES]
    usados = {post.formato for post in posts}
    formatos = ['<button type="button" aria-pressed="true" data-formato="">Todos</button>']
    formatos += [f'<button type="button" aria-pressed="false" data-formato="{f}">{f}</button>'
                 for f in FORMATOS if f in usados]
    body = f"""<main class="wrap" id="conteudo">
<section class="intro" aria-labelledby="titulo">
  <div><p class="tag">Blog do Mark CRM</p><h1 id="titulo">Aprenda a usar o Mark CRM</h1>
  <p>Do primeiro WhatsApp conectado ao fechamento da venda. Encontre o passo a passo para a rotina da sua empresa.</p></div>
  <a class="feature" href="{featured.slug}/">{cover_image(featured, "", eager=True)}
  <span>Comece aqui · Conecte seu WhatsApp</span></a>
</section>
<form class="filters" id="filtros" role="search" aria-label="Buscar no blog" hidden>
  <label for="busca">Buscar no blog</label>
  <input type="search" id="busca" placeholder="Ex.: etiquetas, reuniões, estoque">
  <div class="categories" role="group" aria-labelledby="assunto"><strong id="assunto">Assunto</strong>{''.join(buttons)}</div>
  <div class="categories" role="group" aria-labelledby="formato"><strong id="formato">Formato</strong>{''.join(formatos)}</div>
</form>
<p class="result" id="resultados" role="status"></p>
<button type="button" class="reset" id="limpar" hidden>Limpar filtros</button>
<div class="grid">{''.join(card(post) for post in posts)}</div>
<section class="channel" aria-labelledby="canal">
  <div><h2 id="canal">Assista no YouTube</h2><p>Marcos Roberto fala de CRM, atendimento e marketing no canal CRM com Marcos.</p></div>
  <a href="{CHANNEL}?sub_confirmation=1">Inscreva-se</a>
</section>
{cta()}
</main>"""
    return page(TITLE, DESCRIPTION, BASE, "", body)


def article(post, posts):
    links = "".join(f'<li><a href="#{s.id}">{escape(s.title)}</a></li>' for s in post.sections)
    sections = []
    for section in post.sections:
        number, dot, heading = section.title.partition(". ")
        title = f"<span>{number}.</span> {escape(heading)}" if dot else escape(section.title)
        style = ' class="tips"' if section.title == "Dicas" else ""
        sections.append(f'<section id="{section.id}"{style}><h2>{title}</h2>{paragraphs(section.body)}</section>')
    related = "".join(
        f'<li><a href="../{slug}/">{cover_image(posts[slug], "../")}'
        f'<span>{escape(posts[slug].title)}</span></a></li>'
        for slug in post.related
    )
    extra = video_embed(post) if post.video else tutorial_illustration(post)
    day = post.published.strftime("%d/%m/%Y")
    body = f"""<main class="wrap" id="conteudo">
<nav class="crumb" aria-label="Localização"><a href="../">← Todos os artigos</a></nav>
<article>
  <header class="article-head">
    <div class="classificacao"><p class="tag">{escape(' · '.join(post.categories))}</p><span class="formato">{escape(post.formato)}</span></div>
    <h1>{escape(post.title)}</h1>
    <p class="introline">{escape(post.description)}</p>
    <p class="meta"><time datetime="{post.published.isoformat()}">{day}</time> · {post.minutes} min de leitura · {AUTHOR}</p>
  </header>
  <div class="article-hero">{cover_image(post, "../", decorative=False, eager=True)}</div>
  <div class="article-grid">
    <nav class="toc" aria-labelledby="sumario"><h2 id="sumario">{'Neste artigo' if post.video else 'Neste tutorial'}</h2><ul>{links}</ul></nav>
    <div class="prose">{paragraphs(post.introduction)}{extra}{''.join(sections)}</div>
  </div>
  {author_box()}
</article>
<section class="related"><h2>Artigos relacionados</h2><ul>{related}</ul></section>
{cta()}
</main>"""
    return page(post.title + " | Mark CRM", post.description, post.url, "../", body, post)


def add(parent, name, value):
    ET.SubElement(parent, name).text = value


def xml_output(path, root):
    ET.indent(root, space="  ")
    write(path, ET.tostring(root, encoding="unicode", xml_declaration=True))


def feeds(posts):
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    add(ET.SubElement(sitemap, "url"), "loc", BASE)
    rss = ET.Element("rss", version="2.0", attrib={
        "xmlns:atom": "http://www.w3.org/2005/Atom",
        "xmlns:media": "http://search.yahoo.com/mrss/",
    })
    channel = ET.SubElement(rss, "channel")
    add(channel, "title", TITLE)
    add(channel, "link", BASE)
    add(channel, "description", DESCRIPTION)
    add(channel, "language", "pt-BR")
    ET.SubElement(channel, "atom:link", href=BASE + "rss.xml", rel="self", type="application/rss+xml")
    for post in posts:
        entry = ET.SubElement(sitemap, "url")
        add(entry, "loc", post.url)
        add(entry, "lastmod", post.published.isoformat())
        item = ET.SubElement(channel, "item")
        add(item, "title", post.title)
        add(item, "link", post.url)
        add(item, "guid", post.url)
        add(item, "description", post.description)
        ET.SubElement(item, "media:thumbnail", url=post.cover_url, width=str(WIDTH), height=str(HEIGHT))
        add(item, "pubDate", format_datetime(datetime.combine(post.published, time(), tzinfo=timezone.utc), usegmt=True))
        for category in (*post.categories, post.formato):
            add(item, "category", category)
    xml_output("sitemap.xml", sitemap)
    xml_output("rss.xml", rss)


def main():
    posts = sorted(
        (read_post(path) for path in (ROOT / "_posts").glob("*.md")),
        key=lambda post: (-post.published.toordinal(), post.slug != FIRST, post.slug),
    )
    by_slug = {post.slug: post for post in posts}
    for post in posts:
        missing = set(post.related) - by_slug.keys()
        if missing or post.slug in post.related:
            raise ValueError(f"{post.slug}: artigos relacionados inválidos: {missing or post.slug}")
    logo_svg = (ROOT.parent / "assets" / "logo-claro.svg").read_text(encoding="utf-8").strip()
    logo = logo_svg.split(">", 1)[1].removesuffix("</svg>")
    write("index.html", home(posts, by_slug.get(FIRST, posts[0])))
    for post in posts:
        write(f"{post.slug}/index.html", article(post, by_slug))
        write(f"capas/{post.slug}.svg", cover(post, logo))
        if not post.video:
            write(f"ilustracoes/{post.image}.svg", illustration(post.image))
    feeds(posts)
    print(f"{len(posts)} artigos gerados em {ROOT}")


if __name__ == "__main__":
    main()
