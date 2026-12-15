import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import assert from "node:assert/strict";

const htmlPath = path.resolve("painel/index.html");
const html = fs.readFileSync(htmlPath, "utf8");

// Extrai o script de módulos adicionado ao final do body
const match = html.match(/<script>\s*\(\(\) => \{\s*const MODULOS_DEF = [\s\S]*?<\/script>\s*<\/body>/);
assert.ok(match, "Bloco de script de módulos não encontrado em painel/index.html");
const scriptCode = match[0].replace(/^<script>/, "").replace(/<\/script>\s*<\/body>$/, "");

// Verifica presença da seção Configurações > Módulos no HTML
assert.ok(html.includes('id="cfg-sec-modulos"'), "Seção cfg-sec-modulos ausente");
assert.ok(html.includes('id="cfg-modulos-lista"'), "Lista cfg-modulos-lista ausente");
assert.ok(html.includes("window.__moduloPermitidoPorAba"), "Bloqueio em selecionarSecaoPainel ausente");

// Simula DOM mínimo para testar comportamento real do script
const ids = [
  "aba-inicio", "aba-conversas", "aba-configuracoes",
  "aba-crm", "aba-prospeccao", "aba-hotel", "aba-contatos", "aba-agenda",
  "aba-estoque", "aba-financeiro", "aba-automacoes", "aba-marketing",
  "aba-relatorios", "aba-agentes", "aba-mapas", "aba-pergunte-ia",
  "menu-crm", "crm-contact", "cfg-modulos-lista", "cfg-modulos-aviso"
];

function makeEl(id){
  const attrs = {};
  const classes = new Set();
  return {
    id,
    hidden: false,
    disabled: false,
    checked: true,
    innerHTML: "",
    textContent: "",
    classList: {
      toggle: (c, v) => (v ? classes.add(c) : classes.delete(c)),
      contains: c => classes.has(c),
      add: c => classes.add(c),
      delete: c => classes.delete(c)
    },
    setAttribute: (k, v) => { attrs[k] = String(v); },
    getAttribute: k => attrs[k] ?? null,
    removeAttribute: k => { delete attrs[k]; },
    querySelectorAll: () => [],
    closest: () => null
  };
}

const elements = Object.fromEntries(ids.map(id => [id, makeEl(id)]));
const toasts = [];
const posts = [];
const secoesSelecionadas = [];
let postShouldFail = false;

const listeners = {};
const sandbox = {
  window: null,
  document: {
    getElementById: id => elements[id] || null,
    addEventListener: (ev, fn) => { listeners[ev] = fn; }
  },
  location: { href: "http://localhost/?modulo=hotel", pathname: "/", search: "?modulo=hotel", hash: "" },
  history: { state: null, replaceState: (_s, _t, url) => { sandbox.location.href = "http://localhost" + url; } },
  URL,
  toast: (msg, tipo) => toasts.push({ msg, tipo }),
  selecionarSecaoPainel: id => {
    if (!sandbox.window.__moduloPermitidoPorAba(id)) id = "aba-conversas";
    secoesSelecionadas.push(id);
  },
  get: async () => ({
    success: true,
    modulos: { crm: true, prospeccao: true, hotel: false, contatos: true, agenda: true, estoque: true, financeiro: true, automacoes: true, campanhas: true, relatorios: true, agentes: true, mapas: true, ia: true },
    gerir: true
  }),
  post: async (url, body) => {
    posts.push({ url, body });
    if (postShouldFail) throw new Error("Falha simulada");
    return { success: true, modulos: { ...sandbox.window.__modulosAtivos, [body.modulo]: body.ativo }, gerir: true };
  }
};
sandbox.window = sandbox;
sandbox.window.addEventListener = (ev, fn) => { listeners["win:" + ev] = fn; };

vm.runInNewContext(scriptCode, sandbox);

// Aguarda promise de carregarModulosPainel
await new Promise(r => setTimeout(r, 20));

// 1. Hotel desligado pelo GET inicial
assert.equal(elements["aba-hotel"].hidden, true, "aba-hotel deve ficar oculta");
assert.equal(elements["aba-hotel"].disabled, true, "aba-hotel deve ficar desabilitada");
assert.equal(elements["aba-crm"].hidden, false, "aba-crm deve permanecer visível");
assert.equal(elements["aba-inicio"].hidden, false, "aba-inicio nunca desliga");
assert.equal(elements["aba-conversas"].hidden, false, "aba-conversas nunca desliga");
assert.equal(elements["aba-configuracoes"].hidden, false, "aba-configuracoes nunca desliga");

// 2. URL ?modulo=hotel foi limpa
assert.ok(!sandbox.location.href.includes("modulo=hotel"), "URL com módulo desligado deve ser limpa");

// 3. Bloqueio de navegação para módulo desligado
assert.equal(sandbox.window.__moduloPermitidoPorAba("aba-hotel"), false);
assert.equal(sandbox.window.__moduloPermitidoPorAba("aba-configuracoes"), true);
assert.equal(sandbox.window.__moduloPermitidoPorAba("aba-inicio"), true);
sandbox.selecionarSecaoPainel("aba-hotel");
assert.equal(secoesSelecionadas.at(-1), "aba-conversas", "Módulo desligado deve redirecionar para aba-conversas");

// 4. Renderização de Configurações > Módulos com 13 switches
const switches = [];
elements["cfg-modulos-lista"].querySelectorAll = () => switches;
sandbox.window.__renderizarCfgModulos();
const rendered = elements["cfg-modulos-lista"].innerHTML;
for (const id of ["crm","prospeccao","hotel","contatos","agenda","estoque","financeiro","automacoes","campanhas","relatorios","agentes","mapas","ia"]) {
  assert.ok(rendered.includes(`data-modulo-id="${id}"`), `Switch para ${id} deve existir`);
}

// 5. Permissão gerir=false desabilita controles e mostra aviso
sandbox.window.aplicarModulosPainel({ hotel: false }, false);
sandbox.window.__renderizarCfgModulos();
assert.equal(elements["cfg-modulos-aviso"].hidden, false, "Aviso de permissão deve aparecer quando gerir=false");
assert.ok(elements["cfg-modulos-lista"].innerHTML.includes("disabled"), "Switches devem ficar desabilitados quando gerir=false");

assert.ok(html.includes('["modulos", "Módulos", "cfg-grid"'));
assert.ok(html.includes("then(window.__aguardarModulos).then(()=>abaHotel.click())"));
const hotel = makeEl("hotel");
hotel.setAttribute("data-modulo-id","hotel");
switches.push(hotel);
sandbox.aplicarModulosPainel({hotel:false},true);
sandbox.__renderizarCfgModulos();
hotel.checked = true;
await hotel.onchange();
assert.equal(posts.length,1);
assert.equal(elements["aba-hotel"].hidden,false);
postShouldFail = true;
hotel.checked = false;
await hotel.onchange();
assert.equal(hotel.checked,true);
assert.equal(elements["aba-hotel"].hidden,false);
const getOriginal = sandbox.get;
sandbox.get = async () => {throw new Error("offline")};
await sandbox.carregarModulosPainel();
assert.equal(sandbox.__modulosGerir,false);
assert.equal(elements["cfg-modulos-lista"].innerHTML,"");
assert.match(elements["cfg-modulos-aviso"].textContent,/consultar/);
assert.equal(sandbox.__moduloPermitidoPorAba("aba-hotel"),false);
let liberar;
sandbox.get = () => new Promise(r => liberar=r);
const pendente = sandbox.carregarModulosPainel();
for(const aba of ["aba-hotel","aba-crm","aba-financeiro","aba-agenda"]){
  let parou=false;
  listeners["win:click"]({target:{closest:sel=>sel.includes(".agenda-nav")?elements[aba]:null},preventDefault(){},stopImmediatePropagation(){parou=true;}});
  assert.ok(parou,aba);
}
liberar(await getOriginal());
await pendente;
sandbox.get = getOriginal;
await sandbox.carregarModulosPainel();
assert.equal(elements["aba-hotel"].hidden,true);
assert.equal(sandbox.__modulosGerir,true);
// Atalhos criados depois da consulta inicial seguem o estado da conta.
sandbox.document.documentElement = makeEl("root");
const rootClasses = sandbox.document.documentElement.classList;
for (const id of ["crm","automacoes","estoque","financeiro"]) {
  sandbox.aplicarModulosPainel({[id]:false},true);
  assert.equal(rootClasses.contains("sem-" + id),true);
  assert.ok(html.includes("html.sem-" + id + " "));
  sandbox.aplicarModulosPainel({[id]:true},true);
  assert.equal(rootClasses.contains("sem-" + id),false);
}
// Contratação e preferência local têm estados diferentes.
const convite = elements["convite-plano"] = makeEl("convite-plano");
convite.showModal = () => { convite.open = true; };
for(const id of ["convite-nome","convite-whatsapp","convite-texto","convite-selo"]) elements[id] = makeEl(id);
sandbox.get = async () => ({...(await getOriginal()), contratados:["crm","tarefas","contatos","agenda","ia","oficial"]});
await sandbox.carregarModulosPainel();
assert.equal(elements["aba-hotel"].hidden,false);
assert.equal(elements["aba-hotel"].disabled,false);
assert.equal(elements["aba-hotel"].classList.contains("modulo-pago"),true);
assert.ok(elements["cfg-modulos-lista"].innerHTML.includes('data-contratar="hotel"'));
let interceptado=false;
listeners["win:click"]({target:{closest:s=>s.includes(".agenda-nav")?elements["aba-hotel"]:null},
  preventDefault(){},stopImmediatePropagation(){interceptado=true;}});
assert.ok(interceptado && convite.open);
assert.equal(elements["convite-nome"].textContent,"Hotel");
const mensagem = () => new URL(elements["convite-whatsapp"].href).searchParams.get("text");
assert.equal(mensagem(),"Olá, quero contratar o módulo Hotel no Mark CRM.");
for(const [erro, termo] of [
  ["Seu plano inclui 1 usuário.", "usuários"], ["Sua conta inclui 500 contatos.", "contatos"],
  ["Seu plano inclui 2 agendas.", "agendas"], ["Seu plano inclui 1 número de WhatsApp.", "números de WhatsApp"],
  ["O armazenamento da conta atingiu o limite ou não comporta este arquivo.", "armazenamento"],
  ["Seu plano inclui 3 buscas mensais.", "buscas mensais de Prospecção"]
]){
  convite.open = false;
  sandbox.oferecerAmpliacao(erro+" Informação privada.");
  assert.ok(convite.open);
  assert.equal(mensagem(), "Olá, quero ampliar o limite de "+termo+" no Mark CRM.");
}
convite.open=false;
sandbox.oferecerAmpliacao("limite de uso da OpenAI atingido");
assert.ok(!convite.open);
sandbox.get = getOriginal;
await sandbox.carregarModulosPainel();
assert.equal(elements["aba-hotel"].classList.contains("modulo-pago"),false);
assert.equal(elements["aba-hotel"].hidden,true);
console.log("test_modulos_cfg.mjs: OK");
