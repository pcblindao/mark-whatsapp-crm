<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Tarefas · Mark CRM</title>
<style>
  :root{font:15px/1.45 system-ui,sans-serif;color:#18332c;background:#f6f8f5;--fundo:#f6f8f5;--papel:#fff;--linha:#dce5de;--suave:#51665c;--verde:#14624b;--verde-escuro:#123b30}
  *{box-sizing:border-box}
  [hidden]{display:none!important}
  body{margin:0}
  body,button,input,select,textarea{font-family:system-ui,sans-serif}
  button,input,select,textarea{font-size:1rem}
  h1,h2,h3,p,blockquote{margin:0}
  a{color:var(--verde)}
  button,.acao{border:1px solid var(--linha);border-radius:9px;min-height:42px;padding:8px 13px;background:var(--papel);color:var(--verde-escuro);font-weight:650;display:inline-flex;justify-content:center;align-items:center;gap:6px;text-decoration:none;cursor:pointer;text-align:center}
  button:hover,.acao:hover{border-color:#8ba99a;background:#f0f6f1}
  button:disabled{cursor:wait;opacity:.65}
  :focus-visible{outline:3px solid #b66d17;outline-offset:3px}
  .primario{background:var(--verde);color:white;border-color:var(--verde)}
  .primario:hover{background:var(--verde-escuro);color:white}
  .icone{width:18px;height:18px;flex:none;stroke:currentColor;stroke-width:1.7;fill:none;stroke-linecap:round;stroke-linejoin:round}
  .topo{background:#edf3ec;border-bottom:1px solid var(--linha)}
  .envoltorio{width:min(1160px,100%);margin:auto;padding:0 32px}
  .cabecalho{min-height:105px;display:flex;align-items:center;justify-content:space-between;gap:16px;padding-block:18px}
  h1{font-size:36px;letter-spacing:-.045em;line-height:1.1}
  .marca{display:flex;align-items:center;gap:14px}
  .marca-icone{width:49px;height:49px;border:1px solid #c7dace;background:#e0ece3;border-radius:13px;display:grid;place-items:center;color:var(--verde-escuro)}
  .marca-icone .icone{width:25px;height:25px}
  .botoes{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .navegacao{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:26px 0 22px}
  .aba{display:flex;justify-content:space-between;min-height:55px;padding:10px 12px;text-align:left}
  .aba[aria-pressed=true]{border-color:#80a78f;background:#e8f2e9;color:#153f32;box-shadow:inset 0 -2px #28735c}
  .quantidade{min-width:24px;border-radius:20px;background:#eaf0eb;padding:2px 5px;text-align:center;font-size:.82rem}
  .aba[aria-pressed=true] .quantidade{background:#d3e6d8}
  .filtros{display:grid;grid-template-columns:2fr 1fr;gap:12px;margin-bottom:22px}
  label{display:grid;gap:5px;font-weight:650;min-width:0}
  input:not([type=checkbox]),select,textarea{min-width:0;width:100%;min-height:42px;border:1px solid #cbd8cf;border-radius:8px;padding:8px 10px;background:var(--papel);color:inherit}
  .linha-titulo{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin:15px 0 12px}
  h2{font-size:24px;letter-spacing:-.026em}
  h3{font-size:17px;line-height:1.35;overflow-wrap:anywhere}
  .apoio{color:var(--suave);font-size:.92rem}
  .lista{display:grid;gap:10px;padding-bottom:30px}
  .cartao{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px 20px;align-items:center;padding:15px 17px;border:1px solid var(--linha);border-radius:12px;background:var(--papel);border-left:4px solid #abc4b5}
  .cartao[data-urgencia=Urgente]{border-left-color:#b44839}
  .cartao[data-urgencia=Alta]{border-left-color:#b77a34}
  .cartao[data-urgencia=Baixa]{border-left-color:#9bafa6}
  .cartao .botoes{justify-content:flex-end}
  .metadados{display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap;margin-top:6px;color:var(--suave);font-size:.9rem;overflow-wrap:anywhere}
  .selo{border-radius:6px;padding:3px 7px;background:#eaf1ec;color:#21473a;font-weight:650}
  .selo.Urgente{background:#faece8;color:#8c3023}
  .selo.Alta{background:#fff0da;color:#76440b}
  .selo.Baixa{background:#f0f2ef;color:#4a6056}
  .origem{grid-column:1/-1;padding:9px 12px;background:#f1f5f1;border-radius:8px;color:#3e594d;overflow-wrap:anywhere;white-space:pre-line}
  .origem span{display:block;margin-bottom:3px;font-size:.83rem;font-weight:650;color:#3a574a}
  .notas{grid-column:1/-1;white-space:pre-line;overflow-wrap:anywhere;color:var(--suave)}
  .leitura{grid-column:1/-1;min-width:0;border-top:1px solid var(--linha)}
  .leitura summary{cursor:pointer;color:var(--verde-escuro);font-weight:650;line-height:44px}
  .leitura .notas{max-width:72ch;line-height:1.65;color:inherit;padding-bottom:8px;white-space:pre-wrap}
  .vazio button{margin:8px 0 0;display:block}
  .filtros{align-items:end}
  .check,button,.acao{min-height:44px}
  .vazio,.aviso{border:1px solid var(--linha);background:var(--papel);border-radius:10px;padding:16px}
  .aviso{margin:14px 0;background:#eaf2eb}
  .erro{background:#fff1eb;color:#822c20;border-color:#e9b9ae}
  .aviso .botoes{display:inline-flex;margin-left:10px}
  .config{max-width:800px;margin:24px 0}
  .config section,fieldset{background:var(--papel);border:1px solid var(--linha);border-radius:12px;padding:16px;margin:0 0 12px;min-width:0}
  .config h3{margin-bottom:10px}
  .config p{margin:6px 0 10px}
  .grupos{max-height:205px;overflow:auto;display:grid;gap:5px;margin-top:8px}
  .check{display:flex;align-items:center;gap:10px;min-height:36px}
  .check input{width:18px;height:18px;accent-color:var(--verde);flex:none}
  .grade{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px 14px;margin:12px 0}
  dialog{border:1px solid var(--linha);border-radius:14px;width:min(650px,calc(100% - 24px));padding:20px;color:inherit;max-height:calc(100% - 24px)}
  dialog::backdrop{background:#12282088}
  dialog textarea{min-height:85px;resize:vertical}
  .largo{grid-column:1/-1}
  .editor-rodape{display:flex;justify-content:flex-end;gap:8px;margin-top:14px}
  @media(max-width:780px){
    .envoltorio{padding-inline:16px}
    .navegacao{grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}
    .aba{min-height:46px}
    .cartao{grid-template-columns:minmax(0,1fr);gap:10px}
    .cartao .botoes{justify-content:flex-start}
  }
  @media(max-width:480px){
    .envoltorio{padding-inline:12px}
    .cabecalho{min-height:79px;gap:7px}
    h1{font-size:28px}
    .marca{gap:0}
    .marca-icone{display:none}
    .cabecalho .botoes{gap:5px}
    .cabecalho button{font-size:.82rem;padding:7px 8px}
    .cabecalho button .icone{display:none}
    .navegacao{grid-template-columns:repeat(2,minmax(0,1fr));margin:15px 0}
    .aba{padding-inline:9px;font-size:.87rem}
    .filtros{gap:7px;grid-template-columns:minmax(0,1fr) minmax(0,1fr);margin-bottom:15px;font-size:.84rem}
    .filtros label{font-size:.86rem}
    .cartao{padding:12px}
    .cartao .botoes{gap:6px}
    .cartao .botoes>*{padding-inline:9px;font-size:.87rem}
    .sugestao .botoes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
    h2{font-size:21px}
    dialog{padding:14px}
  }
  @media(prefers-color-scheme:dark){
    :root{color:#edf6f1;background:#0f1b18;--fundo:#0f1b18;--papel:#172822;--linha:#3b554a;--suave:#b6cac1;--verde:#80dbb9;--verde-escuro:#c6f6e0}
    .topo,.marca-icone,.quantidade,.aviso,.origem,button:hover,.acao:hover{background:#233c32;color:inherit;border-color:var(--linha)}
    .origem span{color:var(--suave)}
    .primario,.primario:hover{color:#092b20;background:var(--verde)}
    .aba[aria-pressed=true],.aba[aria-pressed=true] .quantidade{background:#234d40;color:#effff7}
    .erro{color:#ffdcd2;background:#492922;border-color:#985648}
    input:not([type=checkbox]),select,textarea,dialog{background:var(--papel);border-color:var(--linha)}
  }
</style>
</head>
<body data-conta="__WA_ACCOUNT_ID__">
<header class="topo">
  <div class="envoltorio cabecalho">
    <div class="marca"><span class="marca-icone" aria-hidden="true"><svg class="icone" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="17" rx="2"/><path d="M8 4V2m8 2V2M8 12l2.5 2.5L16 9"/></svg></span><h1>Tarefas</h1></div>
    <div class="botoes">
      <button type="button" id="configurar" hidden><svg class="icone" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2" fill="white"/><circle cx="15" cy="17" r="2" fill="white"/></svg>Configurações</button>
      <button type="button" id="nova" class="primario" hidden><svg class="icone" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>Nova tarefa</button>
    </div>
  </div>
</header>
<main class="envoltorio">
  <div id="mensagem" class="aviso" role="status">Carregando tarefas…</div>
  <div id="quadro" hidden>
    <nav class="navegacao" id="abas" aria-label="Listas de tarefas"></nav>
    <div class="filtros">
      <label>Buscar tarefas<input id="busca" type="search" placeholder="Título ou notas" aria-description="Também busca por cliente e empresa"></label>
      <label>Responsável<select id="responsavel"><option value="">Todos</option></select></label>
    </div>
    <div class="linha-titulo"><h2 id="titulo-lista">Hoje e atrasadas</h2><span class="apoio" id="total"></span></div>
    <div class="lista" id="lista"></div>
  </div>
  <div id="config" class="config" hidden></div>
</main>
<dialog id="editor" aria-labelledby="titulo-editor">
  <form id="formulario">
    <h2 id="titulo-editor"></h2>
    <div id="campos-editor" class="grade"></div>
    <p id="erro-editor" class="aviso erro" role="alert" hidden></p>
    <div class="editor-rodape">
      <button type="button" id="cancelar">Cancelar</button>
      <button type="submit" id="salvar" class="primario">Salvar</button>
    </div>
  </form>
</dialog>
<script>
"use strict";
const $ = id => document.getElementById(id);
const conta = document.body.dataset.conta;
const labelsTipo = {me_pediram:"Me pediram",eu_prometi:"Eu prometi",estou_esperando:"Estou esperando"};
const labelsSituacao = {a_fazer:"A fazer",fazendo:"Fazendo",esperando:"Esperando",feita:"Feita"};
const secoes = {
  hoje:"Hoje e atrasadas", proximas:"Próximos 7 dias", esperando:"Esperando alguém", todas:"Todas", sugestoes:"Sugestões da IA"
};
const parametros = new URLSearchParams(location.search);
$("busca").value = (parametros.get("busca") || "").slice(0,200);
const tela = {aba:Object.hasOwn(secoes,parametros.get("aba")) ? parametros.get("aba") : "hoje",
              dados:null, pessoas:[], edicao:null, config:false, ocupado:false};
const esc = valor => String(valor ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const normal = valor => String(valor || "").normalize("NFD").replace(/\p{M}/gu,"").toLocaleLowerCase("pt-BR");
function opcao(valor, nome, selecionado){
  return `<option value="${esc(valor)}"${valor === selecionado ? " selected" : ""}>${esc(nome)}</option>`;
}
async function api(sufixo="", corpo){
  const url = new URL("/api/tarefas" + sufixo, location.origin);
  url.searchParams.set("account_id", conta);
  const req = corpo ? {method:"POST",headers:{"Content-Type":"application/json","X-Painel":"1","X-WhatsApp-Account-ID":conta},body:JSON.stringify(corpo)} : {};
  const resposta = await fetch(url, {...req, cache:"no-store"});
  const dados = await resposta.json().catch(() => ({}));
  if(resposta.status === 403) throw new Error(dados.erro || "Seu perfil não tem acesso. Peça a liberação ao gestor.");
  if(!resposta.ok || !dados.success) throw new Error(dados.erro || "Não foi possível carregar as tarefas. Tente novamente.");
  return dados;
}
function mensagem(texto, erro=false, tentar){
  const div = $("mensagem");
  div.hidden = !texto;
  div.classList.toggle("erro", erro);
  div.textContent = texto;
  if(tentar){
    const bt = document.createElement("button");
    bt.type = "button";
    bt.textContent = "Tentar novamente";
    bt.onclick = tentar;
    const b = document.createElement("span");
    b.className = "botoes";
    b.append(bt);
    div.append(b);
  }
}
function nomeResponsavel(t){
  return tela.pessoas.find(p => p.id === t.responsavel_id)?.nome || t.responsavel || "";
}
function chaveResponsavel(t){
  if(t.responsavel_id) return t.responsavel_id;
  const porNome = tela.pessoas.filter(p => p.nome === t.responsavel);
  return porNome.length === 1 ? porNome[0].id : "nome:" + t.responsavel;
}
function prazo(t){
  if(!t.prazo) return "Sem prazo";
  const [ano,mes,dia] = t.prazo.split("-");
  const data = t.prazo === tela.dados.hoje ? "Hoje" : `${dia}/${mes}/${ano}`;
  return `${t.atrasada ? "Atrasada · " : ""}${data}${t.prazo_hora ? " às " + t.prazo_hora : ""}`;
}
function origem(t){
  if(!t.conversa_jid || !t.mensagem_id) return "";
  const url = new URL("/", location.origin);
  url.search = new URLSearchParams({account_id:t.conta_origem || conta,crm_chat:t.conversa_jid,crm_msg:t.mensagem_id});
  return `<a class="acao" href="${esc(url.pathname + url.search)}" target="_top">Ver mensagem</a>`;
}
function listas(){
  const {tarefas, sugestoes, hoje, em_sete_dias} = tela.dados;
  const abertas = tarefas.filter(t => t.situacao !== "feita");
  return {
    hoje:abertas.filter(t => t.prazo && t.prazo <= hoje),
    proximas:abertas.filter(t => t.prazo > hoje && t.prazo <= em_sete_dias),
    esperando:abertas.filter(t => t.situacao === "esperando" || t.tipo === "estou_esperando"),
    todas:tarefas,
    sugestoes,
  };
}
function botao(acao, id, rotulo, primario=false){
  return `<button type="button"${primario ? ' class="primario"' : ""} data-acao="${acao}" data-id="${esc(id)}">${rotulo}</button>`;
}
function metadados(t, partes){
  const cliente = t.cliente_nome || t.pessoa;
  partes.push(cliente, t.empresa && t.empresa !== cliente ? t.empresa : "");
  if(t.pessoa && t.pessoa !== cliente && t.pessoa !== t.quem_pediu) partes.push(t.pessoa);
  if(t.quem_pediu && t.quem_pediu !== cliente) partes.push("Pedido por " + t.quem_pediu);
  return partes.filter(Boolean).map(x => `<span>${esc(x)}</span>`).join("");
}
const estadosNotas = {agendado:"Agendado", enviando:"Em andamento", enviado:"Enviado",
  falhou:"Falhou", incerto:"Sem confirmação", cancelado:"Cancelado"};
function estadoNotas(t){
  const estado = estadosNotas[t.envio_notas_status];
  if(!estado || tela.dados.usuario_atual !== "dono") return "";
  const data = new Date(t.envio_notas_em || "");
  let quando = "";
  if(Number.isFinite(data.getTime()) && tela.dados.fuso){
    try{
      quando = " · " + data.toLocaleString("pt-BR",{timeZone:tela.dados.fuso,dateStyle:"short",timeStyle:"short"}) + " (" + tela.dados.fuso + ")";
    }catch{}
  }
  return "WhatsApp · " + estado + quando;
}
function cartaoTarefa(t){
  const urg = ["Urgente","Alta","Normal","Baixa"].includes(t.urgencia) ? t.urgencia : "";
  const dados = metadados(t,[labelsSituacao[t.situacao],labelsTipo[t.tipo],prazo(t),nomeResponsavel(t),estadoNotas(t),t.aviso ? "⏰ Lembrete" : ""]);
  const botoes = origem(t) + (t.pode_editar ? botao("editar",t.id,"Editar") +
    (t.situacao !== "feita" ? botao("feita",t.id,"Marcar feita") : "") : "");
  const texto = t.notas ? '<p class="notas">' + esc(t.notas) + '</p>' : "";
  const notas = (t.notas || "").length > 280
    ? '<details class="leitura"><summary>Ler notas completas</summary>' + texto + '</details>' : texto;
  return `<article class="cartao" data-urgencia="${urg}"><div><h3>${esc(t.titulo)}</h3>
    <div class="metadados"><span class="selo ${urg}">${urg}</span>${dados}</div></div>
    ${botoes ? '<div class="botoes">' + botoes + '</div>' : ""}${notas}</article>`;
}
function cartaoSugestao(s){
  const proposta = s.acao === "concluir" ? "Marcar como feita" : s.acao === "atualizar" ? "Atualizar tarefa" :
    s.situacao === "feita" ? "Criar como feita" : labelsTipo[s.tipo];
  const dados = metadados(s,[proposta,s.prazo ? prazo(s) : "",s.cobranca ? "Urgente" : ""]);
  const botoes = origem(s) + (s.pode_editar ? botao("descartar",s.id,"Descartar") + botao("corrigir",s.id,"Corrigir") +
    botao("aprovar",s.id,"Aprovar",true) : "");
  return `<article class="cartao sugestao"><div><h3>${esc(s.titulo)}</h3><div class="metadados">${dados}</div></div>
    ${botoes ? '<div class="botoes">' + botoes + '</div>' : ""}
    <blockquote class="origem"><span>${esc(s.conversa_nome || "Mensagem de origem")}</span>${esc(s.trecho)}</blockquote></article>`;
}
function render(){
  if(!tela.dados || tela.config) return;
  const grupos = listas();
  const chave = tela.aba;
  const ehSugestao = chave === "sugestoes";
  const termo = normal($("busca").value.trim());
  const pessoa = $("responsavel").value;
  const filtradas = grupos[chave].filter(t => {
    const atual = t.tarefa_id ? tela.dados.tarefas.find(a => a.id === t.tarefa_id) : t;
    return (!pessoa || atual && chaveResponsavel(atual) === pessoa)
      && (!termo || normal([t.titulo,t.notas,t.cliente_nome,t.pessoa,t.empresa].join(" ")).includes(termo));
  }).sort((a,b) => (a.prazo || "9999").localeCompare(b.prazo || "9999") ||
    (a.prazo_hora || "24:00").localeCompare(b.prazo_hora || "24:00"));
  $("abas").innerHTML = Object.entries(secoes).filter(([a]) => a !== "sugestoes" || tela.dados.conversas)
    .map(([a,n]) => `<button type="button" class="aba" data-aba="${a}" aria-pressed="${a === chave}">${n}<span class="quantidade">${grupos[a].length}</span></button>`).join("");
  $("titulo-lista").textContent = secoes[chave];
  $("total").textContent = filtradas.length === 1 ? "1 item" : `${filtradas.length} itens`;
  const vazia = termo || pessoa ? 'Nenhuma tarefa encontrada. Tente outro termo ou responsável.<button id="limpar" type="button">Limpar filtros</button>' : {
    hoje:"Nenhuma tarefa para hoje ou em atraso.",proximas:"Nenhuma tarefa vence nos próximos 7 dias.",
    esperando:"Nenhuma tarefa está esperando alguém.",todas:"Ainda não há tarefas.",
    sugestoes:tela.dados.ia_ligada ? "Nenhuma sugestão para revisar." : "A leitura pela IA está desligada."
  }[chave];
  $("lista").innerHTML = filtradas.length ? filtradas.map(ehSugestao ? cartaoSugestao : cartaoTarefa).join("") :
    `<div class="vazio apoio">${vazia}</div>`;
  if($("limpar")) $("limpar").onclick = () => {
    $("busca").value = $("responsavel").value = "";
    render();
    $("busca").focus();
  };
}
async function carregar(aviso=""){
  $("config").hidden = true;
  tela.config = false;
  $("quadro").hidden = true;
  mensagem("Carregando tarefas…");
  try{
    const [dados,equipe] = await Promise.all([api(),api("/equipe")]);
    tela.dados = dados;
    tela.pessoas = equipe.pessoas;
    if(tela.aba === "sugestoes" && !dados.conversas) tela.aba = "hoje";
    const pessoas = new Map(equipe.pessoas.map(p => [p.id,p.nome]));
    for(const t of dados.tarefas){
      const chave = chaveResponsavel(t);
      if(t.responsavel && !pessoas.has(chave)) pessoas.set(chave,t.responsavel);
    }
    const seletor = $("responsavel");
    const anterior = seletor.value;
    seletor.innerHTML = opcao("","Todos",anterior) + [...pessoas].sort((a,b) => a[1].localeCompare(b[1],"pt-BR"))
      .map(([id,nome]) => opcao(id,nome,anterior)).join("");
    $("configurar").hidden = !dados.gerir;
    $("nova").hidden = !dados.editar;
    $("quadro").hidden = false;
    mensagem(aviso || (dados.avisos ? `${dados.avisos} ${dados.avisos === 1 ? "tarefa perto do prazo ou em atraso" : "tarefas perto do prazo ou em atraso"}.` : ""));
    render();
  }catch(e){ mensagem(e.message, true, () => carregar()); }
}
function input(chave, nome, valor, tipo="text", extras=""){
  return `<label>${nome}<input name="${chave}" type="${tipo}" value="${esc(valor)}" ${extras}></label>`;
}
function select(chave,nome,itens,valor){
  return `<label>${nome}<select name="${chave}">${itens.map(([k,v]) => opcao(k,v,valor)).join("")}</select></label>`;
}
function abrirEditor(tarefa=null, sugestao=null){
  const t = tarefa ? {...tarefa,...sugestao?.mudancas} : {...sugestao};
  if(sugestao?.acao === "concluir") t.situacao = "feita";
  const cliente = t.cliente_id || "";
  const responsavel = t.responsavel_id || tela.pessoas.find(p => p.nome === t.responsavel)?.id || tela.dados.usuario_atual;
  const pessoas = tela.pessoas.map(p => [p.id,p.nome]);
  const clientes = [["","Sem vínculo"],...tela.dados.clientes.map(c => [c.id, c.empresa ? c.nome + " · " + c.empresa : c.nome])];
  tela.edicao = {tarefa,sugestao};
  $("titulo-editor").textContent = sugestao ? "Corrigir sugestão" : tarefa ? "Editar tarefa" : "Nova tarefa";
  $("salvar").textContent = sugestao ? "Salvar e aprovar" : "Salvar";
  $("erro-editor").hidden = true;
  $("campos-editor").innerHTML = `<label class="largo">Título<input name="titulo" value="${esc(t.titulo)}" required maxlength="200" autofocus></label>
    ${select("tipo","Tipo",[["","Sem tipo"],...Object.entries(labelsTipo)],t.tipo || (tarefa ? "" : "me_pediram"))}
    ${select("situacao","Situação",Object.entries(labelsSituacao),t.situacao || "a_fazer")}
    ${select("responsavel_id","Responsável",pessoas,pessoas.some(([id]) => id === responsavel) ? responsavel : tela.dados.usuario_atual)}
    ${select("cliente_id","Cliente do CRM",clientes,cliente)}
    ${input("prazo","Prazo",t.prazo,"date")}${input("prazo_hora","Hora do prazo",t.prazo_hora,"time")}
    ${input("quem_pediu","Quem pediu",t.quem_pediu,"text",'maxlength="160"')}
    ${select("urgencia_manual","Urgência",[["","Automática"],...["Urgente","Alta","Normal","Baixa"].map(n => [n,n])],t.urgencia_manual || "")}
    ${input("empresa","Empresa",t.empresa,"text",'maxlength="160"')}
    ${input("pessoa","Pessoa citada",t.pessoa,"text",'maxlength="160"')}
    ${input("cliente_nome","Nome do cliente citado",t.cliente_nome,"text",'maxlength="160"')}
    <label class="largo">Notas<textarea name="notas" maxlength="10000">${esc(t.notas)}</textarea></label>`;
  const final = String(tela.dados.numero_proprio_final || "");
  const estado = estadoNotas(t);
  const travado = ["enviado","incerto","enviando","falhou"].includes(t.envio_notas_status);
  if(!sugestao && estado){
    const aviso = document.createElement("p");
    aviso.className = "largo apoio";
    aviso.textContent = estado;
    $("campos-editor").append(aviso);
  }
  const destino = String(t.envio_notas_final || final);
  if((tela.dados.pode_enviar_notas === true || t.envio_notas_final) && !sugestao && !t.conversa_jid && !t.mensagem_id &&
      !travado && /^[0-9]{4}$/.test(destino) && tela.dados.fuso){
    $("campos-editor").insertAdjacentHTML("beforeend", `<div id="opcao-notas" class="largo">
      ${check("enviar_notas","Enviar as notas para meu WhatsApp no prazo",t.enviar_notas === true)}
      <p class="apoio">Somente o texto das notas será enviado ao número •••• ${esc(destino)}, no prazo da tarefa (${esc(tela.dados.fuso)}).
      Para cancelar antes do envio, desmarque a opção e salve.</p></div>`);
    atualizarOpcaoNotas();
  }
  $("editor").showModal();
}
async function alterar(pedido, textoOk, dialogo=false){
  if(tela.ocupado) return;
  tela.ocupado = true;
  const botoes = [...$("lista").querySelectorAll("button"), $("salvar")];
  botoes.forEach(b => b.disabled = true);
  try{
    await api("",pedido);
    if(dialogo) $("editor").close();
    await carregar(textoOk);
  }catch(e){
    if(dialogo){ $("erro-editor").hidden = false; $("erro-editor").textContent = e.message; }
    else mensagem(e.message, true, () => carregar());
  }finally{
    botoes.forEach(b => b.disabled = false);
    tela.ocupado = false;
  }
}
function atualizarOpcaoNotas(){
  const f = $("formulario").elements;
  if(!f.enviar_notas) return;
  const disponivel = !f.cliente_id.value && f.responsavel_id.value === tela.dados.usuario_atual && f.situacao.value !== "feita";
  $("opcao-notas").hidden = !disponivel;
  if(!disponivel) f.enviar_notas.checked = false;
  const agendar = disponivel && f.enviar_notas.checked;
  f.prazo.required = f.prazo_hora.required = f.notas.required = agendar;
  f.notas.setCustomValidity(agendar && !f.notas.value.trim() ? "Escreva as notas que deseja enviar." : "");
}
$("formulario").addEventListener("input", atualizarOpcaoNotas);
function limparHora(form){ if(!form.elements.prazo.value) form.elements.prazo_hora.value = ""; }
$("formulario").addEventListener("change", e => {
  atualizarOpcaoNotas();
  if(e.target.name === "prazo") limparHora(e.currentTarget);
});
$("formulario").addEventListener("submit", e => {
  e.preventDefault();
  limparHora(e.currentTarget);
  const campos = Object.fromEntries(new FormData(e.currentTarget));
  if(e.currentTarget.elements.enviar_notas) campos.enviar_notas = e.currentTarget.elements.enviar_notas.checked;
  const {sugestao,tarefa} = tela.edicao;
  if(sugestao) return alterar({acao:"aprovar",id:sugestao.id,revisao:sugestao.revisao,campos},"Sugestão aprovada.",true);
  return alterar({acao:"salvar",id:tarefa?.id,versao:tarefa?.atualizado,campos},"Tarefa salva.",true);
});
$("cancelar").onclick = () => $("editor").close();
$("nova").onclick = () => abrirEditor();
$("abas").addEventListener("click",e => {
  const aba = e.target.closest("[data-aba]")?.dataset.aba;
  if(aba){ tela.aba = aba; render(); $("abas").querySelector(`[data-aba="${aba}"]`)?.focus(); }
});
$("busca").addEventListener("input",render);
$("responsavel").addEventListener("change",render);
$("lista").addEventListener("click", e => {
  const b = e.target.closest("button[data-acao]");
  if(!b || tela.ocupado) return;
  const {acao,id} = b.dataset;
  const t = tela.dados.tarefas.find(tarefa => tarefa.id === id);
  const s = tela.dados.sugestoes.find(sugestao => sugestao.id === id);
  if(acao === "editar" && t) return abrirEditor(t);
  if(acao === "feita" && t) return alterar({acao:"salvar",id,versao:t.atualizado,campos:{situacao:"feita"}},"Tarefa concluída.");
  if(!s) return;
  if(acao === "corrigir") return abrirEditor(tela.dados.tarefas.find(x => x.id === s.tarefa_id),s);
  alterar({acao,id,revisao:s.revisao},acao === "aprovar" ? "Sugestão aprovada." : "Sugestão descartada.");
});
function check(nome, rotulo, marcado, valor="on"){
  return `<label class="check"><input type="checkbox" name="${nome}" value="${esc(valor)}"${marcado ? " checked" : ""}> <span>${esc(rotulo)}</span></label>`;
}
async function configuracoes(){
  tela.config = true;
  $("quadro").hidden = $("nova").hidden = $("configurar").hidden = true;
  $("config").hidden = true;
  mensagem("Carregando configurações…");
  try{
    const {config:c,grupos,uso} = await api("/config");
    const opcoes = new Map(grupos.map(g => [g.id,g.nome]));
    c.grupos_excluidos.forEach(g => { if(!opcoes.has(g)) opcoes.set(g,g); });
    const statusResumo = {enviado:"Resumo enviado hoje.",falhou:"O resumo de hoje falhou. Confira a conexão do WhatsApp.",
      reservado:"O envio de hoje foi iniciado. Confira o WhatsApp."}[uso.resumo];
    $("config").innerHTML = `<form id="form-config"><div class="linha-titulo"><h2>Configurações</h2><button type="button" id="voltar-config">Voltar</button></div>
      <section><h3>Sugestões da IA</h3>${check("ia_ligada","Ler novas mensagens",c.ia_ligada)}
      <p class="apoio">Ao ligar, a IA começa pelas mensagens que chegarem daqui em diante.</p>
      <div class="grade">${input("limite_diario","Limite de análises por dia",c.limite_diario,"number",'required min="1" max="1000"')}</div>
      <p class="apoio">${esc(uso.chamadas)} de ${esc(c.limite_diario)} análises usadas hoje.</p>
      <strong>Grupos excluídos</strong><p class="apoio">Marque os grupos que a IA deve pular.</p>
      <div class="grupos">${[...opcoes].map(([id,nome]) => check("grupo",nome,c.grupos_excluidos.includes(id),id)).join("") || '<p class="apoio">Nenhum grupo disponível.</p>'}</div></section>
      <section><h3>Lembretes</h3>${check("avisos","Mostrar avisos no painel até 1 dia antes do prazo",c.avisos)}
      ${check("resumo","Enviar resumo da manhã pelo WhatsApp",c.resumo)}
      <div class="grade">${input("numero","Número com código do país e DDD",c.numero,"tel",'maxlength="25"')}
      ${input("horario","Horário do resumo",c.horario,"time","required")}
      ${input("fuso","Fuso horário da conta",c.fuso,"text",'required maxlength="80" list="fusos-tarefas"')}</div>
      <datalist id="fusos-tarefas"><option value="America/Sao_Paulo">Brasília</option><option value="America/Manaus">Manaus</option>
      <option value="America/Rio_Branco">Rio Branco</option><option value="America/Noronha">Fernando de Noronha</option></datalist>
      ${statusResumo ? '<p class="apoio">' + statusResumo + '</p>' : ""}</section>
      <button class="primario" type="submit">Salvar configurações</button></form>`;
    $("config").hidden = false;
    mensagem("");
    $("voltar-config").onclick = () => carregar();
    $("form-config").onsubmit = async e => {
      e.preventDefault();
      const dados = new FormData(e.currentTarget);
      const botaoSalvar = e.submitter;
      botaoSalvar.disabled = true;
      try{
        await api("/config",{ia_ligada:dados.has("ia_ligada"),avisos:dados.has("avisos"),resumo:dados.has("resumo"),
          numero:dados.get("numero"),horario:dados.get("horario"),fuso:dados.get("fuso"),
          limite_diario:Number(dados.get("limite_diario")),grupos_excluidos:dados.getAll("grupo")});
        await carregar("Configurações salvas.");
      }catch(erro){ mensagem(erro.message,true); window.scrollTo({top:0}); }
      finally{ botaoSalvar.disabled = false; }
    };
  }catch(e){ mensagem(e.message,true,configuracoes); $("configurar").hidden = false; }
}
$("configurar").onclick = configuracoes;
carregar();
</script>
</body>
</html>
