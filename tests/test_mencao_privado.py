"""Testa o clique sem consultar o WhatsApp ou enviar mensagens."""
from pathlib import Path
import subprocess
import unittest


class MencaoPrivado(unittest.TestCase):
    def test_destino_e_limites(self):
        pagina = (Path(__file__).resolve().parents[1] / "painel/index.html").read_text(encoding="utf8")
        codigo = pagina[pagina.index("function formatarWA("):pagina.index('$("#msgs").addEventListener', pagina.index("async function conversarMencao("))]
        codigo += pagina[pagina.index("function htmlTexto("):pagina.index("function lerVCard(")]
        js = r"""
const assert = require('node:assert/strict');
const esc = x => x.replaceAll('<','&lt;').replaceAll('>','&gt;');
const grupo = '10@g.us', st = {jid:grupo}, lid='123456789012345', num='12025550101';
const membro = {jid:lid+'@lid',phone:num,name:'Teste'};
const bt = {dataset:{mencao:lid},isConnected:true};
let ps=[membro], chats=[], selAtiva=false, abertos=[], erros=[];
const infoGrupo=new Map(), get=async()=>({participants:ps}), chatInfo=j=>chats.includes(j);
const abrir=j=>abertos.push(j), toast=t=>erros.push(t);
const window={__WA_ACCOUNT_ID:'A',conversarNumero:n=>abertos.push(n)};
const m={texto:'*@'+lid+'* @'+num+' @'+lid+'9 https://example.test/@'+num,
         mencoes:{[lid]:'<Teste>',[num]:'Outro'}};
const html=htmlTexto(m,true);
assert.equal(html.match(/data-mencao=/g).length,2);
assert.ok(html.includes('&lt;Teste&gt;') && !html.includes('<Teste>'));
assert.ok(!htmlTexto(m,false).includes('button'));
assert.ok(!realcarMencoes('@'+lid,{[lid]:'Você'},true).includes('button'));
assert.ok(!realcarMencoes('x@'+lid,m.mencoes,true).includes('button'));
(async()=>{
 await Promise.all([conversarMencao(bt),conversarMencao(bt)]);
 assert.deepEqual(abertos,[num]);
 chats=[membro.jid]; await conversarMencao(bt);
 assert.deepEqual(abertos,[num,membro.jid]);
 chats=[]; infoGrupo.clear(); ps=[{jid:membro.jid}]; await conversarMencao(bt);
 assert.equal(erros.length,1); assert.equal(bt.disabled,false);
 ps=[membro]; const p=conversarMencao(bt); window.__WA_ACCOUNT_ID='B'; await p;
 selAtiva=true; await conversarMencao(bt);
 selAtiva=false; st.jid=num+'@s.whatsapp.net'; await conversarMencao(bt);
 assert.equal(abertos.length,2);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node", "-"], input=(codigo + js).encode(), check=True)
