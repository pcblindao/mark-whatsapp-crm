// Teste comportamental [leitura-v12]: P2 (.lista-erro-bt sem duplicar) e P3 (get real com signal + finally sem liberar rascBuscando da segunda consulta)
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

// P2: executar o clique real antes e depois da resolução da conta.
{
  const inicio = html.indexOf('lista.querySelector(".lista-erro-bt").addEventListener("click"');
  assert.ok(inicio >= 0);
  const fim = html.indexOf('clearTimeout(errTimer); errTimer = setTimeout', inicio);
  assert.ok(fim > inicio);
  let clique, chats = 0;
  const tentativas = [];
  const window = {__WA_CONTA_CERTA:false, __waRepetirContas:v=>tentativas.push(v)};
  const lista = {querySelector:sel=>sel===".lista-erro-bt" ? {addEventListener:(_,fn)=>clique=fn} : null};
  vm.runInNewContext(html.slice(inicio,fim),{window,lista,clearTimeout,errTimer:0,errTent:0,carregarChats:()=>chats++});
  clique();
  assert.deepEqual(tentativas,[true]);
  assert.equal(chats,0);
  window.__WA_CONTA_CERTA=true;
  clique();
  assert.equal(chats,1);
  assert.deepEqual(tentativas,[true]);
}

// 2. P3: get() real com fetch pendurado recebendo signal; retomada com segunda consulta ainda ativa
{
  const ls = new Map();
  const fetchCalls = [];
  let resolverSegundoFetch;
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
            rej(new Error("aborted"));
          });
        });
      }
      return new Promise(res => {
        resolverSegundoFetch = res;
      });
    },
    post: async () => ({ ok: true }),
    setTimeout, clearTimeout, addEventListener() {},
    Date, Map, Set, Object, Array, JSON, Number, String, Math, Promise, Error, AbortController,
  });

  const trechoRasc = blocoRasc.slice(blocoRasc.indexOf("const RASC ="), blocoRasc.indexOf('addEventListener("pagehide"'));
  vm.runInContext(fnExigeMatch[0] + "\n" + fnGetMatch[0] + "\n" + trechoRasc, ctx);

  // Dispara 1º GET pendurado usando get() real
  const p1 = ctx.rascSincronizar();
  await new Promise(r => setTimeout(r, 20));
  assert.equal(fetchCalls.length, 1);
  assert.ok(fetchCalls[0].signal, "P3: get() real deve repassar signal ao fetch");

  // Dispara retomada (2º GET ainda ativo)
  const p2 = ctx.rascSincronizar(true);
  await p1; // 1º GET abortou e rodou seu finally
  assert.equal(abortedFirst, true, "P3: 1º GET deveria ter sido abortado");
  assert.equal(fetchCalls.length, 2, "P3: 2º GET deveria estar ativo");
  assert.equal(
    vm.runInContext("rascBuscando", ctx),
    true,
    "P3: finally do 1º GET não pode liberar rascBuscando enquanto o 2º GET está ativo"
  );

  // Agora resolve o 2º GET
  resolverSegundoFetch({
    ok: true,
    status: 200,
    json: async () => ({ rascunhos: { "g1@g.us": { t: "Atualizado", em: Date.now() + 500 } } }),
  });
  await p2;
  assert.equal(vm.runInContext("rascBuscando", ctx), false, "P3: rascBuscando deve voltar a false após 2º GET terminar");
  assert.equal(vm.runInContext("rascunhos", ctx).get("g1@g.us")?.t, "Atualizado");
  console.log("✓ [v12] get() real com signal, finally seguro e .lista-erro-bt validados");
}
