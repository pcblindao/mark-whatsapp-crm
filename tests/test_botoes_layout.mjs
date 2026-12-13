// Teste de regressão [BOTOES-V2.md]: faixa de não lidas no celular e imagem sem dimensões no PC
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. Celular: .div-naolidas alinhada ao padding lateral de 12px de #msgs
assert.match(
  html,
  /#msgs\{padding:8px 12px 12px\}/,
  "recuo lateral de #msgs no celular (12px) não encontrado"
);
assert.match(
  html,
  /@media\s*\(max-width:700px\)\{\.div-naolidas\{margin-left:-12px;margin-right:-12px\}\}/,
  "regra mobile de .div-naolidas (-12px) ausente"
);

// 2. PC com Resumo aberto: .b img.mid sem dimensões limitadas a min(100%, 330px)
assert.match(
  html,
  /\.b img\.mid\{max-width:min\(100%,330px\);max-height:330px;height:auto\}/,
  ".b img.mid deve limitar max-width a min(100%,330px) com height:auto"
);

console.log("✓ [botoes-layout-v1] Regras CSS de .div-naolidas (mobile) e .b img.mid (PC) validadas");
