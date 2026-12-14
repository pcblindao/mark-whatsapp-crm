// Teste de regressão [automacoes-fix2] (revisão c5c6c00) — roda o script real do painel num DOM falso.
// Cenários: Esc cedo, lista lenta, lista com erro, resposta atrasada descartada na reabertura e troca de módulo com editor alterado.
import fs from "node:fs";

const caminho = process.argv[2] || "painel/index.html";
const html = fs.readFileSync(caminho, "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);

// ---------- DOM falso (mesmo ambiente do test_grupos_fim.mjs) ----------
function fakeEl(tag) {
  const el = {
    tagName: (tag || "div").toUpperCase(), children: [], dataset: {}, style: { setProperty() {}, removeProperty() {}, getPropertyValue: () => "" }, attrs: {},
    _self: null,
    hidden: false, value: "", textContent: "", isConnected: true, offsetTop: 0, offsetWidth: 0,
    scrollHeight: 2000, scrollTop: 0, clientHeight: 800, firstElementChild: null, lastElementChild: null,
    parentElement: null, parentNode: null, nextElementSibling: null,
    classList: { _s: new Set(), add(...c) { c.forEach(x => this._s.add(x)); }, remove(...c) { c.forEach(x => this._s.delete(x)); }, toggle(c, f) { f === undefined ? (this._s.has(c) ? this._s.delete(c) : this._s.add(c)) : (f ? this._s.add(c) : this._s.delete(c)); }, contains(c) { return this._s.has(c); } },
    addEventListener(t, f) { (this._h = this._h || {})[t] = this._h[t] || []; this._h[t].push(f); },
    removeEventListener() {}, dispatchEvent() { return true; },
    appendChild(c) { if (typeof c === "string") return c; this.children.push(c); if (c && typeof c === "object") c.parentElement = this; if (!this.firstElementChild) this.firstElementChild = c; this.lastElementChild = c; return c; },
    insertBefore(c, ref) { const i = ref ? this.children.indexOf(ref) : -1; if (i >= 0) this.children.splice(i, 0, c); else this.appendChild(c); return c; },
    insertAdjacentHTML() {}, remove() { this.isConnected = false; },
    replaceWith(n) { if (this.parentElement) { const i = this.parentElement.children.indexOf(this); if (i >= 0) this.parentElement.children[i] = n; } },
    replaceChildren() { this.children = []; this.firstElementChild = this.lastElementChild = null; },
    append(...cs) { cs.forEach(c => this.appendChild(c)); }, before() {}, after() {}, prepend(...cs) { cs.forEach(c => this.appendChild(c)); },
    _q: {}, querySelector(s) { const k = s; if (!this._q[k]) { const c = fakeEl("div"); c.parentElement = this; this._q[k] = c; } return this._q[k]; }, querySelectorAll() { return []; },
    closest() { return fakeEl("div"); }, matches() { return false; }, contains() { return false; },
    focus() {}, blur() {}, select() {}, scrollIntoView() {}, scrollTo() {}, scrollBy() {},
    click() { if (typeof this.onclick === "function") return this.onclick({ preventDefault() {}, stopPropagation() {} }); },
    getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
    getClientRects() { return []; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] ?? null; },
    removeAttribute() {}, observe() {}, unobserve() {}, getContext() { return null; },
  };
  Object.defineProperty(el, "innerHTML", { get() { return el._html || ""; }, set(v) { el._html = String(v); if (v && !el.children.length) { const f = fakeEl("div"); f.parentElement = el; el.children.push(f); el.firstElementChild = f; el.lastElementChild = f; } } });
  Object.defineProperty(el, "outerHTML", { get() { return ""; }, set() {} });
  el._self = el; el.parentNode = el;
  return el;
}
const registry = new Map();
function selEl(sel) { if (!registry.has(sel)) registry.set(sel, fakeEl("div")); return registry.get(sel); }

