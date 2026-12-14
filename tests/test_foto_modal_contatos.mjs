import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const htmlPath = path.resolve("painel/index.html");
const html = fs.readFileSync(htmlPath, "utf8");

// 1) CSS: .info-topo .av:not(.grande) deve ter largura e altura iguais e centralização
assert.match(
  html,
  /\.av\{[^}]*border-radius:50%/,
  ".av deve manter border-radius:50%"
);
assert.match(
  html,
  /\.info-topo \.av:not\(\.grande\)\{width:72px;height:72px;margin:0 auto 12px;font-size:24px;flex:none\}/,
  ".info-topo .av:not(.grande) deve ser quadrado 72x72 centralizado"
);
assert.match(
  html,
  /\.av\.grande\{width:180px;height:180px;margin:0 auto 14px;font-size:54px;flex:none\}/,
  ".av.grande deve permanecer 180x180"
);

// 2) JS: perfilAgenda deve renderizar avatar circular inclusive sem wa_jid/foto
assert.match(
  html,
  /function perfilAgenda\(c\)\{\s*if\(!c\) return;\s*const foto = avHtml\(c\.wa_jid \|\| "", c\.nome, false\);/,
  "perfilAgenda deve chamar avHtml(c.wa_jid || \"\", c.nome, false)"
);

// 3) Simulação comportamental de avHtml com dados fictícios (com foto, sem foto, sem wa_jid)
const fotos = new Map([
  ["5511999990001@s.whatsapp.net", "/api/avatar?jid=5511999990001@s.whatsapp.net"],
]);
const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
const iniciais = (n) =>
  String(n || "")
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0] || "")
    .join("")
    .toUpperCase() || "?";
const avHtml = new Function('fotos','esc','iniciais',
  html.match(/const ehFoto = [^\n]+/)[0] + '\n' +
  html.match(/function avHtml[^\n]+\n[^\n]+/)[0] + '\nreturn avHtml;'
)(fotos,esc,iniciais);

const comFoto = avHtml("5511999990001@s.whatsapp.net", "Ana Teste", false);
assert.match(comFoto, /^<div class="av" data-av="5511999990001@s\.whatsapp\.net"><img src="\/api\/avatar\?jid=5511999990001@s\.whatsapp\.net" alt=""><\/div>$/);

const semFoto = avHtml("5511999990002@s.whatsapp.net", "Bruno Fictício", false);
assert.equal(semFoto, '<div class="av" data-av="5511999990002@s.whatsapp.net">BF</div>');

const semJid = avHtml("", "Carla Sem WhatsApp", false);
assert.equal(semJid, '<div class="av" data-av="">CS</div>');

console.log("test_foto_modal_contatos: OK (3/3)");
