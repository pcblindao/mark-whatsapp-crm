"""Catálogo da instalação, montado somente no painel da matriz."""
import json
import re
from pathlib import Path


ROTA = "/api/saas/clientes"
CATALOGO = Path("/run/markcrm-matriz/clientes.json")
SLUG = re.compile(r"[a-z](?:[a-z0-9-]{1,29}[a-z0-9])", re.ASCII)
DOMINIO = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+", re.ASCII)


def resposta(matriz, dono_autenticado, matriz_local=False):
    inexistente = (404, {"erro": "Rota inexistente."})
    if not dono_autenticado:
        return inexistente
    if matriz_local:
        if matriz == "matriz":
            return 200, {"clientes": []}
        return inexistente
    if not CATALOGO.is_file():
        return inexistente
    try:
        catalogo = json.loads(CATALOGO.read_text(encoding="utf-8"))
        if catalogo["matriz"] != matriz or not DOMINIO.fullmatch(catalogo["dominio"]):
            return inexistente

        clientes = []
        for um in catalogo["clientes"]:
            slug = um["slug"]
            if not SLUG.fullmatch(slug) or slug == matriz:
                continue
            clientes.append({
                "slug": slug,
                "empresa": str(um["empresa"])[:160],
                "plano": str(um["plano"])[:32],
                "estado": str(um["estado"])[:32],
                "url": f"https://{slug}.{catalogo['dominio']}/",
            })
        return 200, {"clientes": clientes}
    except (OSError, TypeError, ValueError, KeyError):
        return 503, {"erro": "Não foi possível carregar os clientes."}
