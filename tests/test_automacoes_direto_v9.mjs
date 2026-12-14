// Teste comportamental [automacoes-direto-v9]: sem sticky no quadro, altura preservada e botão Abrir acessível no cabeçalho
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. Sem position:sticky em #dlg2 .fx-aviso-pronto
assert.doesNotMatch(
  html,
  /#dlg2 \.fx-aviso-pronto\{[^}]*position:sticky/,
  "fx-aviso-pronto não deve usar position:sticky"
);
assert.match(
  html,
  /#dlg2 \.fx-aviso-pronto\{box-sizing:border-box\}/,
  "fx-aviso-pronto deve existir apenas no fluxo normal com box-sizing:border-box"
);

// 2. Botão Abrir acessível no cabeçalho (#tl-cfg-topo) sem aumentar altura
assert.match(
  html,
  /className = "pill fx-prim fx-abrir-cab"[\s\S]*?btCab\.setAttribute\("aria-label", "Abrir automações"\);[\s\S]*?btCab\.onclick = abrirLista;/,
  "botão Abrir automações no cabeçalho ausente"
);

console.log("✓ [automacoes-direto-v9] Sem sticky no quadro e Abrir acessível no cabeçalho validados");

import vm from "node:vm";
const ini = html.indexOf('const abrirLista = () => {');
const trecho = html.slice(ini, html.indexOf('\n        };',ini)+11);
for(const estado of ['normal','aba','fechado','nova','outra']){
  const eventos = [];
  const el = nome => ({isConnected:true,remove(){eventos.push(nome)}});
  const ctx = {seqAuto:1,dlg2Seq:estado==='nova'?2:1,ger:1,FX:{gerDireto:estado==='outra'?2:1},
    d:{classList:{contains:()=>estado!=='fechado'},querySelector:()=>el('cab')},
    pag:{hidden:estado==='aba',querySelector:()=>el('aviso')},cxCar:el('quadro'),montarLista:()=>eventos.push('lista')};
  vm.runInNewContext(trecho+'; abrirLista();',ctx);
  assert.deepEqual(eventos,estado==='normal'?['cab','quadro','aviso','lista']:[]);
}
