// Teste comportamental [automacoes-direto-v8]: F1 (preserva altura de cxCar sem deslocar campo) e F2 (fecharDlg2 restaura destaque anterior)
import fs from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";

const html = fs.readFileSync("painel/index.html", "utf8");

// F1: cxCar é transformado em fx-aviso-pronto preservando minHeight até clique em Abrir
assert.match(
  html,
  /if\(cxCar && cxCar\.isConnected\)\{[\s\S]*?cxCar\.style\.minHeight = h0 \+ "px";[\s\S]*?cxCar\.className = "cfg-sec fx-aviso-pronto";[\s\S]*?cxCar\.querySelector\('\[data-fx-abrir-pronto\]'\)\.onclick = abrirLista;/,
  "F1: cxCar deve preservar altura e virar aviso até clique em Abrir"
);

// F2: fecharDlg2 restaura destaque anterior quando aba-configuracoes/bt-cfg está marcada
{
  let restaurada = null;
  const dlg = { classList: { remove() {} } };
  const idx = html.indexOf("function fecharDlg2(){");
  const fn = html.slice(idx, html.indexOf("\n}", idx) + 2);
  const ctx = vm.createContext({
    dlg2Bloqueio: 0,
    dlg2Seq: 1,
    dlg2Acao: null,
    window: { __cfgAnteriorId: "aba-conversas" },
    $: () => dlg,
    document: { querySelector: () => ({ id: "aba-configuracoes" }) },
    selecionarSecaoPainel: id => { restaurada = id; },
  });
  vm.runInContext(fn, ctx);
  ctx.fecharDlg2();
  assert.equal(restaurada, "aba-conversas", "F2: fecharDlg2 deve restaurar __cfgAnteriorId");
}

console.log("✓ [automacoes-direto-v8] F1 (altura preservada em cxCar) e F2 (fecharDlg2 restaura destaque) validados");
