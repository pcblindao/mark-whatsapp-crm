// [comece] reproduz o estado "Tentar novamente" sem erro acima de "Enviar e-mail de confirmação".
// Roda o assets/cadastro.js real num DOM falso com dados fictícios. Sem rede real.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const caminho = process.argv[2] || "site/assets/cadastro.js";
const codigo = fs.readFileSync(caminho, "utf8");

function fakeEl(id) {
  const el = {
    id, tagName: "DIV", children: [], dataset: {}, style: {}, attrs: {}, _listeners: {},
    hidden: false, value: "", textContent: "", innerHTML: "", disabled: false, checked: false,
    tabIndex: 0, isConnected: true, type: "", name: "", validity: {},
    classList: { _s: new Set(), add(...c) { c.forEach(x => this._s.add(x)); }, remove(...c) { c.forEach(x => this._s.delete(x)); }, toggle(c, f) { f ? this._s.add(c) : this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    addEventListener(t, f) { (this._listeners[t] = this._listeners[t] || []).push(f); },
    removeEventListener() {}, dispatchEvent(t) { return true; },
    appendChild(c) { this.children.push(c); return c; }, append(...cs) { cs.forEach(c => this.appendChild(c)); },
    replaceChildren(...cs) { this.children = cs.filter(Boolean); this.textContent = ""; },
    remove() { this.isConnected = false; },
    insertAdjacentHTML() {}, insertBefore(c) { return this.appendChild(c); },
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] ?? null; }, removeAttribute(k) { delete this.attrs[k]; },
    querySelector() { return null; }, querySelectorAll() { return []; }, closest() { return null; }, matches() { return false; }, contains() { return false; },
    focus() { this._focado = true; }, blur() {}, select() {}, click() { (this._listeners["click"] || []).slice().forEach(f => f({ preventDefault() {}, stopPropagation() {} })); }, scrollIntoView() {}, scrollTo() {},
    add(o) { this.children.push(o); return o; },
    setSelectionRange() {},
    getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
    get root() { return this; },
    get form() { return ids.get("cadastro"); },
    elements: { whatsapp_pais: null, whatsapp: null, senha: null, confirmar_senha: null, aceite: null },
  };
  if (id) el.setAttribute("id", id);
  return el;
}
const ids = new Map();
const el = id => { if (!ids.has(id)) ids.set(id, fakeEl(id)); return ids.get(id); };
// elementos que o script le por id
el("requisitos-senha").children = [fakeEl("r1"), fakeEl("r2"), fakeEl("r3"), fakeEl("r4")];
for (const r of el("requisitos-senha").children) r.dataset = {};
["cadastro", "confirmar", "voltar", "reenviar", "trocar-email", "corrigir-email", "novo-email",
 "tempo-reenvio", "aviso-confirmacao", "consultar", "tentar-config", "mensagem-cadastro",
 "mensagem-confirmar", "mensagem-progresso", "etapa-preparo", "entrada-progresso", "dados",
 "confirmacao", "link", "progresso", "sucesso", "regra-teste", "comece", "titulo-dados",
 "titulo-confirmacao", "titulo-link", "titulo-progresso", "titulo-sucesso", "acessar", "fim-teste",
 "voltar-link", "tentar-link", "destino-confirmacao", "mensagem-link", "codigo", "codigo-novo",
 "erro-empresa", "erro-email", "erro-whatsapp", "erro-senha", "erro-confirmar_senha", "erro-aceite",
 "paises-whatsapp", "forca-senha", "requisitos-senha", "suporte-faixa", "consultar-status"].forEach(id => el(id));
const form = el("cadastro");
form.elements = {
  whatsapp_pais: el("whatsapp_pais"), whatsapp: el("whatsapp"), senha: el("senha"),
  confirmar_senha: el("confirmar_senha"), aceite: el("aceite"),
  email: el("email"), empresa: el("empresa"), nome: el("nome"),
  segmento: el("segmento"), cargo: el("cargo"), segmento_outro: el("segmento_outro"),
};
form.querySelector = sel => sel.includes("submit") ? el("enviar-cadastro") : null;
form.elements[Symbol.iterator] = function* () { yield form.elements.whatsapp_pais; yield form.elements.whatsapp; yield form.elements.senha; yield form.elements.confirmar_senha; yield form.elements.aceite; };
const enviarBotao = fakeEl("enviar-cadastro");
enviarBotao.type = "submit"; enviarBotao.disabled = true;
ids.set("enviar-cadastro", enviarBotao);
el("confirmar").querySelector = () => fakeEl("enviar-codigo");

