import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const repoRoot = path.resolve(import.meta.dirname, "..");
const indexHtml = fs.readFileSync(path.join(repoRoot, "painel", "index.html"), "utf8");

// Extrai avisoProtegido(m) real de painel/index.html
const matchAviso = indexHtml.match(/function avisoProtegido\(m\)\{[\s\S]*?\n\}/);
assert.ok(matchAviso, "Função avisoProtegido(m) não encontrada em painel/index.html");

const ctx = {
  st: { porId: new Map() },
};
vm.createContext(ctx);
vm.runInContext(matchAviso[0], ctx);

for (const nome of ["textoAviso", "textoCitacao", "buscarConv"]) {
  const inicio = indexHtml.indexOf("function " + nome + "(");
  assert.ok(inicio >= 0, nome);
  vm.runInContext(indexHtml.slice(inicio, indexHtml.indexOf("\nfunction ", inicio)), ctx);
}

const msgProtegidaAntiga = {
  id: "msg-prot-1",
  texto: "Mensagem de um tipo que o painel ainda não mostra (conditionalRevealMessage). Abra no celular.",
  extra: { aviso_formato: true },
  apagada: false,
  midia: "",
};

const msgProtegidaNova = {
  id: "msg-prot-2",
  texto: "Mensagem com conteúdo protegido. Abra no celular.",
  extra: { aviso_formato: true },
  apagada: false,
  midia: "",
};

const msgOutroFormato = {
  id: "msg-order-1",
  texto: "Mensagem de um tipo que o painel ainda não mostra (orderMessage). Abra no celular.",
  extra: { aviso_formato: true },
  apagada: false,
  midia: "",
};

const msgNormal = {
  id: "msg-norm-1",
  texto: "Bom dia! Tudo certo com a reserva.",
  extra: null,
  apagada: false,
  midia: "",
};

// 1. avisoProtegido(m)
assert.equal(ctx.avisoProtegido(msgProtegidaAntiga), true);
assert.equal(ctx.avisoProtegido(msgProtegidaNova), true);
assert.equal(ctx.avisoProtegido(msgOutroFormato), false);
assert.equal(ctx.avisoProtegido(msgNormal), false);
assert.equal(ctx.avisoProtegido({ ...msgProtegidaNova, apagada: true }), false);
assert.equal(ctx.avisoProtegido({ ...msgProtegidaNova, midia: "image" }), false);

// 2. textoAviso(m)
assert.equal(ctx.textoAviso(msgProtegidaAntiga), "Conteúdo protegido. Abra no celular.");
assert.equal(ctx.textoAviso(msgProtegidaNova), "Conteúdo protegido. Abra no celular.");
assert.equal(ctx.textoAviso(msgOutroFormato), msgOutroFormato.texto);
assert.equal(ctx.textoAviso(msgNormal), msgNormal.texto);

// 3. Busca em mensagens usando textoAviso(m)
const mensagens = [msgProtegidaAntiga, msgProtegidaNova, msgOutroFormato, msgNormal];
ctx.R = {msgs:mensagens};
ctx.bc = {};
ctx.mostrarAchado = () => {};
ctx.normTxt = s => s.toLowerCase();
const buscar = termo => {
  ctx.$ = () => ({value:termo});
  ctx.buscarConv();
  return mensagens.filter(m => ctx.bc.res.includes(m.id));
};

assert.deepEqual(
  buscar("conditionalRevealMessage").map((m) => m.id),
  [],
  "Busca não deve expor nome técnico conditionalRevealMessage"
);
assert.deepEqual(
  buscar("Conteúdo protegido").map((m) => m.id),
  ["msg-prot-1", "msg-prot-2"]
);
assert.deepEqual(
  buscar("reserva").map((m) => m.id),
  ["msg-norm-1"]
);

// 4. textoCitacao(citacao) usando st.porId e preservando digitados
ctx.st.porId.set(msgProtegidaAntiga.id, msgProtegidaAntiga);
ctx.st.porId.set(msgNormal.id, msgNormal);

assert.equal(
  ctx.textoCitacao({ id: "msg-prot-1", texto: msgProtegidaAntiga.texto }),
  "Conteúdo protegido. Abra no celular."
);
assert.equal(
  ctx.textoCitacao({ id: "msg-norm-1", texto: "Bom dia! Tudo certo com a reserva." }),
  "Bom dia! Tudo certo com a reserva."
);
assert.equal(
  ctx.textoCitacao({ id: "inexistente", texto: "Texto digitado pelo usuário" }),
  "Texto digitado pelo usuário"
);
assert.equal(
  ctx.textoCitacao({ texto: "Citação manual sem id" }),
  "Citação manual sem id"
);

ctx.st.porId.set("digitado", {texto:msgProtegidaAntiga.texto});
assert.equal(ctx.textoCitacao({id:"digitado",texto:msgProtegidaAntiga.texto}), msgProtegidaAntiga.texto);
console.log("OK avisos, busca e citações");

// Shift+clique ignora o aviso recolhido, mesmo que ainda exista no histórico.
const inicioSelecao = indexHtml.indexOf("function selIntervalo(");
const fimSelecao = indexHtml.indexOf('\n$("#msgs").addEventListener', inicioSelecao);
assert.ok(inicioSelecao >= 0 && fimSelecao > inicioSelecao);
ctx.selMsg = id => mensagens.find(m => m.id === id);
ctx.selPode = () => true;
ctx.selMsgs = new Set();
ctx.SEL_MAX = 20;
ctx.$ = () => ({querySelectorAll: seletor => {
  assert.match(seletor, /aviso-recolhido/);
  return [{dataset:{id:msgProtegidaNova.id}}];
}});
vm.runInContext(indexHtml.slice(inicioSelecao, fimSelecao), ctx);
assert.equal(ctx.selIntervalo(msgNormal.id, msgProtegidaAntiga.id), true);
assert.deepEqual([...ctx.selMsgs], [msgProtegidaAntiga.id, msgOutroFormato.id, msgNormal.id]);
console.log("OK intervalo com aviso recolhido");
