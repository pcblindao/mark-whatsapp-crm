<!doctype html><html class="crm-embutido" lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Mark CRM</title>
<style>
:root{--bg:#f3f6f9;--ink:#172c38;--muted:#667886;--line:#dce4ea;--brand:#007e70;--soft:#e8f5f1}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px system-ui}button,input,select,textarea{font:inherit}button,a{touch-action:manipulation}button{cursor:pointer}a{color:var(--brand)}.shell{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:100vh}aside{min-width:0;background:#102f38;color:#dcebea;padding:26px 16px;display:flex;flex-direction:column;gap:24px}aside h1{font-size:20px;line-height:1.3;margin:0}aside small{color:#9bb9bf}nav{display:grid;gap:5px}nav button{border:0;background:transparent;color:#c3d8dc;padding:12px;text-align:left;border-radius:8px}nav button.active{color:white;background:#23606a}aside a{color:#c9f3e6;margin-top:auto}main{padding:30px;min-width:0}header{display:flex;justify-content:space-between;gap:16px;align-items:center;flex-wrap:wrap}h2{font-size:28px;margin:0 0 8px}p{line-height:1.6}header p{margin:0;color:var(--muted)}.actions,.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.filters{margin:24px 0}.filters input{flex:1;min-width:190px}.btn{border:1px solid var(--line);background:white;color:var(--ink);border-radius:8px;padding:10px 13px;text-decoration:none;display:inline-flex;align-items:center;gap:5px}.primary{background:var(--brand);color:white;border-color:var(--brand)}.danger{color:#ac2434}.small{font-size:12px;padding:6px 9px}input,select,textarea{border:1px solid #cbd6dd;border-radius:7px;padding:10px;background:white;color:var(--ink);max-width:100%}input:focus,select:focus,textarea:focus{outline:2px solid #8fd8c6;outline-offset:1px}label{display:grid;gap:6px;color:#48616f}label.check{display:flex;align-items:center}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}.metric,.panel{padding:20px;background:white;border:1px solid var(--line);border-radius:12px}.metric small{display:block;color:var(--muted);margin-bottom:12px}.metric strong{font-size:26px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.panel h3{margin-top:0}.board{display:flex;gap:12px;overflow-x:auto;padding-bottom:18px;min-height:350px}.column{flex:1;min-width:230px;background:#e8eef2;border-radius:12px;padding:12px}.column.over{outline:2px solid var(--brand)}.column h3{font-size:14px;margin:4px 0}.column>small{color:var(--muted)}.card{background:white;border:1px solid var(--line);border-radius:10px;padding:15px;margin-top:12px;cursor:grab}.card p{margin:8px 0;color:var(--muted)}.card .money{color:var(--ink);font-size:18px;font-weight:600}.tag{display:inline-block;padding:4px 8px;background:var(--soft);border-radius:20px;color:#136451;font-size:12px}.red{background:#fce7e9;color:#aa2536}.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:12px;background:white}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:13px;border-bottom:1px solid #edf1f4;vertical-align:top}th{background:#f9fbfc;font-size:12px;color:#617783}td small{display:block;color:var(--muted);margin-top:5px}.empty{padding:45px;text-align:center;color:var(--muted);background:white;border:1px dashed #bbcbd4;border-radius:12px}.note{color:var(--muted);font-size:13px}.error{color:#a72133;white-space:pre-wrap}.success{color:#146e50}dialog{border:0;padding:0;border-radius:16px;width:min(760px,94vw);max-height:90vh;box-shadow:0 20px 80px #0004}dialog::backdrop{background:#10273288}dialog header{padding:22px;border-bottom:1px solid var(--line)}dialog h2{font-size:21px}dialog form,dialog .dialog-body{padding:22px}.fields{display:grid;grid-template-columns:1fr 1fr;gap:16px}.wide{grid-column:1/-1}textarea{min-height:100px;resize:vertical}.footer{display:flex;justify-content:flex-end;gap:8px;margin-top:24px}.item{display:grid;grid-template-columns:2fr 80px 110px 32px;gap:8px;margin:8px 0}.item input{width:100%}.bar{height:9px;background:#e5eeef;border-radius:6px;overflow:hidden;margin:7px 0 16px}.bar i{display:block;height:100%;background:#009782}.timeline{border-left:2px solid #dce7e9;padding:0 0 0 18px;margin-top:20px}.timeline article{margin:0 0 20px}.timeline p{white-space:pre-wrap;margin:6px 0}.toast{position:fixed;bottom:20px;right:20px;background:#163b43;color:white;padding:14px 22px;border-radius:10px;z-index:10}.print{display:none}footer{margin-top:28px;color:var(--muted);font-size:12px}@media(max-width:950px){.shell{grid-template-columns:minmax(0,1fr)}aside{padding:16px;gap:14px}aside h1{font-size:18px}aside small{display:none}nav{display:flex;overflow:auto}nav button{white-space:nowrap}aside a{margin:0}main{padding:18px}.metrics{grid-template-columns:1fr 1fr}.grid{grid-template-columns:1fr}}@media(max-width:520px){.fields{grid-template-columns:1fr}.item{grid-template-columns:1fr 65px 85px 30px;gap:4px}.metric strong{font-size:21px}.actions .btn{font-size:12px}}@media print{body>*{display:none!important}body>.print{display:block!important;color:#111;background:white;padding:25px}table{font-size:12px}.print h1{font-size:25px}}
</style><style id="crm-whatsapp-identity">:root{--bg:#eae6df;--painel:#fff;--borda:#e1e4e7;--texto:#111b21;--sub:#5a6872;--ok-txt:#047857;--amb-txt:#8a5a00;--lar-txt:#a33c00;--err-txt:#c5221f;--lemb-txt:#5b45e0;--lemb-bg:#5b45e0;--mudo:#5f6e76;--estrela:#8f6200;--verde:#008069;--verde2:#25d366;--eu:#d9fdd3;--ele:#fff;--sel:#f0f2f5;--fundo-conv:#efeae2;--link:#027eb5;--erro:#d93025}
@media (prefers-color-scheme:dark){:root:not([data-tema=claro]){--bg:#0c1317;--painel:#111b21;--borda:#222d34;--texto:#e9edef;--sub:#97a7b1;--ok-txt:#25d366;--amb-txt:#ffc24d;--lar-txt:#ff9d5c;--err-txt:#f15c6d;--lemb-txt:#b3a6ff;--lemb-bg:#5b45e0;--mudo:#5f6e76;--estrela:#e6a700;--verde:#00a884;--eu:#005c4b;--ele:#202c33;--sel:#2a3942;--fundo-conv:#0b141a;--link:#53bdeb;--erro:#f15c6d}}
:root[data-tema=escuro]{--bg:#0c1317;--painel:#111b21;--borda:#222d34;--texto:#e9edef;--sub:#97a7b1;--ok-txt:#25d366;--amb-txt:#ffc24d;--lar-txt:#ff9d5c;--err-txt:#f15c6d;--lemb-txt:#b3a6ff;--lemb-bg:#5b45e0;--mudo:#5f6e76;--estrela:#e6a700;--verde:#00a884;--eu:#005c4b;--ele:#202c33;--sel:#2a3942;--fundo-conv:#0b141a;--link:#53bdeb;--erro:#f15c6d;--papel:rgba(255,255,255,.025);--onda:#5d6f78;--doc:rgba(255,255,255,.06);color-scheme:dark}
:root{--ink:var(--texto);--muted:var(--sub);--line:var(--borda);--brand:var(--verde);--soft:var(--sel)}body{font:14px/1.4 "Segoe UI",Helvetica,Arial,sans-serif;background:var(--bg);color:var(--texto)}aside{background:var(--painel);color:var(--texto);border-right:1px solid var(--borda)}aside small,aside a{color:var(--sub)}nav button{color:var(--texto)}nav button.active{background:var(--verde);color:#fff}nav button:hover:not(.active){background:var(--sel)}h2{font-size:24px}.btn{border-radius:16px;background:var(--sel);color:var(--texto);border-color:transparent}.primary{background:var(--verde);color:#fff}.metric,.panel,.card,.table-wrap,dialog,.empty{background:var(--painel);color:var(--texto)}.column,th{background:var(--sel);color:var(--sub)}input,select,textarea{background:var(--painel);color:var(--texto);border-color:var(--borda)}label{color:var(--sub)}td{border-color:var(--borda)}.tag{background:var(--sel);color:var(--verde)}.red,.danger,.error{color:var(--erro)}.bar{background:var(--sel)}.bar i{background:var(--verde)}.settings-row{display:grid;grid-template-columns:minmax(140px,1fr) 110px 60px auto;gap:10px;align-items:center;padding:12px 0;border-bottom:1px solid var(--borda)}.settings-row input,.settings-row select{width:100%}.field-row{padding:16px 0;border-bottom:1px solid var(--borda)}.settings-section{margin-bottom:18px}.settings-section h3{margin:0 0 16px}.conversation-messages{height:350px;overflow:auto;padding:16px;background:var(--fundo-conv);display:flex;flex-direction:column;gap:8px}.bubble{background:var(--ele);color:var(--texto);padding:9px 12px;border-radius:8px;max-width:85%;align-self:flex-start;white-space:pre-wrap}.bubble.mine{background:var(--eu);align-self:flex-end}.bubble small{display:block;font-size:11px;color:var(--sub)}.conversation-compose{display:flex;gap:8px;margin-top:10px}.conversation-compose textarea{flex:1;min-width:0}.settings-footer{position:sticky;bottom:8px;background:var(--painel);padding:12px;border:1px solid var(--borda);border-radius:10px;display:flex;gap:12px;align-items:center}.custom-summary{font-size:12px;color:var(--sub);margin-top:8px}.theme-picker{width:100%;margin-top:8px}.settings-scroll{overflow-x:auto}.filters input[type=checkbox]{flex:0;min-width:0}@media(max-width:600px){.settings-row{grid-template-columns:minmax(100px,1fr) 45px auto;gap:6px;min-width:0}.settings-row>input[data-setting=nome]{grid-column:1/-1}.settings-row .actions{gap:3px}.settings-row .btn{padding:6px}.settings-section{padding:14px}.fields{grid-template-columns:1fr}}@media print{.print{background:white!important;color:#111!important}.print table,.print th{background:white!important;color:#111!important}}
</style><style id="kanban-ajuste">html,body,.shell{height:100%}main{padding:22px 26px 10px!important;display:flex;flex-direction:column;height:100vh;min-width:0;overflow:hidden}header{margin-bottom:4px;flex-shrink:0}header h2{font-size:22px!important}header .actions .btn{padding:8px 12px;font-size:13px}.filters{margin:14px 0!important;gap:8px;flex-shrink:0}.filters input,.filters select{height:38px}#content{flex:1;min-height:0;min-width:0;display:flex;flex-direction:column}.board{flex:1;height:100%;display:flex!important;gap:14px;align-items:stretch;min-height:0!important;padding:4px 2px 12px;overflow-x:scroll!important;overflow-y:hidden;width:100%;min-width:0;scrollbar-width:thin;scrollbar-color:var(--sub) var(--painel)}.board::-webkit-scrollbar{height:6px}.board::-webkit-scrollbar-thumb{background:var(--sub);border-radius:6px}.board::-webkit-scrollbar-track{background:transparent}.board .column{flex:0 0 320px!important;min-width:320px!important;height:100%;display:flex;flex-direction:column;overflow-y:auto;padding:12px!important;border-radius:12px}.board .column h3{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:14px;margin:4px 2px 2px!important;position:sticky;top:0}.board .column>small{display:block;font-size:13px;font-weight:600;margin:0 2px 4px}.board .column .card{margin-top:10px;padding:12px!important;box-shadow:0 1px 2px rgba(0,0,0,.08);overflow-wrap:anywhere}.board .column .card b{display:block;font-size:14px}.board .column .card p{margin:4px 0;font-size:13px;line-height:1.4}.board .column .card .btn{margin-top:6px;font-size:12px;padding:6px 9px}.board .note,.note{font-size:12.5px;margin:12px 0 0}footer{display:none!important}#content>.note{display:none!important}</style><style id="crm-oportunidades">
.board .column .card{border-radius:12px;transition:border-color .15s,box-shadow .15s}
.board .column .card:hover,.board .column .card:focus-within{border-color:color-mix(in srgb,var(--verde) 42%,var(--borda));box-shadow:0 3px 10px color-mix(in srgb,var(--texto) 10%,transparent)}
.board .column .card.is-won{background:color-mix(in srgb,var(--verde) 12%,var(--painel));border-color:color-mix(in srgb,var(--verde) 44%,var(--borda))}
.crm-card-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.crm-card-head>div{min-width:0}
.crm-card-title{border:0;background:none;color:var(--texto);font-weight:700;text-align:left;line-height:1.35;padding:0;overflow-wrap:anywhere}
.crm-card-title:hover{text-decoration:underline;text-underline-offset:3px}
.crm-card-avatar{position:relative;display:grid;place-items:center;flex:0 0 38px;width:38px;height:38px;border-radius:50%;overflow:hidden;color:var(--ok-txt);background:color-mix(in srgb,var(--verde) 15%,var(--painel));font-size:12px;font-weight:750}
.crm-card-avatar img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;visibility:hidden;pointer-events:none}
.crm-card-avatar img.foto-pronta{visibility:visible}
.crm-card-value{display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:7px}
.board .column .card .money{font-size:15px;font-weight:700}
.board .column .card.is-won .money{color:var(--ok-txt)}
.crm-card-actions{display:flex;gap:4px;flex-wrap:wrap;margin-top:8px;padding-top:7px;border-top:1px solid var(--borda)}
.board .column .crm-card-actions .btn{margin-top:0}
.crm-op-sec{border:1px solid var(--borda);border-radius:12px;margin:0 0 14px;padding:14px}
.crm-op-sec legend{padding:0 6px;font-weight:700}
.crm-op-sec .fields{align-items:start}
.crm-op-sec label{min-width:0}.crm-op-sec :is(input,select,textarea){width:100%}
.crm-op-sec [hidden]{display:none!important}
.crm-op-sub{display:flex;justify-content:flex-end;margin-top:12px}
.crm-op-tabs{display:flex;gap:6px;margin-bottom:14px;overflow-x:auto;padding:2px 2px 5px}
.crm-op-tabs button{border:1px solid transparent;background:transparent;color:var(--sub);font:inherit;font-size:13px;font-weight:650;padding:7px 10px;border-radius:8px;white-space:nowrap}
.crm-op-tabs button[aria-selected=true]{background:color-mix(in srgb,var(--verde) 12%,var(--painel));color:var(--ok-txt);border-color:color-mix(in srgb,var(--verde) 24%,var(--borda))}
.crm-op-tabs button:focus-visible{outline:2px solid var(--verde)}
.crm-op-pane{max-height:min(52vh,440px);overflow:auto;padding:2px;scrollbar-gutter:stable;scrollbar-width:thin;scrollbar-color:var(--sub) var(--painel)}
.crm-op-sec[hidden],.crm-op-pane [hidden]{display:none!important}
.crm-op-pane>.crm-op-sec{margin:0}
#modal[open]:has(.crm-op-pane){display:flex;flex-direction:column;max-height:calc(100dvh - 20px);overflow:hidden}
#modal:has(.crm-op-pane) header{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center}
#modal:has(.crm-op-pane) h2{margin:0;overflow-wrap:anywhere}
#modal:has(.crm-op-pane) #modal-body,#edit-form:has(.crm-op-pane){display:flex;flex-direction:column;min-height:0}
#edit-form:has(.crm-op-pane) .crm-op-tabs,#edit-form:has(.crm-op-pane) .footer{flex:none}
#edit-form:has(.crm-op-pane) .footer{margin-top:12px}
#edit-form:has(.crm-op-pane) .error:empty{display:none}
@media(max-width:600px){
 #modal:has(.crm-op-pane) header,#edit-form:has(.crm-op-pane){padding:12px}
 #modal:has(.crm-op-pane) h2{font-size:18px}
 .crm-op-sec{min-width:0}
}
.crm-arquivos{display:grid;gap:10px;min-width:0}
.crm-arquivo{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 0;border-bottom:1px solid var(--borda)}
.crm-arquivo-nome{flex:1 1 150px;min-width:0;overflow-wrap:anywhere}
.crm-arquivo-nome small{display:block;color:var(--sub)}
.crm-card-tarefas{list-style:none;margin:12px 0 0;padding:0}
.crm-card-tarefas li{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;padding:9px 0;border-bottom:1px solid var(--borda)}
.crm-card-tarefas li small{display:block;color:var(--sub);margin-top:3px}
.crm-op-reason .btn{justify-self:start}
#content{overflow:auto}
#content:has(>.board){overflow:hidden}
.crm-embutido .shell{display:flex;flex-direction:column;min-height:0}
.crm-embutido #nav{padding:5px 12px;border-right:0;border-bottom:1px solid var(--borda)}

.crm-embutido #nav{display:flex;overflow-x:auto}
.crm-embutido #nav,.crm-op-tabs{scrollbar-width:none}
.crm-embutido #nav::-webkit-scrollbar,.crm-op-tabs::-webkit-scrollbar{display:none}
.crm-embutido #nav button{flex:none;white-space:nowrap;padding:8px 10px}
.crm-embutido main{flex:1;height:auto;min-height:0;padding:16px!important}
@media(max-width:950px){
  .shell{grid-template-rows:auto minmax(0,1fr)}
  main{height:auto;min-height:0}
}
@media(max-width:520px){.board .column{flex-basis:min(320px,calc(100% - 12px))!important;min-width:0!important}}
.conversation-messages{height:min(350px,36vh)}.conv-tools{display:flex;gap:4px;margin-top:10px;flex-wrap:wrap}.conv-tool{border:0;background:transparent;color:var(--texto);font-size:20px;line-height:1;padding:7px 9px;border-radius:8px;cursor:pointer}.conv-tool:hover{background:var(--sel)}.conv-tools+.conversation-compose{margin-top:4px}.conv-pop{max-height:190px;overflow:auto;border:1px solid var(--borda);border-radius:10px;padding:8px;margin-top:10px}.conv-pop[hidden],.conv-attach[hidden]{display:none}.conv-pop button:not(.btn){border:0;background:transparent;color:var(--texto);cursor:pointer;border-radius:8px;padding:5px}.conv-pop button:not(.btn):hover{background:var(--sel)}.conv-pop.emoji button{font-size:22px}.conv-pop.rapidas button{display:block;width:100%;text-align:left}.conv-pop.fig img{width:72px;height:72px;object-fit:contain}.conv-pop video{display:block;max-width:100%;max-height:130px;margin:0 auto 6px}.conv-attach{display:flex;align-items:center;gap:10px;margin-top:10px;flex-wrap:wrap}.conv-attach img{max-height:60px;border-radius:6px}.btn{min-height:38px;box-sizing:border-box;border-radius:10px;padding:0 14px;justify-content:center;align-items:center;font-size:13px;font-weight:600;line-height:1.2;white-space:nowrap;transition:filter .12s}.btn:hover{filter:brightness(.95)}.btn:focus-visible,.conv-tool:focus-visible{outline:2px solid var(--verde);outline-offset:2px}.btn.small,.actions .btn.small{min-height:32px;padding:0 12px;font-size:12.5px;border-radius:8px}header .actions .btn{min-height:38px;padding:0 14px}.filters{align-items:center}.filters input:not([type=checkbox]),.filters select,.filters .btn,.filters .btn.small{height:38px;min-height:38px;box-sizing:border-box;margin:0;border-radius:10px;font-size:13px}.filters label{display:inline-flex;align-items:center;gap:6px;height:38px;margin:0}.board .column .card .btn,.board .column .crm-card-actions .btn{min-height:30px;margin-top:0;padding:0 10px;border-radius:8px;font-size:12px}.conversation-compose{align-items:flex-end}.conversation-compose .btn{min-height:44px;min-width:92px}.conv-tool{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;padding:0;border-radius:10px;color:var(--sub)}.conv-tool:hover{color:var(--texto)}.conv-tool svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.conv-tool .stop,.conv-tool.rec .idle{display:none}.conv-tool.rec{color:#e5484d}.conv-tool.rec .stop{display:block;fill:currentColor}</style><!-- DIALOGOS_PAINEL -->
</head><body><div class="shell"><nav id="nav" aria-label="Seções do CRM"></nav><main><header><div><h2 id="page-title"></h2><p id="subtitle"></p></div><div class="actions" id="actions"></div></header><div id="notice" role="status"></div><div class="filters" id="filters"></div><div id="content"></div><footer>Criado por Marcos Roberto · Mark CRM</footer></main></div><dialog id="modal"><header><h2 id="modal-title"></h2><button class="btn" id="close" aria-label="Fechar">✕</button></header><div id="modal-body"></div></dialog><div class="print" id="print"></div><input hidden type="file" id="import-file" accept=".csv,text/csv"><div id="toast" class="toast" hidden role="status"></div>
<script>
'use strict';
if(window.top === window){
  const entrada = new URL(location.href); entrada.pathname='/'; entrada.searchParams.set('modulo','crm');
  location.replace(entrada); throw new Error('Abrindo o painel principal');
}
document.documentElement.classList.add('crm-embutido');
const WA_ACCOUNT_ID=window.parent.__WA_ACCOUNT_ID || '__WA_ACCOUNT_ID__';
const $=s=>document.querySelector(s),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pages={configuracoes:['Configurações','Colunas, campos e preferências do seu CRM.'],dashboard:['Visão geral','Seus próximos passos e resultados.'],oportunidades:['Funil de vendas','Acompanhe cada negociação e sua etapa no funil.'],clientes:['Clientes','Contatos, empresas e histórico em um só lugar.'],propostas:['Propostas','Monte propostas, acompanhe o retorno e imprima em PDF.'],tarefas:['Tarefas','Organize retornos, compromissos e prazos.'],atividades:['Atividades','Registre ligações, reuniões e anotações.'],produtos:['Produtos e serviços','Seu catálogo para montar propostas.'],relatorios:['Relatórios','Visão dos valores registrados no CRM.'],historico:['Histórico','Alterações e movimentações dos registros.']};
const money=v=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format((v||0)/100),date=v=>v?new Date(v.length===10?v+'T12:00:00':v).toLocaleDateString('pt-BR'):'—',today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
let data={},page=location.hash.slice(1)||'oportunidades',query='',owner='',status='',archived=false,editing=null,contacts=[],toastTimer,fsel='',draft=null;try{fsel=localStorage.getItem('crm.funil')||'';}catch{}
if(!pages[page])page='dashboard';
function toast(s){$('#toast').textContent=s;$('#toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').hidden=true,4000);}
async function api(body,path='/api/crm'){const headers={'X-WhatsApp-Account-ID':WA_ACCOUNT_ID};const r=await fetch(path,body?{method:'POST',headers:{...headers,'Content-Type':'application/json','X-Painel':'1'},body:JSON.stringify(body)}:{headers,cache:'no-store'});const d=await r.json();if(!r.ok)window.parent.oferecerAmpliacao?.(d.erro);if(!r.ok||d.success===false)throw Error(d.erro||'Não foi possível concluir');return d;}
let refreshSeq=0;
async function refresh(preservarConfiguracoes=false){
  const seq=++refreshSeq, novo=await api();
  if(seq!==refreshSeq)return;
  data=novo;
  if(fsel && !fnById(fsel)) fsel='';
  if(page==='oportunidades' && status && !statusNames().includes(status)) status='';
  if(!preservarConfiguracoes || page!=='configuracoes' || !$('#settings-form')) render();
}
function atualizarFunil(){
  refresh(true).catch(err=>{ $("#notice").textContent=err.message; });
}
window.addEventListener("message", e=>{
  if(e.source===window.parent && e.origin===location.origin && e.data?.tipo==="mark-crm-atualizar" &&
    (!e.data.conta || e.data.conta===WA_ACCOUNT_ID)) atualizarFunil();
});
const canalCRM = typeof BroadcastChannel === "function" ? new BroadcastChannel("mark-crm-atualizar:" + WA_ACCOUNT_ID) : null;
if(canalCRM) canalCRM.onmessage = e=>{ if(e.data==="dados-alterados") atualizarFunil(); };
const active=t=>(data[t]||[]).filter(x=>!x.arquivado),client=id=>(data.clientes||[]).find(c=>c.id===id),clientName=id=>client(id)?.nome||'Sem cliente';
const label=t=>pages[t]?.[0]||t;
const funisList=()=>data.funis||[],fnOf=o=>o.funil_id||data.funil_padrao,fnById=id=>funisList().find(f=>f.id===id),fnName=o=>fnById(fnOf(o))?.nome||'',multi=()=>funisList().length>1;
const boardFunil=()=>fnById(fsel)||fnById(data.funil_padrao)||funisList()[0];
const statusNames=()=>[...new Set((fsel?[fnById(fsel)]:funisList()).filter(Boolean).flatMap(f=>f.etapas.map(e=>e.nome)))];
const stageOptions=(fid,sel)=>(fnById(fid)?.etapas||[]).map(e=>`<option value="${esc(e.nome)}" ${e.nome===sel?'selected':''}>${esc(e.nome)}</option>`).join('');
function fnBar(){if(!['oportunidades','dashboard','relatorios'].includes(page)||(!multi()&&page!=='oportunidades'))return '';const todos=page!=='oportunidades'||archived;const cur=todos?fsel:boardFunil().id;return `<select id="funil-sel" aria-label="Funil">${todos?'<option value="">Todos os funis</option>':''}${funisList().map(f=>`<option value="${esc(f.id)}" ${f.id===cur?'selected':''}>${esc(f.nome)}</option>`).join('')}</select>${page==='oportunidades'?'<button type="button" class="btn small" id="funil-novo">+ Novo funil</button>':''}`;}
function rows(t){return (data[t]||[]).filter(x=>(archived?!!x.arquivado:!x.arquivado)&&(t!=='oportunidades'||!fsel||fnOf(x)===fsel)&&(!owner||x.responsavel===owner)&&(!status||(t==='tarefas'?(status==='Vencidas'?!x.concluida&&x.prazo&&x.prazo<today():status==='Concluídas'?!!x.concluida:!x.concluida):(x.etapa||x.status)===status))&&(!query||(Object.values(x).filter(v=>typeof v==='string').join(' ')+' '+clientName(x.cliente_id)).toLocaleLowerCase().includes(query.toLocaleLowerCase())));}
const btn=(text,action,id='',type='')=>`<button type="button" class="btn small ${type}" data-action="${action}" data-id="${esc(id)}">${text}</button>`;
const wa=c=>c?.jid?btn('Conversa','conversation',c.id)+`<a class="btn small" target="_top" href="/?crm_chat=${encodeURIComponent(c.jid)}">WhatsApp ↗</a>`:'';
function metrics(){const ops=active('oportunidades').filter(o=>!fsel||fnOf(o)===fsel),open=ops.filter(o=>stageType(o.etapa,fnOf(o))==='aberta'),won=ops.filter(o=>stageType(o.etapa,fnOf(o))==='ganho'),lost=ops.filter(o=>stageType(o.etapa,fnOf(o))==='perdido'),due=active('tarefas').filter(t=>!t.concluida&&t.prazo&&t.prazo<=today());return {ops,open,won,lost,due};}
function render(){
  if(!pages[page] || (page==='produtos' && data.catalogo_bloqueado))page='oportunidades';
  const [title,sub]=pages[page];$('#page-title').textContent=title;$('#subtitle').textContent=sub;
  $('#nav').innerHTML=Object.entries(pages).map(([k,v])=>k==='produtos' && data.catalogo_bloqueado
    ? '<button type="button" id="catalogo-bloqueado">🔒 Produtos e serviços</button>'
    : `<button class="${k===page?'active':''}" data-page="${k}">${v[0]}</button>`).join('');
  $('#catalogo-bloqueado')?.addEventListener('click',()=>{
    const aba=window.parent.document.getElementById('aba-estoque');
    if(aba && !aba.disabled) aba.click();
    else toast('Confira o módulo Estoque em Configurações → Módulos.');
  });
  const isEntity=!!data[page]&&page!=='historico';$('#actions').innerHTML=btn('Atualizar','refresh')+(isEntity?btn('Exportar CSV','export')+(page==='oportunidades'?'':btn('+ Novo','new','','primary')):'')+(page==='clientes'?btn('Do WhatsApp','contacts')+btn('Importar CSV','import'):'');
$('#filters').innerHTML=fnBar()+(isEntity?`<input type="search" id="search" placeholder="Pesquisar ${title.toLowerCase()}" value="${esc(query)}" aria-label="Pesquisar"><select id="owner" aria-label="Responsável"><option value="">Todos os responsáveis</option>${[...new Set([...(data[page]||[]).map(x=>x.responsavel),...(data.usuarios||[])])].filter(Boolean).map(x=>`<option ${owner===x?'selected':''}>${esc(x)}</option>`).join('')}</select>${['oportunidades','tarefas','propostas'].includes(page)?`<select id="status" aria-label="Situação"><option value="">Todas as situações</option>${(page==='oportunidades'?statusNames():page==='tarefas'?['Pendentes','Vencidas','Concluídas']:['Rascunho','Enviada','Aceita','Recusada']).map(x=>`<option ${status===x?'selected':''}>${esc(x)}</option>`).join('')}</select>`:''}<label class="check"><input type="checkbox" id="archived" ${archived?'checked':''}>Arquivados</label>`:'');
if($('#funil-novo'))$('#funil-novo').onclick=()=>{page='configuracoes';location.hash=page;query=owner=status='';archived=false;render();$('#funnel-section')?.scrollIntoView({block:'start'});};if($('#funil-sel'))$('#funil-sel').onchange=e=>{fsel=e.target.value;status='';try{localStorage.setItem('crm.funil',fsel);}catch{}render();};if($('#search')){$('#search').oninput=e=>{query=e.target.value;renderContent();};$('#owner').onchange=e=>{owner=e.target.value;renderContent();};$('#archived').onchange=e=>{archived=e.target.checked;render();};if($('#status'))$('#status').onchange=e=>{status=e.target.value;renderContent();};}renderContent();}
function renderContent(){if(page==='configuracoes'){renderSettings();return;}let html='';const m=metrics();
if(['dashboard','relatorios'].includes(page)){const sum=a=>a.reduce((n,o)=>n+o.valor_centavos,0),rate=m.won.length+m.lost.length?Math.round(100*m.won.length/(m.won.length+m.lost.length)):0,dist=()=>{const fl=(fsel?[fnById(fsel)]:funisList()).filter(Boolean);return fl.map(f=>(fl.length>1?`<h4>${esc(f.nome)}</h4>`:'')+f.etapas.map(et=>{const a=m.ops.filter(o=>fnOf(o)===f.id&&o.etapa===et.nome);return `<div>${esc(et.nome)} · ${a.length} · ${money(sum(a))}<div class="bar"><i style="width:${m.ops.length?a.length/m.ops.length*100:0}%"></i></div></div>`;}).join('')).join('');};html=`<div class="metrics">${[['Em negociação',money(sum(m.open))],['Vendas ganhas',money(sum(m.won))],['Conversão de encerradas',rate+'%'],['Tarefas até hoje',m.due.length]].map(([a,b])=>`<div class="metric"><small>${a}</small><strong>${b}</strong></div>`).join('')}</div><div class="grid"><section class="panel"><h3>Distribuição ${fsel?'do funil':'dos funis'}</h3>${dist()}</section><section class="panel"><h3>Próximos retornos</h3>${m.due.length?m.due.slice(0,10).sort((a,b)=>a.prazo.localeCompare(b.prazo)).map(t=>`<p><b>${esc(t.titulo)}</b><br><small>${esc(clientName(t.cliente_id))} · ${date(t.prazo)}</small> ${btn('Concluir','complete',t.id)}</p>`).join(''):'<p class="note">Nenhuma tarefa pendente até hoje.</p>'}</section></div>`;
if(page==='relatorios'){if(multi())html+=`<h3>Resultados por funil</h3><div class="table-wrap"><table><tr><th>Funil</th><th>Oportunidades</th><th>Em aberto</th><th>Ganhas</th><th>Valor ganho</th><th>Perdidas</th><th>Conversão</th></tr>${funisList().map(f=>{const a=active('oportunidades').filter(o=>fnOf(o)===f.id),op=a.filter(o=>stageType(o.etapa,f.id)==='aberta'),w=a.filter(o=>stageType(o.etapa,f.id)==='ganho'),l=a.filter(o=>stageType(o.etapa,f.id)==='perdido');return `<tr><td>${esc(f.nome)}</td><td>${a.length}</td><td>${money(sum(op))}</td><td>${w.length}</td><td>${money(sum(w))}</td><td>${l.length}</td><td>${w.length+l.length?Math.round(100*w.length/(w.length+l.length)):0}%</td></tr>`;}).join('')}</table></div>`;const names=[...new Set(m.ops.map(o=>o.responsavel||'Sem responsável'))];html+=`<h3>Resultados por responsável</h3><div class="table-wrap"><table><tr><th>Responsável</th><th>Oportunidades</th><th>Ganhas</th><th>Valor ganho</th></tr>${names.map(n=>{const a=m.ops.filter(o=>(o.responsavel||'Sem responsável')===n),w=a.filter(o=>stageType(o.etapa,fnOf(o))==='ganho');return `<tr><td>${esc(n)}</td><td>${a.length}</td><td>${w.length}</td><td>${money(sum(w))}</td></tr>`;}).join('')}</table></div><p class="note">Totais dos registros ativos, de todo o período${fsel?` (funil ${esc(fnById(fsel)?.nome||'')})`:''}. Vendas ganhas não representam confirmação de recebimento financeiro.</p>`;}}
else if(page==='oportunidades'&&!archived){const bf=boardFunil(),list=rows(page).filter(o=>fnOf(o)===bf.id);html=`<div class="board">${bf.etapas.map(et=>{const e=et.nome,a=list.filter(o=>o.etapa===e);return `<section class="column" data-stage="${esc(e)}" style="border-top:3px solid ${et.cor||'#008069'}"><h3>${esc(e)} <span class="tag">${a.length}</span></h3><small>${money(a.reduce((n,o)=>n+o.valor_centavos,0))}</small>${a.map(o=>cardOportunidade(o,et.tipo)).join('')}</section>`;}).join('')}</div><p class="note">Arraste os cartões entre as etapas${multi()?' do funil “'+esc(bf.nome)+'”':''} ou use Editar / mover (lá também dá para trocar de funil).</p>`;}
else if(page==='historico'){html=table(['Data','Registro','Evento'],data.historico.map(x=>[date(x.em),esc(label(x.entidade)),esc(x.evento)]));}
else{const list=rows(page);html=list.length?table([page==='clientes'?'Cliente':'Registro','Informações','Ações'],list.map(o=>{let info='';if(page==='clientes')info=`${esc(o.empresa)}<small>${esc(o.telefone)} · ${esc(o.email)}</small><small>${esc(o.origem)} · ${esc(o.responsavel)}</small>`;else if(page==='propostas')info=`${esc(clientName(o.cliente_id))}<small>${money(o.total_centavos)} · ${esc(o.status)} · Validade ${date(o.validade)}</small>`;else if(page==='tarefas')info=`${esc(clientName(o.cliente_id))}<small>${date(o.prazo)} · ${esc(o.responsavel)}</small><span class="tag ${!o.concluida&&o.prazo&&o.prazo<today()?'red':''}">${o.concluida?'Concluída':o.prazo&&o.prazo<today()?'Vencida':'Pendente'} · ${esc(o.prioridade)}</span>`;else if(page==='produtos')info=money(o.valor_centavos)+`<small>${esc(itemTxt(o))}</small><small>${esc(o.descricao)}</small>`;else if(page==='atividades')info=esc(clientName(o.cliente_id))+`<small>${esc(o.tipo)} · ${esc(o.notas)}</small>`;else if(page==='equipe')info=esc(o.email)+`<small>${esc(o.funcao)}</small>`;else info=esc((multi()?fnName(o)+' › ':'')+o.etapa)+' · '+money(o.valor_centavos);info+=customSummary(page,o);let actions=o.arquivado?btn('Restaurar','restore',o.id):btn('Editar','edit',o.id)+btn('Arquivar','archive',o.id);if(!o.arquivado&&page==='clientes')actions=btn('Ficha','profile',o.id)+wa(o)+actions;if(!o.arquivado&&page==='tarefas')actions=btn(o.concluida?'Reabrir':'Concluir','complete',o.id)+actions;if(!o.arquivado&&page==='propostas')actions=btn('Ver / PDF','proposal',o.id)+actions;return [esc(o.nome||o.titulo),info,actions];})):empty();if(page==='equipe')html+='<p class="note">Responsáveis organizam a atribuição do trabalho. O acesso desta instalação continua compartilhado; este cadastro não cria logins nem permissões individuais.</p>';}
$('#content').innerHTML=html;document.querySelectorAll('[data-drag]').forEach(el=>{
  el.ondragstart=e=>e.dataTransfer.setData('text/plain',el.dataset.drag);
  el.onclick=e=>{if(!e.target.closest("button,a")){const o=data.oportunidades.find(x=>x.id===el.dataset.drag); if(o)openEditor("oportunidades",o);}};
});document.querySelectorAll('[data-stage]').forEach(el=>{el.ondragover=e=>{e.preventDefault();el.classList.add('over');};el.ondragleave=()=>el.classList.remove('over');el.ondrop=async e=>{e.preventDefault();el.classList.remove('over');const o=data.oportunidades.find(x=>x.id===e.dataTransfer.getData('text/plain'));if(o)await saveAction({entidade:'oportunidades',id:o.id,versao:o.atualizado,etapa:el.dataset.stage});};});}
function avatarCard(c, titulo){
  const iniciais = String(c?.nome || titulo || "").match(/[\p{L}\p{N}]+/gu)?.slice(0,2).map(p=>[...p][0]).join("").toUpperCase() || "?";
  const jid = c?.jid || "";
  const img = /^[0-9]{5,25}@(s\.whatsapp\.net|lid|g\.us)$/.test(jid) ?
    `<img src="/api/avatar?${esc(new URLSearchParams({jid,account_id:WA_ACCOUNT_ID}))}" alt="" loading="lazy" decoding="async" draggable="false">` : "";
  return `<span class="crm-card-avatar" aria-hidden="true"><span>${esc(iniciais)}</span>${img}</span>`;
}
document.addEventListener("load",e=>{if(e.target.matches?.(".crm-card-avatar img")) e.target.classList.add("foto-pronta");},true);
document.addEventListener("error",e=>{
  const img=e.target;
  if(!img.matches?.(".crm-card-avatar img")) return;
  const url=new URL(img.src);
  if(url.searchParams.has("full")){img.remove();return;}
  url.searchParams.set("full","1"); img.src=url.href;
},true);
function cardOportunidade(o,tipo){
  const c=client(o.cliente_id), titulo=o.titulo || c?.nome || "Oportunidade";
  const normaliza=v=>String(v || "").trim().replace(/\s+/g," ").normalize("NFD").replace(/\p{M}/gu,"").toLocaleLowerCase("pt-BR");
  const nome=c?.nome && normaliza(titulo)!==normaliza(c.nome) ? c.nome : "";
  const subtitulo=[nome,c?.empresa && normaliza(c.empresa)!==normaliza(nome || titulo) ? c.empresa : ""].filter(Boolean).join(" · ");
  return `<article class="card${tipo==="ganho" ? " is-won" : ""}" draggable="true" data-drag="${esc(o.id)}">
    <div class="crm-card-head"><div><button type="button" class="crm-card-title" data-action="edit" data-id="${esc(o.id)}">${esc(titulo)}</button>
      ${subtitulo ? `<p>${esc(subtitulo)}</p>` : ""}</div>${avatarCard(c,titulo)}</div>
    <div class="crm-card-value"><span class="money">${money(o.valor_centavos)}</span>${o.previsao ? `<small>Previsão ${date(o.previsao)}</small>` : ""}</div>
    <p>${esc(o.responsavel || "Sem responsável")}</p>
    <div class="crm-card-actions">${btn("Editar / mover","edit",o.id)}${c?.jid ? btn("Conversa","conversation",c.id) : ""}${c ? btn("Tarefas","card-tarefas",c.id) : ""}</div></article>`;
}
function tarefasDoCard(id){
  const c=client(id);
  if(!c)return;
  const tarefas=active("tarefas").filter(t=>t.cliente_id===id)
    .sort((a,b)=>Number(a.concluida)-Number(b.concluida)||(a.prazo||"9999").localeCompare(b.prazo||"9999"));
  $("#modal-title").textContent="Tarefas · "+c.nome;
  $("#modal-body").innerHTML=`<div class="dialog-body"><div class="actions">${btn("+ Nova tarefa","client-task",id,"primary")}</div>
    ${tarefas.length?`<ul class="crm-card-tarefas">${tarefas.map(t=>`<li><div><b>${esc(t.titulo)}</b>
      <small>${t.concluida?"Concluída":"Pendente"}${t.prazo?" · "+date(t.prazo):""}</small></div><div class="actions">
      ${btn("Editar","card-tarefa-editar",t.id)}${btn(t.concluida?"Reabrir":"Concluir","card-tarefa-alternar",t.id)}</div></li>`).join("")}</ul>`:
      '<p class="note">Nenhuma tarefa para este cliente.</p>'}<p class="error" data-tarefas-erro role="alert"></p></div>`;
  if(!$("#modal").open)$("#modal").showModal();
}
async function alternarTarefaDoCard(id,botao){
  const tarefa=active("tarefas").find(t=>t.id===id);
  if(!tarefa || botao.disabled)return;
  const erro=botao.closest(".dialog-body").querySelector("[data-tarefas-erro]");
  botao.disabled=true;erro.textContent="";
  try{
    await api({entidade:"tarefas",id,versao:tarefa.atualizado,concluida:tarefa.concluida?0:1});
    await refresh();
    if(erro.isConnected && $("#modal").open)tarefasDoCard(tarefa.cliente_id);
    toast(tarefa.concluida?"Tarefa reaberta":"Tarefa concluída");
  }catch(e){erro.textContent=e.message;}
  finally{botao.disabled=false;}
}
function empty(){return '<div class="empty"><h3>Nenhum registro por aqui</h3><p>Crie um registro ou ajuste os filtros para começar.</p></div>';}
function table(headers,rows){return `<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
const fields={clientes:['nome','telefone','email','empresa','jid','origem','responsavel','notas'],oportunidades:['titulo','cliente_id','funil_id','etapa','valor_centavos','previsao','responsavel','motivo_perda','notas'],tarefas:['titulo','cliente_id','prazo','prioridade','responsavel','concluida','notas'],produtos:['nome','tipo_item','descricao','valor_centavos','unidade','recorrente'],propostas:['titulo','cliente_id','status','validade','desconto_centavos','notas'],atividades:['titulo','cliente_id','tipo','notas'],equipe:['nome','email','funcao']};
const names={nome:'Nome',titulo:'Título',telefone:'Telefone com DDI',email:'E-mail',empresa:'Empresa',jid:'Conversa vinculada',origem:'Origem do contato',responsavel:'Responsável',notas:'Anotações',cliente_id:'Cliente',funil_id:'Funil',etapa:'Etapa do funil',valor_centavos:'Valor (R$)',previsao:'Previsão de fechamento',motivo_perda:'Motivo da perda',prazo:'Prazo',prioridade:'Prioridade',concluida:'Situação',descricao:'Descrição',status:'Situação',validade:'Válida até',desconto_centavos:'Desconto (R$)',tipo:'Tipo de atividade',funcao:'Função',tipo_item:'Tipo',unidade:'Cobrança',recorrente:'Cobrança recorrente'};
const UNI={month:'mês',hour:'hora',project:'projeto',once:'único',year:'ano',week:'semana'},itemTxt=o=>(o.tipo_item==='service'?'Serviço':'Produto')+(o.tipo_item==='service'&&o.unidade?' · cobrado por '+UNI[o.unidade]+(o.recorrente==='1'?' · repete':''):'');
function options(k,o={}){return k==='cliente_id'?[['','Sem cliente'],...active('clientes').map(x=>[x.id,x.nome])]:k==='funil_id'?funisList().map(f=>[f.id,f.nome]):k==='etapa'?(fnById(o.funil_id||fsel||data.funil_padrao)||funisList()[0]).etapas.map(x=>[x.nome,x.nome]):k==='status'?['Rascunho','Enviada','Aceita','Recusada'].map(x=>[x,x]):k==='prioridade'?['Baixa','Normal','Alta','Urgente'].map(x=>[x,x]):k==='concluida'?[[0,'Pendente'],[1,'Concluída']]:k==='tipo'?['Nota','Ligação','Reunião','Retorno'].map(x=>[x,x]):k==='tipo_item'?[['service','Serviço'],['product','Produto']]:k==='unidade'?[['month','Por mês'],['hour','Por hora'],['project','Por projeto'],['once','Pagamento único'],['year','Por ano'],['week','Por semana']]:k==='recorrente'?[['','Não'],['1','Sim, repete']]:null;}
function motivoDaPerda(valor){
  const opcoes=[...new Set([...(data.motivos_perda || []),valor].filter(Boolean))];
  return `<div class="crm-op-reason"><label for="crm-motivo-perda">Motivo da perda
    <select id="crm-motivo-perda" name="motivo_perda"><option value="">Selecione um motivo</option>
    ${opcoes.map(m=>`<option value="${esc(m)}"${m===valor?" selected":""}>${esc(m)}</option>`).join("")}</select></label>
    <button type="button" class="btn small" data-novo-motivo aria-expanded="false">+ Criar novo motivo</button>
    <label data-campo-novo-motivo hidden>Novo motivo<input name="motivo_novo" maxlength="80" disabled></label></div>`;
}
function configurarContatoDaOportunidade(form){
  const clienteSel=form.elements.cliente_id, email=form.elements.email_cliente, telefone=form.elements.whatsapp_cliente;
  let clienteInicial;
  function preencher(){
    const c=clienteInicial=client(clienteSel.value);
    email.value=c?.email || ""; telefone.value=c?.telefone || (c?.jid?.endsWith("@s.whatsapp.net") ? "+"+c.jid.split("@")[0] : "");
    email.disabled=telefone.disabled=!c;
    form.querySelector("[data-ficha-vinculada]").hidden=!c;
    if(c?.jid?.endsWith("@lid") && !telefone.value){
      api(null,"/api/crm?conversa="+encodeURIComponent(c.jid)).then(r=>{
        if(form.isConnected && clienteSel.value===c.id && !telefone.value && r.contato?.telefone) telefone.value=r.contato.telefone;
      }).catch(()=>{});
    }
  }
  clienteSel.onchange=preencher; preencher();
  form.querySelector("[data-ficha-vinculada]").onclick=()=>{const c=client(clienteSel.value);if(c)profile(c.id);};
  const botao=form.querySelector("[data-novo-motivo]"), novo=form.elements.motivo_novo, motivo=form.elements.motivo_perda;
  botao.onclick=()=>{
    const abrir=novo.disabled;
    novo.disabled=!abrir; novo.required=abrir; motivo.disabled=abrir;
    form.querySelector("[data-campo-novo-motivo]").hidden=!abrir;
    botao.setAttribute("aria-expanded",String(abrir)); botao.textContent=abrir?"Escolher motivo cadastrado":"+ Criar novo motivo";
    (abrir?novo:motivo).focus();
  };
  return ()=>clienteInicial;
}
function navegarEdicaoOportunidade(form){
  const abas=[...form.querySelectorAll("[data-op-aba]")], paineis=[...form.querySelectorAll("[data-op-painel]")];
  const area=form.querySelector(".crm-op-pane");
  const selecionar=(id,focar=false)=>{
    for(const aba of abas){
      const ativa=aba.dataset.opAba===id;aba.tabIndex=ativa?0:-1;aba.setAttribute("aria-selected",String(ativa));
      if(ativa&&focar)aba.focus();
    }
    for(const painel of paineis)painel.hidden=painel.dataset.opPainel!==id;
    area.scrollTop=0;
    form.dispatchEvent(new CustomEvent('crm-op-aba',{detail:id}));
  };
  abas.forEach((aba,i)=>{
    aba.onclick=()=>selecionar(aba.dataset.opAba);
    aba.onkeydown=e=>{
      const delta=e.key==="ArrowRight"?1:e.key==="ArrowLeft"?-1:0;
      if(!delta)return;
      e.preventDefault();selecionar(abas[(i+delta+abas.length)%abas.length].dataset.opAba,true);
    };
  });
  let invalido=false;
  form.addEventListener("invalid",e=>{
    const painel=e.target.closest("[data-op-painel]");
    if(!painel||invalido)return;
    invalido=true;selecionar(painel.dataset.opPainel);queueMicrotask(()=>{invalido=false;});
  },true);
}
async function mapasDaOportunidade(form, oportunidade){
  const painel=form.querySelector('#crm-mapas-vinculados');
  if(!painel)return;
  painel.textContent='Carregando mapas…';
  try{
    const rota='/api/mapas-mentais';
    const [vinculados,todos]=await Promise.all([api(null,rota+'?oportunidade='+encodeURIComponent(oportunidade)),api(null,rota)]);
    if(!painel.isConnected)return;
    painel.replaceChildren();
    const lista=document.createElement('div');lista.className='actions';
    for(const mapa of vinculados.mapas){
      const a=document.createElement('a');a.className='btn small';a.textContent=mapa.titulo+' ↗';
      a.href='/mapas-mentais?mapa='+encodeURIComponent(mapa.id);a.target='_blank';a.rel='noopener';lista.append(a);
    }
    if(!lista.childElementCount)lista.textContent='Nenhum mapa vinculado.';
    painel.append(lista);
    const disponiveis=todos.mapas.filter(m=>!vinculados.mapas.some(v=>v.id===m.id));
    if(!disponiveis.length)return;
    const select=document.createElement('select'),acao=document.createElement('button'),status=document.createElement('p');
    select.setAttribute('aria-label','Mapa para vincular');select.add(new Option('Escolha um mapa',''));
    for(const mapa of disponiveis)select.add(new Option(mapa.titulo,mapa.id));
    acao.type='button';acao.className='btn primary';acao.textContent='Vincular mapa';acao.disabled=true;
    status.setAttribute('role','status');select.onchange=()=>{acao.disabled=!select.value;};
    acao.onclick=async()=>{
      acao.disabled=select.disabled=true;status.textContent='';
      try{await api({acao:'vincular_crm',id:select.value,oportunidade},rota);await mapasDaOportunidade(form,oportunidade);}
      catch(e){status.textContent=e.message;acao.disabled=select.disabled=false;}
    };
    const controles=document.createElement('div');controles.className='actions';
    controles.append(select,acao);painel.append(controles,status);
  }catch(e){painel.textContent=e.message;}
}
function prepararArquivosOportunidade(form, oportunidade){
  const painel=form.querySelector('.crm-arquivos'), input=painel.querySelector('input');
  const lista=painel.querySelector('[data-arquivos-lista]'), status=painel.querySelector('[role=status]');
  const atualizar=painel.querySelector('[data-recarregar-arquivos]');
  let ocupado=false, estado=null, confirmar='';
  const rota=(arquivo='')=>'/api/crm/arquivos?'+new URLSearchParams({
    account_id:WA_ACCOUNT_ID,oportunidade,...(arquivo?{arquivo}:{})
  });
  const tamanho=n=>n<1048576?Math.max(1,Math.round(n/1024))+' KB':new Intl.NumberFormat('pt-BR',{maximumFractionDigits:1}).format(n/1048576)+' MB';
  function pintar(){
    if(!estado)return;
    input.parentElement.hidden=!estado.editar;
    input.disabled=ocupado;
    lista.replaceChildren();
    if(!estado.arquivos.length){lista.textContent='Nenhum arquivo nesta oportunidade.';return;}
    for(const {id,nome,tamanho:bytes} of estado.arquivos){
      const linha=document.createElement('div'), info=document.createElement('div');
      const rotulo=document.createElement('strong'), peso=document.createElement('small'), baixar=document.createElement('a');
      linha.className='crm-arquivo';info.className='crm-arquivo-nome';
      rotulo.textContent=nome;peso.textContent=tamanho(bytes); info.append(rotulo,peso);
      baixar.className='btn small';baixar.textContent='Baixar';baixar.href=rota(id);baixar.download=nome;
      linha.append(info,baixar);
      if(estado.editar){
        const remover=document.createElement('button');
        remover.className='btn small danger';remover.type='button';remover.disabled=ocupado;
        remover.textContent=confirmar===id?'Confirmar remoção':'Remover';
        remover.setAttribute('aria-label',remover.textContent+' '+nome);
        remover.onclick=()=>{
          if(confirmar!==id){confirmar=id;pintar();lista.querySelector('button[data-cancelar-remocao]')?.previousElementSibling?.focus();return;}
          operacao(async()=>{estado=await alterar(id);confirmar='';status.textContent='Arquivo removido.';});
        };
        linha.append(remover);
        if(confirmar===id){
          const cancelar=document.createElement('button');cancelar.className='btn small';cancelar.type='button';
          cancelar.dataset.cancelarRemocao='';cancelar.textContent='Cancelar remoção';cancelar.disabled=ocupado;
          cancelar.onclick=()=>{confirmar='';pintar();};linha.append(cancelar);
        }
      }
      lista.append(linha);
    }
  }
  async function alterar(id, arquivo){
    const headers={'X-WhatsApp-Account-ID':WA_ACCOUNT_ID,'X-Painel':'1'};
    if(arquivo){headers['Content-Type']='application/octet-stream';headers['X-Mark-Arquivo']=encodeURIComponent(arquivo.name);}
    const r=await fetch(rota(id)+'&acao='+(id?'excluir':'anexar'),{method:'POST',headers,body:arquivo||null});
    const d=await r.json().catch(()=>null);
    if(!r.ok)window.parent.oferecerAmpliacao?.(d?.erro);
    if(!r.ok||!d?.success)throw Error(d?.erro||'Não foi possível alterar o arquivo.');
    return d;
  }
  async function operacao(acao){
    if(ocupado)return;
    ocupado=atualizar.disabled=true;pintar();
    painel.setAttribute('aria-busy','true');
    try{await acao();}
    catch(e){status.textContent=e.message;}
    finally{ocupado=atualizar.disabled=false;painel.setAttribute('aria-busy','false');pintar();}
  }
  function carregar(){
    return operacao(async()=>{
      status.textContent='Carregando arquivos…';
      estado=await api(null,rota());status.textContent='';
    });
  }
  atualizar.onclick=carregar;
  form.addEventListener('crm-op-aba',e=>{if(e.detail==='arquivos'&&!estado)carregar();});
  input.onchange=()=>{
    const selecionados=[...input.files];input.value='';
    if(!selecionados.length)return;
    operacao(async()=>{
      const falhas=[];let enviados=0;
      for(const arquivo of selecionados){
        if(!painel.isConnected||!$('#modal').open)break;
        status.textContent='Enviando '+arquivo.name+'…';
        try{
          if(!arquivo.size||arquivo.size>25*1048576)throw Error('O arquivo deve ter até 25 MB e conter dados.');
          estado=await alterar('',arquivo);enviados++;
        }catch(e){falhas.push(arquivo.name+' — '+e.message);}
      }
      status.textContent=[enviados===1?'1 arquivo anexado.':enviados+' arquivos anexados.',...falhas].join(' ');
    });
  };
}
function ownerOptions(v){const us=data.usuarios||[];return [['','Sem responsável'],...us.map(u=>[u,u]),...(v&&!us.includes(v)?[[v,v+' (não é usuário)']]:[])];}
function openEditor(t,o={}){
  if(t==="produtos"&&o.id&&!o.tipo_item)o={...o,tipo_item:"product"};
  if(t==="propostas"&&!o.id){
    const dt=new Date();dt.setDate(dt.getDate()+data.config.propostas.validade_dias);
    o={validade:[dt.getFullYear(),String(dt.getMonth()+1).padStart(2,"0"),String(dt.getDate()).padStart(2,"0")].join("-"),notas:data.config.propostas.condicoes,...o};
  }
  editing={t,o};
  const opp=t==="oportunidades";
  $("#modal-title").textContent=opp?(o.id?"Oportunidade · "+o.titulo:"Nova oportunidade"):(o.id?"Editar · ":"Novo · ")+label(t);
  function campo(k){
    if(opp&&k==="motivo_perda") return motivoDaPerda(o[k]);
    const opts=k==="responsavel"?ownerOptions(o[k]):options(k,o),v=o[k]??(k==="prioridade"?"Normal":k==="funil_id"?(fnById(fsel)?fsel:data.funil_padrao):"");
    const input=opts?`<select name="${k}">${opts.map(([a,b])=>`<option value="${esc(a)}" ${String(v)===String(a)?"selected":""}>${esc(b)}</option>`).join("")}</select>`:
      ["notas","descricao"].includes(k)?`<textarea name="${k}" maxlength="10000">${esc(v)}</textarea>`:
      `<input name="${k}" ${["titulo","nome"].includes(k)?'required maxlength="200"':""}
      type="${["prazo","previsao","validade"].includes(k)?"date":k.endsWith("_centavos")?"number":k==="email"?"email":"text"}"
      ${k.endsWith("_centavos")?'min="0" step="0.01"':""} value="${esc(k.endsWith("_centavos")?(Number(v)||0)/100:v)}">`;
    return `<label class="${["notas","descricao","jid"].includes(k)?"wide":""}">${names[k]}${input}</label>`;
  }
  const htmlCampos=fields[t].filter(k=>(k!=="funil_id"||multi())&&(!opp||!["cliente_id","notas"].includes(k))).map(campo).join("");
  const extras=customFields(t,o);
  const paginas=opp?[
    ["cliente","Cliente",`${campo("cliente_id")}<label>E-mail<input name="email_cliente" type="email" maxlength="254"></label>
      <label>WhatsApp<input name="whatsapp_cliente" type="tel" maxlength="40"></label>
      <div class="crm-op-sub"><button type="button" class="btn small" data-ficha-vinculada>Ficha do cliente</button></div>`],
    ["oportunidade","Oportunidade",htmlCampos],
    ["notas","Anotações",campo("notas")],
    ["arquivos","Arquivos",o.id?`<div class="wide crm-arquivos">
      <div class="actions"><button type="button" class="btn small" data-recarregar-arquivos>Atualizar arquivos</button></div>
      <label hidden>Anexar arquivos<input type="file" multiple aria-describedby="crm-arquivos-limites"></label>
      <small id="crm-arquivos-limites" class="note">Até 25 MB por arquivo e 100 MB por oportunidade.</small>
      <div data-arquivos-lista></div><p role="status" class="note"></p></div>`:
      '<p class="note wide">Salve a oportunidade para anexar arquivos.</p>'],
    ...(o.id?[["mapas","Mapas mentais",'<div class="wide" id="crm-mapas-vinculados">Carregando mapas…</div>']]:[]),
    ...(extras?[["campos","Campos personalizados",extras]]:[])
  ]:[];
  const secoes=opp?`<div class="crm-op-tabs" role="tablist" aria-label="Seções da oportunidade">
    ${paginas.map(([id,nome],i)=>`<button type="button" role="tab" id="crm-aba-${id}" data-op-aba="${id}"
      aria-controls="crm-pane-${id}" aria-selected="${i===0}" tabindex="${i===0?0:-1}">${nome}</button>`).join("")}</div>
    <div class="crm-op-pane">${paginas.map(([id,nome,html],i)=>`<fieldset class="crm-op-sec" role="tabpanel" id="crm-pane-${id}" data-op-painel="${id}"
      aria-labelledby="crm-aba-${id}"${i===0?"":" hidden"}><legend>${nome}</legend><div class="fields">${html}</div></fieldset>`).join("")}</div>`:
    `<div class="fields">${htmlCampos}${extras}</div>`;
  $("#modal-body").innerHTML=`<form id="edit-form">${secoes}<datalist id="owners">${active("equipe").map(x=>`<option value="${esc(x.nome)}">`).join("")}</datalist>
    ${t==="propostas"?`<h3>Itens da proposta</h3><p class="note">Descrição · Quantidade · Valor unitário</p><div id="items"></div><div class="actions">${btn("+ Item","add-item")}<select id="catalog"><option value="">Adicionar do catálogo…</option>${active("produtos").map(x=>`<option value="${esc(x.id)}">${esc(x.nome)} · ${money(x.valor_centavos)}</option>`).join("")}</select></div><p id="proposal-total"></p>`:""}
    <p class="error" id="form-error" role="alert"></p><div class="footer"><button type="button" class="btn" id="cancel">Cancelar</button><button class="btn primary" id="save">Salvar</button></div></form>`;
  const form=$("#edit-form"),save=$("#save"),erro=$("#form-error");
  if(t==="propostas"){
    $("#catalog").hidden=!!data.catalogo_bloqueado;
    (o.itens?.length?o.itens:[{nome:"",quantidade:1,valor_centavos:0}]).forEach(addItem);
    $("#catalog").onchange=e=>{const p=active("produtos").find(x=>x.id===e.target.value);if(p)addItem({nome:p.nome,quantidade:1,valor_centavos:p.valor_centavos});e.target.value="";};
    form.oninput=proposalTotal;proposalTotal();
  }
  const clienteInicial=opp?configurarContatoDaOportunidade(form):null;
  if(opp)navegarEdicaoOportunidade(form);
  if(opp&&o.id)prepararArquivosOportunidade(form,o.id);
  if(opp&&o.id)form.querySelector('#crm-aba-mapas').addEventListener('click',()=>mapasDaOportunidade(form,o.id));
  if(opp){
    if(form.elements.funil_id)form.elements.funil_id.onchange=()=>{
      const f=fnById(form.elements.funil_id.value),ab=f.etapas.find(x=>x.tipo==="aberta")||f.etapas[0];
      form.elements.etapa.innerHTML=stageOptions(f.id,ab.nome);
    };
  }
  $("#cancel").onclick=()=>$("#modal").close();
  form.onsubmit=async e=>{
    e.preventDefault(); if(save.disabled)return;
    const d=Object.fromEntries(new FormData(form)); d.entidade=t; d.extras=readCustom(t,form);
    if(o.id){d.id=o.id;d.versao=o.atualizado;}
    for(const k of ["valor_centavos","desconto_centavos"])if(k in d)d[k]=Math.round(Number(d[k])*100);
    if("concluida" in d)d.concluida=Number(d.concluida);
    if(t==="propostas")d.itens=readItems();
    if(opp){
      const c=clienteInicial();
      if(c){
        d.dados_contato={email:d.email_cliente.trim(),telefone:d.whatsapp_cliente.trim(),versao:c.atualizado};
        if(d.dados_contato.email!==(c.email||"")||d.dados_contato.telefone!==(c.telefone||""))d.acao="salvar_oportunidade_com_contato";
      }
      delete d.email_cliente;delete d.whatsapp_cliente;
      if("motivo_novo" in d){d.motivo_perda=d.motivo_novo.trim();d.novo_motivo_perda=true;delete d.motivo_novo;}
      if(o.id&&d.funil_id&&d.funil_id!==fnOf(o)&&!await dialogosPainel.confirmar("Mover oportunidade", "Mover", "Mover esta oportunidade para "+(fnById(d.funil_id)?.nome||"")+" na etapa "+d.etapa+"?"))return;
    }
    save.disabled=true;erro.textContent="";
    try { await api(d);$("#modal").close();await refresh();toast("Registro salvo"); }
    catch(e){erro.textContent=e.message;}
    finally{save.disabled=false;}
  };
  if(!$("#modal").open)$("#modal").showModal();
}
function addItem(i={nome:'',quantidade:1,valor_centavos:0}){$('#items').insertAdjacentHTML('beforeend',`<div class="item"><input data-item="nome" placeholder="Descrição" required maxlength="200" aria-label="Descrição do item" value="${esc(i.nome)}"><input data-item="quantidade" type="number" min="1" max="10000" required aria-label="Quantidade" value="${i.quantidade}"><input data-item="valor" type="number" min="0" step="0.01" required aria-label="Valor unitário" value="${i.valor_centavos/100}"><button type="button" class="btn small danger" data-action="remove-item" aria-label="Remover item">×</button></div>`);proposalTotal();}
function readItems(){return [...document.querySelectorAll('#items .item')].map(el=>({nome:el.querySelector('[data-item=nome]').value,quantidade:Number(el.querySelector('[data-item=quantidade]').value),valor_centavos:Math.round(Number(el.querySelector('[data-item=valor]').value)*100)}));}
function proposalTotal(){if(!$('#proposal-total'))return;const discount=Number($('#edit-form [name=desconto_centavos]').value||0)*100;$('#proposal-total').textContent='Total: '+money(readItems().reduce((s,i)=>s+i.quantidade*i.valor_centavos,0)-discount);}
async function saveAction(d){try{await api(d);await refresh();toast('Alteração salva');}catch(e){$('#notice').className='error';$('#notice').textContent=e.message;}}
function origemResumo(c){const utm=['utm_source','utm_medium','utm_campaign','utm_content','utm_term'].filter(k=>c[k]).map(k=>k.slice(4)+'='+c[k]).join(', ');if(!c.origem&&!c.campanha&&!utm)return '';return `<p class="note">Origem: ${esc([c.origem,c.campanha&&('campanha: '+c.campanha),utm&&('utm: '+utm)].filter(Boolean).join(' · '))}</p>`;}
function profile(id){const c=client(id);$('#modal-title').textContent=c.nome;$('#modal-body').innerHTML=`<div class="dialog-body"><p>${esc(c.empresa)}<br>${esc(c.telefone)} · ${esc(c.email)}</p>${origemResumo(c)}<div class="actions">${wa(c)}${btn('+ Tarefa','client-task',id)}${btn('+ Atividade','client-activity',id)}${btn('+ Proposta','client-proposal',id)}</div><p style="white-space:pre-wrap">${esc(c.notas)}</p>${customSummary('clientes',c)}<h3>Negociações</h3>${active('oportunidades').filter(o=>o.cliente_id===id).map(o=>`<p>${esc(o.titulo)} · ${esc((multi()?fnName(o)+' › ':'')+o.etapa)} · ${money(o.valor_centavos)}</p>`).join('')||'<p class="note">Sem oportunidades.</p>'}<h3>Acompanhamento</h3><div class="timeline">${[...active('atividades').filter(o=>o.cliente_id===id).map(o=>({titulo:o.titulo,notas:o.notas,em:o.atualizado,tipo:o.tipo})),...active('tarefas').filter(o=>o.cliente_id===id).map(o=>({titulo:o.titulo,notas:o.notas,em:o.atualizado,tipo:(o.concluida?'Concluída':'Pendente')+' · '+date(o.prazo)}))].sort((a,b)=>b.em.localeCompare(a.em)).map(o=>`<article><b>${esc(o.titulo)}</b><small> · ${esc(o.tipo)} · ${date(o.em)}</small><p>${esc(o.notas)}</p></article>`).join('')||'<p class="note">Registre seu primeiro contato ou próximo retorno.</p>'}</div></div>`;$('#modal').showModal();}
function proposal(id){const p=data.propostas.find(x=>x.id===id),c=client(p.cliente_id);const company=data.config.empresa;const html=`<div><b>${esc(company.nome)}</b><p>${esc(company.documento)} · ${esc(company.email)} · ${esc(company.telefone)}<br>${esc(company.endereco)}</p></div><h1>${esc(p.titulo)}</h1><p>Proposta ${esc(p.id.slice(0,8).toUpperCase())} · ${date(p.criado||p.atualizado)}</p><p><b>${esc(c?.nome||'Cliente não informado')}</b><br>${esc(c?.empresa||'')}<br>${esc(c?.email||'')}</p><p>Validade: ${date(p.validade)} · Situação: ${esc(p.status)}</p>${table(['Item','Quantidade','Unitário','Subtotal'],p.itens.map(i=>[esc(i.nome),i.quantidade,money(i.valor_centavos),money(i.quantidade*i.valor_centavos)]))}<p>Desconto: ${money(p.desconto_centavos)}</p><h2>Total: ${money(p.total_centavos)}</h2><p style="white-space:pre-wrap">${esc(p.notas)}</p>`;$('#modal-title').textContent='Proposta comercial';$('#modal-body').innerHTML=`<div class="dialog-body">${html}<div class="footer">${btn('Imprimir / salvar PDF','print')}${wa(c)}</div></div>`;$('#print').innerHTML=html;$('#modal').showModal();}
async function showContacts(){const r=await api(null,'/api/crm/contatos');contacts=r.contatos;$('#modal-title').textContent='Adicionar cliente do WhatsApp';$('#modal-body').innerHTML='<div class="dialog-body"><input id="contact-search" type="search" placeholder="Pesquisar nome ou telefone" style="width:100%"><p class="note">Selecione um contato para revisar e salvar a ficha.</p><div id="contact-list"></div></div>';const draw=()=>{const q=$('#contact-search').value.toLowerCase();$('#contact-list').innerHTML=contacts.filter(c=>(c.nome+' '+c.telefone).toLowerCase().includes(q)).slice(0,50).map(c=>`<p>${esc(c.nome)} · ${esc(c.telefone)} ${btn('Selecionar','contact',c.jid)}</p>`).join('')||'<p>Nenhum contato encontrado.</p>';};$('#contact-search').oninput=draw;draw();$('#modal').showModal();}
function exportCSV(){const list=rows(page).map(x=>({...x}));if(!list.length)return toast('Nenhum registro para exportar');const keys=Object.keys(list[0]).filter(k=>!['itens','extras'].includes(k));for(const f of data.config.campos.filter(f=>f.entidade===page&&f.ativo)){const col='Campo: '+f.nome+' ('+f.id+')';keys.push(col);for(const x of list)x[col]=x.extras?.[f.id]??'';}const cell=v=>'"'+String(v??'').replace(/^[=+@\-\t\r]/,"'$&").replace(/"/g,'""')+'"';const text=[keys,...list.map(x=>keys.map(k=>x[k]))].map(r=>r.map(cell).join(';')).join('\r\n');const a=document.createElement('a'),url=URL.createObjectURL(new Blob(['\ufeff'+text],{type:'text/csv;charset=utf-8'}));a.href=url;a.download='mark-crm-'+page+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function parseCSV(s){s=s.replace(/^\ufeff/,'');const sep=s.split(/\r?\n/)[0].includes(';')?';':',';let rows=[],row=[],v='',quoted=false;for(let i=0;i<s.length;i++){const c=s[i];if(c==='"'){if(quoted&&s[i+1]==='"'){v+='"';i++;}else quoted=!quoted;}else if(c===sep&&!quoted){row.push(v);v='';}else if(c==='\n'&&!quoted){row.push(v.replace(/\r$/,''));rows.push(row);row=[];v='';}else v+=c;}if(quoted)throw Error('CSV com aspas incompletas');if(v||row.length){row.push(v.replace(/\r$/,''));rows.push(row);}return rows.filter(r=>r.some(Boolean));}
$('#import-file').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>1000000)throw Error('Limite de importação: 1 MB');const all=parseCSV(await file.text()),head=all.shift()?.map(x=>x.trim().toLowerCase());if(!head?.includes('nome'))throw Error('O CSV precisa da coluna nome. Opcionais: telefone, email, empresa, origem, responsavel, notas.');if(all.length>200)throw Error('Importe até 200 clientes por vez');const records=all.map(r=>Object.fromEntries(head.map((k,i)=>[k,r[i]||'']))).filter(r=>r.nome);if(!await dialogosPainel.confirmar("Importar clientes", "Importar", `Importar ${records.length} clientes? Números e e-mails já cadastrados serão ignorados.`))return;let saved=0,skipped=0;const known=[...active('clientes')];for(const r of records){if(known.some(c=>(r.telefone&&c.telefone.replace(/\D/g,'')===r.telefone.replace(/\D/g,''))||(r.email&&c.email.toLowerCase()===r.email.toLowerCase()))){skipped++;continue;}const d={entidade:'clientes'};for(const k of ['nome','telefone','email','empresa','origem','responsavel','notas'])d[k]=r[k]||'';try{await api(d);known.push(d);saved++;}catch(err){await refresh();throw Error(`Importação parcial: ${saved} salvos, ${skipped} ignorados. Falha em ${r.nome}: ${err.message}`);}}await refresh();toast(`${saved} clientes importados; ${skipped} ignorados.`);}catch(err){$('#notice').className='error';$('#notice').textContent=err.message;}finally{e.target.value='';}};
document.addEventListener('click',async e=>{const p=e.target.closest('[data-page]');if(p){page=p.dataset.page;location.hash=page;query=owner=status='';archived=false;render();return;}const b=e.target.closest('[data-action]');if(!b)return;const a=b.dataset.action,id=b.dataset.id,o=(data[page]||[]).find(x=>x.id===id);try{if(a==='new')openEditor(page);else if(a==='edit')openEditor(page,o);else if(a==='refresh')await refresh();else if(a==='export')exportCSV();else if(a==='import')$('#import-file').click();else if(a==='contacts')await showContacts();else if(a==='contact'){const c=contacts.find(x=>x.jid===id),existing=active('clientes').find(x=>x.jid===id);openEditor('clientes',existing||{nome:c.nome,telefone:c.telefone,jid:c.jid});}else if(a==='archive'&&await dialogosPainel.confirmar("Arquivar registro", "Arquivar", 'Arquivar este registro? Você poderá restaurá-lo usando o filtro Arquivados.'))await saveAction({entidade:page,id,acao:'arquivar',versao:o.atualizado});else if(a==='restore')await saveAction({entidade:page,id,acao:'restaurar',versao:o.atualizado});else if(a==='complete'){const t=data.tarefas.find(x=>x.id===id);await saveAction({entidade:'tarefas',id,versao:t.atualizado,concluida:t.concluida?0:1});}else if(a==='conversation')await openConversation(id);else if(a==='card-tarefas')tarefasDoCard(id);else if(a==='card-tarefa-editar'){const t=active('tarefas').find(x=>x.id===id);if(t)openEditor('tarefas',t);}else if(a==='card-tarefa-alternar')await alternarTarefaDoCard(id,b);else if(a==='profile')profile(id);else if(a.startsWith('client-')){const t={'client-op':'oportunidades','client-task':'tarefas','client-activity':'atividades','client-proposal':'propostas'}[a];openEditor(t,{cliente_id:id});}else if(a==='proposal')proposal(id);else if(a==='print')window.print();else if(a==='convert'){const p=data.propostas.find(x=>x.id===id);openEditor('oportunidades',{titulo:p.titulo,cliente_id:p.cliente_id,funil_id:data.funil_padrao,valor_centavos:p.total_centavos,etapa:p.status==='Aceita'?data.config.etapas.find(e=>e.tipo==='ganho').nome:data.config.etapas.find(e=>e.tipo==='aberta').nome,notas:'Proposta: '+p.id});}else if(a==='add-item')addItem();else if(a==='remove-item'){b.closest('.item').remove();proposalTotal();}}catch(err){$('#notice').className='error';$('#notice').textContent=err.message;}});
function stageType(name,fid){const f=fnById(fid||data.funil_padrao);return f?.etapas.find(e=>e.nome===name)?.tipo||'aberta';}
function customFields(t,o){return data.config.campos.filter(f=>f.entidade===t&&f.ativo).map(f=>{const v=o.extras?.[f.id]??'',req=f.obrigatorio?'required':'',attrs=`data-custom="${esc(f.id)}" ${req}`;let input;if(f.tipo==='selecao'||f.tipo==='booleano'){const opts=f.tipo==='booleano'?[['true','Sim'],['false','Não']]:f.opcoes.map(x=>[x,x]);input=`<select ${attrs}><option value="">Selecione…</option>${opts.map(([a,b])=>`<option value="${esc(a)}" ${String(v)===a?'selected':''}>${esc(b)}</option>`).join('')}</select>`;}else input=`<input ${attrs} type="${f.tipo==='numero'?'number':f.tipo==='data'?'date':'text'}" ${f.tipo==='numero'?'step="any"':''} maxlength="5000" value="${esc(v)}">`;return `<label>${esc(f.nome)}${f.obrigatorio?' *':''}${input}</label>`;}).join('');}
function readCustom(t,form){const out={};for(const f of data.config.campos.filter(f=>f.entidade===t&&f.ativo)){const el=form.querySelector(`[data-custom="${f.id}"]`),v=el?.value??'';out[f.id]=v===''?'':f.tipo==='numero'?Number(v):f.tipo==='booleano'?v==='true':v;}return out;}
function customSummary(t,o){return '<div class="custom-summary">'+data.config.campos.filter(f=>f.entidade===t&&f.ativo&&o.extras?.[f.id]!==undefined&&o.extras?.[f.id]!=='').map(f=>`${esc(f.nome)}: ${esc(typeof o.extras[f.id]==='boolean'?(o.extras[f.id]?'Sim':'Não'):o.extras[f.id])}`).join('<br>')+'</div>';}
let settingsVersion=0;
const funnelCount=id=>(data.oportunidades||[]).filter(o=>fnOf(o)===id).length;
function funnelHTML(){const f=draft.funis.find(x=>x.id===draft.atual),n=funnelCount(f.id);return `<h3>Funis e colunas</h3><p class="note">Cada funil tem as próprias colunas (ex.: Vendas, Pós-venda, Cobrança) e cada oportunidade vive em um funil. Em cada funil: uma coluna ganha, uma perdida e pelo menos uma em aberto (3 a 20 colunas). Só dá para apagar funil ou coluna sem oportunidades, inclusive arquivadas.</p><div class="actions"><select id="funnel-pick" aria-label="Funil">${draft.funis.map(x=>`<option value="${esc(x.id)}" ${x.id===f.id?'selected':''}>${esc(x.nome)}${x.id===draft.padrao?' (padrão)':''}</option>`).join('')}</select><input type="color" id="funnel-color" value="${esc(f.cor||'#008069')}" aria-label="Cor do funil">${btn('+ Novo funil','funnel-new')}${btn('Renomear','funnel-rename')}${btn('Tornar padrão','funnel-default')}${btn('↑','funnel-up')}${btn('↓','funnel-down')}${btn('Apagar funil','funnel-delete','','danger')}</div><p class="note">${n?n+(n===1?' oportunidade':' oportunidades')+' neste funil.':'Funil vazio.'}</p><div class="settings-scroll"><div id="stage-rows">${f.etapas.map(stageRow).join('')}</div></div>${btn('+ Coluna','stage-add')}`;}
function commitStages(){const f=draft&&draft.funis.find(x=>x.id===draft.atual),rows=[...document.querySelectorAll('[data-stage-id]')];if(f&&rows.length)f.etapas=rows.map(el=>({id:el.dataset.stageId,...Object.fromEntries([...el.querySelectorAll('[data-setting]')].map(x=>[x.dataset.setting,x.value]))}));}
function paintFunnels(){$('#funnel-section').innerHTML=funnelHTML();}
document.addEventListener('change',e=>{if(!draft)return;if(e.target.id==='funnel-pick'){commitStages();draft.atual=e.target.value;paintFunnels();}if(e.target.id==='funnel-color'){draft.funis.find(x=>x.id===draft.atual).cor=e.target.value;}});
function stageRow(e){return `<div class="settings-row" data-stage-id="${esc(e.id)}"><input data-setting="nome" aria-label="Nome da coluna" maxlength="60" required value="${esc(e.nome)}"><select data-setting="tipo" aria-label="Tipo da coluna">${[['aberta','Em aberto'],['ganho','Ganha'],['perdido','Perdida']].map(([v,l])=>`<option value="${v}" ${v===e.tipo?'selected':''}>${l}</option>`).join('')}</select><input data-setting="cor" type="color" value="${esc(e.cor)}" aria-label="Cor da coluna"><div class="actions">${btn('↑','stage-up')}${btn('↓','stage-down')}${btn('×','stage-remove','','danger')}</div></div>`;}
function fieldRow(f){return `<div class="field-row" data-field-id="${esc(f.id)}"><div class="fields"><label>Nome do campo<input data-field="nome" required maxlength="80" value="${esc(f.nome)}"></label><label>Módulo<select data-field="entidade" ${f.saved?'disabled':''}>${Object.keys(fields).map(t=>`<option value="${t}" ${t===f.entidade?'selected':''}>${esc(label(t))}</option>`).join('')}</select></label><label>Tipo<select data-field="tipo" ${f.saved?'disabled':''}>${[['texto','Texto'],['numero','Número'],['data','Data'],['selecao','Lista de opções'],['booleano','Sim / Não']].map(([v,l])=>`<option value="${v}" ${v===f.tipo?'selected':''}>${l}</option>`).join('')}</select></label><label>Opções da lista (uma por linha)<textarea data-field="opcoes">${esc((f.opcoes||[]).join('\n'))}</textarea></label><label class="check"><input type="checkbox" data-field="obrigatorio" ${f.obrigatorio?'checked':''}>Obrigatório</label><label class="check"><input type="checkbox" data-field="ativo" ${f.ativo?'checked':''}>Ativo</label></div><p class="note">Desative para ocultar o campo mantendo os valores já preenchidos.</p></div>`;}
function renderSettings(){const c=data.config;settingsVersion=c.versao;draft={funis:JSON.parse(JSON.stringify(c.funis)),padrao:c.funil_padrao,atual:(draft&&c.funis.some(f=>f.id===draft.atual))?draft.atual:c.funil_padrao};$('#content').innerHTML=`<form id="settings-form"><section class="panel settings-section"><h3>Empresa</h3><div class="fields">${Object.entries({nome:'Nome da empresa',documento:'CPF / CNPJ',email:'E-mail comercial',telefone:'Telefone',endereco:'Endereço'}).map(([k,l])=>`<label>${l}<input data-company="${k}" maxlength="500" value="${esc(c.empresa[k])}"></label>`).join('')}</div><p class="note">Esses dados aparecem no cabeçalho das propostas.</p></section><section class="panel settings-section" id="funnel-section">${funnelHTML()}</section><section class="panel settings-section"><h3>Campos personalizados</h3><p class="note">Crie campos para clientes, oportunidades, propostas e demais módulos. Campos ativos aparecem nos formulários e nas fichas.</p><div id="field-rows">${c.campos.map(f=>fieldRow({...f,saved:true})).join('')}</div>${btn('+ Campo','field-add')}</section><section class="panel settings-section"><h3>Padrões das propostas</h3><div class="fields"><label>Validade em dias<input id="setting-days" type="number" min="1" max="365" required value="${c.propostas.validade_dias}"></label><label class="wide">Condições comerciais padrão<textarea id="setting-terms" maxlength="10000">${esc(c.propostas.condicoes)}</textarea></label></div><p class="note">Aplicados às novas propostas; propostas existentes mantêm seus textos e datas.</p></section><section class="panel settings-section"><h3>Motivos de cancelamento</h3><label class="wide">Um por linha (opcional)<textarea id="setting-reasons" maxlength="3000" placeholder="Em branco: o painel não pergunta o motivo ao encerrar uma cobrança.">${esc((c.listas&&c.listas.motivos_cancelamento||[]).join('\n'))}</textarea></label><p class="note">Você define a lista. Ao encerrar uma cobrança recorrente na ficha do cliente, o painel pergunta o motivo e mostra os cancelamentos por motivo no Financeiro.</p></section><div class="settings-footer"><button class="btn primary" id="settings-save">Salvar configurações</button><span id="settings-error" class="error" role="alert"></span></div></form>`;
$('#settings-form').onsubmit=async e=>{e.preventDefault();const cfg={empresa:{},propostas:{validade_dias:Number($('#setting-days').value),condicoes:$('#setting-terms').value},funis:(commitStages(),draft.funis),funil_padrao:draft.padrao,listas:{motivos_cancelamento:$('#setting-reasons').value.split('\n').map(s=>s.trim()).filter(Boolean)},campos:[...document.querySelectorAll('[data-field-id]')].map(el=>({id:el.dataset.fieldId,...Object.fromEntries([...el.querySelectorAll('[data-field]')].map(x=>[x.dataset.field,x.type==='checkbox'?x.checked:x.dataset.field==='opcoes'?x.value.split('\n').map(s=>s.trim()).filter(Boolean):x.value]))}))};for(const el of document.querySelectorAll('[data-company]'))cfg.empresa[el.dataset.company]=el.value;$('#settings-save').disabled=true;try{await api({acao:'configurar',config:cfg,versao:settingsVersion});await refresh();toast('Configurações salvas');}catch(err){$('#settings-error').textContent=err.message;}finally{if($('#settings-save'))$('#settings-save').disabled=false;}};
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-action]');if(!b)return;const a=b.dataset.action,row=b.closest('[data-stage-id]');
if(draft&&a.startsWith('funnel-')){commitStages();const i=draft.funis.findIndex(x=>x.id===draft.atual),f=draft.funis[i];
if(a==='funnel-new'){const nome=(await dialogosPainel.pedirTexto({titulo:'Novo funil', rotulo:'Nome do funil', acao:'Continuar'})||'').trim();if(!nome)return;if(draft.funis.some(x=>x.nome.toLowerCase()===nome.toLowerCase())){await dialogosPainel.avisar('Já existe um funil com esse nome.');return;}if(draft.funis.length>=20){await dialogosPainel.avisar('O limite é de 20 funis.');return;}const copiar=await dialogosPainel.confirmar("Colunas do novo funil", "Copiar colunas", 'Copiar as colunas do funil “'+f.nome+'”?\n\nComeçar do zero cria as colunas Novo, Ganho e Perdido.', 'Começar do zero');const id='funil_'+crypto.randomUUID().replace(/-/g,'').slice(0,16),mk=(n,t,c)=>({id:'col_'+crypto.randomUUID().replace(/-/g,'').slice(0,16),nome:n,tipo:t,cor:c||'#008069'});draft.funis.push({id,nome,cor:f.cor||'#008069',etapas:copiar?f.etapas.map(x=>mk(x.nome,x.tipo,x.cor)):[mk('Novo','aberta'),mk('Ganho','ganho'),mk('Perdido','perdido')]});draft.atual=id;toast('Funil criado. Clique em Salvar configurações para guardar.');}
else if(a==='funnel-rename'){const nome=(await dialogosPainel.pedirTexto({titulo:'Renomear funil', rotulo:'Novo nome do funil', valor:f.nome, acao:'Renomear'})||'').trim();if(!nome)return;if(draft.funis.some(x=>x.id!==f.id&&x.nome.toLowerCase()===nome.toLowerCase())){await dialogosPainel.avisar('Já existe um funil com esse nome.');return;}f.nome=nome;}
else if(a==='funnel-default')draft.padrao=f.id;
else if(a==='funnel-up'&&i>0)[draft.funis[i-1],draft.funis[i]]=[draft.funis[i],draft.funis[i-1]];
else if(a==='funnel-down'&&i<draft.funis.length-1)[draft.funis[i+1],draft.funis[i]]=[draft.funis[i],draft.funis[i+1]];
else if(a==='funnel-delete'){if(draft.funis.length<=1){await dialogosPainel.avisar('Mantenha pelo menos um funil.');return;}if(funnelCount(f.id)){await dialogosPainel.avisar('Este funil tem oportunidades. Mova todas (inclusive as arquivadas) para outro funil antes de apagar.');return;}if(!await dialogosPainel.perigo("Apagar funil", "Apagar", 'Apagar o funil “'+f.nome+'” ao salvar?'))return;draft.funis.splice(i,1);if(draft.padrao===f.id)draft.padrao=draft.funis[0].id;draft.atual=draft.funis[0].id;}
paintFunnels();return;}if(a==='stage-add')$('#stage-rows').insertAdjacentHTML('beforeend',stageRow({id:'col_'+crypto.randomUUID(),nome:'Nova coluna',tipo:'aberta',cor:'#008069'}));if(a==='stage-up'&&row.previousElementSibling)row.parentNode.insertBefore(row,row.previousElementSibling);if(a==='stage-down'&&row.nextElementSibling)row.parentNode.insertBefore(row.nextElementSibling,row);if(a==='stage-remove'&&await dialogosPainel.perigo("Remover coluna", "Remover", 'Remover esta coluna ao salvar? Colunas com oportunidades não podem ser removidas.'))row.remove();if(a==='field-add')$('#field-rows').insertAdjacentHTML('beforeend',fieldRow({id:'campo_'+crypto.randomUUID(),nome:'Novo campo',entidade:'clientes',tipo:'texto',ativo:true,obrigatorio:false,opcoes:[]}));});
function sincronizarTema(){
  const tema=window.parent.document.documentElement.dataset.tema;
  if(tema)document.documentElement.dataset.tema=tema;else delete document.documentElement.dataset.tema;
}
sincronizarTema();
new MutationObserver(sincronizarTema).observe(window.parent.document.documentElement,{attributes:true,attributeFilter:['data-tema']});
// [atalhos] barra de mensagem da conversa no CRM, com os mesmos envios da tela do WhatsApp
let composerCleanup=null;
const CONV_EMOJIS='😀 😃 😄 😁 😅 😂 🤣 🙂 😉 😊 😍 🥰 😘 😎 🤩 🥳 🤔 🤗 😐 😴 😢 😭 😡 😱 👍 👎 👏 🙌 🙏 🤝 💪 👋 👌 ✌️ 👀 🔥 ✨ 🎉 ✅ ❌ ⚠️ ❤️ 💙 💚 💰 💳 📈 📅 ⏰ 📌 📎 📞 📱 💻 🚀 🎯 🏆 ☕'.split(' ');
async function uploadFile(f){const r=await fetch('/api/upload?tipo='+encodeURIComponent(f.tipo)+'&nome='+encodeURIComponent(f.nome),{method:'POST',headers:{'X-WhatsApp-Account-ID':WA_ACCOUNT_ID,'X-Painel':'1','Content-Type':'application/octet-stream'},body:f.blob});const d=await r.json();if(!r.ok)window.parent.oferecerAmpliacao?.(d.erro);if(!r.ok||d.success===false)throw Error(d.erro||'Falha ao anexar');return d;}
function setupComposer(c,gen,load){
 const form=$('#conversation-form'),field=$('#conversation-text'),send=$('#conversation-send'),state=$('#conversation-status'),pop=$('#conv-pop'),tray=$('#conv-attach'),file=$('#conv-file'),mic=form.querySelector('[data-tool="mic"]');
 const alive=()=>gen===conversationGeneration&&form.isConnected,say=t=>{if(alive())state.textContent=t;};
 let pending=null,recorder=null,stream=null,timer=null,opened='',quick=null,closed=false;
 const stopStream=()=>{clearInterval(timer);stream?.getTracks().forEach(t=>t.stop());stream=null;};
 const closePop=()=>{if(opened==='cam')stopStream();opened='';pop.hidden=true;pop.innerHTML='';};
 const openPop=(name,html)=>{closePop();opened=name;pop.className='conv-pop '+name;pop.innerHTML=html;pop.hidden=false;};
 const clearPending=()=>{if(pending?.url)URL.revokeObjectURL(pending.url);pending=null;tray.hidden=true;tray.innerHTML='';file.value='';};
 const attach=(blob,nome,tipo)=>{clearPending();const url=URL.createObjectURL(blob);pending={blob,nome,tipo,url};
  tray.innerHTML=(tipo==='voz'?`<audio controls src="${url}"></audio>`:(blob.type.startsWith('image/')?`<img alt="" src="${url}">`:'')+`<span>${esc(nome)}</span>`)+'<button type="button" class="btn small" data-remove>✕ Remover</button>';
  tray.hidden=false;say(tipo==='voz'?'Ouça o áudio e clique em Enviar.':'Anexo pronto. Clique em Enviar.');};
 const insert=t=>{field.setRangeText(t,field.selectionStart,field.selectionEnd,'end');field.focus();};
 const firstName=()=>String(c.nome||'').trim().split(/\s+/)[0]||'';
 const showQuick=async(filter,replace)=>{try{quick??=await api(null,'/api/rapidas');}catch(e){say(e.message);return;}if(!alive())return;
  const list=(Array.isArray(quick)?quick:[]).filter(r=>!filter||String(r.atalho).toLowerCase().includes(filter));
  openPop('rapidas',list.map((r,i)=>`<button type="button" data-quick="${i}"><b>/${esc(r.atalho)}</b> <small>${esc(String(r.texto).slice(0,80))}</small></button>`).join('')||'<p>Nenhuma resposta rápida encontrada.</p>');
  pop.onclick=e=>{const b=e.target.closest('[data-quick]');if(!b)return;const text=String(list[+b.dataset.quick].texto).replace(/\{nome\}/gi,firstName());if(replace)field.value='';insert(text);closePop();if(/\{\w+\}/.test(text))say('Complete os campos entre chaves antes de enviar.');};};
 const showStickers=async()=>{openPop('fig','<p>Carregando figurinhas…</p>');try{const r=await api(null,'/api/figurinhas');if(!alive()||opened!=='fig')return;
   pop.innerHTML=(r.itens||[]).slice(0,60).map(f=>`<button type="button" data-sticker="${esc(f.hash)}" title="${esc(f.nome||'Enviar figurinha')}"><img loading="lazy" alt="${esc(f.nome||'figurinha')}" src="/api/figurinhas/arquivo?h=${encodeURIComponent(f.hash)}&account_id=${encodeURIComponent(WA_ACCOUNT_ID)}"></button>`).join('')||'<p>Nenhuma figurinha salva.</p>';
   pop.onclick=async e=>{const b=e.target.closest('[data-sticker]');if(!b||send.disabled)return;send.disabled=true;closePop();say('Enviando figurinha…');let sending=false;
    try{const f=await api({acao:'preparar',h:b.dataset.sticker},'/api/figurinhas');if(!alive())return;sending=true;await api({jid:c.jid,texto:'',path:f.path,nome:f.nome,tipo:'figurinha'},'/api/enviar');say('Figurinha enviada');send.disabled=false;await load();}
    catch(err){say((sending?'Envio não confirmado. Confira a conversa antes de tentar novamente. ':'A figurinha não foi enviada. ')+err.message);if(!sending)send.disabled=false;}};
  }catch(err){say(err.message);closePop();}};
 const showCamera=async()=>{openPop('cam','<video autoplay playsinline muted></video><button type="button" class="btn small primary" data-shot>Capturar foto</button>');
  try{const s=await navigator.mediaDevices.getUserMedia({video:true,audio:false});if(!alive()||opened!=='cam'){s.getTracks().forEach(t=>t.stop());return;}stream=s;const video=pop.querySelector('video');video.srcObject=s;
   pop.onclick=e=>{if(!e.target.closest('[data-shot]')||!video.videoWidth)return;const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;canvas.getContext('2d').drawImage(video,0,0);canvas.toBlob(b=>{if(!alive()||!b)return;closePop();attach(b,'foto.jpg','foto');},'image/jpeg',0.9);};
  }catch(err){say('Câmera indisponível: '+err.message);closePop();}};
 const record=async()=>{if(recorder){if(recorder.state!=='inactive')recorder.stop();return;}closePop();clearPending();mic.disabled=true;
  try{const s=await navigator.mediaDevices.getUserMedia({audio:true});if(!alive()||closed){s.getTracks().forEach(t=>t.stop());return;}stream=s;
   const type=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/webm'].find(t=>MediaRecorder.isTypeSupported(t))||'',parts=[],rec=new MediaRecorder(s,type?{mimeType:type,audioBitsPerSecond:32000}:undefined),start=Date.now();
   rec.ondataavailable=e=>{if(e.data.size)parts.push(e.data);};
   rec.onstop=()=>{stopStream();recorder=null;mic.classList.remove('rec');if(closed||!alive())return;const blob=new Blob(parts,{type:rec.mimeType||'audio/webm'});attach(blob,'voz'+(blob.type.includes('ogg')?'.ogg':'.webm'),'voz');};
   recorder=rec;rec.start(250);mic.classList.add('rec');say('Gravando… 0 s. Clique no botão vermelho para parar.');timer=setInterval(()=>say('Gravando… '+Math.round((Date.now()-start)/1000)+' s. Clique no botão vermelho para parar.'),1000);
  }catch(err){stopStream();say('Microfone indisponível: '+err.message);}finally{mic.disabled=false;}};
 form.querySelector('.conv-tools').onclick=e=>{const b=e.target.closest('[data-tool]');if(!b)return;const tool=b.dataset.tool;if(tool==='mic'){record();return;}if(recorder){say('Pare a gravação primeiro.');return;}if(tool==='clip'){closePop();file.click();return;}if(opened===tool){closePop();return;}
  if(tool==='emoji'){openPop('emoji',CONV_EMOJIS.map(x=>`<button type="button">${x}</button>`).join(''));pop.onclick=ev=>{const x=ev.target.closest('button');if(x)insert(x.textContent);};}
  else if(tool==='rapidas')showQuick('',false);else if(tool==='fig')showStickers();else if(tool==='cam')showCamera();};
 file.onchange=()=>{const f=file.files[0];if(f)attach(f,f.name,'arquivo');};
 tray.onclick=e=>{if(e.target.closest('[data-remove]')&&!send.disabled){clearPending();say('');}};
 field.onpaste=e=>{const f=[...(e.clipboardData?.files||[])][0];if(f){e.preventDefault();attach(f,f.name||'imagem.png','arquivo');}};
 field.oninput=()=>{const m=field.value.match(/^\/([\p{L}\p{N}_-]{0,30})$/u);if(m)showQuick(m[1].toLowerCase(),true);else if(opened==='rapidas')closePop();};
 field.onkeydown=e=>{if(e.key==='Escape'&&opened){e.preventDefault();e.stopPropagation();closePop();}else if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!matchMedia('(pointer:coarse)').matches){e.preventDefault();if(opened==='rapidas'){pop.querySelector('[data-quick]')?.click();return;}form.requestSubmit();}};
 form.onsubmit=async e=>{e.preventDefault();if(send.disabled)return;if(recorder){say('Pare a gravação antes de enviar.');return;}const text=field.value.trim(),att=pending;if(!text&&!att)return;send.disabled=true;closePop();say('Enviando…');let sending=false;
  try{const body={jid:c.jid,texto:text};if(att){att.path??=(await uploadFile(att)).path;if(!alive())return;Object.assign(body,{path:att.path,nome:att.nome,tipo:att.tipo});if(att.tipo==='voz')body.texto='';}
   sending=true;await api(body,'/api/enviar');if(!alive())return;if(!att||att.tipo!=='voz')field.value='';clearPending();say('Mensagem enviada');send.disabled=false;await load();}
  catch(err){say((sending?'Envio não confirmado. Confira a conversa antes de tentar novamente. ':'Nada foi enviado. ')+err.message);if(!sending)send.disabled=false;}};
 return()=>{closed=true;if(recorder&&recorder.state!=='inactive')recorder.stop();closePop();stopStream();clearPending();};
}
let conversationTimer=null,conversationGeneration=0;
const CHAVE_ESTILO="whatsapp-ia-estilo-respostas";
function followupBrief(clientId){const all=active('oportunidades').filter(o=>o.cliente_id===clientId),op=all.find(o=>stageType(o.etapa,o.funil_id)==='aberta')||all[0];const goal={aberta:'retomar o ponto pendente e avançar a venda com um próximo passo claro',ganho:'venda fechada: acompanhar a entrega e a satisfação, sem vender de novo',perdido:'venda perdida: reabrir a conversa com leveza, sem pressionar'}[op?stageType(op.etapa,op.funil_id):'aberta'];let text='Faça um follow-up. Objetivo: '+goal+'. Hoje é '+new Date().toLocaleDateString('pt-BR')+'. Não repita senhas nem dados de acesso.';if(op){const value=Number(op.valor_centavos)||0;text+=' Venda: '+String(op.titulo||'').slice(0,80)+'; etapa '+op.etapa+(value?'; valor '+(value/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'}):'')+(op.previsao?'; previsão '+op.previsao:'')+(op.notas?'; notas: '+String(op.notas):'')+'.';}return text.slice(0,500);}
async function openConversation(id){const c=client(id);if(!c?.jid)return;clearInterval(conversationTimer);composerCleanup?.();composerCleanup=null;const gen=++conversationGeneration;$('#modal-title').textContent='Conversa · '+c.nome;$('#modal-body').innerHTML=`<div class="dialog-body"><div class="actions"><button type="button" class="btn small primary" id="conversation-followup">✨ Follow-up com IA</button>${btn('Ficha do cliente','chat-profile',id)}${btn('+ Tarefa','client-task',id)}${btn('+ Atividade','client-activity',id)}<a class="btn small" target="_top" href="/?crm_chat=${encodeURIComponent(c.jid)}">WhatsApp completo ↗</a></div><p class="note">Últimas 60 mensagens. Atualização a cada 5 segundos. Mídias completas ficam disponíveis no WhatsApp.</p><div id="conversation-messages" class="conversation-messages" aria-live="polite"></div><form id="conversation-form"><div id="conv-pop" class="conv-pop" hidden></div><div id="conv-attach" class="conv-attach" hidden></div><div class="conv-tools" role="toolbar" aria-label="Atalhos da mensagem"><button type="button" class="conv-tool" data-tool="clip" title="Anexar arquivo" aria-label="Anexar arquivo"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m21.4 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg></button><button type="button" class="conv-tool" data-tool="fig" title="Figurinhas (clicar envia)" aria-label="Figurinhas (clicar envia)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8.5L15.5 3Z"/><path d="M15 3v6h6M8 13h.01M16 13h.01M10 16s.8 1 2 1 2-1 2-1"/></svg></button><button type="button" class="conv-tool" data-tool="cam" title="Tirar foto" aria-label="Tirar foto"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/></svg></button><button type="button" class="conv-tool" data-tool="emoji" title="Emojis" aria-label="Emojis"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01"/></svg></button><button type="button" class="conv-tool" data-tool="rapidas" title="Respostas rápidas (ou digite /)" aria-label="Respostas rápidas (ou digite /)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/></svg></button><button type="button" class="conv-tool" data-tool="mic" title="Gravar áudio" aria-label="Gravar áudio"><svg viewBox="0 0 24 24" aria-hidden="true" class="idle"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3"/></svg><svg viewBox="0 0 24 24" aria-hidden="true" class="stop"><rect x="6" y="6" width="12" height="12" rx="2"/></svg></button></div><input type="file" id="conv-file" hidden><div class="conversation-compose"><textarea id="conversation-text" maxlength="4000" placeholder="Escreva uma mensagem (Enter envia, Shift+Enter quebra a linha)" aria-label="Mensagem para o cliente"></textarea><button class="btn primary" id="conversation-send">Enviar</button></div></form><p id="conversation-status" role="status"></p></div>`;if(!$('#modal').open)$('#modal').showModal();
const load=async()=>{try{const r=await api(null,'/api/mensagens?jid='+encodeURIComponent(c.jid)+'&limite=60');if(gen!==conversationGeneration||!$('#conversation-messages'))return;const box=$('#conversation-messages'),bottom=box.scrollTop+box.clientHeight>=box.scrollHeight-60;box.innerHTML=(r.mensagens||[]).map(m=>`<div class="bubble ${m.eu?'mine':''}">${esc(m.apagada?'Mensagem apagada':m.texto||m.transcricao||(m.midia?'['+m.midia+']':''))}<small>${esc(m.hora||'')}</small></div>`).join('')||'<p>Nenhuma mensagem disponível.</p>';if(bottom)box.scrollTop=box.scrollHeight;}catch(e){if($('#conversation-status'))$('#conversation-status').textContent=e.message;}};
$('#conversation-followup').onclick=async()=>{const button=$('#conversation-followup'),field=$('#conversation-text'),state=$('#conversation-status');const before=field.value;if(before.trim()&&!await dialogosPainel.confirmar("Substituir texto", "Substituir", 'Substituir o texto que está na caixa pelo follow-up da IA?'))return;button.disabled=true;state.textContent='A IA está lendo a conversa…';try{let estilo='';try{estilo=localStorage.getItem(CHAVE_ESTILO)||'';}catch{}const r=await api({jid:c.jid,orientacao:followupBrief(id),personalidade:estilo},'/api/ia/sugerir');if(gen!==conversationGeneration||!field.isConnected)return;if(field.value!==before){state.textContent='Você começou a digitar; o texto da IA não foi colocado. Clique de novo para gerar.';return;}field.value=String(r.texto||'').trim().slice(0,4000);field.focus();state.textContent='Rascunho pronto. Revise e clique em Enviar; nada foi enviado.';}catch(err){if(gen===conversationGeneration&&state.isConnected)state.textContent='Não foi possível gerar o follow-up. '+err.message;}finally{button.disabled=false;}};
composerCleanup=setupComposer(c,gen,()=>load());
await load();conversationTimer=setInterval(()=>{if(!$('#modal').open||!$('#conversation-messages')){clearInterval(conversationTimer);return;}if(!document.hidden)load();},5000);
}
$('#modal').addEventListener('close',()=>{composerCleanup?.();composerCleanup=null;clearInterval(conversationTimer);conversationGeneration++;});document.addEventListener('click',e=>{const b=e.target.closest('[data-action="chat-profile"]');if(b){clearInterval(conversationTimer);composerCleanup?.();composerCleanup=null;conversationGeneration++;profile(b.dataset.id);}});

$('#close').onclick=()=>$('#modal').close();refresh().then(()=>{
 const params=new URLSearchParams(location.search), jid=params.get('jid');
 if(params.has('oportunidade')){
   const op=active('oportunidades').find(o=>o.id===params.get('oportunidade'));
   if(!op)throw Error('Oportunidade indisponível.');
   openEditor('oportunidades',op); $('#crm-aba-oportunidade').click(); return;
 }
 const id=params.get('cliente');
 if(!id && !jid)return;
 const c=active('clientes').find(x=>id ? x.id===id : x.jid===jid);
 if(!c){
   if(id)throw Error('Ficha de cliente indisponível.');
   openEditor('clientes',{nome:params.get('nome')||'',jid,telefone:jid.endsWith('@s.whatsapp.net')?jid.split('@')[0]:''});return;
 }
 const acao=params.get('acao');
 if(['tarefas','atividades'].includes(acao))openEditor(acao,{cliente_id:c.id});
 else profile(c.id);
}).catch(e=>{$('#notice').className='error';$('#notice').textContent=e.message;});
</script></body></html>
