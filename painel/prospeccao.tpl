<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prospecção</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.css" integrity="sha256-qx5w1Z7EBGW65+cDDaLzzPKBM/1QLmK9WY7vut/XpzI=" crossorigin="anonymous">
<script defer src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.js" integrity="sha256-RamwepGJzlYFTGIKlHzPQeKR5YyV6bYVM7dAqqZe5cs=" crossorigin="anonymous"></script>
<style>
:root {
  color-scheme: light;
  --bg:#f0eeea; --surface:#fff; --muted:#eef3f0; --text:#182822; --sub:#496158;
  --line:#c8d4cd; --accent:#007861; --accent-text:#fff; --focus:#007861; --error:#952e24;
  --control:40px; --radius:12px; --gap:16px;
  font: 14px/1.5 system-ui,sans-serif;
}
:root[data-tema=escuro] {
  color-scheme:dark;
  --bg:#111b20; --surface:#1d292e; --muted:#26373b; --text:#ebf4ee; --sub:#bfcec6;
  --line:#43565a; --accent:#9af0cf; --accent-text:#102a22; --focus:#9af0cf; --error:#ffb1a8;
}
@media(prefers-color-scheme:dark) {
  :root:not([data-tema=claro]) {
    color-scheme:dark;
    --bg:#111b20; --surface:#1d292e; --muted:#26373b; --text:#ebf4ee; --sub:#bfcec6;
    --line:#43565a; --accent:#9af0cf; --accent-text:#102a22; --focus:#9af0cf; --error:#ffb1a8;
  }
}
* { box-sizing:border-box }
[hidden] { display:none!important }
body { margin:0; background:var(--bg); color:var(--text) }
main { height:100dvh; display:flex; flex-direction:column; gap:8px; padding:12px var(--gap) }
h1,h2,h3,p { margin:0; overflow-wrap:anywhere }
h1 { font-size:24px; line-height:1.2; letter-spacing:-.03em }
h2,h3 { font-size:16px; line-height:1.35 }
small,.muted { color:var(--sub) }
small { font-size:12px }
button,input,select,textarea { font:inherit; color:var(--text); background:var(--surface); border:1px solid var(--line); border-radius:8px; min-height:var(--control) }
button { padding:8px 12px; font-weight:650; cursor:pointer }
button:hover:not(:disabled) { border-color:var(--accent); background:var(--muted) }
button.primary { background:var(--accent); color:var(--accent-text); border-color:var(--accent) }
button.primary:hover:not(:disabled) { background:var(--accent); filter:brightness(.92) }
button:disabled { color:var(--sub); background:var(--muted); border-color:var(--line); cursor:default }
:focus-visible { outline:2px solid var(--focus); outline-offset:2px }
input,select,textarea { width:100%; padding:8px 12px; min-width:0 }
input::placeholder,textarea::placeholder { color:var(--sub); opacity:1 }
textarea { min-height:96px; resize:vertical }
input[type=checkbox] { width:18px; min-height:18px; accent-color:var(--accent); margin:0 }
.consulta-ia summary,.ficha summary { width:fit-content; min-height:var(--control); padding-block:10px; cursor:pointer; font-weight:650; color:var(--focus) }
label { font-size:14px; font-weight:650; display:grid; gap:4px; min-width:0 }
label.check { display:flex; min-height:var(--control); align-items:center; gap:8px }
.card { min-width:0; padding:var(--gap); border:1px solid var(--line); border-radius:var(--radius); background:var(--surface) }
.cab,.linha,.paginacao,.acoes { display:flex; align-items:center; gap:8px; flex-wrap:wrap }
.cab { justify-content:space-between }
.abas { display:flex; gap:2px; padding:2px; background:var(--muted); border:1px solid var(--line); border-radius:var(--radius) }
.abas button { border-color:transparent; background:transparent }
.abas button[aria-pressed=true] { background:var(--surface); border-color:var(--line); color:var(--focus) }
.barra-busca { position:relative; z-index:4; padding:8px 12px }
.filtros { display:grid; grid-template-columns:minmax(0,1.25fr) minmax(0,1fr) minmax(80px,.32fr) auto auto; gap:8px; align-items:end }
.filtros-local { display:contents }
.filtros label { font-size:12px }
.filtros input,.filtros select,.filtros button { height:var(--control) }
#buscar-bt { min-width:96px }
#mais-filtros[aria-expanded=true] { background:var(--muted); border-color:var(--accent); color:var(--focus) }
.filtros-extra { position:absolute; top:calc(100% + 6px); right:0; width:min(100%,492px);
  max-height:55dvh; overflow:auto; box-shadow:0 12px 32px #0004 }
.filtros-extra .linha { gap:4px 12px }
.filtros-extra .grade { margin-top:8px }
.filtros-extra .centro { margin-top:8px }
.consulta-ia { margin-top:8px; border-top:1px solid var(--line) }
.grade { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px }
.ia-busca { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:12px; align-items:end }
.pesquisa-card { display:grid; gap:6px; padding:8px 12px }
.pesquisa-card label { font-size:12px }
.pesquisa-card .linha { flex-wrap:nowrap }
.pesquisa-card .linha > :first-child { min-width:0; flex:1 }
.pesquisa-card button { white-space:nowrap }
.pesquisa-card details { min-width:0 }
.pesquisa-card summary { width:fit-content; cursor:pointer; color:var(--focus); font-weight:650; padding-block:4px }
.pesquisa-meta { display:flex; flex-wrap:wrap; align-items:baseline; gap:2px 16px }
#pesquisa-progresso { margin:0 }
#pesquisa-etapas { max-height:100px; overflow:auto; margin:4px 0; padding-inline-start:22px; color:var(--sub); font-size:12px }
#pesquisa-historico[open] .linha { margin:4px 0 }
#pesquisa-historico-status:empty { display:none }
.resultado-web { border-bottom:1px solid var(--line) }
.resultado-web .resultado { border:0 }
.resultado-fonte { display:block; width:fit-content; max-width:90%; margin:0 12px 8px 56px; color:var(--focus); font-size:12px; overflow-wrap:anywhere }
.pino-entrada span { animation:entrada-pino .28s ease-out both }
@keyframes entrada-pino { from { opacity:.25; scale:.65 } to { opacity:1; scale:1 } }
@media(prefers-reduced-motion:reduce) { .pino-entrada span { animation:none } }
@media(max-width:440px) {
  .cab .abas button { padding-inline:10px }
  .pesquisa-card button { padding-inline:8px }
}
.chip { display:inline-flex; align-items:center; font-size:12px; padding:2px 8px; border-radius:999px; background:var(--muted); color:var(--sub) }
#total-filtros { margin-inline-start:4px; padding:0 5px; background:var(--accent); color:var(--accent-text) }
.status { margin:8px 0 0; color:var(--sub); font-size:14px }
.status:empty { margin:0 }
.erro { color:var(--error)!important }
.vistas { display:none }
.area { flex:1; display:grid; grid-template-columns:minmax(0,1fr) clamp(280px,24vw,360px); grid-template-rows:minmax(0,1fr); gap:12px; min-height:390px }
.painel { display:grid; min-width:0; min-height:0 }
.resultados,.mapa-card { padding:0; min-height:0; display:flex; flex-direction:column }
.resultados header,.mapa-cab { flex:none; min-height:44px; padding:6px 12px; border-bottom:1px solid var(--line); display:flex; justify-content:space-between; align-items:center; gap:4px 8px; flex-wrap:wrap }
.mapa-cab>div:first-child { display:flex; align-items:baseline; flex-wrap:wrap; gap:0 8px }
.resultados header small { display:block }
.lista-moldura { position:relative; min-height:0; display:grid }
.lista-moldura.tem-mais::after { content:""; position:absolute; inset:auto 1px 0; height:16px; background:linear-gradient(transparent,light-dark(#18282230,#0009)); pointer-events:none }
.lista { min-height:0; overflow:auto; scrollbar-color:var(--sub) var(--surface); scrollbar-width:thin }
.resultados:has(#paginacao[hidden]) .lista { border-radius:0 0 var(--radius) var(--radius) }
.painel:has(.ficha:not([hidden])) .resultados { display:none }
.resultado { width:100%; min-height:64px; text-align:left; border:0; border-radius:0; border-bottom:1px solid var(--line); padding:10px 16px; display:grid; grid-template-columns:28px minmax(0,1fr); align-items:start; gap:12px }
.resultado:last-child { border-bottom:0 }
.resultado:focus-visible { outline-offset:-3px }
.resultado[aria-pressed=true] { background:var(--muted); box-shadow:inset 4px 0 var(--accent) }
.resultado .indice { display:grid; place-items:center; min-height:28px; background:var(--muted); border:1px solid var(--line); border-radius:50%; color:var(--sub); font-size:12px }
.resultado[aria-pressed=true] .indice { background:var(--accent); color:var(--accent-text); border-color:var(--accent) }
.resultado strong,.resultado small { display:block; overflow-wrap:anywhere }
.resultado small { font-weight:400 }
.resultado-meta { display:flex; align-items:center; flex-wrap:wrap; gap:4px 8px; margin-top:2px }
.selo-situacao { background:var(--pino); color:var(--pino-texto); font-weight:650 }
.paginacao { flex:none; padding:12px 16px; border-top:1px solid var(--line); justify-content:space-between }
.estado { display:grid; justify-items:start; gap:8px; padding:16px; color:var(--sub) }
.estado h3 { color:var(--text) }
.estado button { margin-top:4px }
.estado-icone { display:grid; place-items:center; width:40px; height:40px; border-radius:10px; color:var(--focus); background:var(--muted); margin-bottom:4px }
.estado-icone svg { width:20px; height:20px }
.esqueleto { margin-top:4px; display:grid; width:100%; gap:8px; visibility:hidden; animation:mostrar-esqueleto 0s .3s forwards }
.esqueleto span { display:block; height:12px; border-radius:6px; background:var(--muted) }
.esqueleto span:last-child { width:66% }
@keyframes mostrar-esqueleto { to { visibility:visible } }
.mapa-card { overflow:hidden }
.mapa-cab:has(#acoes-centro[hidden]) { position:absolute; width:1px; height:1px; min-height:0; padding:0; border:0; overflow:hidden; clip-path:inset(50%) }
.mapa-area { position:relative; flex:1; min-height:0; isolation:isolate; background:var(--muted) }
#mapa { position:absolute; inset:0; background:var(--muted); z-index:0 }
.mapa-area.sem-regiao #mapa { visibility:hidden }
.mapa-area.escolhendo-centro::after { content:"+"; position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); z-index:1;
  color:#172a23; font-size:32px; font-weight:700; text-shadow:0 0 3px white,0 0 6px white; pointer-events:none }
.mapa-estilos { position:absolute; z-index:2; top:10px; right:10px; display:flex; gap:2px; padding:2px;
  background:var(--surface); border:1px solid var(--line); border-radius:8px; box-shadow:0 1px 2px #0002 }
.mapa-estilos button { min-height:40px; padding:4px 10px; border-color:transparent; border-radius:6px; font-size:12px }
.mapa-estilos button[aria-pressed=true] { color:var(--accent-text); background:var(--accent); border-color:var(--accent) }
.mapa-estilos button:focus-visible { outline-offset:-3px }
.mapa-estilos button[aria-pressed=true]:focus-visible { outline-color:var(--accent-text) }
#satelite-creditos a { color:inherit }
#satelite-aviso:empty { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%) }
.mapa-contexto { position:absolute; z-index:1; inset:auto 12px 32px; width:fit-content; max-width:calc(100% - 24px); padding:8px 12px; border:1px solid var(--line); border-radius:8px; background:var(--surface); color:var(--sub); font-size:12px; pointer-events:none }
.mapa-area.sem-regiao .mapa-contexto { inset:50% auto auto 50%; width:max-content; transform:translate(-50%,-50%); text-align:center }
#mapa-falha { height:100%; padding:16px; display:grid; place-items:center; color:var(--sub); text-align:center }
.mapa-rodape { flex:none; display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 16px; border-top:1px solid var(--line); padding:6px 12px }
.mapa-resumo { display:flex; align-items:baseline; flex-wrap:wrap; gap:0 8px }
.mapa-resumo strong { color:var(--text) }
#satelite-creditos,#satelite-aviso:not(:empty) { flex-basis:100% }
.legenda { display:flex; flex-wrap:wrap; gap:4px 12px; list-style:none; margin:0; padding:0; color:var(--sub); font-size:12px }
.legenda li { display:flex; align-items:center; gap:5px }
.pino-novo { --pino:light-dark(#205e83,#8dc9f1) }
.pino-contatado { --pino:light-dark(#89500a,#f0b751) }
.pino-respondeu { --pino:light-dark(#256637,#79d593) }
.pino-descartado { --pino:light-dark(#535d69,#b7bec8) }
.pino-bloqueado { --pino:light-dark(#9f2940,#ff929d) }
.legenda i { width:9px; height:9px; border-radius:50%; background:var(--pino) }
.pin,.selo-situacao { --pino-texto:light-dark(#fff,#111b20) }
/* Pinos ficam sobre o mapa claro: cores fortes com texto branco nos dois temas. */
.pin.pino-novo { --pino:#205e83 }
.pin.pino-contatado { --pino:#89500a }
.pin.pino-respondeu { --pino:#256637 }
.pin.pino-descartado { --pino:#535d69 }
.pin.pino-bloqueado { --pino:#9f2940 }
.pin { --pino-texto:#fff }
.pin,.cluster { display:grid; place-items:center; width:44px; height:44px; min-height:0; padding:0; border:0; border-radius:50%; background:transparent; color:#fff; font-size:12px }
.pin span,.cluster span { display:grid; place-items:center; width:32px; height:32px; border:2px solid #fff; border-radius:50%; background:var(--pino); color:var(--pino-texto,#fff); box-shadow:0 2px 6px #132a264d }
.pin:hover:not(:disabled),.cluster:hover:not(:disabled) { background:transparent }
.pin.active span { outline:3px solid #132a26; outline-offset:1px; transform:scale(1.12) }
.pin.active,.pin:focus-visible { z-index:2 }
.cluster span { --pino:#125b4c; width:38px; height:38px; border-width:3px; box-shadow:0 0 0 3px #125b4c4d,0 2px 6px #132a264d }
.pino-popup { pointer-events:none; z-index:3 }
.pino-popup .maplibregl-popup-content { pointer-events:none; background:var(--surface); color:var(--text); padding:8px 12px; border:1px solid var(--line); border-radius:8px; overflow-wrap:anywhere }
.pino-dica { display:grid; gap:2px }
.pino-dica strong { font-size:14px; line-height:1.3 }
.pino-popup .maplibregl-popup-tip { display:none }
.maplibregl-ctrl-attrib button,.maplibregl-ctrl-group button { padding:0; min-height:0 }
.maplibregl-ctrl-group button { width:44px; height:44px }
.ficha { min-height:0; overflow:auto; scrollbar-color:var(--sub) var(--surface); scrollbar-width:thin }
.ficha header { display:flex; align-items:start; justify-content:space-between; gap:8px }
.ficha h2 { font-size:16px }
.ficha .empresa-meta { margin-top:4px }
.ficha dl { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px 16px; margin:12px 0 }
.ficha dt { font-size:12px; color:var(--sub) }
.ficha dd { margin:2px 0 0; overflow-wrap:anywhere }
.acoes { margin-top:12px; align-items:end }
.acoes select { width:auto }
.ficha details { border-top:1px solid var(--line); margin-top:8px }
.ficha details>div,.ficha details>form { display:grid; gap:8px; margin-bottom:8px }
#ia-resultado { display:grid; gap:8px; margin-top:8px }
#conversa-ajuda { display:block; margin-top:8px }
@media(max-width:760px) {
  :root { --control:44px }
  main { padding:8px }
  main[data-vista=lista] { height:auto; min-height:100dvh }
  h1 { font-size:20px }
  .cab { gap:4px }
  .abas button { padding-inline:8px }
  .area { grid-template-columns:minmax(0,1fr) }
  main[data-vista=mapa] .painel,main[data-vista=lista] .mapa-card { display:none }
  main[data-vista=lista] .area { min-height:0; grid-template-rows:auto }
  .vistas { display:flex; align-self:stretch }
  .vistas button { flex:1 }
  .mapa-estilos button { min-height:44px }
  .mapa-contexto { bottom:64px }
  .barra-busca { padding:6px 8px }
  .filtros { grid-template-columns:minmax(0,1fr) auto auto; gap:4px 8px }
  .filtros-local { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; grid-column:1 / -1 }
  .filtros input,.filtros select,.filtros button { padding-inline:8px }
  input,select,textarea { font-size:16px }
  .filtros-extra { max-height:54dvh }
  .ia-busca { grid-template-columns:1fr }
}
@media(max-width:440px) {
  .grade { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .grade label:first-child { grid-column:1/-1 }
  .acoes { display:grid; grid-template-columns:minmax(0,1fr) }
  .acoes select { width:100% }
}
</style>
<!-- DIALOGOS_PAINEL -->
</head>
<body>
<main id="prospeccao" data-vista="mapa">
<header class="cab">
  <h1>Prospecção</h1>
  <nav class="abas" aria-label="Prospecção"><button id="buscar-aba" type="button" aria-pressed="true">Busca</button><button id="ia-aba" type="button" aria-pressed="false" hidden>IA pesquisar</button><button id="salvas-aba" type="button" aria-pressed="false">Empresas salvas</button></nav>
</header>
<form id="buscar" class="card barra-busca">
  <div class="filtros">
    <div class="filtros-local">
      <label>Segmento<input name="segmento" placeholder="Ex.: padaria" aria-describedby="segmento-ajuda" maxlength="100"></label>
      <label>Cidade<input name="cidade" placeholder="Ex.: Campinas" maxlength="100"></label>
    </div>
    <label>Estado<select name="uf" id="uf"><option value="">Todos</option></select></label>
    <button id="buscar-bt" type="submit" class="primary" aria-describedby="busca-ajuda" disabled>Buscar</button>
    <button id="mais-filtros" type="button" aria-expanded="false" aria-controls="filtros-extra">Mais filtros<span id="total-filtros" class="chip" hidden></span></button>
  </div>
  <p id="busca-ajuda" class="status"></p>
  <div id="filtros-extra" class="card filtros-extra" role="region" aria-labelledby="mais-filtros" hidden>
    <p id="segmento-ajuda" class="muted">Em Segmento, informe o nome ou o código da atividade.</p>
    <div class="grade">
      <label>Porte<select name="porte"><option value="">Todos</option><option value="micro">Microempresa</option><option value="pequena">Pequeno porte</option><option value="demais">Demais</option></select></label>
      <label>Idade mínima (anos)<input name="idade" type="number" min="0" max="200" step="1"></label>
      <label>Raio (km)<input name="raio" type="number" min="1" max="200" step="any" aria-describedby="centro-texto"></label>
    </div>
    <div class="linha"><label class="check"><input name="telefone" type="checkbox">Com telefone</label><label class="check"><input name="email" type="checkbox">Com e-mail</label></div>
    <div class="linha centro">
      <button id="escolher-centro" type="button" disabled>Escolher centro no mapa</button>
      <small id="centro-texto">Para buscar por raio, defina o centro no mapa.</small>
    </div>
    <details id="consulta-ia" class="consulta-ia" hidden>
      <summary>Preencher filtros com IA</summary>
      <div class="ia-busca"><label>Que tipo de empresa você procura?<input id="pergunta" maxlength="400" placeholder="Ex.: padarias em Campinas"></label>
      <button id="sugerir" type="button">Preencher filtros</button></div>
    </details>
    <p id="status" class="status" role="status"></p>
  </div>
</form>
<section id="pesquisa-card" class="card pesquisa-card" aria-label="Pesquisar empresas com IA" hidden>
  <form id="pesquisa-form">
    <label for="pesquisa-pedido">Quais empresas você procura?</label>
    <div class="linha"><input id="pesquisa-pedido" maxlength="400" required placeholder="Ex.: padarias no ABC" aria-describedby="pesquisa-custo">
      <button type="submit" id="pesquisa-iniciar" class="primary">Pesquisar</button>
      <button type="button" id="pesquisa-cancelar" hidden>Cancelar</button>
    </div>
  </form>
  <small id="pesquisa-custo"></small>
  <div class="pesquisa-meta">
    <details id="pesquisa-historico">
      <summary>Pesquisas salvas</summary>
      <label for="pesquisa-selecao">Escolha uma pesquisa</label>
      <div class="linha"><select id="pesquisa-selecao"></select><button id="pesquisa-abrir" type="button">Abrir</button></div>
      <div class="linha" id="pesquisa-editar" hidden>
        <input id="pesquisa-titulo" maxlength="120" aria-label="Novo nome da pesquisa">
        <button id="pesquisa-renomear" type="button">Renomear</button>
        <button id="pesquisa-apagar" type="button">Apagar</button>
      </div>
      <p class="status" id="pesquisa-historico-status" role="status"></p>
    </details>
    <details id="pesquisa-andamento" hidden>
      <summary>Etapas da pesquisa</summary><ol id="pesquisa-etapas"></ol>
    </details>
  </div>
  <p class="status" id="pesquisa-progresso" role="status" aria-atomic="true"></p>
  <small id="pesquisa-info" hidden></small>
</section>
<nav class="abas vistas" aria-label="Visualização da busca">
  <button id="ver-mapa" type="button" aria-pressed="true" aria-controls="mapa-card">Mapa</button>
  <button id="ver-lista" type="button" aria-pressed="false" aria-controls="painel-resultados">Lista<span id="total-lista"></span></button>
</nav>
<div class="area">
  <section id="mapa-card" class="card mapa-card" aria-labelledby="mapa-titulo">
    <div class="mapa-cab">
      <div><h2 id="mapa-titulo" tabindex="-1">Mapa</h2></div>
      <div id="acoes-centro" class="linha" hidden>
        <button id="cancelar-centro" type="button">Cancelar</button>
        <button id="definir-centro" class="primary" type="button">Confirmar centro</button>
      </div>
    </div>
    <div class="mapa-area" id="mapa-area">
      <div id="mapa" aria-label="Localização das empresas encontradas"></div>
      <div class="mapa-estilos" id="mapa-estilos" role="group" aria-label="Visualização do mapa" hidden>
        <button id="estilo-mapa" type="button" aria-pressed="true">Mapa</button>
        <button id="estilo-satelite" type="button" aria-pressed="false">Satélite</button>
      </div>
      <p id="mapa-contexto" class="mapa-contexto">Busque empresas para ver os pinos.</p>
      <p id="mapa-falha" hidden>O mapa está indisponível. Consulte os endereços na lista.</p>
    </div>
    <footer class="mapa-rodape">
      <small id="satelite-creditos" hidden><a href="https://cloudless.eox.at" target="_blank" rel="noopener">EOxCloudless</a> · <a href="https://eox.at" target="_blank" rel="noopener">EOX IT Services GmbH</a> · Contém dados Copernicus Sentinel modificados (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener" title="Licença CC BY 4.0" aria-label="Imagens de 2016, licença CC BY 4.0">2016</a>)</small>
      <small class="erro" id="satelite-aviso" role="status"></small>
      <small class="mapa-resumo"><strong id="mapa-regiao" tabindex="-1">Brasil</strong><span id="mapa-aviso"></span></small>
      <ul class="legenda" id="mapa-legenda" aria-label="Situações dos pinos" hidden>
        <li><i class="pino-novo"></i>Novo</li>
        <li><i class="pino-contatado"></i>Contatado</li>
        <li><i class="pino-respondeu"></i>Respondeu</li>
        <li><i class="pino-descartado"></i>Descartado</li>
        <li><i class="pino-bloqueado"></i>Bloqueado</li>
      </ul>
    </footer>
  </section>
  <div id="painel-resultados" class="painel">
    <section class="card resultados" aria-labelledby="resultado-titulo">
      <header>
        <div><h2 id="resultado-titulo" tabindex="-1">Resultados</h2><small id="quantidade" hidden></small></div>
      </header>
      <div id="estado-resultados" class="estado" role="status" hidden></div>
      <div class="lista-moldura"><div class="lista" id="resultados"></div></div>
      <div class="paginacao" id="paginacao" hidden>
        <button type="button" id="anterior">Anterior</button><small id="pagina"></small><button type="button" id="proxima">Próxima</button>
      </div>
    </section>
    <section id="ficha" class="card ficha" hidden aria-labelledby="empresa-nome">
      <header>
        <div><h2 id="empresa-nome" tabindex="-1"></h2><small id="empresa-cnae" class="empresa-meta"></small></div>
        <button id="fechar-ficha" type="button" aria-label="Fechar ficha">Fechar</button>
      </header>
      <dl id="empresa-dados"></dl>
      <p id="empresa-bloqueio" class="erro" hidden>Não contatar. Este cadastro ou telefone está bloqueado.</p>
      <small id="ficha-acesso" hidden>Seu perfil pode consultar empresas. Peça acesso ao administrador para editar.</small>
      <div class="acoes" id="acoes">
        <button id="salvar" class="primary" type="button">Salvar empresa</button>
        <label id="situacao-label" hidden>Situação<select id="situacao"><option value="novo">Novo</option><option value="contatado">Contatado</option><option value="respondeu">Respondeu</option><option value="descartado">Descartado</option></select></label>
        <button id="crm" type="button">Criar oportunidade no CRM</button>
        <button id="conversa" type="button" aria-describedby="conversa-ajuda">Iniciar conversa</button>
      </div>
      <small id="conversa-ajuda" hidden></small>
      <p id="detalhe-status" class="status" role="status"></p>
      <details id="contato">
        <summary>Permissão de contato</summary>
        <div>
          <small id="permissao-texto"></small>
          <label id="origem-label">Como a empresa aceitou receber mensagens?<input id="origem" maxlength="200" placeholder="Ex. Formulário, com data"></label>
          <div class="linha"><button id="permissao" type="button">Registrar permissão</button><button id="bloquear" type="button">Marcar como não contatar</button></div>
        </div>
      </details>
      <details id="qualificar" hidden>
        <summary>Avaliar com IA</summary>
        <form id="qualificar-form">
          <label>Perfil de cliente ideal<input id="perfil" required maxlength="400" placeholder="Ex. Comércio local que vende por encomenda"></label>
          <div><button type="submit" id="avaliar">Avaliar empresa</button></div>
        </form>
        <div id="ia-resultado" hidden>
          <h3 id="nota"></h3><p id="motivo"></p><p id="resumo"></p>
          <label>Rascunho de abordagem<textarea id="mensagem" maxlength="1500"></textarea></label>
          <div><button type="button" id="copiar">Copiar rascunho</button></div>
        </div>
      </details>
    </section>
  </div>
</div>
</main>
<script>
(() => {
  const $ = id => document.getElementById(id);
  const form = $('buscar'), campos = form.elements, rota = '/api/prospeccao';
  const mobile = matchMedia('(max-width:760px)');
  const filtrosExtra = $('filtros-extra'), maisFiltros = $('mais-filtros');
  const pai = window.parent === window ? null : window.parent;
  const preferencia = new URLSearchParams(location.search).get('preferencias') || '';
  const chave = /^(markcrm\.[a-z0-9-]+\.)?painel\.prospeccao\.filtros$/.test(preferencia) ? preferencia : 'painel.prospeccao.filtros';
  const uf = 'AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split(' ');
  const portes = {micro:'Microempresa', pequena:'Pequeno porte', demais:'Demais'};
  const estados = {novo:'Novo', contatado:'Contatado', respondeu:'Respondeu', descartado:'Descartado', bloqueado:'Bloqueado'};
  const nomes = ['segmento','cidade','uf','porte','idade','raio','telefone','email'];
  uf.forEach(u => $('uf').add(new Option(u,u)));
  let permissoes = {}, catalogo = false, itens = [], atual = null;
  let modo = 'buscar', pagina = 1, mais = false, aplicada = null, centro = null, mapa;
  let pronto = false, erroInicial = null, falhaBusca = null, destinoPendente = '';
  let centroRegiao = null, ultimaRegiao = null, escolhendoCentro = false, mapaAjustePendente = true;
  let popup, origemFicha, dadosPinos = new Map();
  const marcadores = new Map();
  let erroMapa = false;
  let ocupado = false, editando = false, esperando = '';
  let pesquisaAtual = null, iniciandoPesquisa = false, timerPesquisa, versaoPesquisa = 0;
  let cobertura = [], historico = [];
  const pinosMostrados = new Set();
  const avisoCobertura = () => cobertura.length ? 'Cidades cobertas pelo catálogo: ' + cobertura.join('; ') + '.' :
    'Esta conta não tem um catálogo da Receita disponível.';
  const pesquisando = () => pesquisaAtual?.estado === 'em_curso';
  const eWeb = item => Boolean(item.fonte);
  function mostrarVista(vista) {
    $('prospeccao').dataset.vista = vista;
    $('ver-mapa').setAttribute('aria-pressed',String(vista === 'mapa'));
    $('ver-lista').setAttribute('aria-pressed',String(vista === 'lista'));
  }
  $('ver-mapa').onclick = () => mostrarVista('mapa');
  $('ver-lista').onclick = () => mostrarVista('lista');
  function abrirFiltros(aberto) {
    filtrosExtra.hidden = !aberto;
    maisFiltros.setAttribute('aria-expanded',String(aberto));
  }
  maisFiltros.onclick = () => abrirFiltros(filtrosExtra.hidden);
  document.addEventListener('pointerdown', e => {
    if (!filtrosExtra.hidden && !filtrosExtra.contains(e.target) && !maisFiltros.contains(e.target)) abrirFiltros(false);
  });
  form.addEventListener('invalid', e => {
    if (filtrosExtra.contains(e.target)) abrirFiltros(true);
  },true);
  function status(mensagem, erro = false, detalhe = false) {
    const sinal = $(detalhe ? 'detalhe-status' : 'status');
    sinal.textContent = mensagem;
    sinal.classList.toggle('erro', erro);
  }
  function lerCampos() {
    const saida = {};
    for (const k of nomes) saida[k] = campos[k].type === 'checkbox' ? campos[k].checked : campos[k].value.trim();
    if (centro) Object.assign(saida, {lat:centro[0], lon:centro[1]});
    return saida;
  }
  function aplicar(f) {
    for (const k of nomes) {
      if (!Object.hasOwn(f,k)) continue;
      if (campos[k].type === 'checkbox') campos[k].checked = f[k] === true;
      else campos[k].value = f[k] ?? '';
    }
    if (Number.isFinite(f.lat) && Number.isFinite(f.lon)) centro = [f.lat, f.lon];
    atualizarFiltros();
  }
  function atualizarFiltros() {
    const f = lerCampos();
    const n = ['porte','idade','raio','telefone','email'].filter(k => f[k]).length;
    $('total-filtros').hidden = !n;
    $('total-filtros').textContent = n;
    $('centro-texto').textContent = centro ? 'Centro do raio: ' + centro.map(v=>v.toFixed(4)).join(', ') : 'Para buscar por raio, defina o centro no mapa.';
    try { localStorage.setItem(chave, JSON.stringify(f)); } catch {}
  }
  try { aplicar(JSON.parse(localStorage.getItem(chave) || '{}')); } catch {}
  try { ultimaRegiao = JSON.parse(localStorage.getItem(chave + '.mapa') || 'null'); } catch {}
  form.addEventListener('input', atualizarFiltros);
  async function api(url, dados) {
    const headers = {'X-WhatsApp-Account-ID':pai?.__WA_ACCOUNT_ID || '__WA_ACCOUNT_ID__'};
    const op = {headers, cache:'no-store'};
    if (dados) {
      headers['Content-Type'] = 'application/json';
      headers['X-Painel'] = '1';
      Object.assign(op,{method:'POST', body:JSON.stringify(dados)});
    }
    const r = await fetch(url, op).catch(() => { throw new Error('A conexão falhou. Tente novamente.'); });
    const d = await r.json().catch(()=>({}));
    if (!r.ok || d.success === false) {
      window.parent.oferecerAmpliacao?.(d.erro);
      const erro = new Error(d.login ? 'Entre no painel novamente.' : d.erro || 'Não foi possível concluir o pedido. Tente novamente.');
      erro.codigo = r.status;
      throw erro;
    }
    return d;
  }
  function botoes() {
    $('buscar-bt').disabled = ocupado || !catalogo;
    $('buscar-bt').textContent = destinoPendente === 'buscar' ? 'Buscando…' : 'Buscar';
    $('buscar-aba').disabled = $('salvas-aba').disabled = ocupado || !pronto;
    $('anterior').disabled = ocupado || pagina <= 1;
    $('proxima').disabled = ocupado || !mais || pagina >= 100;
    $('sugerir').disabled = Boolean(esperando);
    $('ia-aba').disabled = ocupado || !pronto;
    $('pesquisa-iniciar').disabled = editando || iniciandoPesquisa || pesquisando();
    $('pesquisa-iniciar').hidden = $('pesquisa-pedido').readOnly = pesquisando();
    $('pesquisa-cancelar').hidden = !pesquisando();
  }
  const localizado = item => Number.isFinite(item.lat) && Number.isFinite(item.lon);
  const situacaoEmpresa = item => item.bloqueado ? 'bloqueado' : item.salvo && Object.hasOwn(estados,item.situacao) ? item.situacao : 'novo';
  function estadoResultados() {
    const box = $('estado-resultados');
    const carregando = Boolean(destinoPendente) || !pronto && !erroInicial;
    const falha = falhaBusca || erroInicial;
    let titulo, texto, rotulo, agir;
    if (carregando) {
      titulo = destinoPendente === 'buscar' ? 'Buscando empresas…' : 'Carregando empresas…';
    } else if (falha) {
      const proibido = erroInicial?.codigo === 403;
      titulo = proibido ? 'Acesso restrito' : erroInicial ? 'Não foi possível abrir a Prospecção' : 'A busca não foi concluída';
      texto = proibido ? 'Seu perfil não tem acesso à Prospecção. Peça acesso ao administrador da conta.' : falha.message;
      if (!proibido) {
        rotulo = 'Tentar novamente';
        agir = falhaBusca ? falhaBusca.tentar : iniciar;
      }
    } else if (itens.length) {
      box.hidden = true;
      return;
    } else if (modo === 'salvas') {
      titulo = 'Nenhuma empresa salva nesta página';
      texto = 'Abra uma empresa nos resultados e selecione Salvar empresa.';
      rotulo = 'Voltar à busca'; agir = () => $('buscar-aba').click();
    } else if (modo === 'ia') {
      titulo = pesquisando() ? 'A pesquisa está em andamento' : pesquisaAtual ? 'Nenhuma empresa encontrada' : 'Pesquise empresas com IA';
      texto = pesquisando() ? 'As empresas aparecem aqui conforme as fontes são analisadas.' :
        pesquisaAtual ? avisoCobertura() : 'Descreva o segmento e a região que você procura.';
    } else if (aplicada) {
      titulo = 'Nenhuma empresa encontrada';
      texto = avisoCobertura();
      rotulo = 'Limpar filtros'; agir = limparFiltros;
    } else if (catalogo) {
      titulo = 'Encontre sua próxima oportunidade';
      texto = 'Escolha um estado e, se quiser, informe o segmento e a cidade.';
      rotulo = 'Preencher filtros'; agir = () => campos.segmento.focus();
    } else {
      titulo = 'A busca precisa de um catálogo de empresas';
      texto = 'Peça ao administrador da conta para ativar o catálogo.';
      rotulo = permissoes.ia ? 'Pesquisar com IA' : 'Ver empresas salvas';
      agir = () => $(permissoes.ia ? 'ia-aba' : 'salvas-aba').click();
    }
    const icone = document.createElement('span');
    icone.className = 'estado-icone';
    icone.setAttribute('aria-hidden','true');
    icone.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/></svg>';
    const h = document.createElement('h3'); h.textContent = titulo;
    box.replaceChildren(icone,h); box.hidden = false;
    if (texto) {
      const p = document.createElement('p'); p.textContent = texto;
      box.append(p);
    }
    if (rotulo) {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = rotulo; b.onclick = agir;
      box.append(b);
    }
    if (carregando) {
      const esqueleto = document.createElement('div'); esqueleto.className = 'esqueleto';
      esqueleto.setAttribute('aria-hidden','true');
      esqueleto.append(document.createElement('span'),document.createElement('span'));
      box.append(esqueleto);
    }
  }
  const lista = $('resultados');
  function sinalizarRolagem() {
    lista.parentElement.classList.toggle('tem-mais',lista.scrollHeight - lista.scrollTop - lista.clientHeight > 1);
  }
  lista.addEventListener('scroll',sinalizarRolagem,{passive:true});
  new ResizeObserver(sinalizarRolagem).observe(lista);

  function linkFonte(item) {
    const link = document.createElement('a');
    link.href = item.fonte;
    link.target = '_blank'; link.rel = 'noopener noreferrer';
    link.textContent = 'Fonte da web';
    link.setAttribute('aria-label','Fonte da web de ' + item.nome);
    return link;
  }
  function escreverResultados() {
    lista.replaceChildren();
    $('quantidade').hidden = !itens.length;
    $('quantidade').textContent = itens.length + (itens.length === 1 ? ' empresa' : ' empresas') + (modo === 'ia' ? '' : ' nesta página');
    $('total-lista').textContent = itens.length ? ' (' + itens.length + ')' : '';
    itens.forEach((item,i) => {
      const b = document.createElement('button'), indice = document.createElement('span');
      const nome = document.createElement('strong'), local = document.createElement('small'), conteudo = document.createElement('span');
      const meta = document.createElement('span'), selo = document.createElement('span');
      b.type = 'button'; b.className = 'resultado'; b.dataset.cnpj = item.cnpj;
      b.setAttribute('aria-pressed', String(item.cnpj === atual?.cnpj));
      indice.className = 'indice'; indice.textContent = i + 1; indice.setAttribute('aria-hidden','true');
      nome.textContent = item.nome;
      local.textContent = [item.cidade, item.uf, item.segmento].filter(Boolean).join(' · ');
      const situacao = situacaoEmpresa(item);
      meta.className = 'resultado-meta';
      selo.className = 'chip selo-situacao pino-' + situacao; selo.textContent = estados[situacao];
      meta.append(local,selo);
      if (eWeb(item)) {
        const fonte = document.createElement('span');
        fonte.className = 'chip'; fonte.textContent = item.confirmado ? 'CNPJ confirmado' : 'Confira antes de contatar';
        meta.append(fonte);
      }
      if (!localizado(item) || eWeb(item) && item.localizacao_fonte.includes('aproximado')) {
        const chip = document.createElement('span'); chip.className = 'chip'; chip.textContent = localizado(item) ? 'Pino aproximado' : 'Sem localização';
        meta.append(chip);
      }
      conteudo.append(nome,meta);
      b.append(indice,conteudo);
      b.onclick = () => selecionar(item,b);
      if (eWeb(item)) {
        const linha = document.createElement('div'), fonte = linkFonte(item);
        linha.className = 'resultado-web'; fonte.className = 'resultado-fonte';
        linha.append(b,fonte); lista.append(linha);
      } else lista.append(b);
    });
    sinalizarRolagem();
    $('paginacao').hidden = pagina === 1 && !mais;
    $('pagina').textContent = 'Página ' + pagina;
    estadoResultados();
    botoes();
  }
  function focar(secao, bloco='nearest') {
    secao.focus({preventScroll:true});
    secao.scrollIntoView({block:bloco});
  }
  function selecionar(item, origem) {
    if (editando || ocupado) return;
    atual = item;
    origemFicha = origem;
    $('qualificar').open = $('contato').open = false;
    $('ia-resultado').hidden = true;
    $('origem').value = '';
    status('', false, true);
    document.querySelectorAll('.resultado').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.cnpj===item.cnpj)));
    ficha();
    popup?.remove();
    if (mapa && localizado(item)) {
      mapaAjustePendente = false;
      mapa.jumpTo({center:[item.lon,item.lat],zoom:Math.max(17,mapa.getZoom())});
    }
    mapa?.triggerRepaint();
    if (mobile.matches) mostrarVista('lista');
    focar($('empresa-nome'),mobile.matches ? 'start' : 'nearest');
  }
  $('fechar-ficha').onclick = () => {
    if (editando) return;
    atual = null;
    document.querySelector('.resultado[aria-pressed=true]')?.setAttribute('aria-pressed','false');
    ficha(); mapa?.triggerRepaint();
    const doMapa = origemFicha?.classList.contains('pin');
    if (doMapa && mobile.matches) mostrarVista('mapa');
    focar(origemFicha?.isConnected ? origemFicha : $(doMapa ? 'mapa-regiao' : 'resultado-titulo'));
  };
  function ficha() {
    $('ficha').hidden = !atual;
    if (!atual) return;
    const d = atual;
    $('empresa-nome').textContent = d.nome;
    $('empresa-cnae').textContent = [d.segmento,d.cnae && 'Código da atividade ' + d.cnae].filter(Boolean).join(' · ');
    const linhas = [
      ['CNPJ',d.cnpj.startsWith('web-') ? 'Ainda não confirmado' : d.cnpj.replace(/^(..)(...)(...)(....)(..)$/, '$1.$2.$3/$4-$5')],
      ['Porte',portes[d.porte]],
      ['Endereço',[d.endereco,d.cidade,d.uf].filter(Boolean).join(', ')],
      ['Em atividade desde',d.abertura && d.abertura.split('-').reverse().join('/')],
      ['Telefone',d.telefone ? '+' + d.telefone : ''],
      ['E-mail',d.email], ['Site',d.site], ['Fonte cadastral',[d.cadastro_fonte || (d.edicao && 'Receita Federal'),d.edicao,d.cadastro_consultado && 'Consultado em ' + d.cadastro_consultado.split('-').reverse().join('/')].filter(Boolean).join(' · ')],
      ['Fonte da coordenada', d.localizacao_fonte || 'Sem localização no mapa']
    ];
    const lista = $('empresa-dados'); lista.replaceChildren();
    for (const [rotulo,valor] of linhas) {
      if (rotulo === 'Fonte da coordenada' && !valor) continue;
      const box = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = rotulo; dd.textContent = valor || 'Não informado'; box.append(dt,dd); lista.append(box);
    }
    if (eWeb(d)) {
      const box = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = 'Confira antes de contatar'; dd.append(linkFonte(d)); box.append(dt,dd); lista.append(box);
    }
    $('empresa-bloqueio').hidden = !d.bloqueado;
    $('ficha-acesso').hidden = Boolean(permissoes.salvar);
    $('salvar').hidden = d.salvo || !permissoes.salvar;
    $('situacao-label').hidden = !d.salvo;
    $('situacao').disabled = !permissoes.salvar || editando;
    if (!editando) $('situacao').value = d.situacao;
    $('crm').hidden = !pai || !permissoes.crm;
    $('conversa').hidden = !pai || !permissoes.conversar;
    $('conversa').disabled = editando || !d.permissao || d.bloqueado;
    $('conversa-ajuda').hidden = $('conversa').hidden || !d.bloqueado && Boolean(d.permissao);
    $('conversa-ajuda').textContent = d.bloqueado ? 'A conversa está bloqueada.' : !d.telefone ?
      'O cadastro não tem telefone.' : d.salvo ? 'Registre a permissão para iniciar a conversa.' : 'Salve a empresa para registrar a permissão.';
    $('contato').hidden = !permissoes.salvar;
    $('origem-label').hidden = $('permissao').hidden = d.bloqueado || !d.telefone;
    $('permissao').disabled = editando || !d.salvo;
    $('permissao-texto').textContent = d.bloqueado ? 'O bloqueio também vale para outros registros com este telefone.' :
      !d.telefone ? 'A fonte não informou telefone.' : !d.salvo ? 'Salve a empresa para registrar a permissão.' :
      d.permissao ? 'Permissão registrada para este telefone.' : 'Registre a permissão antes de iniciar a conversa.';
    $('bloquear').textContent = d.bloqueio_proprio ? 'Remover bloqueio' : 'Marcar como não contatar';
    $('bloquear').disabled = editando || (d.bloqueio_proprio && !permissoes.desbloquear);
    $('qualificar').hidden = !permissoes.ia || !permissoes.salvar;
    for (const id of ['salvar','crm','avaliar']) $(id).disabled = editando;
  }
  const brasil = [-53,-14];
  const fontePinos = 'empresas-prospeccao';
  const camadaPinos = 'alvos-prospeccao';
  const estiloMapa = 'https://tiles.openfreemap.org/styles/liberty';
  const fonteSatelite = 'imagem-satelite';
  const chaveSatelite = chave + '.satelite';
  const pinturaRotulos = new Map();
  let tempoSatelite;
  const ponto = (coordinates,properties={}) => ({type:'Feature',geometry:{type:'Point',coordinates},properties});
  const colecao = features => ({type:'FeatureCollection',features});
  const regiaoBusca = f => [f.cidade,f.uf].filter(Boolean).join(' · ');
  const parValido = par => Array.isArray(par) && par.length === 2 && par.every(Number.isFinite);

  function atualizarMapaTexto() {
    const quantidade = dadosPinos.size;
    const regiao = aplicada && regiaoBusca(aplicada);
    const semRegiao = !escolhendoCentro && Boolean(aplicada) && !aplicada.raio && !quantidade && !centroRegiao;
    $('mapa-area').classList.toggle('sem-regiao',semRegiao);
    $('mapa-area').classList.toggle('escolhendo-centro',escolhendoCentro);
    $('mapa-regiao').textContent = escolhendoCentro ? 'Centro do raio' :
      aplicada?.raio ? 'Raio de ' + aplicada.raio + ' km' :
      regiao || (itens.length ? 'Localização das empresas' : ultimaRegiao?.nome || 'Brasil');
    $('mapa-contexto').textContent = escolhendoCentro ? 'Mova o mapa e confirme o centro.' :
      semRegiao ? 'A região ainda não tem uma localização no catálogo.' :
      aplicada ? 'Nenhum pino nesta página.' : 'Busque empresas para ver os pinos.';
    $('mapa-contexto').hidden = $('mapa').hidden || Boolean(erroInicial) || !escolhendoCentro && Boolean(quantidade);
    $('mapa-legenda').hidden = !quantidade || $('mapa').hidden;
    const aproximados = modo === 'ia' && itens.some(item => eWeb(item) && item.localizacao_fonte.includes('aproximado'));
    $('mapa-aviso').textContent = (erroMapa ? 'Mapa base indisponível. Os endereços continuam na lista. ' : '') +
      (itens.length ? quantidade + ' de ' + itens.length + ' no mapa.' : '') +
      (aproximados ? ' Há pinos aproximados do IBGE.' : '');
    $('mapa-estilos').hidden = !mapa?.getLayer(camadaPinos) || semRegiao || $('mapa').hidden;
    $('satelite-creditos').hidden = $('mapa-estilos').hidden || !mapa?.getSource(fonteSatelite);
    $('acoes-centro').hidden = !escolhendoCentro;
    $('escolher-centro').disabled = !mapa || !pronto || ocupado;
  }

  function ajustarMapa() {
    const locais = [...dadosPinos.values()];
    if (aplicada?.raio && Number.isFinite(aplicada.lat) && Number.isFinite(aplicada.lon)) {
      const area = circulo(aplicada.lat,aplicada.lon,Number(aplicada.raio));
      mapa.fitBounds(area.reduce((limites,p) => limites.extend(p),new maplibregl.LngLatBounds()),
        {padding:32,maxZoom:16,duration:0});
    } else if (locais.length) {
      const limites = new maplibregl.LngLatBounds();
      locais.forEach(({item}) => limites.extend([item.lon,item.lat]));
      // Reserve espaço para o zoom à esquerda e os créditos no rodapé.
      const suave = modo === 'ia' && !matchMedia('(prefers-reduced-motion: reduce)').matches;
      mapa.fitBounds(limites,{padding:{top:48,right:48,bottom:76,left:76},maxZoom:14,duration:suave ? 350 : 0});
    } else if (parValido(centroRegiao) || !aplicada && parValido(ultimaRegiao?.centro)) {
      mapa.jumpTo({center:centroRegiao || ultimaRegiao.centro,zoom:12});
    } else if (!aplicada && centro) {
      mapa.jumpTo({center:[centro[1],centro[0]],zoom:10});
    } else if (!aplicada) {
      mapa.jumpTo({center:brasil,zoom:mapa.getContainer().clientWidth > 580 ? 3.4 : 2.9});
    }
  }

  function desenharMapa(ajustar) {
    dadosPinos = new Map(itens.flatMap((item,i) => localizado(item) ? [[item.cnpj,{item,numero:i+1}]] : []));
    atualizarMapaTexto();
    mapaAjustePendente ||= ajustar;
    const fonte = mapa?.getSource(fontePinos);
    if (!fonte) return;
    popup?.remove();
    for (const {marca} of marcadores.values()) marca.remove();
    marcadores.clear();
    fonte.setData(colecao([...dadosPinos.values()].map(({item}) => ponto([item.lon,item.lat],{cnpj:item.cnpj}))));
    if (mapaAjustePendente && $('mapa').clientWidth) {
      ajustarMapa(); mapaAjustePendente = false;
    }
  }

  function posicionarDica(botao) {
    const area = mapa.getContainer().getBoundingClientRect();
    const alvo = botao.getBoundingClientRect();
    const {width,height} = popup.getElement().getBoundingClientRect();
    const x = alvo.left + alvo.width / 2, y = alvo.top + alvo.height / 2;
    const esquerda = area.left + 8 + width / 2, direita = area.right - 8 - width / 2;
    const limitarX = valor => Math.max(esquerda,Math.min(direita,valor));
    // Procure um espaço livre acima do pino. Perto da borda, tente abaixo.
    const obstaculos = [...marcadores.values()].map(({bt}) => bt.firstElementChild.getBoundingClientRect());
    const controles = mapa.getContainer().querySelectorAll('.maplibregl-ctrl-group,.maplibregl-ctrl-attrib');
    for (const controle of controles) obstaculos.push(controle.getBoundingClientRect());
    obstaculos.push($('mapa-estilos').getBoundingClientRect());
    const acima = alvo.top - 8, abaixo = alvo.bottom + 8 + height;
    const alternativas = obstaculos.flatMap(r => [r.top - 8,r.bottom + 8 + height])
      .sort((a,b) => Math.abs(a-acima) - Math.abs(b-acima));
    for (const base of [acima,abaixo,...alternativas]) {
      if (base - height < area.top + 8 || base > area.bottom - 8) continue;
      const faixa = obstaculos.filter(r => r.top < base + 4 && r.bottom > base - height - 4);
      const colunas = [x,...faixa.flatMap(r => [r.left - width / 2 - 4,r.right + width / 2 + 4])]
        .map(limitarX).sort((a,b) => Math.abs(a-x) - Math.abs(b-x));
      const coluna = colunas.find(c => faixa.every(r => c + width / 2 <= r.left - 4 || c - width / 2 >= r.right + 4));
      if (coluna !== undefined) { popup.setOffset([coluna-x,base-y]); return; }
    }
    // Em mapas estreitos, preserve o acesso aos controles se os pinos ocuparem toda a área livre.
    const topoLivre = Math.max(...[...controles].filter(el => el.matches('.maplibregl-ctrl-group'))
      .map(el => el.getBoundingClientRect().bottom),$('mapa-estilos').getBoundingClientRect().bottom);
    popup.setOffset([limitarX(x)-x,Math.max(topoLivre + 8 + height,acima)-y]);
  }

  function criarMarcador(id, posicao, dados, grupo) {
    const b = document.createElement('button');
    const rotulo = document.createElement('span');
    b.type = 'button'; b.setAttribute('role','button'); b.append(rotulo);
    if (grupo) {
      b.className = 'cluster'; rotulo.textContent = grupo.point_count;
      b.setAttribute('aria-label',grupo.point_count + ' empresas próximas. Aproximar mapa');
      b.onclick = async () => {
        try {
          const zoom = await mapa.getSource(fontePinos).getClusterExpansionZoom(grupo.cluster_id);
          if (marcadores.get(id)?.bt === b) mapa.jumpTo({center:posicao,zoom});
        } catch {
          // A busca pode substituir esse agrupamento antes de o cálculo terminar.
        }
      };
    } else {
      const {item,numero} = dados;
      const situacao = situacaoEmpresa(item);
      b.className = 'pin pino-' + situacao; rotulo.textContent = numero;
      if (modo === 'ia' && !pinosMostrados.has(item.cnpj)) b.classList.add('pino-entrada');
      if (modo === 'ia') pinosMostrados.add(item.cnpj);
      b.setAttribute('aria-label',item.nome + ' · ' + estados[situacao]);
      b.onclick = () => selecionar(item,b);
      const mostrar = () => {
        const conteudo = document.createElement('div');
        conteudo.className = 'pino-dica';
        const nome = document.createElement('strong'), segmento = document.createElement('small');
        nome.textContent = item.nome; segmento.textContent = item.segmento;
        conteudo.append(nome);
        if (item.segmento) conteudo.append(segmento);
        popup.setLngLat(posicao).setDOMContent(conteudo).addTo(mapa);
        posicionarDica(b);
      };
      b.addEventListener('pointerenter',mostrar);
      b.addEventListener('focus',mostrar);
      b.addEventListener('pointerleave',() => { if (document.activeElement !== b) popup.remove(); });
      b.addEventListener('blur',() => popup.remove());
    }
    const marca = new maplibregl.Marker({element:b}).setLngLat(posicao).addTo(mapa);
    return {marca,bt:b};
  }

  function sincronizarMarcadores() {
    // A fonte decide quais pontos aparecem juntos em cada nível de zoom.
    const visiveis = new Map();
    for (const f of mapa.queryRenderedFeatures({layers:[camadaPinos]})) {
      const grupo = f.properties.cluster ? f.properties : null;
      const id = grupo ? 'grupo-' + grupo.cluster_id : f.properties.cnpj;
      const dados = dadosPinos.get(id);
      if (grupo || dados) visiveis.set(id,{posicao:f.geometry.coordinates,dados,grupo});
    }
    if (atual && dadosPinos.has(atual.cnpj) && mapa.getBounds().contains([atual.lon,atual.lat])) {
      visiveis.set(atual.cnpj,{posicao:[atual.lon,atual.lat],dados:dadosPinos.get(atual.cnpj)});
    }
    for (const [id,m] of marcadores) {
      if (visiveis.has(id)) continue;
      if (m.bt.matches(':hover,:focus')) popup.remove();
      m.marca.remove(); marcadores.delete(id);
    }
    for (const [id,{posicao,dados,grupo}] of visiveis) {
      if (!marcadores.has(id)) marcadores.set(id,criarMarcador(id,posicao,dados,grupo));
      const bt = marcadores.get(id).bt;
      if (!grupo) {
        const ativo = id === atual?.cnpj;
        bt.classList.toggle('active',ativo);
        bt.setAttribute('aria-pressed',String(ativo));
      }
    }
  }

  function circulo(lat,lon,raio) {
    const borda = [];
    const p = lat * Math.PI / 180, r = raio / 6371;
    for (let i = 0; i <= 48; i++) {
      const a = i % 48 * 2 * Math.PI / 48;
      const y = Math.asin(Math.sin(p)*Math.cos(r) + Math.cos(p)*Math.sin(r)*Math.cos(a));
      const x = Math.atan2(Math.sin(a)*Math.sin(r)*Math.cos(p), Math.cos(r)-Math.sin(p)*Math.sin(y));
      borda.push([lon+x*180/Math.PI,y*180/Math.PI]);
    }
    return borda;
  }
  function marcarCentro() {
    const fonte = mapa?.getSource('raio-prospeccao');
    if (!fonte) return;
    const dados = [];
    if (centro && modo === 'buscar') {
      const [lat,lon] = centro;
      const raio = Number(campos.raio.value);
      dados.push(ponto([lon,lat]));
      if (raio >= 1 && raio <= 200)
        dados.push({type:'Feature',geometry:{type:'Polygon',coordinates:[circulo(lat,lon,raio)]}});
    }
    fonte.setData(colecao(dados));
  }
  function mostrarSatelite(ativo, falhou = false) {
    clearTimeout(tempoSatelite);
    if (ativo) {
      mapa.addSource(fonteSatelite,{
        type:'raster', tileSize:256, maxzoom:14,
        tiles:['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg']
      });
      // No Liberty, as divisas e os rótulos ficam acima da imagem.
      mapa.addLayer({id:fonteSatelite,type:'raster',source:fonteSatelite},
        mapa.getLayer('boundary_3') ? 'boundary_3' : 'raio-area');
      tempoSatelite = setTimeout(() => mostrarSatelite(false,true),12000);
    } else if (mapa.getSource(fonteSatelite)) {
      mapa.removeLayer(fonteSatelite);
      mapa.removeSource(fonteSatelite);
    }
    const cor = {'text-color':'#fff','text-halo-color':'#172722','text-halo-width':1.5};
    for (const [id,pintura] of pinturaRotulos) {
      for (const [prop,valor] of Object.entries(pintura)) {
        mapa.setPaintProperty(id,prop,ativo ? cor[prop] : valor);
      }
    }
    $('estilo-mapa').setAttribute('aria-pressed',String(!ativo));
    $('estilo-satelite').setAttribute('aria-pressed',String(ativo));
    atualizarMapaTexto();
    $('satelite-aviso').textContent = falhou ? 'Satélite indisponível. Voltamos ao mapa.' : '';
    try { localStorage.setItem(chaveSatelite,ativo ? 'satelite' : 'mapa'); } catch {}
  }

  function iniciarMapa() {
    try {
      if (!window.maplibregl) throw new Error();
      mapa = new maplibregl.Map({container:'mapa',style:estiloMapa,
        center:brasil,zoom:3,renderWorldCopies:false,cooperativeGestures:matchMedia('(pointer:coarse)').matches,
        maxZoom:19,dragRotate:false,pitchWithRotate:false,locale:{
          'AttributionControl.ToggleAttribution':'Créditos do mapa',
          'NavigationControl.ZoomIn':'Aproximar','NavigationControl.ZoomOut':'Afastar','Map.Title':'Mapa das empresas',
          'CooperativeGesturesHandler.WindowsHelpText':'Use Ctrl e a rodinha para dar zoom no mapa',
          'CooperativeGesturesHandler.MacHelpText':'Use ⌘ e a rodinha para dar zoom no mapa',
          'CooperativeGesturesHandler.MobileHelpText':'Use dois dedos para mover o mapa'
        }});
    } catch {
      $('mapa').hidden = true; $('mapa-falha').hidden = false; atualizarMapaTexto(); return;
    }
    ajustarMapa();
    // Ao voltar da Lista no celular, recalcule o tamanho da área que estava oculta.
    new ResizeObserver(() => {
      if (!$('mapa').clientWidth) return;
      mapa.resize();
      if (mapaAjustePendente && mapa.getSource(fontePinos)) {
        ajustarMapa(); mapaAjustePendente = false;
      }
    }).observe($('mapa'));
    popup = new maplibregl.Popup({className:'pino-popup',anchor:'bottom',maxWidth:'min(232px, calc(100% - 16px))',
      closeButton:false,closeOnClick:false,closeOnMove:true,focusAfterOpen:false});
    mapa.addControl(new maplibregl.NavigationControl({showCompass:false}),'top-left');
    mapa.on('error', evento => {
      if (evento.sourceId === fonteSatelite) {
        if (mapa.getSource(fonteSatelite)) mostrarSatelite(false,true);
        return;
      }
      erroMapa = true; atualizarMapaTexto();
    });
    mapa.on('sourcedata', evento => {
      if (evento.sourceId === fonteSatelite && evento.coord) {
        clearTimeout(tempoSatelite);
      }
    });
    mapa.on('style.load', () => {
      erroMapa = false;
      for (const camada of ['label_city','label_city_capital']) {
        if (!mapa.getLayer(camada)) continue;
        mapa.setLayoutProperty(camada,'text-anchor','top');
        mapa.setLayoutProperty(camada,'text-offset',[0,1.65]);
        mapa.setPaintProperty(camada,'text-opacity',.82);
      }
      for (const {id} of mapa.getStyle().layers) {
        if (!/^(label_|highway-name-|water.*_label$)/.test(id)) continue;
        pinturaRotulos.set(id,Object.fromEntries(['text-color','text-halo-color','text-halo-width']
          .map(prop => [prop,mapa.getPaintProperty(id,prop)])));
      }
      mapa.addSource('raio-prospeccao',{type:'geojson',data:colecao([])});
      mapa.addLayer({id:'raio-area',type:'fill',source:'raio-prospeccao',filter:['==','$type','Polygon'],
        paint:{'fill-color':'#087660','fill-opacity':.16}});
      mapa.addLayer({id:'raio-borda-clara',type:'line',source:'raio-prospeccao',filter:['==','$type','Polygon'],
        paint:{'line-color':'#fff','line-width':4}});
      mapa.addLayer({id:'raio-borda',type:'line',source:'raio-prospeccao',filter:['==','$type','Polygon'],
        paint:{'line-color':'#087660','line-width':2}});
      mapa.addLayer({id:'raio-centro',type:'circle',source:'raio-prospeccao',filter:['==','$type','Point'],
        paint:{'circle-color':'#087660','circle-radius':6,'circle-stroke-width':2,'circle-stroke-color':'#fff'}});
      mapa.addSource(fontePinos,{type:'geojson',data:colecao([]),cluster:true,clusterRadius:42,clusterMaxZoom:16});
      // A camada fornece os pontos visíveis. Os botões HTML dão nome e foco a cada pino.
      mapa.addLayer({id:camadaPinos,type:'circle',source:fontePinos,paint:{'circle-radius':22,'circle-opacity':0}});
      marcarCentro(); desenharMapa(false);
      let preferiuSatelite = false;
      try { preferiuSatelite = localStorage.getItem(chaveSatelite) === 'satelite'; } catch {}
      if (preferiuSatelite) mostrarSatelite(true);
    });
    mapa.on('render',() => { if (mapa.getLayer(camadaPinos)) sincronizarMarcadores(); });
    $('estilo-mapa').onclick = () => mostrarSatelite(false);
    $('estilo-satelite').onclick = () => {
      if (!mapa.getSource(fonteSatelite)) mostrarSatelite(true);
    };
    $('escolher-centro').onclick = () => {
      abrirFiltros(false); mostrarVista('mapa');
      escolhendoCentro = true; atualizarMapaTexto();
      focar($('mapa-titulo'));
    };
    $('cancelar-centro').onclick = () => {
      escolhendoCentro = false; atualizarMapaTexto();
      abrirFiltros(true); $('escolher-centro').focus();
    };
    $('definir-centro').onclick = () => {
      const p = mapa.getCenter().wrap();
      centro = [p.lat,p.lng];
      escolhendoCentro = false; marcarCentro(); atualizarFiltros(); atualizarMapaTexto();
      abrirFiltros(true); campos.raio.focus();
    };
    campos.raio.addEventListener('input',marcarCentro);
    atualizarMapaTexto();
  }
  window.addEventListener('DOMContentLoaded',iniciarMapa);
  async function carregar(destino, numero, pesquisa) {
    if (!pronto || ocupado || editando || destino === 'buscar' && !catalogo) return;
    pausarPesquisa(); ocupado = true; destinoPendente = destino; falhaBusca = null;
    abrirFiltros(false); escolhendoCentro = false;
    botoes(); estadoResultados(); atualizarMapaTexto(); status('');
    $('resultados').setAttribute('aria-busy','true');
    try {
      const r = destino === 'salvas' ? await api(rota+'?pagina='+numero) : await api(rota+'/buscar',{...pesquisa,pagina:numero});
      modo = destino; pagina = numero; mais = r.mais; aplicada = pesquisa; cobertura = r.cobertura || [];
      escolhendoCentro = false;
      centroRegiao = parValido(r.centro_regiao) ? r.centro_regiao : null;
      $('buscar-aba').setAttribute('aria-pressed',String(modo==='buscar'));
      $('salvas-aba').setAttribute('aria-pressed',String(modo==='salvas'));
      $('resultado-titulo').textContent = modo === 'salvas' ? 'Empresas salvas' : 'Resultados';
      form.hidden = modo === 'salvas'; $('pesquisa-card').hidden = true; $('ia-aba').setAttribute('aria-pressed','false');
      itens = r.empresas; atual = null;
      if (aplicada?.cidade) {
        const nome = regiaoBusca(aplicada);
        const referencia = itens.find(localizado);
        const local = centroRegiao || (referencia && [referencia.lon,referencia.lat]);
        if (local) {
          ultimaRegiao = {nome,centro:local};
          try { localStorage.setItem(chave + '.mapa',JSON.stringify(ultimaRegiao)); } catch {}
        } else if (ultimaRegiao?.nome === nome && parValido(ultimaRegiao.centro)) {
          centroRegiao = ultimaRegiao.centro;
        }
      }
      ficha(); escreverResultados(); marcarCentro(); desenharMapa(true);
      if (mobile.matches && (destino === 'salvas' || !dadosPinos.size)) {
        mostrarVista('lista'); focar($('resultado-titulo'));
      }
    } catch(e) {
      falhaBusca = {message:e.message,tentar:() => carregar(destino,numero,pesquisa)};
      if (mobile.matches) {
        mostrarVista('lista'); focar($('resultado-titulo'));
      }
    } finally {
      ocupado = false; destinoPendente = '';
      $('resultados').removeAttribute('aria-busy');
      botoes(); estadoResultados(); atualizarMapaTexto();
    }
  }
  function limparFiltros() {
    form.reset(); centro = centroRegiao = aplicada = null; escolhendoCentro = false;
    pagina = 1; mais = false; falhaBusca = null;
    atualizarFiltros(); marcarCentro(); escreverResultados(); desenharMapa(true);
    mostrarVista('mapa');
    campos.segmento.focus();
  }
  $('buscar-aba').onclick = () => {
    if (editando || modo === 'buscar' && !falhaBusca) return;
    pausarPesquisa(); $('pesquisa-card').hidden = true; $('ia-aba').setAttribute('aria-pressed','false');
    modo = 'buscar'; pagina = 1; mais = false; aplicada = null; itens = []; atual = null;
    centroRegiao = falhaBusca = null; escolhendoCentro = false;
    form.hidden = false;
    $('buscar-aba').setAttribute('aria-pressed','true'); $('salvas-aba').setAttribute('aria-pressed','false');
    $('resultado-titulo').textContent = 'Resultados';
    ficha(); escreverResultados(); marcarCentro(); desenharMapa(true); status('');
    mostrarVista('mapa');
  };
  $('salvas-aba').onclick = () => carregar('salvas',1,null);
  $('anterior').onclick = () => carregar(modo,pagina-1,aplicada);
  $('proxima').onclick = () => carregar(modo,pagina+1,aplicada);
  form.addEventListener('submit', e => { e.preventDefault(); carregar('buscar',1,lerCampos()); });
  $('sugerir').onclick = async () => {
    if (esperando) return;
    if (!$('pergunta').value.trim()) { status('Escreva que empresas deseja encontrar.',true); $('pergunta').focus(); return; }
    esperando = 'ia'; botoes(); status('Preparando os filtros…');
    try {
      const r = await api(rota,{acao:'filtros_ia',pergunta:$('pergunta').value});
      const {segmento,cidade,uf,porte,idade,telefone,email} = r.resultado;
      aplicar({segmento,cidade,uf,porte,idade:idade ?? '',telefone,email,raio:''});
      status('Confira os filtros sugeridos e clique em Buscar.');
    } catch(e) { status(e.message,true); }
    finally { esperando = ''; botoes(); }
  };
  function pausarPesquisa() {
    clearTimeout(timerPesquisa);
    versaoPesquisa += 1;
  }
  function sinalPesquisa(texto, erro=false) {
    const alvo = $('pesquisa-progresso');
    if (alvo.textContent !== texto) alvo.textContent = texto;
    alvo.classList.toggle('erro',erro);
  }
  async function mostrarHistorico() {
    const {pesquisas} = await api(rota+'?pesquisas=1');
    historico = pesquisas;
    const select = $('pesquisa-selecao');
    const anterior = select.value || pesquisaAtual?.id;
    select.replaceChildren();
    for (const p of historico) {
      const data = new Intl.DateTimeFormat('pt-BR',{dateStyle:'short'}).format(new Date(p.inicio*1000));
      select.add(new Option(p.titulo + ' · ' + data,p.id));
    }
    if (!historico.length) select.add(new Option('Nenhuma pesquisa salva',''));
    if (historico.some(p=>p.id===anterior)) select.value = anterior;
    editarHistorico();
  }
  function editarHistorico() {
    const p = historico.find(p=>p.id===$('pesquisa-selecao').value);
    $('pesquisa-abrir').disabled = !p;
    $('pesquisa-editar').hidden = !p || !permissoes.salvar;
    $('pesquisa-titulo').value = p?.titulo || '';
    $('pesquisa-apagar').disabled = p?.estado === 'em_curso';
  }
  function retratoPesquisa(p) {
    const antigas = new Set(itens.map(e=>e.cnpj));
    const listaMudou = p.empresas.length !== itens.length || p.empresas.some(e=>!antigas.has(e.cnpj));
    const fim = pesquisando() && p.estado !== 'em_curso';
    if (pesquisaAtual?.id !== p.id) $('pesquisa-pedido').value = p.pedido;
    pesquisaAtual = p; cobertura = p.cobertura || [];
    const prov = {openai:'OpenAI',claude:'Claude',chatgpt:'Conta OpenAI',claude_conta:'Conta Claude',qwen:'Qwen',kimi:'Kimi'};
    const quando = new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short'}).format(new Date(p.inicio*1000));
    $('pesquisa-info').textContent = [p.autor,prov[p.provedor] || 'IA da conta',quando].filter(Boolean).join(' · ');
    $('pesquisa-info').hidden = p.estado === 'em_curso';
    itens = p.empresas;
    if (atual && !editando) atual = itens.find(e=>e.cnpj===atual.cnpj) || null;
    $('pesquisa-andamento').hidden = !p.etapas.length;
    const log = $('pesquisa-etapas');
    if (log.childElementCount !== p.etapas.length || log.lastElementChild?.textContent !== p.etapas.at(-1)) {
      log.replaceChildren(...p.etapas.map(e=>{ const li=document.createElement('li'); li.textContent=e; return li; }));
    }
    sinalPesquisa([p.estado === 'em_curso' && p.aviso, p.estado === 'em_curso' || p.estado === 'concluida' ? p.etapas.at(-1) : '',
      p.estado !== 'em_curso' && p.aviso, !itens.length && p.estado === 'concluida' && avisoCobertura()].filter(Boolean).join(' '),p.estado === 'erro');
    if (listaMudou) {
      ficha(); escreverResultados(); desenharMapa(!atual);
    } else {
      botoes(); estadoResultados();
    }
    if (fim && !itens.some(localizado) && mobile.matches) mostrarVista('lista');
    if (fim && !atual && mapa && $('mapa').clientWidth) {
      requestAnimationFrame(() => {
        if (modo === 'ia' && pesquisaAtual?.id === p.id && !atual && $('mapa').clientWidth) {
          mapa.resize(); desenharMapa(true);
        }
      });
    }
    if (fim && $('pesquisa-historico').open) mostrarHistorico().catch(e=>sinalPesquisa(e.message,true));
  }
  function acompanhar(id) {
    const versao = versaoPesquisa;
    const ler = async () => {
      try {
        const {pesquisa} = await api(rota+'?pesquisa='+encodeURIComponent(id));
        if (versao !== versaoPesquisa) return;
        retratoPesquisa(pesquisa);
        if (pesquisando()) timerPesquisa = setTimeout(ler,650);
      } catch (e) {
        if (versao !== versaoPesquisa) return;
        sinalPesquisa(e.message + ' Reabra a pesquisa em Pesquisas salvas para acompanhar.',true);
        pesquisaAtual = null; botoes();
      }
    };
    ler();
  }
  function limparPesquisa() {
    pausarPesquisa(); pesquisaAtual = null; pagina = 1; mais = false;
    aplicada = centroRegiao = atual = falhaBusca = null; itens = []; pinosMostrados.clear();
    $('pesquisa-andamento').hidden = $('pesquisa-info').hidden = true;
    $('pesquisa-etapas').replaceChildren();
    sinalPesquisa(''); ficha(); escreverResultados(); marcarCentro(); desenharMapa(true);
  }
  $('ia-aba').onclick = () => {
    if (modo === 'ia' || ocupado || editando) return;
    modo = 'ia'; escolhendoCentro = false;
    $('buscar-aba').setAttribute('aria-pressed','false');
    $('salvas-aba').setAttribute('aria-pressed','false');
    $('ia-aba').setAttribute('aria-pressed','true');
    abrirFiltros(false); form.hidden = true; $('pesquisa-card').hidden = false;
    $('resultado-titulo').textContent = 'Resultados da pesquisa';
    limparPesquisa();
    mostrarVista('mapa');
    if ($('pesquisa-historico').open) mostrarHistorico().catch(e=>sinalPesquisa(e.message,true));
  };
  $('pesquisa-form').onsubmit = async e => {
    e.preventDefault();
    if (editando || iniciandoPesquisa || pesquisando()) return;
    const pergunta = $('pesquisa-pedido').value.trim();
    if (!pergunta) { sinalPesquisa('Escreva quais empresas deseja encontrar.',true); return; }
    limparPesquisa(); $('pesquisa-historico').open = false;
    const versao = versaoPesquisa;
    iniciandoPesquisa = true; botoes(); sinalPesquisa('Preparando a pesquisa…');
    try {
      const {pesquisa} = await api(rota,{acao:'pesquisa_iniciar',pergunta});
      if (versao !== versaoPesquisa) return;
      retratoPesquisa(pesquisa); acompanhar(pesquisa.id);
    } catch (err) {
      if (versao === versaoPesquisa) sinalPesquisa(err.message,true);
    } finally { iniciandoPesquisa = false; botoes(); }
  };
  $('pesquisa-cancelar').onclick = async () => {
    if (!pesquisaAtual) return;
    const id = pesquisaAtual.id;
    $('pesquisa-cancelar').disabled = true;
    try {
      await api(rota,{acao:'pesquisa_cancelar',pesquisa:id});
      if (modo === 'ia' && pesquisaAtual?.id === id) {
        pausarPesquisa(); acompanhar(id);
      }
    } catch (e) { sinalPesquisa(e.message,true); }
    finally { $('pesquisa-cancelar').disabled = false; }
  };
  $('pesquisa-historico').ontoggle = () => {
    if ($('pesquisa-historico').open) mostrarHistorico().catch(e=>sinalPesquisa(e.message,true));
  };
  $('pesquisa-selecao').onchange = editarHistorico;
  $('pesquisa-abrir').onclick = () => {
    const id = $('pesquisa-selecao').value;
    if (!id || editando) return;
    limparPesquisa(); acompanhar(id); $('pesquisa-historico').open = false; mostrarVista('mapa');
  };
  async function alterarHistorico(acao) {
    const id = $('pesquisa-selecao').value;
    if (!id) return;
    if (acao === 'pesquisa_apagar' && !await dialogosPainel.perigo("Apagar pesquisa", "Apagar", 'Apagar esta pesquisa salva? As empresas da carteira serão mantidas.')) return;
    const titulo = $('pesquisa-titulo').value.trim(), sinal = $('pesquisa-historico-status');
    sinal.textContent = '';
    try {
      await api(rota,{acao,pesquisa:id,titulo});
      if (acao === 'pesquisa_apagar' && pesquisaAtual?.id === id) limparPesquisa();
      await mostrarHistorico();
      sinal.textContent = acao === 'pesquisa_apagar' ? 'Pesquisa apagada.' : 'Pesquisa renomeada.';
      sinal.classList.remove('erro');
    } catch(e) { sinal.textContent = e.message; sinal.classList.add('erro'); }
  }
  $('pesquisa-renomear').onclick = () => alterarHistorico('pesquisa_renomear');
  $('pesquisa-apagar').onclick = () => alterarHistorico('pesquisa_apagar');

  async function acao(nome, dados={}) {
    if (!atual || editando) return;
    editando = true; ficha(); botoes(); status('Processando…',false,true);
    try {
      const r = await api(rota,{acao:nome,cnpj:atual.cnpj,...(modo === 'ia' && pesquisaAtual ? {pesquisa:pesquisaAtual.id} : {}),...dados});
      if (r.empresa) {
        itens = itens.map(x=>{
          if(x.cnpj === r.empresa.cnpj) return r.empresa;
          if(x.telefone && x.telefone === r.empresa.telefone)
            return {...x,bloqueado:x.bloqueio_proprio || r.empresa.telefone_bloqueado};
          return x;
        });
        atual = r.empresa; escreverResultados(); desenharMapa(false);
        status({salvar:'Empresa salva.',situacao:'Situação atualizada.',permissao:'Permissão registrada.',
          bloquear:'Contato bloqueado.',desbloquear:'Bloqueio removido. Confirme a permissão antes de contatar.'}[nome],false,true);
      }
      if (nome === 'avaliar') {
        const v = r.resultado;
        $('ia-resultado').hidden = false; $('nota').textContent = v.nota + '/100 · Encaixe no perfil';
        $('motivo').textContent = v.motivo; $('resumo').textContent = v.resumo; $('mensagem').value = v.mensagem;
        status('Avaliação concluída. Revise o rascunho antes de usar.',false,true);
      }
      if (nome === 'crm' || nome === 'conversa') {
        pai.postMessage({tipo:'mark-prospeccao-'+nome, resultado:r, conta:permissoes.conta_crm},location.origin);
        status(nome==='crm' ? (r.existente ? 'Oportunidade existente encontrada.' : 'Oportunidade criada.') : 'Abrindo Conversas…',false,true);
      }
    } catch(e) { status(e.message,true,true); }
    finally { editando = false; ficha(); botoes(); }
  }
  window.addEventListener('message',e=>{
    if (e.source === pai && e.origin === location.origin && e.data?.tipo === 'mark-prospeccao-retorno')
      status(e.data.texto,Boolean(e.data.erro),true);
  });
  if (pai) {
    const tema = () => document.documentElement.dataset.tema = pai.document.documentElement.dataset.tema || 'auto';
    tema();
    new MutationObserver(tema).observe(pai.document.documentElement,{attributes:true,attributeFilter:['data-tema']});
  }
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    if (!filtrosExtra.hidden) {
      e.preventDefault(); abrirFiltros(false); maisFiltros.focus();
    } else if (escolhendoCentro) {
      e.preventDefault(); $('cancelar-centro').click();
    } else if (atual && !(mobile.matches && $('prospeccao').dataset.vista === 'mapa')) {
      e.preventDefault(); $('fechar-ficha').click();
    } else if (pai) {
      pai.postMessage({tipo:'mark-prospeccao-fechar'},location.origin);
    }
  });
  $('salvar').onclick = () => acao('salvar');
  $('situacao').onchange = () => acao('situacao',{situacao:$('situacao').value});
  $('crm').onclick = () => acao('crm');
  $('conversa').onclick = () => acao('conversa');
  $('permissao').onclick = () => acao('permissao',{origem:$('origem').value});
  $('bloquear').onclick = () => acao(atual.bloqueio_proprio ? 'desbloquear' : 'bloquear');
  $('qualificar-form').onsubmit = e => { e.preventDefault(); acao('avaliar',{perfil:$('perfil').value}); };
  $('copiar').onclick = async () => {
    try { await navigator.clipboard.writeText($('mensagem').value); status('Rascunho copiado.',false,true); }
    catch { $('mensagem').select(); status('Texto selecionado. Use a função de copiar do dispositivo.',false,true); }
  };
  async function iniciar() {
    erroInicial = null; escreverResultados();
    try {
      const r = await api(rota);
      permissoes = r.permissoes; catalogo = r.catalogo; pronto = true;
      $('consulta-ia').hidden = !permissoes.ia;
      $('ia-aba').hidden = !permissoes.ia;
      const [dia,mes] = r.pesquisa_limites || [];
      $('pesquisa-custo').textContent = [r.pesquisa_aviso, 'Usa a IA conectada à sua conta.',
        dia !== undefined ? 'Até ' + dia + ' pesquisas por dia e ' + mes + ' por mês.' : '',
        r.pesquisa_chamadas ? 'Até ' + r.pesquisa_chamadas + ' chamadas externas por pesquisa.' : ''].filter(Boolean).join(' ');
      $('busca-ajuda').textContent = catalogo ? '' : 'A busca fica disponível quando o catálogo é ativado.';
    } catch (e) {
      erroInicial = e;
      form.hidden = true;
      if (mobile.matches) mostrarVista('lista');
    }
    if (pronto) form.hidden = false;
    botoes(); estadoResultados(); atualizarMapaTexto();
  }
  iniciar();
})();
</script>
</body>
</html>