const documentStub = {
  documentElement: fakeEl("html"), body: fakeEl("body"), head: fakeEl("head"), title: "",
  readyState: "complete", visibilityState: "visible", activeElement: fakeEl("div"),
  getElementById: id => selEl("#" + id),
  querySelector: s => selEl(s), querySelectorAll: () => [],
  createElement: t => { const f = fakeEl(t); if (t === "template") f.content = f; return f; }, createTextNode: t => ({ textContent: t }),
  createDocumentFragment: () => { const f = fakeEl("#fragment"); f.content = f; return f; },
  addEventListener() {}, removeEventListener() {},
  execCommand() { return true; }, hasFocus: () => true,
};
const storage = new Map();
const windowStub = {
  document: documentStub, navigator: { userAgent: "Mozilla/5.0 test", onLine: true, clipboard: {} },
  scrollX: 0, scrollY: 0, pageXOffset: 0, pageYOffset: 0,
  location: { href: "http://localhost/painel/", pathname: "/painel/", search: "", hash: "", origin: "http://localhost", protocol: "http:", host: "localhost", reload() {} },
  history: { replaceState() {}, pushState() {} },
  localStorage: { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k), clear: () => storage.clear() },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  innerWidth: 1400, innerHeight: 900, devicePixelRatio: 1,
  addEventListener() {}, removeEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {}, removeListener() {}, addListener() {} }),
  getComputedStyle: () => ({ getPropertyValue: () => "", fontSize: "16px" }),
  requestAnimationFrame: cb => setTimeout(cb, 0), cancelAnimationFrame: clearTimeout,
  setTimeout, clearTimeout, setInterval, clearInterval, btoa: s => Buffer.from(s).toString("base64"), atob: s => Buffer.from(s, "base64").toString(),
  fetch: () => Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve({}), text: () => Promise.resolve("{}"), blob: () => Promise.resolve(new Blob()) }),
  ResizeObserver: class { observe() {} unobserve() {} disconnect() {} },
  IntersectionObserver: class { constructor(cb) { this.cb = cb; } observe() {} unobserve() {} disconnect() {} },
  MutationObserver: class { observe() {} disconnect() {} },
  Notification: { permission: "denied", requestPermission: () => Promise.resolve("denied") },
  Audio: class { play() { return Promise.resolve(); } pause() {} },
  URL: class extends globalThis.URL { static createObjectURL() { return "blob:x"; } static revokeObjectURL() {} },
  crypto: globalThis.crypto, console, alert() {}, confirm() { return false; }, open: () => null, focus() {}, close() {},
  scrollTo() {}, print() {}, getSelection: () => ({ removeAllRanges() {}, addRange() {} }),
  performance: globalThis.performance, StructuredClone: globalThis.StructuredClone, AbortSignal: globalThis.AbortSignal,
  Blob: globalThis.Blob, URLSearchParams: globalThis.URLSearchParams, AbortController: globalThis.AbortController,
  Event: class { constructor(t) { this.type = t; } preventDefault() {} stopPropagation() {} stopImmediatePropagation() {} },
  CustomEvent: class { constructor(t) { this.type = t; } }, FormData: class { append() {} },
  Image: class { set src(v) { if (this.onload) setTimeout(this.onload, 0); } }, Worker: class { postMessage() {} addEventListener() {} },
  FileReader: class { readAsDataURL() { if (this.onloadend) setTimeout(this.onloadend, 0); } },
  screen: { width: 1920, height: 1080 }, CSS: { escape: globalThis.CSS && globalThis.CSS.escape ? globalThis.CSS.escape : s => s, supports: () => true },
  Headers: class {
    constructor(init) { this._m = new Map(); if (init) { if (typeof init.forEach === "function") init.forEach((v, k) => this._m.set(String(k).toLowerCase(), String(v))); else if (typeof init === "object") Object.entries(init).forEach(([k, v]) => this._m.set(k.toLowerCase(), String(v))); } }
    get(k) { return this._m.get(String(k).toLowerCase()) ?? null; } has(k) { return this._m.has(String(k).toLowerCase()); }
    set(k, v) { this._m.set(String(k).toLowerCase(), String(v)); } forEach(cb, t) { this._m.forEach((v, k) => cb.call(t, v, k, this)); }
  },
  Request: class { constructor(u, o) { this.url = String(u); this.method = (o && o.method) || "GET"; } },
  Response: class { constructor(body, o) { this.ok = ((o && o.status) || 200) < 400; this.status = (o && o.status) || 200; } },
  XMLHttpRequest: class { open() {} send() {} addEventListener() {} setRequestHeader() {} },
  WebSocket: class { close() {} send() {} addEventListener() {} },
  Element: fakeEl("div").constructor, HTMLElement: fakeEl("div").constructor, Node: fakeEl("div").constructor,
  MediaRecorder: class { start() {} stop() {} addEventListener() {} }, navigator2: null,
  speechSynthesis: { speak() {}, cancel() {} }, AudioContext: class { createGain() { return { connect() {}, gain: {} }; } createOscillator() { return { connect() {}, start() {}, stop() {} }; } },
};
windowStub.window = windowStub; windowStub.globalThis = windowStub; windowStub.self = windowStub;
{ const sample = fakeEl("div");
  for (const k of ["replaceChildren", "append", "appendChild", "insertBefore", "before", "after", "prepend", "remove", "replaceWith", "querySelector", "querySelectorAll", "closest", "matches", "addEventListener", "removeEventListener", "getBoundingClientRect", "getClientRects"]) {
    if (typeof sample[k] === "function") windowStub.Element.prototype[k] = sample[k]; } }

