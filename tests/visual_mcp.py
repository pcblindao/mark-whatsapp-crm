"""Teste visual isolado. Rode com Python, Playwright e Chrome instalados."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGEM = "https://painel.example.test"
TOKEN = "exemplo-apenas-para-teste"

def conferir(browser, largura, tema, destino):
    ctx = browser.new_context(viewport={"width": largura, "height": 844 if largura == 390 else 900},
                              color_scheme="dark" if tema == "escuro" else "light",
                              permissions=["clipboard-read", "clipboard-write"])
    pagina = ctx.new_page()
    erros = []
    pagina.on("pageerror", lambda e: erros.append(e.stack[:400]))
    pagina.set_default_timeout(6000)
    html = (ROOT / "painel/index.html").read_text(encoding="utf8").replace("__MARK_PASSWORD_POLICY__", "{}")
    areas = [dict(id="mapas", nome="Mapa mental", escrita=True), dict(id="crm", nome="CRM", escrita=False)]
    chaves = []
    posts = []
    ativo = True
    titular = True
    erro = False
    def atender(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(content_type="text/html; charset=utf-8", body=html)
        if path == "/api/tempos":
            return route.fulfill(content_type="application/json", body="null")
        respostas = {
            "/api/contas": dict(conta_atual="teste", contas={"teste": {}}),
            "/api/modulos": dict(success=True, gerir=titular, contratados=["mcp"] if ativo else [],
                                 modulos=dict(mcp=ativo, integracao=False)),
            "/api/acessos/eu": dict(success=True, tipo="dono" if titular else "pessoa", gestor=True,
                                    niveis={"ia": 0, "configuracoes": 0 if titular else 3}),
            "/api/ia": dict(ativa=False, provedor="", modelos={}, claude={}, openai={}, kimi={}, qwen={}),
            "/api/config-painel": dict(enderecos=[], aparelhos=1),
            "/api/campanhas": dict(campanhas=[]),
            "/api/resumo": dict(agendadas_hoje=[], recebidas=0, enviadas=0, conversas=0),
            "/api/automacoes": dict(fluxos=[], catalogo={}),
            "/api/chats": [], "/api/vivo": dict(digitando={}, presenca={}),
        }
        if path == "/api/mcp":
            if route.request.method == "GET":
                resposta = dict(success=True, areas=areas, url=ORIGEM+"/mcp", chaves=chaves)
            else:
                dados = route.request.post_data_json
                posts.append(dados)
                if erro:
                    resposta = dict(success=False, erro="Falha simulada.")
                elif dados["acao"] == "criar":
                    chaves.append(dict(id="exemplo", nome=dados["nome"], permissoes=dados["permissoes"],
                                       criada_em="2026-12-15T12:00:00Z", ultimo_uso=None))
                    resposta = dict(success=True, token=TOKEN)
                else:
                    assert dados == dict(acao="revogar", id="exemplo")
                    chaves.clear()
                    resposta = dict(success=True)
        else:
            resposta = respostas.get(path, [])
        route.fulfill(json=resposta)
    ctx.route("**/*", atender)
    def abrir():
        pagina.goto(ORIGEM, wait_until="domcontentloaded")
        pagina.evaluate("(tema) => document.documentElement.dataset.tema=tema", tema)
        pagina.evaluate("window.__modulosProntos")
        pagina.locator("#aba-configuracoes").dispatch_event("click")
        pagina.locator('[data-cfg-grupo="integracoes"]').click()
    def foto(nome):
        if destino:
            pagina.screenshot(path=destino/f"{largura}-{tema}-{nome}.png")
    abrir()
    menu = pagina.locator('[data-cfg-grupo="integracoes"] + [data-cfg-grupo="mcp"]')
    entrada = pagina.locator("#cfg-mcp")
    expect(entrada).to_be_hidden()
    expect(menu).to_be_visible()
    menu.click()
    expect(menu).to_have_attribute("aria-current", "page")
    expect(pagina.locator('[data-pag="mcp"] #cfg-mcp')).to_be_visible()
    expect(pagina.locator('[data-pag="integracoes"] #cfg-mcp')).to_have_count(0)
    expect(pagina.locator("#dlg2-corpo > .aprov-cfg")).to_be_hidden()
    assert entrada.evaluate("el => el.scrollWidth <= el.clientWidth")
    foto("menu")
    entrada.click()
    dlg = pagina.locator("#mcp-dialogo")
    expect(dlg.get_by_label("URL do MCP")).to_have_value(ORIGEM+"/mcp")
    dlg.get_by_text("Criar chave", exact=True).click()
    selects = dlg.locator("select")
    assert selects.evaluate_all("(els) => els.every(el => el.value === '')")
    assert selects.nth(1).locator("option[value=editar]").count() == 0
    dlg.get_by_label("Nome da chave").fill("Assistente de projetos")
    dlg.get_by_text("Criar chave", exact=True).click()
    expect(dlg.get_by_role("alert")).to_contain_text("selecione")
    assert not posts
    selects.first.select_option("editar")
    erro = True
    dlg.get_by_text("Criar chave", exact=True).click()
    expect(dlg.get_by_role("alert")).to_have_text("Falha simulada.")
    erro = False
    selects.nth(1).select_option("ler")
    dlg.get_by_text("Criar chave", exact=True).click()
    expect(dlg.get_by_label("Chave criada")).to_have_value(TOKEN)
    assert posts[-1] == dict(acao="criar", nome="Assistente de projetos", permissoes={"mapas":"editar","crm":"ler"})
    dlg.get_by_text("Copiar chave", exact=True).click()
    expect(dlg.get_by_role("status")).to_have_text("Copiado.")
    assert pagina.evaluate("navigator.clipboard.readText()") == TOKEN
    dlg.get_by_text("Fechar", exact=True).click()
    expect(dlg).to_have_count(0)
    assert not pagina.evaluate("(t) => JSON.stringify([localStorage,sessionStorage]).includes(t)", TOKEN)
    entrada.click()
    expect(dlg.get_by_text("Assistente de projetos")).to_be_visible()
    foto("chaves")
    dlg.get_by_text("Criar chave", exact=True).click()
    foto("permissoes")
    assert dlg.evaluate("el => el.scrollWidth <= el.clientWidth")
    dlg.get_by_text("Voltar", exact=True).click()
    dlg.get_by_text("Revogar", exact=True).click()
    dlg.get_by_text("Cancelar", exact=True).click()
    assert len(posts) == 2
    dlg.get_by_text("Revogar", exact=True).click()
    dlg.get_by_text("Revogar chave", exact=True).click()
    expect(dlg.get_by_text("Nenhuma chave criada.")).to_be_visible()
    dlg.get_by_text("Fechar", exact=True).click()
    pagina.locator('[data-cfg-grupo="modulos"]').click()
    linha = pagina.locator(".mcp-mod")
    expect(linha.get_by_text("Ativo")).to_be_visible()
    ativo = False
    pagina.evaluate("carregarModulosPainel()")
    expect(linha.get_by_text("Sob consulta")).to_be_visible()
    expect(menu).to_be_hidden()
    linha.scroll_into_view_if_needed()
    foto("contratacao")
    assert "wa.me/" in linha.get_by_role("link").get_attribute("href")
    pagina.locator('[data-cfg-grupo="integracoes"]').click()
    expect(entrada).to_be_hidden()
    ativo, titular = True, False
    abrir()
    expect(entrada).to_be_hidden()
    expect(menu).to_be_hidden()
    assert not erros, erros
    ctx.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capturas", type=Path)
    args = parser.parse_args()
    if args.capturas:
        args.capturas.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for largura in (1440, 390):
            for tema in ("claro", "escuro"):
                conferir(browser, largura, tema, args.capturas)
                print(f"OK {largura} {tema}", flush=True)
        browser.close()
