// Teste de regressão [automacoes-fix] com dados fictícios — roda o script real do painel num DOM falso.
// Cenários: clique no botão Automações da barra principal (acesso direto) e abertura por Configurações.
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

windowStub.fetch = url => {
  if(String(url).includes("/api/modulos")) return Promise.resolve({ok:true,status:200,headers:{get:()=>null},json:async()=>({success:true,modulos:{automacoes:true},gerir:true})});
  if(String(url).includes("/api/pendentes")||String(url).includes("/api/chats")) return Promise.resolve({ok:true,json:async()=>[],text:async()=>"[]"});
  if(String(url)==="/api/contas") return Promise.resolve({ok:true,status:200,json:async()=>({contas:{principal:{}},conta_atual:"principal"})});
  const u = String(url);
  const body = u.includes("/api/automacoes") && !u.includes("avisos") ? { fluxos: [{ id: "f1", nome: "Fluxo Fictício", ativo: false, gatilhos: [], nos: [], pastas: [] }], pastas: [], migrado: {}, rascunhos_fila: 0 }
    : u.includes("/api/config-painel") ? { local: false, enderecos: [], aparelhos: 0 }
    : u.includes("/api/campanhas") ? { campanhas: [], grupos: [], hoje: [], resumo: {ativas:0,total:0,enviados_hoje:0} }
    : u.includes("/api/cadencias") ? { cadencias: [], avisos: [], resumo: {ativas:0,pausadas:0} }
    : u.includes("/api/agendadas") || u.includes("/api/buscar") ? [] : {};
  return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
};

// ---------- carrega o script principal ----------
const vm = (await import("node:vm")).default;
const ctx = vm.createContext(windowStub);
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });
for (let i = 0; i < scripts.length; i++) { try { vm.runInContext(scripts[i], ctx, { filename: "bloco-" + i + ".js" }); } catch (e) { console.log("AVISO carga bloco", i, ":", e.stack.split("\n").slice(0, 3).join(" | ")); } }

const resultados = [];
async function testeA(nome, fn) { try { await fn(); resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 3).join(" | ")]); } }
const espera = ms => new Promise(r => setTimeout(r, ms));

const dlg2 = selEl("#dlg2"), corpo = selEl("#dlg2-corpo");
corpo.querySelector = s => s === ".fx-cfg" ? (corpo.children.find(c => String(c.className || "").includes("fx-cfg")) || null) : fakeEl("div");
const docQuery0 = documentStub.querySelector;
documentStub.querySelector = s => s === "#dlg2-corpo .fx-cfg" ? (corpo.children.find(c => String(c.className || "").includes("fx-cfg")) || null)
  : s === "#dlg2-corpo .ia-host .ia-cards" ? null   // sem cards de IA embutida: o wrapper de fechar não deve interceptar
  : docQuery0(s);   // sec() precisa achar a tela montada
// o diálogo responde com largura real (o painel só posiciona em tela cheia com largura > 400)
dlg2.getBoundingClientRect = () => ({ left: 10, right: 910, top: 20, bottom: 620, width: 900, height: 600 });

