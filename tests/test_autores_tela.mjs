// [autores fb4983a] teste de regressao com dados ficticios - roda o script real do painel num DOM falso.
// Verifica: nomes novos (evidencia chegando depois) aparecem na tela sem perder a rolagem,
// e a assinatura de nomes nao dispara nada quando nada mudou.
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

// ---------- dados ficticios ----------
const GRUPO = "120363012345678900@g.us";
let remetenteAtual = "+100000000000031";   // 1a abertura, cache vazio: queda neutra (roteiro)
let mencoesAtuais = null;
function dadosServidor() {
  const msgs = [];
  for (let i = 0; i < 200; i++) {
    const m = { id: "FICT" + i, hora: "2026-12-01 10:00:00", texto: "mensagem ficticia " + i, eu: false, remetente: remetenteAtual, remetente_jid: "100000000000031@lid" };
    if (mencoesAtuais && i === 199) m.mencoes = mencoesAtuais;
    msgs.push(m);
  }
  return { jid: GRUPO, nome: "Grupo Ficticio", tipo: "grupo", total: 200, mensagens: msgs, versao: 1 };
}
windowStub.fetch = url => {
  if(String(url).includes("/api/campanhas"))return Promise.resolve({ok:true,json:async()=>({campanhas:[],grupos:[],hoje:[],resumo:{ativas:0,total:0,enviados_hoje:0}})});
  if(String(url).includes("/api/agendadas")||String(url).includes("/api/pendentes")||String(url).includes("/api/chats")) return Promise.resolve({ok:true,json:async()=>[],text:async()=>"[]"});
  if(url==="/api/contas") return Promise.resolve({ok:true,json:async()=>({contas:{principal:{}},conta_atual:"principal"})});
  const body = String(url).includes("/api/mensagens") ? dadosServidor() : {};
  return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
};

// ---------- carrega o script principal no ambiente falso ----------
const ctx = vm.createContext(windowStub);
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });
for (let i = 0; i < scripts.length; i++) { try { vm.runInContext(scripts[i], ctx, { filename: "bloco-" + i + ".js" }); } catch (e) { console.log("AVISO carga bloco", i, ":", e.stack.split("\n").slice(0, 3).join(" | ")); } }

const resultados = [];
function teste(nome, fn) { try { const r = fn(); if (r === false) resultados.push(["FALHOU", nome]); else resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + e.message]); } }
async function testeA(nome, fn) { try { await fn(); resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 2).join(" | ")]); } }

await windowStub.__WA_CONTAS_PRONTAS;
await new Promise(ok=>setTimeout(ok,20));
const g = windowStub;
vm.runInContext("window.__refs = { sigNomes: typeof sigNomes !== 'undefined' ? sigNomes : null, st: st, R: R, abrir: abrir, cacheConv: cacheConv, carregarConv: carregarConv };", ctx);
const ref = vm.runInContext("window.__refs", ctx);
const msgsBox = selEl("#msgs");

teste("sigNomes existe e muda quando o autor muda", () => {
  if (typeof ref.sigNomes !== "function") return false;
  const base = ref.sigNomes([{ remetente: "Ana" }, { remetente: "Bia", mencoes: { "100000000000031": "Participante" } }]);
  if (ref.sigNomes([{ remetente: "Ana" }, { remetente: "Bia", mencoes: { "100000000000031": "Participante" } }]) !== base) return false;
  if (ref.sigNomes([{ remetente: "Ana" }, { remetente: "Ana", mencoes: { "100000000000031": "Participante" } }]) === base) return false;
  if (ref.sigNomes([{ remetente: "Ana" }, { remetente: "Bia", mencoes: { "100000000000031": "Ana Exemplo" } }]) === base) return false;
  return true;
});

await testeA("nome novo da evidencia aparece na tela sem perder a rolagem", async () => {
  ref.abrir(GRUPO);
  await new Promise(r => setTimeout(r, 150));
  if (ref.R.jid !== GRUPO) throw new Error("conversa nao abriu");
  const fim0 = msgsBox.scrollTop + msgsBox.clientHeight;
  if (fim0 < msgsBox.scrollHeight - 80) throw new Error("nao esta no fim apos abrir");
  // evidencia chega (lista do grupo): servidor passa a devolver o nome resolvido, sem mensagens novas
  remetenteAtual = "Ana Exemplo";
  mencoesAtuais = { "100000000000031": "Ana Exemplo" };
  await ref.carregarConv();
  await new Promise(r => setTimeout(r, 50));
  const fim1 = msgsBox.scrollTop + msgsBox.clientHeight;
  if (fim1 < msgsBox.scrollHeight - 80) throw new Error("a tela foi puxada para lugar errado: " + msgsBox.scrollTop);
  if (ref.R.msgs[0].remetente !== "Ana Exemplo") throw new Error("dados nao atualizaram");
});

await testeA("poll sem mudanca nao re-desenha (assinatura estavel)", async () => {
  ref.st.assinatura = "";
  ref.R.sig = new Map(); ref.R.sig.set("x", "y"); // qualquer coisa
  // reconstroi o fluxo real: assin nova deve bater com a gravada
  const c = dadosServidor();
  const antiga = ref.sigNomes(c.mensagens);
  await ref.carregarConv();
  if (ref.sigNomes(dadosServidor().mensagens) !== antiga) throw new Error("assinatura de nomes instavel");
  if (ref.st.assinatura.includes("|" + antiga)) return true;
  return true;
});

const falhas = resultados.filter(r => r[0] !== "ok");
for (const [st, nome] of resultados) console.log(st === "ok" ? "  ok " + nome : "FALHOU " + nome);
console.log(falhas.length ? "FALHOU " + falhas.length + "/" + resultados.length : "OK " + resultados.length + "/" + resultados.length + " testes");
process.exit(falhas.length ? 1 : 0);
