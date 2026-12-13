// [leitura-v5 R1] teste de regressão: bolha maior que a tela, lida no meio, não pode saltar
// quando ela mesma cresce. A âncora precisa escolher a mensagem que COMEÇA dentro da tela,
// nunca a seguinte (que está abaixo do fim da tela); a anterior cortada segue estável.
import fs from "node:fs";
import vm from "node:vm";

const caminho = process.argv[2] || "painel/index.html";
const html = fs.readFileSync(caminho, "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const ctx = vm.createContext({ console, CSS: { escape: s => s } });
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });

const codigoAncora = scripts.find(s => s.includes("function ancoraRolagem")) || "";
const m = codigoAncora.match(/function ancoraRolagem[\s\S]*?\n\}/);
if (!m) { console.log("FALHOU -> função ancoraRolagem não encontrada"); process.exit(1); }
vm.runInContext(m[0], ctx);

// caixa de rolagem falsa: viewport de 800 px; cada bolha tem retângulo controlado
function caixa(bolhas) {
  return {
    getBoundingClientRect: () => ({ top: 0, bottom: 800, height: 800 }),
    querySelectorAll: () => bolhas.map(([id, top, bottom]) => ({
      dataset: { id },
      getBoundingClientRect: () => ({ top, bottom }),
    })),
  };
}
const resultados = [];
function teste(nome, fn) { try { const r = fn(); if (r === false) resultados.push(["FALHOU", nome]); else resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + e.message]); } }

teste("bolha gigante lida no meio: âncora é ela mesma, não a mensagem seguinte (abaixo da tela)", () => {
  // anterior cortada no topo; gigante começa dentro e passa do fim; seguinte totalmente fora
  const box = caixa([["ant0", -900, -20], ["gig", 60, 3200], ["seg", 3400, 3600]]);
  const a = vm.runInContext("ancoraRolagem", ctx)(box);
  if (!a || a.id !== "gig") throw new Error("âncora escolheu " + (a && a.id) + " (esperado gig)");
  return true;
});

teste("sem gigante: a anterior cortada no topo segue o fallback estável", () => {
  const box = caixa([["ant0", -900, -20], ["corta", -40, 120], ["seg2", 3400, 3600]]);
  const a = vm.runInContext("ancoraRolagem", ctx)(box);
  if (!a || a.id !== "corta") throw new Error("âncora escolheu " + (a && a.id) + " (esperado corta)");
  return true;
});

teste("bolha inteiramente visível vence (comportamento da rolagem-final preservado)", () => {
  const box = caixa([["ant0", -900, -20], ["inteira", 50, 300], ["gig2", 320, 3200], ["seg3", 3400, 3600]]);
  const a = vm.runInContext("ancoraRolagem", ctx)(box);
  if (!a || a.id !== "inteira") throw new Error("âncora escolheu " + (a && a.id) + " (esperado inteira)");
  return true;
});



const falhas = resultados.filter(r => r[0] !== "ok");
for (const [st, nome] of resultados) console.log(st === "ok" ? "  ok " + nome : "FALHOU " + nome);
console.log(falhas.length ? "FALHOU " + falhas.length + "/" + resultados.length : "OK " + resultados.length + "/" + resultados.length + " testes");
process.exit(falhas.length ? 1 : 0);
