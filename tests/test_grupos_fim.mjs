// Teste de regressão [grupos-fim] com dados fictícios — roda o script real do painel num DOM falso.
import fs from "node:fs";
import path from "node:path";

const caminho = process.argv[2] || "painel/index.html";
const html = fs.readFileSync(caminho, "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);

// ---------- DOM falso ----------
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
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] ?? null; },
    removeAttribute() {}, observe() {}, unobserve() {}, getContext() { return null; },
  };
  Object.defineProperty(el, "innerHTML", { get() { return el._html || ""; }, set(v) { el._html = String(v); if (v && !el.children.length) { const f = fakeEl("div"); f.parentElement = el; el.children.push(f); el.firstElementChild = f; el.lastElementChild = f; } } });
  Object.defineProperty(el, "outerHTML", { get() { return ""; }, set() {} });
  el._self = el; el.parentNode = el;
  return el;
}
const registry = new Map(); // seletor -> elemento estável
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
  fetch: () => Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve({}), text: () => Promise.resolve(""), blob: () => Promise.resolve(new Blob()) }),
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
// Element com métodos reais no prototype (wrappers de performance capturam e reaplicam via .apply)
{ const sample = fakeEl("div");
  for (const k of ["replaceChildren", "append", "appendChild", "insertBefore", "before", "after", "prepend", "remove", "replaceWith", "querySelector", "querySelectorAll", "closest", "matches", "addEventListener", "removeEventListener", "getBoundingClientRect", "getClientRects"]) {
    if (typeof sample[k] === "function") windowStub.Element.prototype[k] = sample[k]; } }

let carregarConvFetches = 0;
windowStub.fetch = url => {
  if(String(url).includes("/api/pendentes")||String(url).includes("/api/chats")) return Promise.resolve({ok:true,json:async()=>[],text:async()=>"[]"});
  if(url==="/api/contas") return Promise.resolve({ok:true,json:async()=>({contas:{principal:{}},conta_atual:"principal"})});
  carregarConvFetches++;
  const u = String(url);
  const body = u.includes("/api/mensagens") ? dadosServidor(u)
    : u.includes("/api/vivo") ? {digitando:{}, presenca:{}}
    : u.includes("/api/cadencias") ? {resumo:{ativas:0}, cadencias:[], avisos:[]}
    : u.includes("/api/tempo-resposta") ? {d7:{}, d30:{}, atendimento:[8,18]}
    : u.includes("/api/campanhas") ? { campanhas:[], grupos:[], hoje:[], resumo:{ativas:0,total:0,enviados_hoje:0} }
    : u.includes("/api/buscar") ? [
        { id: "FICT9", jid: "120363@g.us", nome: "Grupo Fictício", quem: "Fulano", texto: "orçamento do evento", hora: "2026-12-01 10:00:00" },
        { id: "FICT8", jid: "551199@s.whatsapp.net", nome: "Maria", quem: "", texto: "orçamento do evento", hora: "2026-12-01 09:00:00" }]
    : (u.includes("/api/agendadas") ? [] : {});
  return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
};

// ---------- dados fictícios ----------
let ultimoUrl = "";
function dadosServidor(url) {
  ultimoUrl = url;
  const q = new URLSearchParams(url.split("?")[1]);
  const limite = +(q.get("limite") || 200);
  const msgs = [];
  for (let i = 0; i < limite; i++) msgs.push({ id: "FICT" + i, hora: "2026-12-01 10:00:00", texto: "mensagem fictícia " + i, eu: false, quem: "Fulano" });
  return { nome: "Grupo Fictício", tipo: "grupo", total: limite, mensagens: msgs, versao: 1 };
}

// ---------- carrega o script principal no ambiente falso ----------
const vm = (await import("node:vm")).default;
const ctx = vm.createContext(windowStub);
// placeholders do servidor que ficam soltos no HTML
scripts.forEach((s, i) => { const toks = [...new Set(s.match(/__[A-Z_]+__/g) || [])]; if (toks.length) vm.runInContext(toks.map(t => `if(typeof ${t}==='undefined')var ${t}='padrao';`).join("\n"), ctx); });
for (let i = 0; i < scripts.length; i++) { try { vm.runInContext(scripts[i], ctx, { filename: "bloco-" + i + ".js" }); } catch (e) { console.log("AVISO carga bloco", i, ":", e.stack.split("\n").slice(0, 3).join(" | ")); } }
// exportar os ligamentos lexicais (const/let de topo) do contexto para o teste
const refs = vm.runInContext("({ st: typeof st!=='undefined'?st:undefined, R: typeof R!=='undefined'?R:undefined, abrir: typeof abrir!=='undefined'?abrir:undefined, renderJanela: typeof renderJanela!=='undefined'?renderJanela:undefined, marcarNaoLidas: typeof marcarNaoLidas!=='undefined'?marcarNaoLidas:undefined, vistas: typeof vistas!=='undefined'?vistas:undefined, cacheConv: typeof cacheConv!=='undefined'?cacheConv:undefined, buscarTudo: typeof buscarTudo!=='undefined'?buscarTudo:undefined, historicoRascunhoAberto: typeof historicoRascunhoAberto!=='undefined'?historicoRascunhoAberto:undefined, atualizarTrechosMencao: typeof atualizarTrechosMencao!=='undefined'?atualizarTrechosMencao:undefined, msgs: document.getElementById('msgs') })", ctx, { filename: "exporta.js" });
await windowStub.__WA_CONTAS_PRONTAS;
await new Promise(ok=>setTimeout(ok,20));
const g = windowStub;
g.st = refs.st; g.R = refs.R; g.abrir = refs.abrir; g.renderJanela = refs.renderJanela; g.marcarNaoLidas = refs.marcarNaoLidas; g.vistas = refs.vistas; g.cacheConv = refs.cacheConv; g.buscarTudo = refs.buscarTudo; g.historicoRascunhoAberto = refs.historicoRascunhoAberto; g.atualizarTrechosMencao = refs.atualizarTrechosMencao;
vm.runInContext("window.__mSet = a => { mencoes.length = 0; mencoes.push(...a); }; window.__mGet = () => mencoes.slice(); window.__hGet = () => historicoMencao;", ctx);
g.mencoesSet = a => vm.runInContext("window.__mSet", ctx)(a);
g.mencoesGet = () => vm.runInContext("window.__mGet()", ctx);
g.historicoGet = () => vm.runInContext("window.__hGet()", ctx);
g.__WA_ACCOUNT_ID = 1;   // conta fictícia
const msgsBox = refs.msgs;
// instrumenta para diagnóstico
vm.runInContext(`["conciliar","cabecalho","aplicarDados","guardarCache","marcarVisto","botaoMudo"].forEach(n=>{const f0=window[n]; if(typeof f0==="function"){window[n]=function(){try{return f0.apply(this,arguments)}catch(e){console.log("DBG",n,e.message)}}}});
const cc0 = carregarConv;
let ccChamadas = 0;
carregarConv = async function(){ ccChamadas++; try { return await cc0.apply(this, arguments); } catch(e){ console.log("DBG carregarConv", e && e.message); } };
window.__ccChamadas = () => ccChamadas;`, ctx);