let redeLista = { modo: "ok", atraso: 0 };   // mutável: o wrapper interno captura esta função na carga
windowStub.fetch = url => {
  if(String(url).includes("/api/modulos")) return Promise.resolve({ok:true,status:200,headers:{get:()=>null},json:async()=>({success:true,modulos:{automacoes:true},gerir:true})});
  if(String(url).includes("/api/pendentes")||String(url).includes("/api/chats")) return Promise.resolve({ok:true,json:async()=>[],text:async()=>"[]"});
  if(String(url)==="/api/contas") return Promise.resolve({ok:true,status:200,json:async()=>({contas:{principal:{}},conta_atual:"principal"})});
  const u = String(url);
  const responder = body => ({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
  const dadosAuto = { fluxos: [{ id: "f1", nome: "Fluxo Fictício", ativo: false, gatilhos: [], nos: [], pastas: [] }], pastas: [], migrado: {}, rascunhos_fila: 0 };
  let body;
  if (u.includes("/api/automacoes") && !u.includes("avisos")) body = dadosAuto;
  else if (u.includes("/api/config-painel")) body = { local: false, enderecos: [], aparelhos: 0 };
  else if(u.includes("/api/campanhas")) body = { campanhas:[], resumo:{}, grupos:[], hoje:[] };
  else if(u.includes("/api/cadencias")) body = { cadencias:[], resumo:{}, avisos:[] };
  else if (u.includes("/api/agendadas") || u.includes("/api/buscar")) body = [];
  else body = {};
  if (u.includes("/api/automacoes") && !u.includes("avisos")) {
    if (redeLista.modo === "erro") return Promise.reject(new Error("lista falhou"));
    if (redeLista.atraso) return new Promise(res => setTimeout(() => res(responder(body)), redeLista.atraso));
  }
  return Promise.resolve(responder(body));
};

// ---------- carrega o script principal ----------
const vm = (await import("node:vm")).default;
const ctx = vm.createContext(windowStub);
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });
for (let i = 0; i < scripts.length; i++) { try { vm.runInContext(scripts[i], ctx, { filename: "bloco-" + i + ".js" }); } catch (e) { console.log("AVISO carga bloco", i, ":", e.stack.split("\n").slice(0, 3).join(" | ")); } }



const resultados = [];
async function testeA(nome, fn) { try { await fn(); resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 3).join(" | ")]); } }
const espera = ms => new Promise(r => setTimeout(r, ms));

