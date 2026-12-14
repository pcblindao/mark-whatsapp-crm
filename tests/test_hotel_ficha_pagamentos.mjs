import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const root = path.resolve(import.meta.dirname, "..");
const tpl = fs.readFileSync(path.join(root, "painel", "hotel.tpl"), "utf8");

// Extrai o trecho de renderFicha de painel/hotel.tpl
const mFicha = tpl.match(/function renderFicha\(d\) \{[\s\S]*?\n  \}/);
assert.ok(mFicha, "renderFicha não encontrada em painel/hotel.tpl");
const fnCode = mFicha[0];

function makeEl(tag, props = {}) {
  const el = {
    tagName: tag.toUpperCase(),
    children: [],
    attrs: {},
    listeners: {},
    className: props.class || "",
    textContent: props.texto || "",
    innerHTML: "",
    append(...nodes) {
      for (const n of nodes.flat(Infinity)) {
        if (n == null || n === false) continue;
        this.children.push(typeof n === "string" ? { textContent: n, children: [] } : n);
      }
    },
    addEventListener(ev, fn) {
      this.listeners[ev] = fn;
    },
    setAttribute(k, v) {
      this.attrs[k] = String(v);
    },
  };
  return el;
}

function textOf(el) {
  if (!el) return "";
  return [el.textContent || "", ...(el.children || []).map(textOf)].join(" ").replace(/\s+/g, " ").trim();
}

const fichaCorpo = makeEl("div");
const ctx = {
  S: { perm: { editar: true, gerir: true }, config: { sinal_pct: 50 } },
  OCUPA_PAG: ["pre_reserva", "confirmada", "hospedado"],
  FORMAS: [["pix", "Pix"], ["dinheiro", "Dinheiro"]],
  DOCUMENTOS: [["cpf", "CPF"]],
  TIPO_PEDIDO: {},
  STATUS_PEDIDO: {},
  ST: { hospedado: "Hospedado" },
  quartoNome: () => "Suíte 01",
  periodoReserva: () => "10/12 a 12/12",
  valorChip: (r, v) => makeEl("span", { texto: String(v) }),
  montarForm: () => makeEl("form"),
  bloco: () => {},
  itemLista: (...xs) => makeEl("div", { texto: xs.map(String).join(" ") }),
  $: (id) => (id === "ficha-corpo" ? fichaCorpo : makeEl("div")),
  h: (tag, props = {}, ...kids) => {
    const el = makeEl(tag, props);
    el.append(...kids);
    return el;
  },
  fill: (el, ...kids) => {
    el.children = [];
    el.textContent = "";
    el.append(...kids);
  },
  ficha: (titulo, ...xs) => {
    const el = makeEl("section");
    el.append(makeEl("h3", { texto: titulo }), ...xs);
    return el;
  },
  difDias: () => 2,
  lista: (v) => (Array.isArray(v) ? v : []),
  moeda: (cent) => "R$ " + (Number(cent || 0) / 100).toFixed(2).replace(".", ","),
  reaisCampo: c => (c / 100).toFixed(2),
  reais: (cent) => "R$ " + (Number(cent || 0) / 100).toFixed(2).replace(".", ","),
  quando: (s) => s || "",
  dataBR: (s) => s || "",
  horaBR: (s) => s || "",
  rotStatus: (s) => s,
  badgeStatus: (s) => makeEl("span", { texto: s }),
  esc: (s) => String(s || ""),
  api: async () => ({}),
  toast: () => {},
  confirmar: async () => true,
  abrirFicha: async () => {},
  carregarReservas: async () => {},
  carregarPainel: async () => {},
  renderizar: () => {},
};
vm.createContext(ctx);
vm.runInContext(fnCode, ctx);

const reservaFicticia = {
  id: 101,
  codigo: "RES-101",
  quarto: "Suíte 01",
  status: "hospedado",
  entrada: "2026-12-10",
  saida: "2026-12-12",
  adultos: 2,
  criancas: [],
  pets: 0,
  total_cent: 50000,
  sinal_cent: 25000,
  pagamentos: [{ id: 1, valor_cent: 50000, forma: "pix", em: "2026-12-10T10:00:00", autor: "Recepção", estornado_em: null }],
  hospedes: [{ id: 1, nome: "Hóspede Fictício", documento: "000.000.000-00" }],
  pedidos: [{ id: 1, descricao: "Água", valor_cent: 0, status: "entregue" }],
  historico: [{ evento: "Check-in realizado", autor: "Recepção", em: "2026-12-10T14:00:00" }],
};

// Testa retorno direto de _ficha(dados)
ctx.renderFicha(reservaFicticia);
const txtDireto = textOf(fichaCorpo);
assert.ok(txtDireto.includes("R$ 500,00"), "Deve mostrar Já pago R$ 500,00");
assert.ok(txtDireto.includes("R$ 0,00"), "Deve mostrar Falta pagar R$ 0,00");
assert.ok(txtDireto.includes("Hóspede Fictício"), "Deve listar hóspede");
assert.ok(txtDireto.includes("Check-in realizado"), "Deve listar histórico");

// Testa retorno aninhado { reserva: ... }
ctx.renderFicha({ reserva: reservaFicticia });
const txtAninhado = textOf(fichaCorpo);
assert.ok(txtAninhado.includes("R$ 500,00"), "Com {reserva} também deve mostrar Já pago R$ 500,00");
assert.ok(txtAninhado.includes("Hóspede Fictício"), "Com {reserva} também deve listar hóspede");

assert.ok(txtAninhado.includes("Água"));
assert.ok(txtAninhado.includes("Já pago R$ 500,00 Falta pagar R$ 0,00"));
ctx.renderFicha({reserva:{...reservaFicticia, pagamentos:[{...reservaFicticia.pagamentos[0], estornado_em:"2026-12-11"}, {...reservaFicticia.pagamentos[0], valor_cent:15000}]}});
assert.ok(textOf(fichaCorpo).includes("Já pago R$ 150,00 Falta pagar R$ 350,00"));
console.log("OK ficha direta, aninhada, parcial e estorno");