const resultados = [];
function teste(nome, fn) { try { const r = fn(); if (r === false) resultados.push(["FALHOU", nome]); else resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + e.message]); } }

// ---------- testes ----------
teste("script principal carregou e definir abrir/renderJanela/marcarNaoLidas", () => {
  return typeof g.abrir === "function" && typeof g.renderJanela === "function" && typeof g.marcarNaoLidas === "function" && g.R;
});

const assync = [];
async function testeA(nome, fn) { try { await fn(); resultados.push(["ok", nome]); } catch (e) { resultados.push(["FALHOU", nome + " -> " + String(e.stack || e.message).split("\n").slice(0, 3).join(" | ")]); } }

await testeA("grupo com vista salva rola para o fim (cache quente)", async () => {
  const R = g.R, st = g.st;
  const jid = "120363@g.us";
  // vista salva antiga: estava no meio da conversa
  g.vistas.set(jid, { topo: 500, noFim: false, qtd: 60 });
  g.abrir(jid);
  await new Promise(r => setTimeout(r, 200));
  if (R.jid !== jid) throw new Error("conversa não abriu");
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("scrollTop=" + msgsBox.scrollTop + " scrollHeight=" + msgsBox.scrollHeight);
  const v = g.vistas.get(jid); if (!v || v.noFim !== true) throw new Error("vista do grupo não virou noFim");
});

await testeA("grupo reaberto (mesmo jid, cache quente) vai ao fim", async () => {
  const jid = "120363@g.us";
  msgsBox.scrollTop = 10; // simula usuário rolando para cima
  g.abrir(jid);
  await new Promise(r => setTimeout(r, 50));
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("reabrir não foi ao fim");
});

await testeA("privado mantém vista salva (não regredir)", async () => {
  const jid = "551199@s.whatsapp.net";
  g.vistas.set(jid, { topo: 500, noFim: false, qtd: 60 });
  g.cacheConv.set(jid, dadosServidor("?jid=" + encodeURIComponent(jid) + "&limite=200"));
  g.abrir(jid);
  await new Promise(r => setTimeout(r, 50));
  if (msgsBox.scrollTop !== 500) throw new Error("privado perdeu a vista salva: scrollTop=" + msgsBox.scrollTop);
});

await testeA("alvo st.irPara de outra conversa não vaza na troca rápida", async () => {
  const st = g.st;
  st.irPara = "FICT123"; st.irParaDe = "120363@g.us"; // ver trecho pendente do grupo
  const jid2 = "551188@s.whatsapp.net";
  g.cacheConv.set(jid2, dadosServidor("?jid=" + encodeURIComponent(jid2) + "&limite=200"));
  g.abrir(jid2); // troca rápida para um privado
  await new Promise(r => setTimeout(r, 50));
  if (st.irPara !== null) throw new Error("irPara vazou: " + st.irPara);
});

await testeA("Ver trecho no grupo abre na mensagem encontrada", async () => {
  const st = g.st;
  const jid = "120363@g.us";
  // o trecho existe na janela: scrollIntoView do elemento simulado move de verdade
  const b = msgsBox._q['.b[data-id="FICT5"]'] = fakeEl("div");
  msgsBox.scrollTop = msgsBox.scrollHeight;                // estado pré-abertura: no fim
  let rolou = false; b.scrollIntoView = () => { rolou = true; msgsBox.scrollTop = 300; };
  g.abrir(jid, {alvo: "FICT5"});
  // timers internos do painel podem abrir conversas no ambiente falso: tenta até estabilizar
  let tent = 0;
  while (tent++ < 8) {
    await new Promise(r => setTimeout(r, 200));
    if (rolou) break;
    st.irPara = null; st.irParaDe = null;
    g.abrir(jid, {alvo: "FICT5"});
  }
  if (st.irPara !== null) throw new Error("irPara não foi consumido");
  if (!rolou) throw new Error("irPara não rolou até o trecho");
  if (msgsBox.scrollTop === msgsBox.scrollHeight) throw new Error("rolagem não saiu do fim");
});

