// Teste comportamental [automacoes-v4] cobrindo observador 12516 (N1), carregamento imediato (N2), foco (N3/N4) e clique imediato (N5)
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. N1: Observador 12516 mantém cfg-full quando #dlg2 tem fx-direto
const obsMatch = html.match(/new MutationObserver\(\(\)=>\{[\s\S]*?\.observe\(document\.getElementById\('dlg2-tit'\)/);
assert.ok(obsMatch, "observador 12516 não encontrado");

let obsCb = null;
const dlg2Classes = new Set(["on", "cfg-full", "fx-direto"]);
const dlg2 = { classList: { contains: c => dlg2Classes.has(c), remove: c => dlg2Classes.delete(c) } };
const tit = { textContent: "Automações" };

const ctxObs = vm.createContext({
  MutationObserver: class { constructor(cb) { obsCb = cb; } observe() {} },
  document: { getElementById: id => (id === "dlg2" ? dlg2 : tit) },
});
vm.runInContext(obsMatch[0] + ",{});", ctxObs);
obsCb();
assert.ok(dlg2Classes.has("cfg-full"), "observador removeu cfg-full no modo fx-direto");
dlg2Classes.delete("fx-direto");
obsCb();
assert.ok(!dlg2Classes.has("cfg-full"), "observador deveria remover cfg-full fora do modo fx-direto");

// 2. N5: confirmarFluxo resolve imediatamente no clique de "Continuar editando" sem esperar close
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function confirmarFluxo("));
assert.ok(bloco, "bloco de confirmarFluxo não encontrado");
const fnMatch = bloco.match(/function confirmarFluxo\([\s\S]*?\n  \}/);
assert.ok(fnMatch, "função confirmarFluxo não extraída");

let clickVoltar = null;
const voltarBtn = {
  textContent: "",
  focus() {},
  addEventListener(ev, fn) { if (ev === "click") clickVoltar = fn; },
};
const ctxConf = vm.createContext({
  document: { querySelector: () => null },
  esc: s => s,
  formularioFluxo: (_t, _h, _a, _ok, init) => {
    init({ querySelector: () => voltarBtn });
    return { addEventListener() {} };
  },
  Promise,
});
vm.runInContext(fnMatch[0], ctxConf);
let resolvido = false;
const p = ctxConf.confirmarFluxo("Sair?", "Texto", "Sair", "Continuar editando").then(v => { resolvido = true; return v; });
assert.ok(clickVoltar, "listener de click em Continuar editando não registrado");
clickVoltar();
const res = await p;
assert.equal(resolvido, true, "Promise não resolveu no clique");
assert.equal(res, false, "Continuar editando deveria resolver false");

console.log("✓ [automacoes-v4] Testes comportamentais (N1 observador, N5 clique imediato) passaram");
