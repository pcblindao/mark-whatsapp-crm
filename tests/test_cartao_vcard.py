"""Executa a leitura e os destinos dos botões do painel com dados fictícios."""
import subprocess
import unittest
from pathlib import Path


class CartaoContato(unittest.TestCase):
    def test_leitura_e_acoes(self):
        raiz = Path(__file__).resolve().parents[1]
        html = (raiz / "painel/index.html").read_text(encoding="utf8")
        funcoes = html[html.index("function lerVCard("):html.index("function estiloMidia(")]
        acoes = html[html.index("async function agirCartaoContato("):html.index('  $("#msgs").addEventListener', html.index("async function agirCartaoContato("))]
        js = r"""
const assert = require('node:assert/strict');
const nome = 'Equipe Exemplo', principal = '12025550101', outro = '12025550102';
const c = {vcard:'BEGIN:VCARD\r\nFN:Equipe Exem\r\n plo\r\nitem1.tel;TYPE=CELL;waid=12025550101:(202) 555-0101\r\nTEL:+1-202-555-0101\r\nTEL;VALUE=uri:tel:+12025550102\r\nTEL:sem telefone\r\nEND:VCARD'};
const window = {}, st = {jid:'origem@lid'}, esc = s=>s, iniciais = ()=> 'EE', fmtTel = n=>'+'+n;
assert.deepEqual(lerVCard(c),{nome,numeros:[principal,outro]});
for (const eu of [true,false]){
 const html = htmlExtra({eu,extra:{tipo:'contato',contatos:[c,{nome:'Sem telefone'}]}});
 assert.equal(html.match(/class="vcard"/g).length,2);
 assert.equal(html.match(/data-vc="conversar"/g).length,1);
 assert.match(html,/sem número utilizável/);
}
let registro, permitido=true;
window.conversarNumero=(num,bt,nome)=>{registro=[num,nome]};
const navigator={clipboard:{writeText:async n=>{registro=n}}}, toast=(msg,estado)=>{if(estado==='erro')registro=msg};
const editarCadastroContato=c=>{registro=c}, fecharDlg2=()=>{}, abrirDlg2=()=>{};
const get=async url=>{assert.equal(decodeURIComponent(url),'/api/crm?conversa='+outro+'@s.whatsapp.net');return {pode_criar:permitido}};
const abrirOportunidade=(d,jid,chat,origem)=>{registro=[jid,chat,origem]};
const menu={hidden:true}, cartao={dataset:{nome,numero:principal},querySelector:s=>s==='select'?{value:outro}:menu};
const bt={closest:()=>cartao,dataset:{},isConnected:true,setAttribute(){}};
(async()=>{
 for(const [acao,esperado] of [['conversar',[outro,nome]],['copiar','+'+outro],['salvar',{nome,telefone:outro}],
 ['crm',[outro+'@s.whatsapp.net',{nome,tel:'+'+outro},st.jid]]]){
   bt.dataset.vc=acao; await agirCartaoContato(bt);assert.deepEqual(registro,esperado);
 }
 permitido=false;await agirCartaoContato(bt);assert.match(registro,/perfil não pode/);
 bt.dataset.vc='mais';await agirCartaoContato(bt);assert.equal(menu.hidden,false);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node", "-"], input=(funcoes + acoes + js).encode(), check=True)
