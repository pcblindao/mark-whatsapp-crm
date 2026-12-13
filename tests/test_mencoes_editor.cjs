const assert = require("node:assert/strict"), fs = require("node:fs");
const html = fs.readFileSync("painel/index.html","utf8");
const t = {value:"",selectionStart:0,setSelectionRange(i){this.selectionStart=i},focus(){}};
const st={jid:"1@g.us"}, window={__WA_ACCOUNT_ID:1}, $=()=>t;
let mencoes=[],popMenc;
function fecharMencoes(){}
function ajustarTexto(){}
function bloco(start,end){const i=html.indexOf(start);return html.slice(i,html.indexOf(end,i))}
let historicoMencao;
eval(bloco("function registrarMencoes",'$("#texto").addEventListener')+
     bloco("function escolherMencao",'$("#texto").addEventListener')+
     bloco("function aplicarMencoes","// ---------- busca em todas"));
function editar(valor,pos=valor.length){t.value=valor;t.selectionStart=pos;atualizarTrechosMencao(t)}
function marcar(name,id){
  editar(t.value+"@");
  popMenc={lista:[{name,jid:id+"@lid"}],ini:t.value.length-1,antes:t.value,jid:st.jid,conta:window.__WA_ACCOUNT_ID};
  escolherMencao(0);
}
function conferir(texto,...ids){
  assert.deepEqual(aplicarMencoes(t.value.trimEnd()),{texto,jids:ids.map(id=>id+"@lid")});
  editar("");
}
marcar("Ana",1);marcar("Ana Paula",2);conferir("@1 @2",1,2);
marcar("Ana",1);marcar("Ana",2);conferir("@1 @2",1,2);
marcar("Ana",1);marcar("Ana",2);editar("@Ana ",0);conferir("@2",2);
marcar("Ana",1);marcar("Ana",2);editar("@Ana ",5);conferir("@1",1);
marcar("Ana",1);editar("Oi "+t.value,3);conferir("Oi @1",1);
marcar("Ana",1);editar("@Anita ",6);conferir("@Anita");
editar("@Ana ");marcar("Ana",2);conferir("@Ana @2",2);
marcar("Ana",1);marcar("Ana",1);conferir("@1 @1",1);
marcar("Ana",1);window.__WA_ACCOUNT_ID=2;conferir("@Ana");
marcar("Ana",1);editar("@Anabela ",8);conferir("@Anabela");

function corrigir(valor){
  assert.equal(prepararEdicaoMencoes(t.value,valor),true);
  editar(valor);
}
editar("nos vamos falar com ");marcar("Bruno Exemplo",2);
corrigir("nós vamos falar com @Bruno Exemplo.");conferir("nós vamos falar com @2.",2);
marcar("Ana",1);marcar("Ana",2);
corrigir("*@Ana* _@Ana_");conferir("*@1* _@2_",1,2);
marcar("Ana",1);editar("@Ana importante");corrigir("@Ana *importante*");conferir("@1 *importante*",1);
marcar("Ana",1);assert.equal(prepararEdicaoMencoes(t.value,"@Anabela"),false);conferir("@1",1);
marcar("Ana",1);marcar("Ana",2);assert.equal(prepararEdicaoMencoes(t.value,"@Ana"),false);conferir("@1 @2",1,2);
function historico(valor,tipo="historyUndo"){
  t.value=valor;t.selectionStart=valor.length;atualizarTrechosMencao(t,tipo);
}
editar("nos ");marcar("Bruno",2);corrigir("nós @Bruno.");historico("nos @Bruno ");conferir("nos @2",2);
editar("nos ");marcar("Bruno",2);corrigir("nós @Bruno.");historico("nos @Bruno ");historico("nós @Bruno.","historyRedo");conferir("nós @2.",2);
marcar("Ana",1);marcar("Ana",2);editar("");historico("@Ana @Ana ");conferir("@1 @2",1,2);
marcar("Ana",1);editar("");editar("@Ana ");conferir("@Ana");
marcar("Ana",1);editar("");window.__WA_ACCOUNT_ID=3;historico("@Ana ");conferir("@Ana");
historico("@Ana ");conferir("@Ana");
