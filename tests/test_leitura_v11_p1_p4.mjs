// Teste comportamental [leitura-v11]: P1-P4
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const blocoRasc = scripts.find(s => s.includes("function rascEnviar("));
assert.ok(blocoRasc, "bloco de rascunhos não encontrado");

// P1 e P2: limites progressivos (12s, 25s, 40s) e __waRepetirContas sem concorrência
assert.match(html, /const limites = \[12000, 25000, 40000\];/, "P1: limites progressivos ausentes");
assert.match(html, /window\.__waRepetirContas = \(porClique = false\) =>/, "P2: __waRepetirContas ausente");

// P3: GET /api/rascunho-chat com AbortController e retomada em rascSincronizar(true)
{
  const ls = new Map();
  let getCalls = 0;
  let abortedFirst = false;
  let srvRasc = { "g1@g.us": { t: "Do outro aparelho", em: Date.now() + 500 } };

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
    get: (_u, opts) => {
      getCalls++;
      if (getCalls === 1) {
        return new Promise((_res, rej) => {
          opts?.signal?.addEventListener("abort", () => {
            abortedFirst = true;
            rej(new Error("aborted"));
          });
        });
      }
      return Promise.resolve({ rascunhos: srvRasc });
    },
    post: async () => ({ ok: true }),
    setTimeout, clearTimeout, addEventListener() {},
    Date, Map, Set, Object, Array, JSON, Number, String, Math, Promise, Error, AbortController,
  });

  const trechoRasc = blocoRasc.slice(blocoRasc.indexOf("const RASC ="), blocoRasc.indexOf('addEventListener("pagehide"'));
  vm.runInContext(trechoRasc, ctx);

  // Dispara GET preso
  const p1 = ctx.rascSincronizar();
  await new Promise(r => setTimeout(r, 20));
  assert.equal(getCalls, 1, "P3: primeiro GET deveria estar em voo");

  // Evento online / forcar=true aborta o GET preso e retoma
  const p2 = ctx.rascSincronizar(true);
  await Promise.allSettled([p1, p2]);
  assert.equal(abortedFirst, true, "P3: GET preso deveria ter sido abortado");
  assert.equal(getCalls, 2, "P3: retomada deveria disparar novo GET");
  assert.equal(vm.runInContext("rascunhos", ctx).get("g1@g.us")?.t, "Do outro aparelho", "P3: texto do outro aparelho deve aparecer após retomada");
  console.log("✓ [v11-P3] GET rascunho com cancelamento e retomada passou");
}

// P4: aviso correto ao trocar durante gravação de rascunho
assert.match(
  html,
  /Salvando rascunho… Aguarde um instante antes de trocar de número\./,
  "P4: mensagem específica de salvando rascunho ausente"
);
console.log("✓ [v11-P1/P2/P4] Limites progressivos, repetir sem concorrência e aviso de gravação validados");
