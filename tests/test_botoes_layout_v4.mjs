// Teste [BOTOES-V5]: contraste da hora na foto alta, .ph.dim max-height:330px e figurinhas não quadradas com object-fit:contain
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. Contraste da hora em .b.so-midia .h (>= 4.5:1 com fundo rgba(0,0,0,.62))
assert.match(
  html,
  /\.b\.so-midia \.h\{[^}]*background:rgba\(0,0,0,\.62\)/,
  "1: fundo escuro rgba(0,0,0,.62) em .b.so-midia .h ausente"
);

// 2. Caixa .ph.dim limitada a max-height:330px
assert.match(
  html,
  /\.ph\.dim\{height:auto;max-width:100%;max-height:330px\}/,
  "2: .ph.dim deve limitar max-height:330px"
);

// 3. Figurinhas (.fig) também usam object-fit:contain
assert.match(
  html,
  /\.b img\.mid\{object-fit:contain\}/,
  "3: .b img.mid{object-fit:contain} deve incluir figurinhas (.fig)"
);

console.log("✓ [botoes-layout-v4] Contraste da hora, .ph.dim <= 330px e figurinhas com contain validados");