const storage = new Map();
const windowStub = {
  document: {
    documentElement: fakeEl("html"), body: fakeEl("body"), title: "",
    readyState: "complete", visibilityState: "visible", activeElement: fakeEl("div"),
    getElementById: id => el(id),
    querySelector: () => null, querySelectorAll: () => [],
    createElement: t => fakeEl(t), createTextNode: t => ({ textContent: t }),
    addEventListener() {}, removeEventListener() {},
    execCommand() { return true; }, hasFocus: () => true,
  },
  navigator: { userAgent: "Mozilla/5.0 teste", onLine: true },
  location: { href: "https://crm.markcloud.com.br/#comece", pathname: "/", search: "", hash: "#comece", origin: "https://crm.markcloud.com.br", protocol: "https:", host: "crm.markcloud.com.br", replace() {}, reload() {} },
  history: { replaceState() {}, pushState() {} },
  sessionStorage: { getItem: k => storage.get("s:" + k) ?? null, setItem: (k, v) => storage.set("s:" + k, String(v)), removeItem: k => storage.delete("s:" + k) },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  innerWidth: 1400, innerHeight: 900,
  addEventListener() {}, removeEventListener() {},
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {} }),
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  requestAnimationFrame: cb => setTimeout(cb, 0), cancelAnimationFrame: clearTimeout,
  setTimeout, clearTimeout, setInterval, clearInterval,
  btoa: s => Buffer.from(s).toString("base64"), atob: s => Buffer.from(s, "base64").toString(),
  Intl, URL, URLSearchParams, AbortSignal: globalThis.AbortSignal, FormData: class {
    constructor(formEl) { this.d = {}; }
    append(k, v) { this.d[k] = v; }
    * entries() { yield* Object.entries(this.d); }
  },
  fetch: () => Promise.reject(new Error("sem rede no teste")),
  console, alert() {}, confirm() { return false; },
  crypto: globalThis.crypto, performance: globalThis.performance,
  ResizeObserver: class { observe() {} disconnect() {} },
  MutationObserver: class { observe() {} disconnect() {} },
  Option: class { constructor(text, value) { this.text = text; this.value = value; } },
  Event: class { constructor(t) { this.type = t; } preventDefault() {} stopPropagation() {} },
};
windowStub.window = windowStub; windowStub.globalThis = windowStub; windowStub.self = windowStub;
const ctx = vm.createContext(windowStub);
vm.runInContext(codigo, ctx, { filename: "cadastro.js" });
windowStub.fetch = windowStub.fetch; // retomar() ja rodou com fetch falhando
await new Promise(r => setTimeout(r, 100));

const g = id => el(id);
const resultado = [];
function teste(nome, fn) { try { const r = fn(); if (r === false) resultado.push(["FALHOU", nome]); else resultado.push(["ok", nome]); } catch (e) { resultado.push(["FALHOU", nome + " -> " + e.message]); } }
async function testeA(nome, fn) { try { await fn(); resultado.push(["ok", nome]); } catch (e) { resultado.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 2).join(" | ")]); } }

await testeA("falha real do servidor: mostra erro E Tentar novamente", async () => {
  if (g("tentar-config").hidden !== false) throw new Error("botao nao apareceu na falha real");
  if (!g("mensagem-cadastro").textContent) throw new Error("sem mensagem de erro na falha real");
});

teste("digitar preserva o erro de conexao e a nova tentativa", () => {
  g("mensagem-cadastro").textContent = "Não foi possível conectar ao cadastro. Tente novamente em instantes.";
  g("tentar-config").hidden = false;
  for (const f of form._listeners["input"] || []) f({ target: { name: "empresa" } });
  if (g("mensagem-cadastro").textContent && !g("tentar-config").hidden) return true;
  throw new Error("botao ficou visivel sem erro");
});

