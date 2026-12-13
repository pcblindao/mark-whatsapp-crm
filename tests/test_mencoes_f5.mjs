// [mencoes-f5] teste de regressao com dados ficticios - roda o script real do painel num DOM falso.
// F5 com rascunho marcado: vinculos de marcacao voltam so para rascunho identico, por conta e grupo,
// sem inferir nomes (homoinimos ficam por jid) e sem persistir alem da vida do rascunho.
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const caminho = process.argv[2] || "painel/index.html";
const html = fs.readFileSync(caminho, "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);

// ---------- DOM falso (mesmo esqueleto de test_grupos_fim.mjs) ----------
function fakeEl(tag) {
  const el = {
    tagName: (tag || "div").toUpperCase(), children: [], dataset: {}, style: { setProperty() {}, removeProperty() {}, getPropertyValue: () => "" }, attrs: {},
    _self: null,
    hidden: false, value: "", textContent: "", isConnected: true, offsetTop: 0, offsetWidth: 0,
    scrollHeight: 2000, scrollTop: 0, clientHeight: 800, firstElementChild: null, lastElementChild: null,
    parentElement: null, parentNode: null, nextElementSibling: null,
    classList: { _s: new Set(), add(...c) { c.forEach(x => this._s.add(x)); }, remove(...c) { c.forEach(x => this._s.delete(x)); }, toggle(c, f) { f ? this._s.add(c) : this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    addEventListener(t, f) { (this._h = this._h || {})[t] = this._h[t] || []; this._h[t].push(f); },
    removeEventListener() {}, dispatchEvent() { return true; },
    appendChild(c) { if (typeof c === "string") return c; this.children.push(c); if (c && typeof c === "object") c.parentElement = this; if (!this.firstElementChild) this.firstElementChild = c; this.lastElementChild = c; return c; },
    insertBefore(c) { return this.appendChild(c); }, insertAdjacentHTML() {}, remove() { this.isConnected = false; },
    replaceWith(n) { if (this.parentElement) { const i = this.parentElement.children.indexOf(this); if (i >= 0) this.parentElement.children[i] = n; } },
    replaceChildren() { this.children = []; this.firstElementChild = this.lastElementChild = null; },
    append(...cs) { cs.forEach(c => this.appendChild(c)); }, before() {}, after() {}, prepend(...cs) { cs.forEach(c => this.appendChild(c)); },
    _q: {}, querySelector(s) { const k = s; if (!this._q[k]) { const c = fakeEl("div"); c.parentElement = this; this._q[k] = c; } return this._q[k]; }, querySelectorAll() { return []; },
    closest() { return fakeEl("div"); }, matches() { return false; }, contains() { return false; },
    focus() {}, blur() {}, select() {}, click() {}, scrollIntoView() {}, scrollTo() {}, scrollBy() {},
    getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }; },
    getClientRects() { return []; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] ?? null; }, removeAttribute() {},
    observe() {}, unobserve() {}, getContext() { return null; },
  };
  Object.defineProperty(el, "innerHTML", { get() { return el._html || ""; }, set(v) { el._html = String(v); } });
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
  addEventListener() {}, removeEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {} }),
  getComputedStyle: () => ({ getPropertyValue: () => "", fontSize: "16px" }),
  requestAnimationFrame: cb => setTimeout(cb, 0), cancelAnimationFrame: clearTimeout,
  setTimeout, clearTimeout, setInterval, clearInterval, btoa: s => Buffer.from(s).toString("base64"), atob: s => Buffer.from(s, "base64").toString(),
  fetch: () => Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve({}), text: () => Promise.resolve("{}") }),
  ResizeObserver: class { observe() {} unobserve() {} disconnect() {} },
  IntersectionObserver: class { constructor(cb) { this.cb = cb; } observe() {} unobserve() {} disconnect() {} },
  MutationObserver: class { observe() {} disconnect() {} },
  Notification: { permission: "denied", requestPermission: () => Promise.resolve("denied") },
  Audio: class { play() { return Promise.resolve(); } pause() {} },
  URL: class extends globalThis.URL { static createObjectURL() { return "blob:x"; } static revokeObjectURL() {} },
  crypto: globalThis.crypto, console, alert() {}, confirm() { return false; }, open: () => null, focus() {}, close() {},
  scrollTo() {}, print() {}, getSelection: () => ({ removeAllRanges() {}, addRange() {} }),
  performance: globalThis.performance, AbortSignal: globalThis.AbortSignal,
  Blob: globalThis.Blob, URLSearchParams: globalThis.URLSearchParams, AbortController: globalThis.AbortController,
  Event: class { constructor(t) { this.type = t; } preventDefault() {} stopPropagation() {} stopImmediatePropagation() {} },
  CustomEvent: class { constructor(t) { this.type = t; } }, FormData: class { append() {} },
  Image: class { set src(v) { if (this.onload) setTimeout(this.onload, 0); } }, Worker: class { postMessage() {} addEventListener() {} },
  FileReader: class { readAsDataURL() { if (this.onloadend) setTimeout(this.onloadend, 0); } },
  screen: { width: 1920, height: 1080 }, CSS: { escape: globalThis.CSS && globalThis.CSS.escape ? globalThis.CSS.escape : s => s, supports: () => true },
  Headers: class { get() { return null; } has() { return false; } set() {} forEach() {} },
  Request: class { constructor(u) { this.url = String(u); this.method = "GET"; } },
  Response: class { constructor(body) { this.ok = true; this.status = 200; } },
  XMLHttpRequest: class { open() {} send() {} addEventListener() {} setRequestHeader() {} },
  WebSocket: class { close() {} send() {} addEventListener() {} },
  Element: fakeEl("div").constructor, HTMLElement: fakeEl("div").constructor, Node: fakeEl("div").constructor,
  MediaRecorder: class { start() {} stop() {} addEventListener() {} },
  speechSynthesis: { speak() {}, cancel() {} }, AudioContext: class { createGain() { return { connect() {}, gain: {} }; } createOscillator() { return { connect() {}, start() {}, stop() {} }; } },
};
windowStub.window = windowStub; windowStub.globalThis = windowStub; windowStub.self = windowStub;
{ const sample = fakeEl("div");
  for (const k of ["replaceChildren", "append", "appendChild", "insertBefore", "before", "after", "prepend", "remove", "replaceWith", "querySelector", "querySelectorAll", "closest", "matches", "addEventListener", "removeEventListener", "getBoundingClientRect", "getClientRects"]) {
    if (typeof sample[k] === "function") windowStub.Element.prototype[k] = sample[k]; } }