// ---------- testes ----------
const dlg2 = selEl("#dlg2"), corpo = selEl("#dlg2-corpo");
corpo.querySelector = s => s === ".fx-cfg" ? (corpo.children.find(c => String(c.className || "").includes("fx-cfg")) || null) : fakeEl("div");
const docQuery0 = documentStub.querySelector;
documentStub.querySelector = s => s === "#dlg2-corpo .fx-cfg" ? (corpo.children.find(c => String(c.className || "").includes("fx-cfg")) || null)
  : s === "#dlg2-corpo .ia-host .ia-cards" ? null
  : docQuery0(s);
dlg2.getBoundingClientRect = () => ({ left: 10, right: 910, top: 20, bottom: 620, width: 900, height: 600 });

function clicarAbaAutomacoes() {
  const bt = selEl("#aba-automacoes");
  const hs = (bt._h && bt._h.click) || []; if (!hs.length) throw new Error("listener do botão Automações não registrado");
  for (const h of hs) { try { h({ preventDefault() {}, stopPropagation() {} }); } catch (e) {} }
}
function limparCorpo() { corpo.children = []; corpo._html = ""; corpo.firstElementChild = corpo.lastElementChild = null; }

await testeA("[auto-fix2] modo direto ativo no clique; Esc cedo limpa e a resposta atrasada não religa; próxima Configurações normal", async () => {
  vm.runInContext("window.__ssp0 = selecionarSecaoPainel; window.__sspArgs = []; selecionarSecaoPainel = function(){ window.__sspArgs.push(String(arguments[0])); return window.__ssp0.apply(this, arguments); };", ctx);
  redeLista = { modo: "ok", atraso: 400 };
  limparCorpo(); dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  clicarAbaAutomacoes();
  if (!dlg2.classList.contains("fx-direto")) throw new Error("modo direto só ficou ativo depois da espera");
  windowStub.fecharDlg2();   // Esc cedo (o handler de Esc chama fecharDlg2)
  if (dlg2.classList.contains("on")) throw new Error("Esc cedo não fechou");
  if (dlg2.classList.contains("fx-direto")) throw new Error("Esc cedo deixou o modo direto ligado");
  const ssp = vm.runInContext("window.__sspArgs.slice()", ctx);
  if (ssp[ssp.length - 1] !== "aba-conversas") throw new Error("Esc cedo não voltou o destaque: " + JSON.stringify(ssp));
  await new Promise(r => setTimeout(r, 800));   // a resposta atrasada chega depois do fechamento
  if (dlg2.classList.contains("fx-direto")) throw new Error("resposta atrasada religou o modo direto");
  if (corpo.children.some(c => String(c.className || "").includes("fx-cfg"))) throw new Error("resposta atrasada montou a tela com o diálogo fechado");
  vm.runInContext("selecionarSecaoPainel = window.__ssp0; delete window.__ssp0; delete window.__sspArgs;", ctx);
  delete documentStub.body.dataset.fxDir;
  redeLista = { modo: "ok", atraso: 0 };
  limparCorpo(); dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  const btCfg = selEl("#bt-cfg");
  await btCfg.onclick({ preventDefault() {}, stopPropagation() {} });
  await new Promise(r => setTimeout(r, 400));
  if (dlg2.classList.contains("fx-direto")) throw new Error("Configurações herdou o modo direto");
  limparCorpo();
});

await testeA("[auto-fix2] lista lenta: coluna de Configurações não aparece antes da lista", async () => {
  redeLista = { modo: "ok", atraso: 400 };
  limparCorpo(); dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  clicarAbaAutomacoes();
  await new Promise(r => setTimeout(r, 120));
  if (!dlg2.classList.contains("fx-direto")) throw new Error("coluna de Configurações apareceu durante a espera");
  await new Promise(r => setTimeout(r, 600));
  const el = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  if (!el || !String((el.querySelector(".fx-corpo") || {})._html || "").includes("fx-ws")) throw new Error("lista não montou após o atraso");
  limparCorpo();
});

