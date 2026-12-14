// Teste [automacoes-direto-v6]: R1-R4
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// R1 e R3: selecionarSecaoPainel invalida abertura atrasada de Configurações
assert.match(
  html,
  /function selecionarSecaoPainel\(id\)\{\s*if\(id !== "bt-cfg" && id !== "aba-configuracoes"\) window\.__cfgAbrirSeq = \(window\.__cfgAbrirSeq \|\| 0\) \+ 1;/,
  "R1/R3: selecionarSecaoPainel deve invalidar __cfgAbrirSeq"
);

// R2: não cobrir campo em edição; mostrar aviso "Automações carregadas." com botão Abrir
assert.match(
  html,
  /if\(manterFoco && !direto\)\{[\s\S]*?Automações carregadas\.[\s\S]*?data-fx-abrir-pronto/,
  "R2: aviso 'Automações carregadas.' com botão Abrir ausente"
);

// R4: botão de nova tentativa no celular com max-width:100% e texto curto
assert.match(
  html,
  /data-fx-erro="de-novo-mini"[^>]*style="max-width:100%;white-space:normal;text-align:center">Carregar automações</,
  "R4: estilo/texto curto do botão de nova tentativa ausente"
);

console.log("✓ [automacoes-direto-v6] R1-R4 validados");
