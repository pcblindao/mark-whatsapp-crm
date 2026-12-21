import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(import.meta.url);
const { exemplosDeUso, mensalidadeEmCentavos } = require("../site/assets/cadastro-planos.js");
const pagina = readFileSync(new URL("../site/planos/index.html", import.meta.url), "utf8").replaceAll("\r\n", "\n");
const home = readFileSync(new URL("../site/index.html", import.meta.url), "utf8").replaceAll("\r\n", "\n");

test("preços e exemplos da página /planos/", () => {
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
  assert.equal((pagina.match(/data-preco=/g) || []).length, 0);
  assert.equal((pagina.match(/class="impl-card"/g) || []).length, 0);
  assert.equal((pagina.match(/data-implementacao/g) || []).length, 0);
  assert.match(pagina, /Quero implantar IA na minha empresa/);
});

test("página inicial aponta para /planos/ em vez de duplicar a tabela", () => {
  assert.match(home, /href="\/planos\/"/);
  assert.equal((home.match(/data-item=/g) || []).length, 0);
});
