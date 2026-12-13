// Faixa de mensagens não lidas no celular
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
