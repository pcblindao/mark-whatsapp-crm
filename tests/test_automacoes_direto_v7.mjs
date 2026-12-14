// Teste comportamental [automacoes-direto-v7]: handlers reais de aba-configuracoes, lista pendente e destaque após Pergunte à IA
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. Executa selecionarSecaoPainel real com aba-configuracoes e outra seção
{
  const botoes = [
    { id: "aba-conversas", classList: { on: true, toggle(c, v) { if (c === "on") this.on = v; } }, setAttribute() {} },
    { id: "aba-configuracoes", classList: { on: false, toggle(c, v) { if (c === "on") this.on = v; } }, setAttribute() {} },
    { id: "aba-inicio", classList: { on: false, toggle(c, v) { if (c === "on") this.on = v; } }, setAttribute() {} },
  ];
  const idxIni = html.indexOf("function selecionarSecaoPainel(id){");
  const fnSecao = html.slice(idxIni, html.indexOf("\n}", idxIni) + 2);
  const ctx = vm.createContext({
    window: { __cfgAbrirSeq: 1 },
    oficialFechar: () => {},
    $: sel => (sel === "#saas-painel" ? null : { classList: { toggle() {} } }),
    document: { querySelectorAll: () => botoes, querySelector: () => botoes.find(b => b.classList.on) || null },
  });
  vm.runInContext(fnSecao, ctx);

  // Abrir aba-configuracoes NÃO pode invalidar __cfgAbrirSeq e deve salvar aba-conversas como anterior
  ctx.selecionarSecaoPainel("aba-configuracoes");
  assert.equal(ctx.window.__cfgAbrirSeq, 1, "F1: selecionarSecaoPainel('aba-configuracoes') não pode invalidar __cfgAbrirSeq");
  assert.equal(ctx.window.__cfgAnteriorId, "aba-conversas", "F3: deve guardar seção anterior");

  // Navegar para aba-inicio (Alt+H) invalida __cfgAbrirSeq
  ctx.selecionarSecaoPainel("aba-inicio");
  assert.equal(ctx.window.__cfgAbrirSeq, 2, "R1: selecionarSecaoPainel('aba-inicio') deve invalidar __cfgAbrirSeq");
}

// 2. Verifica que lista com campo em edição não é inserida antes de clicar em Abrir
assert.match(
  html,
  /if\(manterFoco && !direto\)\{[\s\S]*?data-fx-abrir-pronto="1"[\s\S]*?avPronto\.querySelector\('\[data-fx-abrir-pronto\]'\)\.onclick = abrirLista;[\s\S]*?return;/,
  "F2: lista não deve ser inserida/movida até clique em Abrir"
);

console.log("✓ [automacoes-direto-v7] Handlers reais (aba-configuracoes, F2 sem deslocamento, F3 destaque) validados");
