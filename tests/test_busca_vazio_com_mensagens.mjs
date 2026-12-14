import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const root = path.resolve(import.meta.dirname, "..");
const html = fs.readFileSync(path.join(root, "painel", "index.html"), "utf8");

const mVazio = html.match(/function vazioLista\(\)\{[\s\S]*?\n\}/);
const mBuscar = html.match(/async function buscarTudo\(\)\{[\s\S]*?\n\}/);
assert.ok(mVazio && mBuscar, "vazioLista ou buscarTudo não encontrada em painel/index.html");

let resMsgsEl = {
  hidden: true,
  innerHTML: "",
  querySelector(sel) {
    return sel === ".res" && this.innerHTML.includes('class="res"') ? {} : null;
  },
};
let aviso;
const buscaEl = { value: "termo-ficticio" };

let mockApiRes = [];
const ctx = {
  st: { filtro: "todas", busca: "termo-ficticio", chats: [] },
  sequenciaBusca: 0,
  $: (sel) => {
    if (sel === "#res-msgs") return resMsgsEl;
    if (sel === "#busca") return buscaEl;
    if (sel === "#lista") return {dataset:{vazio:"anterior"}};
    if (sel === "#res-msgs:not([hidden]) .res") return !resMsgsEl.hidden && resMsgsEl.querySelector(".res");
    return null;
  },
  renderLista: () => { aviso = ctx.vazioLista(); },
  get: async () => mockApiRes,
  esc: (s) => String(s || ""),
  luc: () => "",
  lucCheio: () => "",
  normTxt: (s) => String(s || "").toLowerCase(),
  horaLista: () => "10:00",
};
vm.createContext(ctx);
vm.runInContext(mVazio[0] + "\n" + mBuscar[0], ctx);

// 1. Antes da resposta da API (carregando): vazioLista mostra aviso
assert.ok(ctx.vazioLista().includes("Nenhum nome, número ou prévia"), "Antes da resposta deve mostrar aviso");

// 2. Resposta chega com resultados de mensagens: oculta o aviso
mockApiRes = [{ id: "m1", jid: "5511999990001@s.whatsapp.net", nome: "Contato", hora: 1000, texto: "termo-ficticio aqui", quem: "" }];
await ctx.buscarTudo();
assert.equal(resMsgsEl.hidden, false);
assert.match(aviso, /hidden/, "Deve remover #chats .vazio quando há resultados de mensagens");

// 3. Troca de filtro com resultados de mensagens visíveis: vazioLista retorna vazio
ctx.st.filtro = "grupo";
assert.match(ctx.vazioLista(), /hidden/, "Com resultados em #res-msgs não deve exibir aviso vazio");

// 4. Sem nenhum resultado: aviso continua
mockApiRes = [];
await ctx.buscarTudo();
ctx.st.filtro = "todas";
assert.ok(ctx.vazioLista().includes("Nenhum nome, número ou prévia"), "Sem resultados o aviso deve continuar");

console.log(JSON.stringify({ ok: true, casos: 4 }));