await testeA("[auto-fix2] lista com erro: aviso com Tentar de novo e Voltar, sem coluna", async () => {
  redeLista = { modo: "erro", atraso: 0 };
  limparCorpo(); dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  clicarAbaAutomacoes();
  await new Promise(r => setTimeout(r, 300));
  if (!dlg2.classList.contains("fx-direto")) throw new Error("erro mostrou o menu de configura??es");
  const av = corpo.children.find(c => String(c.className || "").includes("fx-erro-abrir"));
  if (!av) throw new Error("sem aviso de erro");
  const deNovo = av.querySelector('[data-fx-erro="de-novo"]'), voltar = av.querySelector('[data-fx-erro="voltar"]');
  if (typeof (deNovo && deNovo.onclick) !== "function" || typeof (voltar && voltar.onclick) !== "function") throw new Error("aviso sem Tentar de novo / Voltar");
  voltar.onclick();
  await new Promise(r => setTimeout(r, 30));
  if (dlg2.classList.contains("on")) throw new Error("Voltar do erro não fechou");
  limparCorpo();
});

await testeA("[auto-fix2] reabertura descarta a resposta atrasada da abertura anterior", async () => {
  redeLista = { modo: "ok", atraso: 600 };
  limparCorpo(); dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  clicarAbaAutomacoes();
  await new Promise(r => setTimeout(r, 60));
  delete documentStub.body.dataset.fxDir;
  const btCfg = selEl("#bt-cfg");
  const p = btCfg.onclick({ preventDefault() {}, stopPropagation() {} });   // reabertura sem direto (usuário abriu Configurações)
  await p;
  await new Promise(r => setTimeout(r, 800));
  if (dlg2.classList.contains("fx-direto")) throw new Error("resposta atrasada da abertura anterior religou o modo direto na reabertura");
  limparCorpo();
});

await testeA("[auto-fix2] trocar de módulo com editor alterado pergunta; cancelar mantém, confirmar fecha", async () => {
  redeLista = { modo: "ok", atraso: 0 };
  limparCorpo(); dlg2.classList.add("on", "cfg-full"); dlg2.classList.remove("fx-direto");
  clicarAbaAutomacoes();
  await new Promise(r => setTimeout(r, 400));
  const rail = selEl(".agenda-nav");
  const hs = (rail._h && rail._h.click) || []; if (!hs.length) throw new Error("listener do rail de navegação não registrado");
  let sujo = true, cliques = 0, bloqueios = 0;
  const alvo = { id:"aba-conversas", isConnected:true, click(){ cliques++; hs.forEach(h => h(ev())); } };
  const ev = () => ({ preventDefault(){}, stopImmediatePropagation(){ bloqueios++; }, target:{ closest: s => s === "button" ? alvo : null } });
  windowStub.fxExigeConfirmacao = () => sujo;
  let perguntas = 0;
  const saida0 = windowStub.saidaFxConfirmada;
  windowStub.saidaFxConfirmada = () => { perguntas++; return Promise.resolve(false); };   // cancelar
  hs.forEach(h => h(ev()));
  await new Promise(r => setTimeout(r, 50));
  if (!dlg2.classList.contains("on")) throw new Error("cancelar fechou e descartou a edição");
  if (perguntas !== 1) throw new Error("troca de módulo não perguntou (perguntas=" + perguntas + ")");
  windowStub.saidaFxConfirmada = () => { perguntas++; sujo = false; return Promise.resolve(true); };   // confirmar
  hs.forEach(h => h(ev()));
  await new Promise(r => setTimeout(r, 50));
  if (dlg2.classList.contains("on")) throw new Error("confirmou mas não fechou");
  if(cliques !== 1 || bloqueios !== 2 || perguntas !== 2) throw new Error("navegacao duplicada ou nao bloqueada");
  windowStub.saidaFxConfirmada = saida0;
});

// relatório
let falhas = 0;
for (const [st2, nome] of resultados) { console.log((st2 === "ok" ? "✓" : "✗") + " " + nome); if (st2 !== "ok") falhas++; }
console.log(falhas ? "\n" + falhas + " teste(s) falharam" : "\nTodos os testes passaram");
process.exit(falhas ? 1 : 0);
