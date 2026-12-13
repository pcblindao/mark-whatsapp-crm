// Teste comportamental [BOTOES-V3 regressão 4]: carregarImg aplica estiloMidia quando sem data-est
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function carregarImg("));
assert.ok(bloco, "bloco de carregarImg não encontrado");

const fnEstiloMatch = html.match(/function estiloMidia\([^)]*\)\s*\{[\s\S]*?\n\}/);
const fnCarregarStr = bloco.slice(bloco.indexOf("function carregarImg("), bloco.indexOf("function falhaMidia("));
assert.ok(fnEstiloMatch, "estiloMidia não encontrada");
assert.ok(fnCarregarStr, "carregarImg não encontrada");

class FakeImage {
  constructor() {
    this.className = "";
    this.alt = "";
    this.decoding = "";
    this.style = { cssText: "" };
    this.naturalWidth = 1200;
    this.naturalHeight = 800;
  }
  set src(_v) {
    setTimeout(() => {
      if (this._fail && this.onerror) this.onerror();
      else if (this.onload) this.onload();
    }, 0);
  }
}

const ctx = vm.createContext({
  Image: FakeImage,
  $: () => ({ scrollTop: 0, scrollHeight: 500 }),
  R: { preso: false },
  setTimeout,
});
vm.runInContext(fnEstiloMatch[0] + "\n" + fnCarregarStr, ctx);

// 1. Imagem larga sem data-est recebe estiloMidia(..., 330)
{
  let trocado = null;
  const ph = {
    classList: { contains: () => false },
    dataset: { src: "img1.jpg" },
    replaceWith: el => { trocado = el; },
  };
  await ctx.carregarImg(ph);
  assert.ok(trocado, "imagem deveria substituir placeholder");
  assert.match(trocado.style.cssText, /width:330px/, "imagem larga sem data-est deve receber width:330px");
  assert.match(trocado.style.cssText, /aspect-ratio:1200\/800/, "deve preservar proporção natural");
}

// 2. Imagem com data-est preserva o estilo original
{
  let trocado = null;
  const ph = {
    classList: { contains: () => false },
    dataset: { src: "img2.jpg", est: "width:180px;aspect-ratio:1/1" },
    replaceWith: el => { trocado = el; },
  };
  await ctx.carregarImg(ph);
  assert.equal(trocado.style.cssText, "width:180px;aspect-ratio:1/1", "data-est existente deve ser preservado");
}

// 3. Figurinha (.fig) sem data-est não recebe estiloMidia
{
  let trocado = null;
  const ph = {
    classList: { contains: c => c === "fig" },
    dataset: { src: "fig.webp" },
    replaceWith: el => { trocado = el; },
  };
  await ctx.carregarImg(ph);
  assert.equal(trocado.style.cssText, "", "figurinha não deve receber estiloMidia");
}

console.log("✓ [botoes-layout-v2] carregarImg aplica estiloMidia sem data-est e preserva data-est/fig");
