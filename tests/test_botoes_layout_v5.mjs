// Teste [FOTOS-V6]: reserva espaço inferior em .b.so-midia .ph para a hora não cobrir o aviso de erro
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

assert.match(
  html,
  /\.b\.so-midia \.ph\{padding-bottom:24px;box-sizing:border-box\}/,
  "regra .b.so-midia .ph{padding-bottom:24px;box-sizing:border-box} ausente"
);

console.log("✓ [fotos-v5] Espaço inferior reservado em .b.so-midia .ph para evitar sobreposição da hora");
