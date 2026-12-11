"""Ilustrações didáticas e fictícias, desenhadas para os tutoriais."""
from html import escape

PANELS = {
    "whatsapp": ("Conexão e números", "WhatsApp da loja", "Ler no celular",
                 ("Aparelhos conectados", "Conectar um aparelho")),
    "api-oficial": ("API oficial do WhatsApp", "Atendimento oficial", "Salvar e testar",
                    ("1. META|App criado|Número ok", "2. TOKEN|Permanente|2 permissões",
                     "3. MARK CRM|Conectado|Webhook ligado")),
    "equipe": ("Pessoas e acessos", "Atendente da loja", "Criar acesso",
               ("Função|Atendente", "Acesso|Número da loja")),
    "conversas": ("Conversas", "Filtros", "Etiquetas",
                   ("Loja Modelo|Orçamento enviado", "Oficina Exemplo|Retornar nesta semana")),
    "funil": ("Funil de vendas", "Vendas da loja", "+ Novo funil",
              ("Primeiro contato|Mesa sob medida", "Proposta enviada|Balcão da loja", "Ganha|Kit de prateleiras")),
    "ia": ("Pergunte à IA", "Onde configuro cadências?", "Enviar pergunta",
           ("Abra Automações.", "Depois acesse a aba Cadências.")),
    "automacao": ("Fluxos", "Retorno de orçamento", "Testar",
                  ("QUANDO|24 h sem resposta", "SE|Orçamento enviado", "AÇÃO|Avisar no painel")),
    "inicio": ("Início", "Principal     Atendimento     Vendas", "Organizar",
               ("Conversas do dia|18", "Primeira resposta|12 min", "Resolvidas|9")),
    "agenda": ("Agenda e Financeiro", "Rotina da oficina", "Visão do dia",
               ("AGENDA|Entrega do serviço|Quinta • 14h", "FINANCEIRO|A receber|R$ 280,00")),
    "perdas": ("Acompanhamento de vendas", "Revisão dos orçamentos", "Exemplo da semana",
               ("Em aberto|Mesa sob medida", "Sem retorno|Balcão da loja", "Próxima ação|Combinar prazo")),
    "agendamentos": ("Agenda de atendimento", "Semana de teste", "Visão semanal",
                     ("Conversas|Em triagem", "Horários|A confirmar", "Agenda|Confirmados")),
    "campanhas": ("Campanhas e funil", "Origem da conversa", "Revisar funil",
                  ("ANÚNCIO|Aula experimental", "CRM|Horário marcado", "RESULTADO|Venda concluída")),
    "custo": ("Planejamento de custos", "IA no atendimento", "Revisar proposta",
              ("Implantação|Configuração", "Mensalidade|Uso da IA", "Equipe|Tempo de revisão")),
}

STYLE = """
.mockup{--surface:#fff;--field:#f0f2f5;--ink:#111b21;--sub:#5a6872;
--rule:#e1e4e7;--green:#00735e;--tint:#d9fdd3;--edge:#a6dec9;--canvas:#d8e9e2}
.mockup[data-tema=escuro]{--surface:#111b21;--field:#202c33;--ink:#e9edef;
--sub:#adbac2;--rule:#314149;--green:#75e3be;--tint:#153f34;--edge:#286257;--canvas:#132d29}
@media(prefers-color-scheme:dark){.mockup{--surface:#111b21;--field:#202c33;
--ink:#e9edef;--sub:#adbac2;--rule:#314149;--green:#75e3be;--tint:#153f34;--edge:#286257;--canvas:#132d29}}
.mockup text{font-family:Segoe UI,Arial,sans-serif;fill:var(--ink)}
.canvas{fill:var(--canvas)}.surface{fill:var(--surface);stroke:var(--rule)}
.field{fill:var(--field)}.tint{fill:var(--tint);stroke:var(--edge)}
.mockup .green{fill:var(--green)}.mockup .sub{fill:var(--sub)}
"""


def box(x, y, w, h, kind, radius=12):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" class="{kind}"/>'


def label(x, y, value, size=17, weight=600, kind=""):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'class="{kind}">{escape(value)}</text>')


def illustration(key, frame=None):
    heading, subject, action, items = PANELS[key]
    canvas = '<svg xmlns="http://www.w3.org/2000/svg" class="mockup" viewBox="0 0 680 352"'
    if frame:
        x, y, w, h = frame
        canvas += f' x="{x}" y="{y}" width="{w}" height="{h}" data-tema="escuro"'
    parts = [
        canvas + ">",
        f'<title>{escape(heading)} · exemplo fictício</title><style>{STYLE}</style>',
        box(0, 0, 680, 352, "canvas", 0),
        box(32, 28, 616, 296, "surface", 20),
        '<path d="M33 84H647" stroke="var(--rule)"/>',
        box(54, 47, 18, 18, "green", 6),
        label(84, 65, heading, 21, 700),
        label(485, 64, "EXEMPLO FICTÍCIO", 13, 700, "sub"),
        label(56, 120, subject, 21, 700),
        box(467, 98, 157, 32, "tint", 16),
        label(480, 120, action, 15, 700, "green"),
    ]
    if key == "whatsapp":
        parts += [box(56, 151, 138, 138, "tint"), box(93, 184, 64, 50, "surface"),
                  '<path d="M102 202v-9h9m28 0h9v9m0 14v9h-9m-28 0h-9v-9" '
                  'stroke="var(--green)" fill="none" stroke-width="4"/>',
                  label(81, 262, "QR ilustrativo", 14, 600, "green")]
        for i, item in enumerate(items, 1):
            y = 158 + (i - 1) * 68
            parts += [box(220, y, 404, 52, "field"), label(238, y + 33, str(i), 16, 700, "green"),
                      label(269, y + 33, item, 19)]
    elif key in {"equipe", "conversas", "ia"}:
        for i, item in enumerate(items):
            y = 153 + i * 69
            x = 56 + (110 if key == "ia" and i else 0)
            first, _, second = item.partition("|")
            parts += [box(x, y, 624 - x, 54, "field" if i == 0 else "tint"),
                      label(x + 17, y + 34, first, 19)]
            if second:
                parts.append(label(382, y + 34, second, 16, 600, "green"))
    else:
        width = 177 if len(items) == 3 else 273
        for i, item in enumerate(items):
            x = 56 + i * (width + 21)
            first, second, *rest = item.split("|")
            parts += [box(x, 155, width, 136, "field"),
                      label(x + 13, 184, first, 16, 700, "sub"),
                      box(x + 10, 203, width - 20, 42, "tint", 8),
                      label(x + 20, 230, second, 17, 700, "green")]
            if rest:
                parts.append(label(x + 14, 271, rest[0], 18, 700))
    return "\n".join(parts + ["</svg>"])
