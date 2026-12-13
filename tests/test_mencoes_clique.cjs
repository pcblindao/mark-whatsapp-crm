const assert=require("node:assert/strict"),html=require("node:fs").readFileSync("painel/index.html","utf8");
const st={jid:"1@g.us"},infoGrupo=new Map(),selAtiva=false,id="100000000000003",tel="5511999999999",lid=id+"@lid",pn=tel+"@s.whatsapp.net";
let result,chat,ps=[];
const window={conversarNumero:n=>result=n},chatInfo=j=>j===chat,abrir=j=>result=j,toast=m=>result=m,get=async()=>({participants:ps}),esc=String;
eval(html.slice(html.indexOf("function realcarMencoes("),html.indexOf('$("#msgs").addEventListener("click", e => {',html.indexOf("async function conversarMencao"))));
async function clicar(telefone,esperado){
 result=null;
 await conversarMencao({dataset:{mencao:id,jidMarcado:lid,telMarcado:telefone},isConnected:true});
 assert.equal(result,esperado);
}
(async()=>{
 assert.match(realcarMencoes("@"+id,{[id]:"Teste"},true,{[id]:{jid:lid,telefone:tel}}),/data-tel-marcado="5511999999999"/);
 chat=pn;await clicar(tel,pn);
 chat=lid;await clicar(tel,lid);
 chat=null;await clicar(tel,tel);
 infoGrupo.set(st.jid,{participants:[]});ps=[{jid:lid,phone:tel}];await clicar("",tel);
 infoGrupo.clear();ps=[{jid:lid}];await clicar("","Sem telefone ou conversa anterior para abrir o privado deste contato.");
 infoGrupo.clear();ps=null;await clicar("","Não foi possível consultar o contato. Tente novamente.");
})().catch(e=>{console.error(e);process.exitCode=1});
