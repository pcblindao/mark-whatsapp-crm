// Teste comportamental [leitura-v10]: inicialização real da conta (sem injeção manual) e post real com signal
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const bloco = scripts.find(s => s.includes("function rascEnviar("));
assert.ok(bloco, "bloco de rascunhos não encontrado");

const fnPostMatch = bloco.match(/async function post\([^)]*\)\s*\{[\s\S]*?\n\}/);
assert.ok(fnPostMatch, "função post não encontrada");

// 1. Inicialização real da conta com fetch falso (resposta de B atrasada)
{
  const init=scripts.find(x=>x.includes("window.__WA_PRIMARY_ACCOUNT_ID ="));
  const ls=new Map([["painel.conta_ativa","contaB"]]);
  for(const id of ["contaA","contaB"]) ls.set("painel.rascunhos."+id,JSON.stringify({g:{t:id,em:Date.now()}}));
  const reads=[];
  const ctx=vm.createContext({window:{}, location:{hostname:"localhost"}, localStorage:{getItem:k=>ls.get(k)},lsGet:k=>{reads.push(k);return ls.get(k)},lsSet(){},setTimeout,clearTimeout,AbortSignal, addEventListener(){},
    fetch:async()=>{await new Promise(r=>setTimeout(r,7000));return {ok:true,json:async()=>({contas:{contaA:{},contaB:{}},conta_atual:"contaA"})}}});
  vm.runInContext(init.slice(init.indexOf("window.__WA_PRIMARY_ACCOUNT_ID ="),init.indexOf("window.__WA_ACCOUNT_RUNTIME =")).replace("__WA_ACCOUNT_ID__","contaA"),ctx);
  vm.runInContext(bloco.slice(bloco.indexOf("const RASC ="),bloco.indexOf('addEventListener("pagehide"')) + bloco.slice(bloco.indexOf("function rascCarregarContaNova("),bloco.indexOf("window.__waSelectAccount=async")),ctx);
  await new Promise(r=>setTimeout(r,5500));
  assert.equal(ctx.rascContaPronta(),false);
  assert.equal(ctx.rascDe("g"),"");
  assert.deepEqual(reads,[]);
  await ctx.window.__WA_CONTAS_PRONTAS;
  ctx.rascCarregarContaNova(ctx.window.__WA_ACCOUNT_ID);
  assert.equal(ctx.rascDe("g"),"contaB");
  assert.ok(reads.every(k=>k.startsWith("painel.rascunhos.contaB")));
  console.log("OK conta B 7s");
}

// 2. post() real com fetch pendurado recebendo signal + edição durante POST salva em seguida
{
  const ls = new Map();
  const fetchCalls = [];
  let resolverPrimeiroFetch;

  const ctx = vm.createContext({
    window: { __WA_ACCOUNT_ID: "contaA", __WA_CONTA_CERTA: true },
    document: { activeElement: null, addEventListener() {}, documentElement: { style: { setProperty() {} } } },
    localStorage: { getItem: k => ls.get(k) ?? null, setItem: (k, v) => ls.set(k, String(v)) },
    lsGet: (k, d) => ls.get(k) ?? d,
    lsSet: (k, v) => ls.set(k, JSON.stringify(v)),
    st: { jid: "g1@g.us" },
    $: () => ({ value: "", style: {}, closest: () => null }),
    ajustarTexto: () => {},
    renderLista: () => {},
    rascDe: j => (vm.runInContext("rascunhos", ctx).get(j)?.t || ""),
    mencaoGravarJa: () => {},
    get: async () => ({ rascunhos: {} }),
    exigeLogin:()=>false, fetch: (url, opts) => {
      fetchCalls.push({ url, opts, body: opts?.body ? JSON.parse(opts.body) : null });
      if (fetchCalls.length === 1) {
        return new Promise(r => { resolverPrimeiroFetch = r; });
      }
      return Promise.resolve({ ok: true, json: async () => ({ ok: true }) });
    },
    setTimeout, clearTimeout, addEventListener() {},
    Date, Map, Set, Object, Array, JSON, Number, String, Math, Promise, Error, AbortController,
  });

  const trechoRasc = bloco.slice(bloco.indexOf("const RASC ="), bloco.indexOf('addEventListener("pagehide"'));
  vm.runInContext(fnPostMatch[0] + "\n" + trechoRasc, ctx);

  const rascunhos = vm.runInContext("rascunhos", ctx);
  rascunhos.set("g1@g.us", { t: "Primeiro", em: Date.now() });
  ctx.rascEnviar("g1@g.us");

  await new Promise(r => setTimeout(r, 1550));
  assert.equal(fetchCalls.length, 1, "primeiro POST deveria ter sido disparado");
  assert.ok(fetchCalls[0].opts.signal instanceof AbortSignal);
  ctx.rascSet("g1@g.us","Editado durante POST");
  await new Promise(r=>setTimeout(r,1650));
  assert.equal(fetchCalls.length,1);
  resolverPrimeiroFetch({ok:true,json:async()=>({success:true})});
  await new Promise(r=>setTimeout(r,100));
  assert.equal(fetchCalls.length,2);
  assert.equal(fetchCalls[1].body.t,"Editado durante POST");
  assert.equal(vm.runInContext("rascPend.size",ctx),0);
  console.log("OK edicao durante POST");
}
