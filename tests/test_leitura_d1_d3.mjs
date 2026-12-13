// Teste comportamental [leitura-v8 D1-D3]: conta atrasada (D1), GET atrasado (D2), POST retry e troca durante retry (D3)
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function rascEnviar("));
assert.ok(bloco, "bloco de rascunhos não encontrado");

const ls = new Map();
let srvRasc = {};
let falharPost = false;
let posts = [];
let contaNovaChamada = null;

const ctx = vm.createContext({
  window: { __WA_CONTA_CERTA: true, __WA_ACCOUNT_ID: "contaA", __WA_CONTAS_PRONTAS: Promise.resolve() },
  document: { activeElement: null, addEventListener() {}, documentElement: { style: { setProperty() {} } } },
  localStorage: { getItem: k => ls.get(k) ?? null, setItem: (k, v) => ls.set(k, String(v)) },
  lsGet: (k, d) => ls.get(k) ?? d,
  lsSet: (k, v) => ls.set(k, String(v)),
  st: { jid: "g1@g.us" },
  $: () => ({ value: "", style: {}, closest: () => null }),
  ajustarTexto: () => {},
  renderLista: () => {},
  rascDe: j => (vm.runInContext("rascunhos", ctx).get(j)?.t || ""),
  mencaoGravarJa: () => {},
  get: async () => ({ rascunhos: srvRasc }),
  post: async (_u, body) => {
    if (falharPost) throw new Error("rede");
    posts.push(body);
    return { ok: true };
  },
  setTimeout, clearTimeout, addEventListener() {},
  Date, Map, Set, Object, Array, JSON, Number, String, Math, Promise, Error,
});

const trechoRasc = bloco.slice(bloco.indexOf("const RASC ="), bloco.indexOf('addEventListener("pagehide"'));
const trechoConta = bloco.match(/function rascCarregarContaNova\([\s\S]*?rascPendCarregar\(\);\s*\}/)[0];
vm.runInContext(trechoRasc + "\n" + trechoConta, ctx);

const rascunhos = vm.runInContext("rascunhos", ctx);
const rascUltimaMudanca = vm.runInContext("rascUltimaMudanca", ctx);
const espera = ms => new Promise(r => setTimeout(r, ms));

// D1: __WA_CONTA_CERTA=false impede rascEnviar e rascSincronizar em conta incerta
ctx.window.__WA_CONTA_CERTA = false;
rascunhos.set("g1@g.us", { t: "Incerto", em: Date.now() });
ctx.rascEnviar("g1@g.us");
await ctx.rascSincronizar();
assert.equal(vm.runInContext("rascPend", ctx).size, 0, "D1: rascEnviar gravou com conta incerta");
ctx.window.__WA_CONTA_CERTA = true;
rascunhos.delete("g1@g.us");

// D2: GET atrasado com em <= rascUltimaMudanca não ressuscita exclusão e limpa por conta
const emDel = Date.now();
rascUltimaMudanca.set("g1@g.us", emDel);
srvRasc["g1@g.us"] = { t: "Antigo do servidor", em: emDel - 100 };
await ctx.rascSincronizar();
assert.equal(rascunhos.has("g1@g.us"), false, "D2: GET atrasado ressuscitou rascunho excluído");

// D3: POST falha -> retry progressivo -> troca de conta durante retry aborta envio na conta errada
falharPost = true;
rascunhos.set("g1@g.us", { t: "Retry", em: Date.now() });
ctx.rascEnviar("g1@g.us");
await espera(1600);
assert.equal(posts.length, 0, "D3: post deveria ter falhado");
// Troca de conta durante retry:
ctx.window.__WA_ACCOUNT_ID="contaB";
ctx.rascCarregarContaNova("contaB");
assert.equal(rascUltimaMudanca.size, 0, "D2: rascUltimaMudanca não foi limpa na troca de conta");
falharPost = false;
await espera(2200);
assert.equal(posts.length, 0, "D3: retry após troca de conta enviou na conta errada");

assert.equal(ctx.rascContaPronta(),true);
console.log("OK D1-D3");