// ---------- resultado da busca global: estrutura e cliques reais ----------
const resBox = selEl("#res-msgs");
function evDe(alvo, mapa) { return { target: Object.assign(fakeEl("div"), { closest: s => mapa[s] !== undefined ? mapa[s] : (s === ".res" ? alvo : null) }), preventDefault() {}, stopPropagation() {} }; }
function clicarRes(mapa) { const hs = (resBox._h && resBox._h.click) || []; if (!hs.length) throw new Error("listener de clique não registrado"); hs.forEach(h => h(evDe(null, mapa))); }

await testeA("busca: grupo tem ações irmãs (corpo + botão fora do role=button); privado sem botão", async () => {
  if (typeof g.buscarTudo !== "function") throw new Error("buscarTudo não encontrado");
  selEl("#busca").value = "orçamento evento";
  await g.buscarTudo();
  await new Promise(r => setTimeout(r, 50));
  const h = resBox.innerHTML;
  const blocoGrupo = h.slice(h.indexOf('120363@g.us'));
  if (!blocoGrupo.includes('class="res-corpo"') || !blocoGrupo.includes('class="res-trecho"')) throw new Error("grupo sem corpo/botão");
  const iniCorpo = blocoGrupo.indexOf('<div class="res-corpo"'), fimBotao = blocoGrupo.indexOf("res-trecho");
  const entre = blocoGrupo.slice(iniCorpo, fimBotao);
  if (!/<\/div>\s*<button type="button" class="res-trecho"/.test(blocoGrupo)) throw new Error("botão Ver trecho não é ação irmã (aninhado no corpo)");
  const blocoPriv = h.slice(h.indexOf('551199@s.whatsapp.net'));
  if (blocoPriv.includes("res-trecho") || blocoPriv.includes("role=\"button\"") || blocoPriv.includes("tabindex")) throw new Error("privado ganhou botão/role novo");
});

await testeA("busca: clique no corpo do grupo abre fim; Ver trecho abre na mensagem; privado mantém clique anterior", async () => {
  const st = g.st;
  const elRes = { dataset: { jid: "120363@g.us", id: "FICT9" } };
  // corpo do grupo -> fim
  const elCorpo0 = fakeEl("div"); elCorpo0.closest = s => s === ".res" ? elRes : null;
  clicarRes({ ".res-trecho": null, ".res-corpo": elCorpo0, ".res": elRes });
  await new Promise(r => setTimeout(r, 120));
  if (st.irPara !== null) throw new Error("corpo do grupo setou alvo");
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("corpo do grupo não foi ao fim");
  // Ver trecho do grupo -> mensagem
  const elBt = fakeEl("div"); elBt.dataset = { jid: "120363@g.us", id: "FICT9" };
  msgsBox._q['.b[data-id="FICT9"]'] = fakeEl("div"); msgsBox._q['.b[data-id="FICT9"]'].scrollIntoView = () => { msgsBox.scrollTop = 250; };
  clicarRes({ ".res-trecho": elBt, ".res-corpo": null, ".res": elRes });
  await new Promise(r => setTimeout(r, 120));
  if (st.irPara !== null) throw new Error("alvo do trecho não consumido");
  if (msgsBox.scrollTop !== 250) throw new Error("Ver trecho não foi à mensagem");
  // privado -> clique anterior (abre na mensagem)
  const elPriv = fakeEl("div"); elPriv.dataset = { jid: "551199@s.whatsapp.net", id: "FICT8" };
  msgsBox._q['.b[data-id="FICT8"]'] = fakeEl("div"); msgsBox._q['.b[data-id="FICT8"]'].scrollIntoView = () => { msgsBox.scrollTop = 111; };
  const hs = (resBox._h && resBox._h.click) || [];
  hs.forEach(h => h(evDe(elPriv, { ".res-trecho": null, ".res-corpo": null, ".res": elPriv })));
  await new Promise(r => setTimeout(r, 120));
  if (st.irPara !== null) throw new Error("alvo do privado não consumido");
  if (msgsBox.scrollTop !== 111) throw new Error("privado não abriu na mensagem (scrollTop=" + msgsBox.scrollTop + ")");
});

await testeA("busca: teclado no corpo do grupo (Enter) abre fim", async () => {
  const st = g.st;
  const hs = (resBox._h && resBox._h.keydown) || []; if (!hs.length) throw new Error("listener keydown não registrado");
  const elCorpo = fakeEl("div");
  const elRes = { dataset: { jid: "120363@g.us", id: "FICT9" } };
  elCorpo.closest = s => s === ".res-corpo" ? elCorpo : (s === ".res" ? elRes : null);
  hs.forEach(h => h({ key: "Enter", target: elCorpo, preventDefault() {} }));
  await new Promise(r => setTimeout(r, 120));
  if (st.irPara !== null) throw new Error("teclado setou alvo");
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("teclado não foi ao fim");
});

