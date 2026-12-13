// Teste comportamental [BOTOES-V4]: fotos muito altas (120x1600) com object-fit:contain sem cortar nem deformar
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. Regra CSS: object-fit:contain apenas em .b img.mid:not(.fig) (sem cover, sem figurinhas, sem vídeos)
assert.match(
  html,
  /\.b img\.mid:not\(\.fig\)\{object-fit:contain\}/,
  "regra .b img.mid:not(.fig){object-fit:contain} ausente"
);

// 2. Comportamento de carregarImg + estiloMidia para foto muito alta (120x1600) e foto larga (1200x800)
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function carregarImg("));
const fnEstiloMatch = html.match(/function estiloMidia\([^)]*\)\s*\{[\s\S]*?\n\}/);
const fnCarregarStr = bloco.slice(bloco.indexOf("function carregarImg("), bloco.indexOf("function falhaMidia("));

class FakeImage {
  constructor() {
    this.className = "";
    this.alt = "";
    this.decoding = "";
    this.style = { cssText: "" };
    this.naturalWidth = 120;
    this.naturalHeight = 1600;
  }
  set src(v) {
    if (String(v).includes("larga")) {
      this.naturalWidth = 1200;
      this.naturalHeight = 800;
    }
    setTimeout(() => this.onload && this.onload(), 0);
  }
}

const ctx = vm.createContext({
  Image: FakeImage,
  $: () => ({ scrollTop: 0, scrollHeight: 500 }),
  R: { preso: false },
  setTimeout,
});
vm.runInContext(fnEstiloMatch[0] + "\n" + fnCarregarStr, ctx);

// Foto muito alta 120x1600 sem data-est
{
  let trocado = null;
  await ctx.carregarImg({
    classList: { contains: () => false },
    dataset: { src: "alta.jpg" },
    replaceWith: el => { trocado = el; },
  });
  assert.match(trocado.style.cssText, /aspect-ratio:120\/1600/, "deve manter aspect-ratio 120/1600");
  assert.equal(trocado.className, "mid", "deve receber classe mid (alvo de :not(.fig))");
}

// Foto larga 1200x800 sem data-est continua com width:330px (sem faixa vazia)
{
  let trocado = null;
  await ctx.carregarImg({
    classList: { contains: () => false },
    dataset: { src: "larga.jpg" },
    replaceWith: el => { trocado = el; },
  });
  assert.match(trocado.style.cssText, /width:330px;aspect-ratio:1200\/800/);
}

console.log("✓ [botoes-layout-v3] Fotos muito altas (120x1600) e largas validadas com object-fit:contain");