process.on("uncaughtException", e => console.log("(timer ignorado no ambiente falso:", e.message + ")"));

const GRUPO = "120363012345678900@g.us";
const GRUPO2 = "120363987654321000@g.us";
windowStub.__WA_ACCOUNT_ID = 1;   // conta ficticia

// ---------- carrega o script principal no ambiente falso ----------
const ctx = vm.createContext(windowStub);
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });
for (let i = 0; i < scripts.length; i++) { try { vm.runInContext(scripts[i], ctx, { filename: "bloco-" + i + ".js" }); } catch (e) { console.log("AVISO carga bloco", i, ":", e.stack.split("\n").slice(0, 3).join(" | ")); } }

vm.runInContext(`window.__WA_CONTA_CERTA = true; rascCarregarContaNova(window.__WA_ACCOUNT_ID); window.__t = {
  mencoesSet: a => { mencoes.length = 0; mencoes.push(...a); },
  mencoesGet: () => mencoes.filter(m => m.chat === st.jid || true),
  gravar: () => mencaoGravarJa(),
  restaurar: jid => mencaoRestaurar(jid),
  recarregar: () => { mencaoSalvas = JSON.parse(lsGet(mencaoChave(), "{}")) || {}; },   // simula o que o F5 recarrega
  salvas: () => JSON.parse(lsGet(mencaoChave(), "{}") || "{}"),
  rascSet: (jid, t) => rascSet(jid, t),
  historico: jid => { st.jid = jid; historicoRascunhoAberto(jid); },
  histGet: () => historicoMencao,
  dbg: () => { const recs = mencaoSalvas["120363012345678900@g.us"]; const tv = $("#texto").value;
    return JSON.stringify({ tv, acc: window.__WA_ACCOUNT_ID, temRecs: !!recs, rec: recs && recs.map(r => [r.texto === tv, r.texto]) }); },
};`, ctx);
const t = vm.runInContext("window.__t", ctx);
const CONTA = vm.runInContext("window.__WA_ACCOUNT_ID", ctx);   // conta real do contexto (server injeta)
const texto = selEl("#texto");
const resultados = [];
function teste(nome, fn) { try { const r = fn(); if (r === false) resultados.push(["FALHOU", nome]); else resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 2).join(" | ")]); } }
const MENCAO1 = { ini: 3, rascunho: "oi @Ana Exemplo tudo bem?", conta: CONTA, nome: "Ana Exemplo", jid: "100000000000031@lid", user: "100000000000031", chat: GRUPO };
const MENCAO2 = { ini: 3, rascunho: "oi @Ana Exemplo tudo bem?", conta: CONTA, nome: "Ana Exemplo", jid: "100000000000032@lid", user: "100000000000032", chat: GRUPO };  // homonimo