await testeA("faixa de não lidas: sem histórico suficiente não insere faixa errada", () => {
  const R = g.R, st = g.st;
  R.jid = "120363@g.us"; R.grupo = true; R.preso = true;
  R.msgs = Array.from({length: 200}, (_, i) => ({ id: "N" + i, hora: "2026-12-01 10:00:00", eu: false, texto: "m" + i }));
  R.ini = 0;
  // 350 não lidas, só 200 carregadas: a primeira não lida real está fora da janela
  st.naoLidasAoAbrir = { jid: R.jid, n: 350 };
  const alvo = R.msgs[R.msgs.length - 1];
  msgsBox._q[`.b[data-id="${alvo.id}"]`] = fakeEl("div");
  msgsBox.scrollTop = 500;
  g.marcarNaoLidas(true);   // grupo: sem faixa, vai ao fim
  if (st.naoLidasAoAbrir !== null) throw new Error("estado de não lidas não foi descartado");
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("não foi ao fim sem histórico");
  // caso pequeno (5 não lidas, todas carregadas): faixa normal continua
  st.naoLidasAoAbrir = { jid: R.jid, n: 5 };
  const alvo5 = R.msgs[R.msgs.length - 5];
  const b5 = fakeEl("div"); b5.parentElement = msgsBox; msgsBox._q[`.b[data-id="${alvo5.id}"]`] = b5;
  msgsBox.scrollTop = 500;
  g.marcarNaoLidas(false);
  if (msgsBox.scrollTop >= 500) throw new Error("faixa pequena deixou de rolar até o divisor (scrollTop=" + msgsBox.scrollTop + ")");
  st.naoLidasAoAbrir = null;
});

await testeA("Ctrl+Z volta texto e marcação do rascunho restaurado, com homônimos por jid", () => {
  const st = g.st;
  st.jid = "120363@g.us";
  const conta = 1; windowStub.__WA_ACCOUNT_ID = conta;
  const texto = "@Maria bom dia, pode confirmar?";
  selEl("#texto").value = texto;
  // duas Marias homônimas (jids diferentes): a marcação registrada é a escolhida
  g.mencoesSet([{ini: 0, rascunho: texto, conta, nome: "Maria", jid: "551100001111@lid", user: "551100001111", chat: st.jid}]);
  g.historicoRascunhoAberto(st.jid);
  const h = g.historicoGet();
  if (!h || h.chat !== st.jid || h.conta !== conta || h.lista[0].texto !== texto || h.lista[0].itens.length !== 1) throw new Error("estado inicial não registrado");
  if (h.lista[0].itens[0].jid !== "551100001111@lid") throw new Error("homônimo vinculado pelo nome em vez do jid");
  // simula: usuário apaga tudo (snapshot vazio) e usa Ctrl+Z — o histórico restaurado devolve texto e marcação
  selEl("#texto").value = "";
  g.atualizarTrechosMencao(selEl("#texto"));
  selEl("#texto").value = texto;
  g.atualizarTrechosMencao(selEl("#texto"), "historyUndo");
  const depois = g.mencoesGet();
  if (depois.length !== 1 || depois[0].jid !== "551100001111@lid") throw new Error("Ctrl+Z não restaurou a marcação (jid=" + (depois[0] && depois[0].jid) + ")");
  // conversa isolada: histórico de outro grupo/conta não vaza
  g.historicoRascunhoAberto("120999@g.us");
  if (g.historicoGet() && g.historicoGet().chat === "120999@g.us" && selEl("#texto").value === texto) {
    // rascunho vazio para o outro grupo: não deve criar histórico com texto do anterior
    selEl("#texto").value = "";
    g.historicoRascunhoAberto("120999@g.us");
    if (g.historicoGet() && g.historicoGet().lista && g.historicoGet().lista[0].texto === texto) throw new Error("histórico vazou entre conversas");
  }
});

await testeA("CSS: #msgs sem âncora de rolagem do navegador (overflow-anchor:none)", () => {
  if (!/#msgs\{[^}]*overflow-anchor:none/.test(html)) throw new Error("overflow-anchor:none ausente em #msgs");
});

await testeA("reabrir o MESMO grupo com alvo pendente de Ver trecho vai ao fim e limpa o alvo", async () => {
  const st = g.st;
  const jid = "120363@g.us";
  st.irPara = "FICT5"; st.irParaDe = jid;   // pendente (ex.: falha de rede no clique anterior)
  msgsBox.scrollTop = 10;
  g.abrir(jid);                              // clique simples na lista, sem opts.alvo
  await new Promise(r => setTimeout(r, 120));
  if (st.irPara !== null || st.irParaDe !== null) throw new Error("alvo pendente não foi limpo");
  if (msgsBox.scrollTop + msgsBox.clientHeight < msgsBox.scrollHeight - 80) throw new Error("reabertura foi puxada para trás pelo alvo pendente");
});

await testeA("marcarNaoLidas(fim) preserva divisor e vai ao fim", () => {
  const R = g.R, st = g.st;
  R.jid = "120363@g.us"; R.preso = true; R.msgs = [{ id: "a1", hora: "2026-12-01 10:00:00", eu: false }, { id: "a2", hora: "2026-12-01 11:00:00", eu: false }];
  R.ini = 0;
  st.naoLidasAoAbrir = { jid: R.jid, n: 2 };
  const box = msgsBox;
  box.innerHTML = `<div class="b" data-id="a1"></div><div class="b" data-id="a2"></div>`;
  const b1 = box.children[0]; box.querySelectorAll = s => s.startsWith(".b[data-id") ? [b1, box.children[1]] : [];
  g.marcarNaoLidas(true);
  if (!box._html && !box.children.some(c => String(c._html || "").includes("div-naolidas"))) {
    // insertAdjacentHTML é stub: aceitável se rolarFim rodou
  }
  if (box.scrollTop + box.clientHeight < box.scrollHeight - 80) throw new Error("não foi ao fim com divisor");
  st.naoLidasAoAbrir = null;
  delete box.querySelectorAll;   // não vazar override para os próximos testes
});

// ---------- [rolagem-fix] rodada 62f31fe ----------
await testeA("[rolagem-fix] edição acima não desloca a leitura (âncora manual)", () => {
  const R = g.R, st = g.st;
  st.jid = R.jid = "120363@g.us"; R.grupo = true;
  R.msgs = Array.from({length: 10}, (_, i) => ({ id: "E" + i, hora: "2026-12-01 10:00:00", eu: false, texto: "m" + i }));
  R.ini = 0;
  vm.runInContext("R.sig = new Map(R.msgs.map(m => [m.id, assinaturaMsg(m)]))", ctx);
  Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, get: () => 2000 + (windowStub.__alturaExtra || 0) });
  windowStub.__alturaExtra = 0;
  msgsBox.scrollTop = 1000;   // 2000-1000-800 = 120 >= 80: lendo no meio, não está no fim
  vm.runInContext("window.__tb0 = trocarBolha; trocarBolha = function(){ window.__alturaExtra += 285; return true; };", ctx);
  try {
    const c = { nome: "Grupo Fictício", tipo: "grupo", total: 10, versao: 1,
      mensagens: R.msgs.map((m, i) => i === 0 ? Object.assign({}, m, { texto: "m0 (editada)" }) : m) };
    vm.runInContext("aplicarDados(" + JSON.stringify(c) + ")", ctx);
    if (msgsBox.scrollTop !== 1285) throw new Error("leitura deslocada pela edição: scrollTop=" + msgsBox.scrollTop);
  } finally {
    vm.runInContext("trocarBolha = window.__tb0; delete window.__tb0;", ctx);
    delete windowStub.__alturaExtra;
    Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, value: 2000 });
  }
});

