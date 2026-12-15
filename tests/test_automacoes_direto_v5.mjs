// Teste comportamental [automacoes-direto-v5]: P1-P5 com atrasos
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// P1: abertura atrasada de Configurações invalidada ao navegar (inclusive CRM)
assert.match(
  html,
  /window\.__cfgAbrirSeq\+\+[\s\S]*?#bt-cfg"\)\.onclick\s*=\s*async\s*\(\)\s*=>\s*\{\s*const seqCfg\s*=\s*\+\+window\.__cfgAbrirSeq;[\s\S]*?if\(seqCfg\s*!==\s*window\.__cfgAbrirSeq\)\s*\{\s*if\(seqCfg !== window\.__cfgUltimoPedido\) return;/,
  "P1: guarda de geração em #bt-cfg ausente"
);

// P2: rodapé vazio ocultado apenas em > .acoes (sem ocultar ações internas)
assert.match(
  html,
  /#dlg2\.cfg-full:has\(\.cfg-app\)\s*>\s*\.caixa\s*>\s*\.acoes,\s*#dlg2\.fx-direto\s*>\s*\.caixa\s*>\s*\.acoes\{display:none!important\}/,
  "P2: regra > .acoes para #dlg2.fx-direto ausente"
);

// P3: preservar foco e seleção ao inserir a lista na aba Automações
assert.match(
  html,
  /const manterFoco = ae && d\.contains\(ae\) && \/\^\(INPUT\|TEXTAREA\|SELECT\)\$\/\.test\(ae\.tagName\);[\s\S]*?ae\.focus\(\{preventScroll: true\}\)/,
  "P3: preservação de foco ao inserir lista ausente"
);

// P4: liberar confirmação no Esc imediatamente (evento cancel)
assert.match(
  fs.readFileSync("painel/dialogos_painel.tpl", "utf8"),
  /janela\.oncancel = evento => \{ evento\.preventDefault\(\); concluir\(recusado\); \};/,
  "P4: listener de cancel para liberar confirmação no Esc ausente"
);

// P5: indicador de carregamento em Configurações e nova tentativa acessível após Voltar
assert.match(
  html,
  /cxCar\.className = "cfg-sec fx-carregando-box";[\s\S]*?data-fx-erro="de-novo-mini"/,
  "P5: indicador de carregamento em Configurações ou botão acessível após Voltar ausente"
);

console.log("✓ [automacoes-direto-v5] P1-P5 validados");

import vm from "node:vm";
const botao={}, ouvintes={};
let liberar, abriu=false;
const ctx=vm.createContext({window:{}, document:{querySelector:()=>null,addEventListener:(k,f)=>ouvintes[k]=f}, $:()=>botao, lsGet:()=>0, get:()=>new Promise(r=>liberar=r),abrirDlg2:()=>{abriu=true}});
const ini=html.indexOf("window.__cfgAbrirSeq = window.__cfgAbrirSeq || 0;");
const fim=html.indexOf('  abrirDlg2("Configura',ini);
assert.ok(ini>0 && fim>ini);
vm.runInContext(html.slice(ini,fim)+'  abrirDlg2(); };',ctx);
for(const id of ['aba-crm','aba-automacoes','aba-agenda']){
 assert.ok(html.includes('id="'+id+'"'));
 const job=botao.onclick();
 ouvintes.click({target:{closest:sel=>sel==='.agenda-nav button'?{id}:null}});
 liberar({}); await job; assert.equal(abriu,false);
}
let restaurou=false;
ctx.window.__cfgAnteriorId="aba-conversas";
ctx.document.querySelector=()=>({id:"aba-configuracoes"});
ctx.selecionarSecaoPainel=()=>{restaurou=true;};
const atrasada=botao.onclick(), primeira=liberar;
const job=botao.onclick();
primeira({}); await atrasada;
assert.equal(restaurou,false); assert.equal(abriu,false);
liberar({});await job;assert.equal(abriu,true);
assert.match(html,/id="dlg2" class="modal"><div class="caixa"[^>]*>[\s\S]*?<div class="acoes"[^>]*><button id="dlg2-cancelar"/);
console.log("OK respostas tardias e abertura normal");
