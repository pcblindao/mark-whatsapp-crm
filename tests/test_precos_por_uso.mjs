import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(import.meta.url);
const { exemplosDeUso, mensalidadeEmCentavos } = require("../site/assets/cadastro-planos.js");
const paginas = ["../site/index.html", "../site/planos/index.html"].map(caminho =>
  readFileSync(new URL(caminho, import.meta.url), "utf8").replaceAll("\r\n", "\n"));

for (const [i, pagina] of paginas.entries()) {
  test("preços e exemplos da página " + (i + 1), () => {
    const itens = [...pagina.matchAll(/data-item="([^"]+)" data-centavos="(\d+)"/g)];
    assert.equal(itens.length, 16);
    assert.ok(!itens.some(([, id]) => id === "oficial"));
    assert.equal(exemplosDeUso.hotel.agenda ?? 0, 0);
    const personalizado = { usuario: 2, agenda: 1 };
    assert.equal(mensalidadeEmCentavos(itens.map(([, id, centavos]) => ({
      quantidade: personalizado[id] || 0, centavos: Number(centavos),
    }))), 4970);
    for (const [nome, esperado] of Object.entries({ solo: 0, loja: 17640, hotel: 29600 })) {
      const selecao = exemplosDeUso[nome];
      const total = mensalidadeEmCentavos(itens.map(([, id, centavos]) => ({
        quantidade: selecao[id] || 0, centavos: Number(centavos),
      })));
      assert.equal(total, esperado);
    }
    assert.deepEqual([...pagina.matchAll(/data-preco="(\d+)"/g)].map(m => Number(m[1])), [39700, 69700, 99700]);
    assert.equal((pagina.match(/class="impl-card"/g) || []).length, 4);
  });
}
test("as duas vitrines têm os mesmos itens, textos e valores", () => {
  const oferta = p => p.slice(p.indexOf('<div class="uso-grid">'), p.indexOf('</div></section>', p.indexOf('id="implementacao"')));
  assert.equal(oferta(paginas[0]), oferta(paginas[1]));
});