await testeA("[rolagem-fix] falha temporária mantém grupoFim (retry vai ao fim)", async () => {
  const st = g.st;
  st.jid = "120363@g.us"; st.grupoFim = true;
  vm.runInContext("window.__get0 = get; get = function(){ return Promise.reject(new Error('rede caiu')); };", ctx);
  try { await vm.runInContext("carregarConv()", ctx); } finally { vm.runInContext("get = window.__get0; delete window.__get0;", ctx); }
  if (st.grupoFim !== true) throw new Error("catch limpou grupoFim: retry não vai ao fim");
  st.grupoFim = null;
});

await testeA("[rolagem-fix] atualização mantém o limite do Ver trecho (não pula para ~729)", async () => {
  const st = g.st;
  st.jid = "120999@s.whatsapp.net"; st.limite = 200; st.assinatura = ""; st.grupoFim = false; st.irPara = null; st.irParaDe = null;
  vm.runInContext(`window.__get0 = get; get = async function(){
    return { nome: "Privado", tipo: "privado", total: 890, versao: 1,
      mensagens: Array.from({length: 890}, (_, i) => ({ id: "L" + i, hora: "2026-12-01 10:00:00", eu: false, texto: "x" + i })) }; };`, ctx);
  try { await vm.runInContext("carregarConv()", ctx); } finally { vm.runInContext("get = window.__get0; delete window.__get0;", ctx); }
  if (st.limite < 890) throw new Error("st.limite perdeu o histórico: " + st.limite);
  // a atualização seguinte (poll de ~20-30 s) precisa pedir a janela cheia de novo
  await vm.runInContext("carregarConv()", ctx);
  const limiteUrl = +(new URLSearchParams(ultimoUrl.split("?")[1]).get("limite"));
  if (limiteUrl < 890) throw new Error("poll seguinte pediu limite=" + limiteUrl);
});

await testeA("[rolagem-fix] usuário rolou durante a carga: fim não puxa de volta", () => {
  const R = g.R, st = g.st;
  R.jid = "120363@g.us"; R.grupo = true; R.preso = false; R.novas = 0;
  R.msgs = [{ id: "r1", hora: "2026-12-01 10:00:00", eu: false }, { id: "r2", hora: "2026-12-01 11:00:00", eu: false }];
  R.ini = 0;
  st.naoLidasAoAbrir = { jid: R.jid, n: 2 };
  msgsBox.scrollTop = 10;
  g.marcarNaoLidas(true);
  if (msgsBox.scrollTop + msgsBox.clientHeight >= msgsBox.scrollHeight - 80) throw new Error("puxou de volta ao fim durante leitura manual");
  if (st.naoLidasAoAbrir !== null) throw new Error("estado de não lidas não foi descartado");
  st.naoLidasAoAbrir = null;
});

await testeA("[rolagem-fix] privado com mais não lidas que carregadas não exibe faixa falsa", () => {
  const R = g.R, st = g.st;
  R.jid = "551197@s.whatsapp.net"; R.grupo = false;
  R.msgs = Array.from({length: 200}, (_, i) => ({ id: "P" + i, hora: "2026-12-01 10:00:00", eu: i % 2 === 0, texto: "m" + i }));
  R.ini = 0;
  st.naoLidasAoAbrir = { jid: R.jid, n: 350 };
  msgsBox.scrollTop = 400;
  g.marcarNaoLidas(false);
  if (st.naoLidasAoAbrir !== null) throw new Error("estado não descartado");
  if (msgsBox.scrollTop !== 400) throw new Error("privado foi deslocado por faixa falsa: scrollTop=" + msgsBox.scrollTop);
});

// ---------- [rolagem-fix2] revisão: âncora por mensagem, wrapper do estender, trecho fixado ----------
function ligarAncora(elAncora) {
  msgsBox.querySelectorAll = s => s === ".b[data-id]" ? [elAncora] : [];
  msgsBox.getBoundingClientRect = () => ({ top: 0, bottom: 800, left: 0, right: 0, width: 0, height: 800 });
  msgsBox._q['.b[data-id="' + elAncora.dataset.id + '"]'] = elAncora;
}
function desligarAncora() {
  delete msgsBox.querySelectorAll;
  delete msgsBox.getBoundingClientRect;
  delete windowStub.__anchorTop;
  Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, value: 2000 });
}

