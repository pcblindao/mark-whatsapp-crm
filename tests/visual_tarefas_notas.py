"""Verifica a tela de Tarefas com respostas locais, sem um servidor."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

template = (Path(__file__).resolve().parents[1] / "painel/tarefas.tpl").read_text("utf-8")
dados = dict(success=True, editar=True, tarefas=[], sugestoes=[], clientes=[dict(id="c", nome="Exemplo")],
             usuario_atual="u", pode_enviar_notas=True, numero_proprio_final="0000", fuso="America/Sao_Paulo")
pedidos = []


def responder(route):
    if "/api/" not in route.request.url:
        return route.fulfill(content_type="text/html; charset=utf-8", body=template)
    if route.request.method == "POST":
        pedidos.append(route.request.post_data_json)
    equipe = dict(success=True, pessoas=[dict(id="u", nome="Titular")])
    route.fulfill(json=equipe if "/equipe" in route.request.url else dados)


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_EXECUTABLE"))
    for width, height in [(390, 844), (1440, 900)]:
        page = browser.new_page(viewport=dict(width=width, height=height))
        page.route("**/*", responder)
        page.goto("http://exemplo.test/")
        page.locator("#nova").click()
        check = page.locator("[name=enviar_notas]")
        assert not check.is_checked()
        check.check()
        assert not page.locator("[name=prazo]").evaluate("(el) => el.checkValidity()")
        page.locator("[name=cliente_id]").select_option("c")
        assert not check.is_visible() and not check.is_checked()
        page.locator("[name=cliente_id]").select_option("")
        check.check()
        for campo, valor in dict(titulo="Gravar apresentação", notas="Apresentar o projeto de exemplo.",
                                 prazo="2030-06-10", prazo_hora="14:00").items():
            page.locator(f"[name={campo}]").fill(valor)
        page.locator("#salvar").scroll_into_view_if_needed()
        assert page.locator("#editor").evaluate("el => el.scrollWidth <= el.clientWidth")
        if len(sys.argv) > 1:
            pasta = Path(sys.argv[1])
            pasta.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=pasta / f"agendamento-{width}.png")
        page.locator("#salvar").click()
        assert pedidos[-1]["campos"]["enviar_notas"] is True
        page.locator("#editor").wait_for(state="hidden")
        for estado in ["enviando", "enviado", "incerto"]:
            page.evaluate("(estado) => abrirEditor({envio_notas_status:estado})", estado)
            assert check.count() == 0
            page.locator("#cancelar").click()
        page.evaluate("delete tela.dados.pode_enviar_notas")
        page.locator("#nova").click()
        assert check.count() == 0
        page.locator("[name=titulo]").fill("Sem agendamento")
        page.locator("#salvar").click()
        page.locator("#editor").wait_for(state="hidden")
        assert "enviar_notas" not in pedidos[-1]["campos"]
        page.close()
    browser.close()