await testeA("[automacoes-fix] CSS do acesso direto existe (menu das Configurações escondido)", () => {
  if (!/#dlg2\.fx-direto \.cfg-menu\{display:none\}/.test(html)) throw new Error("regra #dlg2.fx-direto .cfg-menu ausente");
});

await testeA("[automacoes-fix] botão Automações abre direto: largura toda, sem tela 'entrar', sem coluna", async () => {
  const bt = selEl("#aba-automacoes");
  const hs = (bt._h && bt._h.click) || []; if (!hs.length) throw new Error("listener do botão Automações não registrado");
  dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  corpo.children = []; corpo._html = ""; corpo.firstElementChild = corpo.lastElementChild = null;
  for (const h of hs) { try { h({ preventDefault() {}, stopPropagation() {} }); } catch (e) { /* selecionarSecaoPainel pode depender de DOM real */ } }
  await espera(600);   // bt-cfg + carregar + pintar (+ ciclos de posCheio)
  if (!dlg2.classList.contains("fx-direto")) throw new Error("classe fx-direto não aplicada no acesso direto");
  const el = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  if (!el) throw new Error("tela de Automações não foi montada");
  const wsHtml = String((el.querySelector(".fx-corpo") || {})._html || "");
  if (!wsHtml.includes("fx-ws")) throw new Error("espaço de trabalho não renderizou direto (caiu na tela 'entrar'): " + wsHtml.slice(0, 120));
  if (wsHtml.includes('data-fx="entrar"')) throw new Error("acesso direto mostrou a tela intermediária 'entrar'");
  if (!el.style.width) throw new Error("posição em tela cheia não calculada");
  if (el.style.width !== "900px") throw new Error("largura não cobre a janela toda: " + el.style.width);
});

await testeA("[automacoes-fix] no acesso direto, Voltar fecha o Automações (não abre Configurações) e volta a marcar Conversas", async () => {
  const el = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  const sair = el && el.querySelector(".fx-ws").querySelector('[data-fx="sair"]');
  if (!sair || typeof sair.onclick !== "function") throw new Error("botão Voltar sem ação");
  vm.runInContext("window.__ssp0 = selecionarSecaoPainel; window.__sspArgs = []; selecionarSecaoPainel = function(){ window.__sspArgs.push(String(arguments[0])); return window.__ssp0.apply(this, arguments); };", ctx);
  dlg2.classList.add("on");
  sair.onclick({ preventDefault() {}, stopPropagation() {} });
  await espera(50);
  const ssp = vm.runInContext("({args: window.__sspArgs, restaurado: selecionarSecaoPainel === window.__ssp0})", ctx);
  vm.runInContext("selecionarSecaoPainel = window.__ssp0; delete window.__ssp0; delete window.__sspArgs;", ctx);
  if (dlg2.classList.contains("on")) throw new Error("Voltar não fechou o Automações");
  if (corpo.children.some(c => String(c._html || "").includes('data-fx="entrar"'))) throw new Error("Voltar deixou a tela de Configurações aberta");
  if (ssp.args[ssp.args.length - 1] !== "aba-conversas") throw new Error("barra não voltou a marcar Conversas: " + JSON.stringify(ssp.args));
});

await testeA("[automacoes-fix] permissão n.automacoes=0: clique no acesso direto não abre; botão entra na ocultação", async () => {
  windowStub.__acc = { success: true, gestor: false, niveis: { automacoes: 0, conversas: 1 } };
  if (!/esconde\("#aba-automacoes"/.test(html)) throw new Error("aplicarPermissoes não esconde #aba-automacoes");
  const bt = selEl("#aba-automacoes");
  const hs = (bt._h && bt._h.click) || [];
  corpo.children = []; corpo._html = ""; corpo.firstElementChild = corpo.lastElementChild = null;
  dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  for (const h of hs) { try { h({ preventDefault() {}, stopPropagation() {} }); } catch (e) {} }
  await espera(300);
  if (dlg2.classList.contains("fx-direto")) throw new Error("sem permissão o acesso direto abriu");
  if (corpo.children.some(c => String(c.className || "").includes("fx-cfg"))) throw new Error("sem permissão a tela de Automações montou");
  // permissão liberada abre normalmente
  windowStub.__acc = { success: true, gestor: false, niveis: { automacoes: 1, conversas: 1 } };
  corpo.children = []; corpo._html = ""; corpo.firstElementChild = corpo.lastElementChild = null;
  dlg2.classList.add("on");
  for (const h of hs) { try { h({ preventDefault() {}, stopPropagation() {} }); } catch (e) {} }
  await espera(600);
  if (!dlg2.classList.contains("fx-direto")) throw new Error("com permissão o acesso direto não abriu");
  if (!corpo.children.some(c => String(c.className || "").includes("fx-cfg"))) throw new Error("com permissão a tela não montou");
  windowStub.__acc = undefined;
});

await testeA("[automacoes-fix] abertura por Configurações preserva o caminho antigo (menu + tela entrar no Voltar)", async () => {
  delete documentStub.body.dataset.fxDir;
  const btCfg = selEl("#bt-cfg");
  if (typeof btCfg.onclick !== "function") throw new Error("bt-cfg sem ação");
  corpo.children = []; corpo._html = ""; corpo.firstElementChild = corpo.lastElementChild = null;
  dlg2.classList.add("on"); dlg2.classList.remove("fx-direto");
  await btCfg.onclick({ preventDefault() {}, stopPropagation() {} });
  await espera(400);
  if (dlg2.classList.contains("fx-direto")) throw new Error("classe fx-direto vazou para a abertura por Configurações");
  const el = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  if (!el) throw new Error("tela de Automações não montou via Configurações");
  if (!String((el.querySelector(".fx-corpo") || {})._html || "").includes("fx-ws")) throw new Error("Configurações deixou de abrir o espaço de trabalho");
  // Voltar aqui (sem o acesso direto) deve manter o comportamento antigo: tela 'entrar' dentro de Configurações
  const el2 = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  const sair = el2 && el2.querySelector(".fx-ws").querySelector('[data-fx="sair"]');
  if (!sair || typeof sair.onclick !== "function") throw new Error("botão Voltar sem ação no caminho antigo");
  sair.onclick({ preventDefault() {}, stopPropagation() {} });
  await espera(50);
  if (!dlg2.classList.contains("on")) throw new Error("caminho antigo passou a fechar o diálogo");
  const el3 = corpo.children.find(c => String(c.className || "").includes("fx-cfg"));
  const depois = el3 && String((el3.querySelector(".fx-corpo") || {})._html || "");
  if (!depois.includes('data-fx="entrar"')) throw new Error("caminho antigo perdeu a tela 'entrar'");
});

// relatório
let falhas = 0;
for (const [st2, nome] of resultados) { console.log((st2 === "ok" ? "✓" : "✗") + " " + nome); if (st2 !== "ok") falhas++; }
console.log(falhas ? "\n" + falhas + " teste(s) falharam" : "\nTodos os testes passaram");
process.exit(falhas ? 1 : 0);