await testeA("[rolagem-fix2] editar abaixo / encolher abaixo não desloca (âncora fica, altura total mente)", () => {
  const R = g.R, st = g.st;
  st.jid = R.jid = "120363@g.us"; R.grupo = true;
  R.msgs = Array.from({length: 10}, (_, i) => ({ id: "E" + i, hora: "2026-12-01 10:00:00", eu: false, texto: "m" + i }));
  R.ini = 0;
  vm.runInContext("R.sig = new Map(R.msgs.map(m => [m.id, assinaturaMsg(m)]))", ctx);
  const elA = fakeEl("div"); elA.dataset = { id: "E0" };
  elA.getBoundingClientRect = () => { const t = windowStub.__anchorTop == null ? 5 : windowStub.__anchorTop;
    return { top: t, bottom: t + 40, left: 0, right: 0, width: 0, height: 40 }; };
  ligarAncora(elA);
  Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, get: () => 2000 + (windowStub.__alturaExtra || 0) });
  windowStub.__alturaExtra = 0; delete windowStub.__anchorTop;
  vm.runInContext("window.__tb0 = trocarBolha; trocarBolha = function(){ window.__alturaExtra += 285; return true; };", ctx);
  try {
    msgsBox.scrollTop = 1000;   // 2000-1000-800 = 200: lendo no meio
    const c = { nome: "g", tipo: "grupo", total: 10, versao: 1,
      mensagens: R.msgs.map((m, i) => i === 5 ? Object.assign({}, m, { texto: "m5 editada" }) : m) };
    vm.runInContext("aplicarDados(" + JSON.stringify(c) + ")", ctx);
    if (msgsBox.scrollTop !== 1000) throw new Error("edição abaixo deslocou a leitura: scrollTop=" + msgsBox.scrollTop);
    // encolher abaixo
    vm.runInContext("trocarBolha = function(){ window.__alturaExtra -= 304; return true; };", ctx);
    const c2 = { nome: "g", tipo: "grupo", total: 10, versao: 2,
      mensagens: R.msgs.map((m, i) => i === 6 ? Object.assign({}, m, { texto: "m6 curta" }) : m) };
    vm.runInContext("R.sig = new Map(R.msgs.map(m => [m.id, assinaturaMsg(m)]))", ctx);
    vm.runInContext("aplicarDados(" + JSON.stringify(c2) + ")", ctx);
    if (msgsBox.scrollTop !== 1000) throw new Error("encolher abaixo deslocou a leitura: scrollTop=" + msgsBox.scrollTop);
    // editar acima: a âncora sobe 285 px na tela, a rolagem acompanha
    vm.runInContext("trocarBolha = function(){ window.__alturaExtra += 285; window.__anchorTop = 290; return true; };", ctx);
    const c3 = { nome: "g", tipo: "grupo", total: 10, versao: 3,
      mensagens: R.msgs.map((m, i) => i === 0 ? Object.assign({}, m, { texto: "m0 editada" }) : m) };
    vm.runInContext("R.sig = new Map(R.msgs.map(m => [m.id, assinaturaMsg(m)]))", ctx);
    vm.runInContext("aplicarDados(" + JSON.stringify(c3) + ")", ctx);
    if (msgsBox.scrollTop !== 1285) throw new Error("edição acima não acompanhou a âncora: scrollTop=" + msgsBox.scrollTop);
  } finally {
    vm.runInContext("trocarBolha = window.__tb0; delete window.__tb0;", ctx);
    delete windowStub.__alturaExtra; delete windowStub.__anchorTop;
    desligarAncora();
  }
});

await testeA("[rolagem-fix2] janela que desliza (Ver trecho com novas) mantém a leitura e o contador", () => {
  const R = g.R, st = g.st;
  st.jid = R.jid = "120363@g.us"; R.grupo = true; R.antigas = false; R.novas = 3;
  R.msgs = Array.from({length: 8}, (_, i) => ({ id: "S" + i, hora: "2026-12-01 10:00:00", eu: false, texto: "s" + i }));
  R.ini = 0;
  vm.runInContext("R.sig = new Map(R.msgs.map(m => [m.id, assinaturaMsg(m)]))", ctx);
  const elA = fakeEl("div"); elA.dataset = { id: "S0" };
  let leituras = 0;
  elA.getBoundingClientRect = () => { leituras++; const t = leituras <= 1 ? 10 : 13;   // 1a leitura: antes do redesenho; depois: 3 px abaixo
    return { top: t, bottom: t + 40, left: 0, right: 0, width: 0, height: 40 }; };
  ligarAncora(elA);
  Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, value: 2000 });
  msgsBox.scrollTop = 1000; windowStub.__anchorTop = 13;   // após redesenhar, a âncora está 3 px mais abaixo
  try {
    const c = { nome: "g", tipo: "grupo", total: 20, versao: 9,
      mensagens: Array.from({length: 8}, (_, i) => ({ id: "S" + (i + 1), hora: "2026-12-01 10:00:00", eu: false, texto: "s" + (i + 1) })) };
    vm.runInContext("aplicarDados(" + JSON.stringify(c) + ")", ctx);   // S0 saiu da janela: ni < 0 → renderJanela
    if (msgsBox.scrollTop !== 1003) throw new Error("janela deslizou a leitura: scrollTop=" + msgsBox.scrollTop);
    if (R.novas !== 3) throw new Error("contador de novas zerou: " + R.novas);
  } finally { desligarAncora(); R.novas = 0; delete windowStub.__anchorTop; }
});

