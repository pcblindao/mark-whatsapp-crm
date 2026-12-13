// Teste comportamental [leitura-v7 R2]: servidor falso com posts, reinício, perda de rede, conflito e exclusão
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function rascEnviar("));
assert.ok(bloco, "bloco de rascunhos não encontrado");

const ls = new Map();
let srvRasc = {};
let posts = [];
let falharPost = false;

const ctx = vm.createContext({
  window: { __WA_CONTA_CERTA: true, __WA_ACCOUNT_ID: "contaA" },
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
    if (body.t) srvRasc[body.jid] = { t: body.t, em: body.em };
    else delete srvRasc[body.jid];
    return { ok: true };
  },
  setTimeout, clearTimeout, addEventListener() {},
  Date, Map, Object, Array, JSON, Number, String,
});

const trechoRasc = bloco.slice(bloco.indexOf("const RASC ="), bloco.indexOf('addEventListener("pagehide"'));
const trechoConta = bloco.match(/function rascCarregarContaNova\([\s\S]*?rascPendCarregar\(\);\s*\}/)[0];
vm.runInContext(trechoRasc + "\n" + trechoConta, ctx);

const rascunhos = vm.runInContext("rascunhos", ctx);
const rascPend = vm.runInContext("rascPend", ctx);
const espera = ms => new Promise(r => setTimeout(r, ms));

// 1. Reinício completo após digitar: rascCarregarContaNova reagenda o post com data original
const emOrig = Date.now() - 500;
rascunhos.set("g1@g.us", { t: "Teste", em: emOrig });
ctx.rascGravarJa();
ctx.rascEnviar("g1@g.us");
ctx.rascCarregarContaNova("contaA"); // simula reload cancelando timer
await ctx.rascSincronizar();
assert.equal(rascunhos.get("g1@g.us")?.t, "Teste", "rascunho sumiu antes do post");
await espera(1650);
assert.equal(posts.length, 1, "post pendente não foi reenviado após reload");
assert.equal(posts[0].em, emOrig, "data original não foi preservada");
assert.equal(rascPend.size, 0, "pendência não foi limpa após post");

// 2. Perda de rede: falha no post não descarta pendência nem após rascSincronizar
falharPost = true;
rascunhos.set("g2@g.us", { t: "Offline", em: Date.now() - 40000 });
ctx.rascGravarJa();
ctx.rascEnviar("g2@g.us");
await espera(1650);
await ctx.rascSincronizar();
assert.equal(rascunhos.get("g2@g.us")?.t, "Offline", "pendência foi descartada na falha de rede");

// 3. Edição conflitante: servidor mais recente vence e limpa pendência
falharPost = false;
srvRasc["g2@g.us"] = { t: "Do servidor", em: Date.now() + 5000 };
await ctx.rascSincronizar();
assert.equal(rascunhos.get("g2@g.us")?.t, "Do servidor", "versão mais recente do servidor não venceu");
assert.equal(rascPend.has("g2@g.us"), false, "pendência antiga não foi limpa após conflito");

// 4. Exclusão explícita sobrevive ao reload e apaga no servidor
rascunhos.delete("g1@g.us");
ctx.rascGravarJa();
ctx.rascEnviar("g1@g.us");
ctx.rascCarregarContaNova("contaA");
await espera(1650);
assert.equal(srvRasc["g1@g.us"], undefined, "exclusão explícita não foi enviada ao servidor");

console.log("✓ [leitura-v7 R2] Fluxo completo (reload, rede, conflito, exclusão) passou");

// Reconnect after 31 seconds with no further edits.
falharPost=true;
ctx.rascSet("rede@g.us","Pendente");
ctx.rascGravarJa();
ctx.rascCarregarContaNova("contaA");
await espera(1650);
ctx.Date={now:()=>Date.now()+31000};
falharPost=false;
await ctx.rascSincronizar();
await espera(1650);
assert.equal(srvRasc["rede@g.us"]?.t,"Pendente");
assert.equal(rascPend.size,0);
const total=posts.length;
ctx.rascSet("outro@g.us","Somente A");
ctx.window.__WA_ACCOUNT_ID="contaB";
ctx.rascCarregarContaNova("contaB");
assert.equal(rascPend.size,0);
assert.equal(rascunhos.size,0);
await espera(1600);
assert.equal(posts.length,total);
console.log("OK rede recuperada e troca de conta sem gravacao cruzada");
