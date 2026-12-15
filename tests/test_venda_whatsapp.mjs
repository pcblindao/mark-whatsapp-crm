import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";

const ler = path => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const script = (ctx, nome) => vm.runInNewContext(ler("site/assets/cadastro-" + nome + ".js"), ctx);
function campo(dados={}) {
  return {
    validity: {valid:true},
    addEventListener(ev, fn){ this[ev] = fn; },
    setAttribute(k,v){this[k] = v;},
    removeAttribute(k){delete this[k];},
    ...dados
  };
}
function texto(a) {
  const u = new URL(a.href);
  assert.equal(u.origin + u.pathname, "https://wa.me/5511970530923");
  assert.deepEqual([...u.searchParams.keys()], ["text"]);
  return u.searchParams.get("text").replaceAll("\u00a0"," ");
}

test("simulação envia itens selecionados, mensalidade e implementação separada", () => {
  const usuario = campo({type:"number",value:"2",dataset:{centavos:"1990",item:"usuario"},
    closest:()=>({querySelector:()=>({firstChild:{textContent:"Usuário extra"}})})});
  const item = campo({type:"checkbox",checked:true,dataset:{centavos:"2990",item:"financeiro"},
    closest:()=>null,getAttribute:()=>"Incluir Financeiro & fiscal"});
  const impl = campo({add(){},value:"",selectedOptions:[{text:"Básica"}]});
  const a = campo();
  const elementos = {"[data-exemplo]":campo(),"[data-total]":{},"[data-escolhas]":{},
    "[data-implementacao]":impl,"[data-avulso]":{},".uso-cta":a};
  const raiz = {querySelectorAll:()=>[usuario,item],querySelector:k=>elementos[k]};
  const ctx = {URLSearchParams, location:{search:""},document:{
    getElementById:()=>null, querySelectorAll:s=>s==="[data-simulador]"?[raiz]:[]
  }};
  script(ctx,"whatsapp");
  script(ctx,"planos");
  assert.match(texto(a),/2 × Usuário extra\n1 × Financeiro & fiscal\nTotal mensal: R\$ 69,70$/);
  impl.value="39700"; impl.change();
  assert.match(texto(a),/69,70\nImplementação Básica \(pagamento único\): R\$ 397,00$/);
  impl.value="consulta"; impl.selectedOptions[0].text="Personalizada"; impl.change();
  assert.match(texto(a),/Personalizada .*Sob consulta$/);
  usuario.validity.valid=false; usuario.input();
  assert.equal(a.href,undefined);
  usuario.validity.valid=true;
  impl.value=""; impl.change();
  const exemplo = elementos["[data-exemplo]"];
  exemplo.value="solo"; exemplo.change();
  assert.match(texto(a),/conta grátis.*\nTotal mensal: R\$ 0,00$/);
  assert.doesNotMatch(texto(a),/Financeiro|Implementação/);
});

test("assinatura anterior preserva preços e não encaminha dados privados nem solicita fatura", () => {
  const a=campo(), form=campo(), disco=campo({valueAsNumber:2});
  const ids={"assinar-whatsapp":a,planos:form,whatsapp_extra:campo({valueAsNumber:1}),armazenamento_extra:disco,total:{},"fim-teste":{}};
  const ctx={URLSearchParams,history:{replaceState(){}},location:{search:"?conta=privada&teste=expirado",hash:"#chave=privada"},
    document:{querySelectorAll:()=>[],getElementById:k=>ids[k]}};
  script(ctx,"whatsapp");
  script(ctx,"planos-legado");
  assert.equal(ids["fim-teste"].hidden,false);
  assert.match(texto(a),/Essencial.*\n1 × número de WhatsApp adicional\n2 × bloco de 10 GB\nTotal mensal: R\$ 203,80$/);
  assert.doesNotMatch(texto(a),/chave|privada/);
  disco.validity.valid=false; form.input();
  assert.equal(a.href,undefined);
  disco.validity.valid=true; disco.valueAsNumber=0; form.input();
  assert.match(texto(a),/R\$ 144,00$/);
  ids["escolher-plano"]=campo();
  script(ctx,"expirado");
  assert.match(texto(ids["escolher-plano"]),/teste.*Essencial/);
  assert.doesNotMatch(ler("site/planos/index.html"), /cpf_cnpj|pagador_nome|enviar-link/);
});

test("destino centralizado carregado nas quatro telas e nenhum checkout no navegador", () => {
  for(const pagina of ["site/index.html","site/planos/index.html","site/entrar/index.html","saas/edge/errors/teste-expirado.html"]){
    assert.match(ler(pagina),/assets\/cadastro-whatsapp\.js/);
    assert.doesNotMatch(ler(pagina),/5511970530923/);
  }
  assert.doesNotMatch(ler("site/assets/cadastro-planos-legado.js"),/fetch\(|checkout|sessionStorage/);
  assert.match(ler("site/assets/cadastro.js"),/link.href = makeWhatsUrl\("Olá, meu teste/);
  assert.match(ler("site/assets/cadastro-expirado.js"),/makeWhatsUrl/);
});