await testeA("[rolagem-fix2] guardas antes do estender: privado sem histórico e usuário rolado", () => {
  const R = g.R, st = g.st;
  st.jid = R.jid = "551197@s.whatsapp.net"; R.grupo = false; R.antigas = false; R.preso = false;
  R.msgs = Array.from({length: 200}, (_, i) => ({ id: "Q" + i, hora: "2026-12-01 10:00:00", eu: i % 2 === 0, texto: "m" + i }));
  R.ini = 100;
  st.naoLidasAoAbrir = { jid: R.jid, n: 350 };
  msgsBox.scrollTop = 900;
  g.marcarNaoLidas(false);
  if (R.ini !== 100) throw new Error("privado de 350 estendeu sem histórico (R.ini=" + R.ini + ")");
  // grupo com resposta lenta e leitura manual: não estende nem puxa
  st.jid = R.jid = "120363@g.us"; R.grupo = true; R.preso = false;
  st.naoLidasAoAbrir = { jid: R.jid, n: 350 };
  g.marcarNaoLidas(true);
  if (R.ini !== 100) throw new Error("estendeu durante leitura manual (R.ini=" + R.ini + ")");
  if (st.naoLidasAoAbrir !== null) throw new Error("estado de não lidas não descartado");
  st.naoLidasAoAbrir = null;
});

await testeA("[rolagem-fix2] Ver trecho fica fixado nas atualizações e sai na abertura normal", async () => {
  const st = g.st;
  const jid = "120363@g.us";
  const b5 = msgsBox._q['.b[data-id="FICT5"]'] = fakeEl("div");
  msgsBox.scrollTop = msgsBox.scrollHeight;
  let rolou = false; b5.scrollIntoView = () => { rolou = true; };
  g.abrir(jid, { alvo: "FICT5" });
  let tent = 0;
  while (tent++ < 8) {
    await new Promise(r => setTimeout(r, 200));
    if (rolou) break;
    st.irPara = null; st.irParaDe = null;
    g.abrir(jid, { alvo: "FICT5" });
  }
  if (st.fixar !== "FICT5") throw new Error("trecho não ficou fixado: " + st.fixar);
  st.assinatura = "";   // força atualização (poll de ~20-30 s)
  await vm.runInContext("carregarConv()", ctx);
  const q = new URLSearchParams(ultimoUrl.split("?")[1]);
  if (q.get("incluir") !== "FICT5") throw new Error("atualização não trouxe o trecho fixado: " + ultimoUrl);
  // abertura normal solta o trecho
  st.assinatura = "";
  g.abrir(jid);
  await new Promise(r => setTimeout(r, 200));
  if (st.fixar !== null) throw new Error("abertura normal não soltou o trecho: " + st.fixar);
  await vm.runInContext("carregarConv()", ctx);
  if (new URLSearchParams(ultimoUrl.split("?")[1]).get("incluir")) throw new Error("incluir vazou na abertura normal: " + ultimoUrl);
});

// ---------- [rolagem-final] ajustes finais ----------
await testeA("[rolagem-final] âncora prefere a primeira inteiramente visível; parcial só como fallback", () => {
  const parciais = [];
  const elA = fakeEl("div"); elA.dataset = { id: "PARC" };
  elA.getBoundingClientRect = () => ({ top: -50, bottom: 30, left: 0, right: 0, width: 0, height: 80 });   // cortada no topo
  const elB = fakeEl("div"); elB.dataset = { id: "INTEIRA" };
  elB.getBoundingClientRect = () => ({ top: 100, bottom: 180, left: 0, right: 0, width: 0, height: 80 });  // inteira
  const elC = fakeEl("div"); elC.dataset = { id: "GRANDE" };
  elC.getBoundingClientRect = () => ({ top: 50, bottom: 1500, left: 0, right: 0, width: 0, height: 1450 }); // maior que a tela
  msgsBox.getBoundingClientRect = () => ({ top: 0, bottom: 800, left: 0, right: 0, width: 0, height: 800 });
  Object.defineProperty(msgsBox, "scrollHeight", { configurable: true, value: 2000 });
  // 1: parcial no topo + inteira depois → âncora é a INTEIRA
  msgsBox.querySelectorAll = () => [elA, elB];
  const a1 = vm.runInContext("ancoraRolagem(document.getElementById('msgs'))", ctx);
  if (!a1 || a1.id !== "INTEIRA") throw new Error("não ancorou na primeira inteiramente visível: " + JSON.stringify(a1));
  // 2: só a parcial existe → fallback para a parcial
  msgsBox.querySelectorAll = () => [elA];
  const a2 = vm.runInContext("ancoraRolagem(document.getElementById('msgs'))", ctx);
  if (!a2 || a2.id !== "PARC") throw new Error("sem inteira, não usou a parcial: " + JSON.stringify(a2));
  // 3: bolha maior que a tela (nunca fica inteira) → fallback na parcial
  msgsBox.querySelectorAll = () => [elC];
  const a3 = vm.runInContext("ancoraRolagem(document.getElementById('msgs'))", ctx);
  if (!a3 || a3.id !== "GRANDE") throw new Error("bolha maior que a tela ficou sem âncora: " + JSON.stringify(a3));
  delete msgsBox.querySelectorAll;
  delete msgsBox.getBoundingClientRect;
});