teste("rascunho identico no F5 traz os vinculos de volta (mesma conta, mesmo grupo)", () => {
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.rascSet(GRUPO, texto.value);
  t.mencoesSet([MENCAO1]);
  t.gravar();
  t.mencoesSet([]); t.recarregar();                       // F5: memoria vazia, storage recarregado
  t.restaurar(GRUPO);
  console.log("DBG", t.dbg());
  const m = t.mencoesGet().filter(x => x.chat === GRUPO);
  if (m.length !== 1) throw new Error("vinculo nao voltou: " + m.length);
  if (m[0].user !== "100000000000031" || m[0].ini !== 3 || m[0].jid !== MENCAO1.jid) throw new Error("vinculo trocado");
  return true;
});

teste("rascunho diferente nao restaura nada (so identico)", () => {
  texto.value = "oi @Ana Exemplo e voce?";
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO);
  if (t.mencoesGet().some(x => x.chat === GRUPO)) throw new Error("restaurou com rascunho diferente");
  return true;
});

teste("homonimos ficam por jid, sem inferir pelo nome", () => {
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.rascSet(GRUPO, texto.value);
  t.mencoesSet([MENCAO1, MENCAO2]);
  t.gravar();
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO);
  const m = t.mencoesGet().filter(x => x.chat === GRUPO);
  if (m.length !== 2) throw new Error("perdeu homonimo: " + m.length);
  if (new Set(m.map(x => x.user)).size !== 2) throw new Error("homonimos mesclados");
  return true;
});

teste("texto apagado ou movido: vinculo quebrou nao inventa posicao", () => {
  texto.value = "oi @Ana Exempotudo bem?";                // "@Ana Exemplo" nao esta mais ali
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO);
  if (t.mencoesGet().some(x => x.chat === GRUPO)) throw new Error("restaurou vinculo quebrado");
  return true;
});

teste("conta isolada: vinculo da conta 1 nao aparece na conta 2", () => {
  windowStub.__WA_ACCOUNT_ID = 2;
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO);
  if (t.mencoesGet().some(x => x.chat === GRUPO)) throw new Error("vinculo vazou entre contas");
  windowStub.__WA_ACCOUNT_ID = CONTA;
  return true;
});

teste("estado inicial do historico (Ctrl+Z) inclui os vinculos restaurados", () => {
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.rascSet(GRUPO, texto.value);
  t.mencoesSet([MENCAO1]);
  t.gravar();
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO);
  t.historico(GRUPO);
  const h = t.histGet();
  if (!h || !h.lista[0].itens.length) throw new Error("historico inicial sem vinculos");
  return true;
});

teste("rascunho apagado: vinculo morre com ele (nada persiste alem da vida do rascunho)", () => {
  t.rascSet(GRUPO, "oi @Ana Exemplo tudo bem?");          // rascunho vivo
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.mencoesSet([MENCAO1]);
  t.gravar();
  if (!t.salvas()[GRUPO]) throw new Error("gravou nada com rascunho vivo");
  texto.value = ""; t.rascSet(GRUPO, "");                  // rascunho apagado na caixa e no storage
  t.gravar();
  if (t.salvas()[GRUPO]) throw new Error("vinculo sobreviveu ao rascunho");
  return true;
});

teste("outro grupo nao recebe vinculo de conversa alheia", () => {
  texto.value = "oi @Ana Exemplo tudo bem?";
  t.mencoesSet([MENCAO1]); t.gravar();
  t.mencoesSet([]); t.recarregar();
  t.restaurar(GRUPO2);
  if (t.mencoesGet().some(x => x.chat === GRUPO2)) throw new Error("vinculo vazou para outro grupo");
  return true;
});

const falhas = resultados.filter(r => r[0] !== "ok");
for (const [st, nome] of resultados) console.log(st === "ok" ? "  ok " + nome : "FALHOU " + nome);
console.log(falhas.length ? "FALHOU " + falhas.length + "/" + resultados.length : "OK " + resultados.length + "/" + resultados.length + " testes");
process.exit(falhas.length ? 1 : 0);