await testeA("clique em Tentar novamente na falha real retoma o cadastro (acao preservada)", async () => {
  // servidor volta: config responde com dados ficticios completos
  const config = { paises_whatsapp: { BR: { codigo: "55", tamanhos: [10, 11], mascaras: { 10: "(##) ####-####", 11: "(##) #####-####" } } }, prazo_exclusao_dias: 7, termos_versao: "1", privacidade_versao: "1" };
  windowStub.fetch = url => {
    const body = String(url).includes("/api/cadastro/config") ? config : { ok: true };
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
  };
  g("tentar-config").hidden = false;          // como ficou apos a falha real
  g("tentar-config").click();                 // retomar()
  await new Promise(r => setTimeout(r, 60));
  if (g("tentar-config").hidden !== true) throw new Error("retry nao escondeu o aviso");
  if (enviarBotao.disabled) throw new Error("formulario nao reabriu para o cadastro");
  if (!g("mensagem-cadastro").textContent === false && g("mensagem-cadastro").textContent) throw new Error("mensagem antiga ficou na tela");
});

await testeA("falha de rede com formulario ja aberto: aviso nao reaparece e cadastro segue utilizavel", async () => {
  windowStub.fetch = () => Promise.reject(new Error("sem rede no teste"));
  g("tentar-config").click();
  await new Promise(r => setTimeout(r, 60));
  if (g("tentar-config").hidden !== true) throw new Error("aviso reapareceu com formulario ja aberto");
  if (enviarBotao.disabled) throw new Error("cadastro ficou inutilizavel apos falha de rede");
});

await testeA("abertura normal (servidor ok) nunca mostra Tentar novamente", async () => {
  const config = { paises_whatsapp: { BR: { codigo: "55", tamanhos: [10, 11], mascaras: { 10: "(##) ####-####", 11: "(##) #####-####" } } }, prazo_exclusao_dias: 7, termos_versao: "1", privacidade_versao: "1" };
  windowStub.fetch = url => {
    const body = String(url).includes("/api/cadastro/config") ? config : { ok: true };
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
  };
  // sessao limpa: nova visita
  storage.clear();
  g("tentar-config").hidden = false;
  g("mensagem-cadastro").textContent = "";
  g("tentar-config").click();
  await new Promise(r => setTimeout(r, 60));
  if (g("tentar-config").hidden !== true) throw new Error("botao apareceu sem falha alguma");
});

teste("segmento e cargo vazio mostram o erro ao lado do campo", () => {
  form.elements.empresa.value = "Oficina Fictícia";
  form.elements.nome.value = "Pessoa Fictícia";
  for (const campo of ["segmento", "cargo"]) form.elements[campo].validity.valueMissing = true;
  assert.equal(vm.runInContext("validar()", ctx), false);
  assert.equal(g("segmento")._focado, true);
  assert.equal(g("segmento").getAttribute("aria-invalid"), "true");
  assert.equal(g("cargo").getAttribute("aria-invalid"), "true");
  assert.match(g("erro-segmento").textContent, /Selecione o segmento/);
  assert.match(g("erro-cargo").textContent, /Selecione seu cargo/);
});

teste("Outro revela um campo opcional e desativa o envio ao trocar de segmento", () => {
  const segmento = form.elements.segmento;
  const outro = form.elements.segmento_outro;
  segmento.value = "Outro";
  for (const fn of segmento._listeners.change) fn();
  assert.equal(g("campo-segmento-outro").hidden, false);
  assert.equal(outro.disabled, false);
  assert.equal(outro.value, "");
  outro.value = "Oficina de cerâmica";
  segmento.value = "Varejo e loja";
  for (const fn of segmento._listeners.change) fn();
  assert.equal(g("campo-segmento-outro").hidden, true);
  assert.equal(outro.disabled, true);
  assert.equal(outro.value, "Oficina de cerâmica");
});

const falhas = resultado.filter(r => r[0] !== "ok");
for (const [st, nome] of resultado) console.log(st === "ok" ? "  ok " + nome : "FALHOU " + nome);
console.log(falhas.length ? "FALHOU " + falhas.length + "/" + resultado.length : "OK " + resultado.length + "/" + resultado.length + " testes");
process.exit(falhas.length ? 1 : 0);