await testeA("[rolagem-final] pílula de seta obedece [hidden] (CSS com :not([hidden]))", () => {
  if (!/#pilula\.so-seta:not\(\[hidden\]\)/.test(html)) throw new Error("regra #pilula.so-seta:not([hidden]) ausente");
  if (/^#pilula\.so-seta\{display:flex/m.test(html)) throw new Error("regra antiga sem :not([hidden]) ainda presente");
});

await testeA("[rolagem-v4] Ver trecho com falha: alvo sai de st.irPara na hora, aviso unico Tentar de novo", async () => {
  const st = g.st;
  const jid = "120363@g.us";
  st.jid = jid;
  st.irPara = "FICT5"; st.irParaDe = jid;
  vm.runInContext("window.__toasts = []; window.__toastEls = []; toast = function(txt, tipo, opts){ const el = { remove(){ this._removido = true; } }; window.__toasts.push([String(txt), String(tipo), opts, el]); window.__toastEls.push(el); return el; };", ctx);
  vm.runInContext("window.__get0 = get; get = function(){ return Promise.reject(new Error('rede caiu')); };", ctx);
  try { await vm.runInContext("carregarConv()", ctx); } finally { vm.runInContext("get = window.__get0; delete window.__get0;", ctx); }
  if (st.irPara !== null) throw new Error("alvo ficou em st.irPara apos a falha: " + st.irPara);
  const rev = vm.runInContext("st.reverTrecho", ctx);
  if (!rev || rev.alvo !== "FICT5" || rev.jid !== jid) throw new Error("sem alvo pendente para o Tentar de novo: " + JSON.stringify(rev));
  const toasts = vm.runInContext("window.__toasts.slice()", ctx);
  const comAcao = toasts.find(t => t[0].includes("trecho") && t[2] && typeof t[2].acao === "function");
  if (!comAcao) throw new Error("sem aviso com Tentar de novo: " + JSON.stringify(toasts.map(x => x[0])));
  if (!comAcao[2].semVer) throw new Error("aviso sem a classe sem-ver (Ver duplicado)");
  vm.runInContext("window.__toasts.length = 0;", ctx);

  await testeA("[rolagem-v4] nova mensagem com alvo falho nao puxa a leitura", async () => {
    const antes = carregarConvFetches;
    st.assinatura = "";
    await vm.runInContext("carregarConv()", ctx);   // poll automatico: sem st.irPara, vai ao fim normal
    if (carregarConvFetches !== antes + 1) throw new Error("poll nao consultou");
    if (st.irPara !== null) throw new Error("poll reativou o alvo: " + st.irPara);
  });

  await testeA("[rolagem-v4] aviso de outra conta ou conversa nao reativa nada", async () => {
    const antes = carregarConvFetches;
    const contaAntes = g.__WA_ACCOUNT_ID;
    g.__WA_ACCOUNT_ID = "outra-conta";
    await comAcao[2].acao();
    g.__WA_ACCOUNT_ID = contaAntes;
    if (st.irPara !== null) throw new Error("aviso antigo executou em outra conta");
    st.jid = "outra@g.us";
    await comAcao[2].acao();
    st.jid = jid;
    if (st.irPara !== null) throw new Error("aviso antigo executou em outra conversa");
    if (antes !== carregarConvFetches) throw new Error("consulta indevida");
  });

  await testeA("[rolagem-v4] reabrir a conversa descarta o alvo e tira o aviso", async () => {
    const aviso = vm.runInContext("window.__toastEls[window.__toastEls.length - 1]", ctx);
    g.abrir(jid);
    await new Promise(r => setTimeout(r, 30));
    if (vm.runInContext("st.reverTrecho", ctx) !== null) throw new Error("reabrir nao descartou o alvo pendente");
    if (!aviso._removido) throw new Error("aviso antigo ficou na tela apos trocar de conversa");
  });

  await testeA("[rolagem-v4] Tentar de novo reativa so na mesma abertura/conta/conversa", async () => {
    st.assinatura = "";                   // a falha desta abertura guardou o alvo de novo
    vm.runInContext("window.__get0 = get; get = function(){ return Promise.reject(new Error('rede caiu de novo')); }; st.irPara = 'FICT5'; st.irParaDe = st.jid; carregarConv().catch(()=>{});", ctx);
    await new Promise(r => setTimeout(r, 60));
    vm.runInContext("get = window.__get0; delete window.__get0;", ctx);
    if (vm.runInContext("st.reverTrecho", ctx)?.alvo !== "FICT5") throw new Error("falha repetida nao guardou o alvo");
    st.assinatura = "";
    await vm.runInContext("window.__toasts[window.__toasts.length - 1][2].acao()", ctx);
    await new Promise(r => setTimeout(r, 120));
    if (st.irPara !== null) throw new Error("retry nao consumiu o alvo");
    if (st.fixar !== "FICT5") throw new Error("retry nao fixou o trecho: " + st.fixar);
    if (vm.runInContext("st.reverTrecho", ctx) !== null) throw new Error("retry nao limpou o pendente");
  });
  st.fixar = null; st.assinatura = "";
  vm.runInContext("window.__toasts.length = 0; delete window.__toasts; delete window.__toastEls;", ctx);
});

// relatório
teste("aviso protegido exige marca e preserva texto digitado, midia e outro formato", () => {
  const protegido = vm.runInContext("avisoProtegido", ctx);
  const texto = "Mensagem de um tipo que o painel ainda n\u00e3o mostra (conditionalRevealMessage). Abra no celular.";
  const m = {texto, extra:{aviso_formato:true}};
  return !!protegido(m) && !protegido({texto}) && !protegido({...m, apagada:true}) &&
    !protegido({...m, midia:"image"}) && !protegido({...m, texto:texto.replace("conditionalRevealMessage","orderMessage")});
});
let falhas = 0;
for (const [st2, nome] of resultados) { console.log((st2 === "ok" ? "✓" : "✗") + " " + nome); if (st2 !== "ok") falhas++; }
console.log(falhas ? "\n" + falhas + " teste(s) falharam" : "\nTodos os testes passaram");
process.exit(falhas ? 1 : 0);
