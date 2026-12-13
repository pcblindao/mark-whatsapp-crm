// Teste comportamental [leitura-v7 R3]: ajustarTexto e resize sem digitação atualizam --comp-h
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function ajustarTexto("));
assert.ok(bloco, "bloco de ajustarTexto não encontrado");

const props = new Map();
const comp = { offsetHeight: 112 };
const txt = { scrollHeight: 96, value: "linha1\nlinha2\nlinha3", style: {}, closest: s => (s === "#compositor" ? comp : null), addEventListener() {} };
let onResize = null;

const ctx = vm.createContext({
  $: s => (s === "#texto" ? txt : null),
  document: { documentElement: { style: { setProperty: (k, v) => props.set(k, v) } } },
  st: { jid: "" },
  botoesCompositor: () => {},
  rascSet: () => {},
  addEventListener: (ev, fn) => { if (ev === "resize") onResize = fn; },
  Math,
});

const m = bloco.match(/function ajustarTexto\(\)[\s\S]*?addEventListener\("resize"[^\n]*/);
assert.ok(m, "função ajustarTexto + resize não encontrada");
vm.runInContext(m[0], ctx);

comp.offsetHeight = 140;
assert.ok(onResize, "listener de resize não registrado");
onResize();
assert.equal(props.get("--comp-h"), "140px", "resize sem digitação não atualizou --comp-h");

console.log("✓ [leitura-v7 R3] Teste comportamental de #compositor e resize sem digitação passou");
