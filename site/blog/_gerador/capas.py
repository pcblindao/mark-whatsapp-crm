"""Compõe capas SVG de 1200 × 630 usando os mockups do blog."""
from html import escape

from ilustracoes import illustration

WIDTH = 1200
HEIGHT = 630


def cover(post, logo):
    badge = "Artigo" if post.video else "Tutorial"
    category = escape(post.categories[0])
    short_title = " ".join(post.cover_lines)
    first_line = 300 if len(post.cover_lines) == 2 else 263
    title = "".join(
        f'<tspan x="66" y="{first_line + 66 * i}">{escape(line)}</tspan>'
        for i, line in enumerate(post.cover_lines)
    )
    panel = illustration(post.image, frame=(611, 165, 550, 285))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img">
<title>{escape(short_title)} · {badge} · {category}</title>
<defs>
  <linearGradient id="fundo" x2="1" y2="1" gradientUnits="objectBoundingBox">
    <stop offset=".35" stop-color="#0c1317"/><stop offset="1" stop-color="#15332e"/>
  </linearGradient>
  <clipPath id="recorte"><rect x="611" y="165" width="550" height="285" rx="20"/></clipPath>
  <pattern id="pontos" width="24" height="24" patternUnits="userSpaceOnUse">
    <circle cx="2" cy="2" r="1.5" fill="#00a884" opacity=".26"/>
  </pattern>
</defs>
<rect width="1200" height="630" fill="url(#fundo)"/>
<rect width="10" height="630" fill="#00a884"/>
<rect x="1015" y="46" width="139" height="533" fill="url(#pontos)"/>
<path d="M67 542H1133" stroke="#35534c"/>
<path d="M67 542H220" stroke="#00a884" stroke-width="3"/>
<svg x="66" y="57" width="205" height="53" viewBox="0 0 250 64">{logo}</svg>
<g font-family="Segoe UI, Arial, sans-serif">
  <rect x="66" y="151" width="102" height="40" rx="20" fill="#00a884"/>
  <text x="117" y="177" text-anchor="middle" fill="#0c1317" font-size="17" font-weight="750">{badge}</text>
  <text x="185" y="177" fill="#b4d5cc" font-size="19" font-weight="650">{category}</text>
  <text fill="#e9edef" font-size="60" font-weight="750" letter-spacing="-1.9">{title}</text>
</g>
<rect x="610" y="164" width="552" height="287" rx="21" fill="#132d29" stroke="#2b6658"/>
<g clip-path="url(#recorte)">{panel}</g>
</svg>"""
