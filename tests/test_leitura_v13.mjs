// Teste comportamental [leitura-v13]: R1 (cancelamento exclusivo no clique >15s), R2 (sem fila de chats antes da conta), R3 (1 retomada após timeout de GET sem online)
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const blocoRasc = scripts.find(s => s.includes("function rascEnviar("));
assert.ok(blocoRasc, "bloco de rascunhos não encontrado");

const fnGetMatch = blocoRasc.match(/async function get\([^)]*\)\s*\{[\s\S]*?\n\}/);
const fnExigeMatch = blocoRasc.match(/function exigeLogin\([^)]*\)\s*\{[\s\S]*?\n\}/);
assert.ok(fnGetMatch && fnExigeMatch, "funções get/exigeLogin não encontradas");

// Simula espera inicial, nova tentativa lenta e cliques sucessivos.
{
  const window = {}, sinais = [], timers = new Map();
  let tempo = 0, online;
  const ini = html.indexOf("window.__WA_CONTA_CERTA = false;");
  const fim = html.indexOf("window.__WA_ACCOUNT_RUNTIME =",ini);
  assert.ok(ini>=0 && fim>ini);
  vm.runInNewContext(html.slice(ini,fim),{
    window,AbortController,Date:{now:()=>tempo},
    document:{getElementById:()=>null},
    addEventListener:(ev,fn)=>{if(ev==="online")online=fn;},
    setTimeout:(fn,ms)=>{timers.set(ms,fn);return ms;},clearTimeout:ms=>timers.delete(ms),
    fetch:(_, {signal})=>{
      sinais.push(signal);
      if(sinais.length===3) return Promise.resolve({ok:true,json:async()=>({contas:{B:{}},conta_atual:"B"})});
      return new Promise((_,reject)=>signal.addEventListener("abort",()=>reject(Error("timeout"))));
    }
  });
  tempo=12000; timers.get(12000)();
  await new Promise(r=>setImmediate(r));
  tempo=13000; timers.get(1000)();
  await new Promise(r=>setImmediate(r));
  assert.equal(sinais.length,2);
  tempo+=14999; window.__waRepetirContas(true);
  assert.equal(sinais[1].aborted,false);
  tempo++; online();
  assert.equal(sinais[1].aborted,false);
  for(let n=0;n<3;n++) window.__waRepetirContas(true);
  assert.equal(sinais[1].aborted,true);
  await window.__WA_CONTAS_PRONTAS;
  assert.equal(sinais.length,3);
  assert.equal(window.__WA_ACCOUNT_ID,"B");
}

// R2: .lista-erro-bt não chama carregarChats() enquanto !__WA_CONTA_CERTA
assert.match(
  html,
  /if\(!window\.__WA_CONTA_CERTA\)\{\s*if\(window\.__waRepetirContas\) window\.__waRepetirContas\(true\);\s*return;\s*\}\s*carregarChats\(\)/,
  "R2: .lista-erro-bt deve retornar sem chamar carregarChats() enquanto a conta não estiver pronta"
);

// R3: uma retomada automática após timeout de GET de rascunho sem evento online
{
  const ls = new Map();
  const fetchCalls = [];
  let abortedFirst = false;

  const ctx = vm.createContext({
    window: { __WA_ACCOUNT_ID: "contaA", __WA_CONTA_CERTA: true },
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
    fetch: (url, opts) => {
      const idx = fetchCalls.length + 1;
      fetchCalls.push({ idx, url, signal: opts?.signal });
      if (idx === 1) {
        return new Promise((_res, rej) => {
          opts?.signal?.addEventListener("abort", () => {
            abortedFirst = true;
            rej(new Error("timeout"));
          });
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ rascunhos: { "g1@g.us": { t: "Retomado sem online", em: Date.now() + 500 } } }),
      });
    },
    post: async () => ({ ok: true }),
    setTimeout: (fn, ms, ...args) => setTimeout(fn, ms === 8000 ? 30 : ms, ...args),
    clearTimeout,
    addEventListener() {},
    Date, Map, Set, Object, Array, JSON, Number, String, Math, Promise, Error, AbortController,
  });

  const trechoRasc = blocoRasc.slice(blocoRasc.indexOf("const RASC ="), blocoRasc.indexOf('addEventListener("pagehide"'));
  vm.runInContext(fnExigeMatch[0] + "\n" + fnGetMatch[0] + "\n" + trechoRasc, ctx);

  await ctx.rascSincronizar();
  await new Promise(r => setTimeout(r, 40));

  assert.equal(abortedFirst, true, "R3: 1º GET deveria ter sofrido timeout");
  assert.equal(fetchCalls.length, 2, "R3: deveria ter feito exatamente 1 retomada automática sem evento online");
  assert.equal(vm.runInContext("rascunhos", ctx).get("g1@g.us")?.t, "Retomado sem online");
  console.log("✓ [v13] R1, R2 e R3 (retomada automática após timeout sem online) validados");
}
