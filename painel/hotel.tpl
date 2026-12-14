<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hotel</title>
<style>
:root {
  color-scheme: light;
  --bg:#f0eeea; --surface:#fff; --muted:#eef3f0; --text:#182822; --sub:#496158;
  --line:#c8d4cd; --accent:#007861; --accent-text:#fff; --focus:#007861; --error:#952e24;
  --control:40px; --radius:12px; --gap:16px;
  --col-nome:150px; --col-dia:64px; --faixa:36px;
  --pre-bg:#fff0c2; --pre-tx:#5a3c00; --pre-ln:#8a5e00;
  --conf-bg:#d4f0e6; --conf-tx:#00473a; --conf-ln:#007861;
  --hosp-bg:#dce8ff; --hosp-tx:#173f7a; --hosp-ln:#2d62b5;
  --fin-bg:#e6eaec; --fin-tx:#2f3b40; --fin-ln:#66757b;
  --bloq-bg:#ebe2d6; --bloq-tx:#3d2f20; --bloq-ln:#7a6248;
  --sair-bg:#f6dcd8; --sair-tx:#7a2318; --sair-ln:#952e24;
  font: 14px/1.5 system-ui,sans-serif;
}
:root[data-tema=escuro] {
  color-scheme:dark;
  --bg:#111b20; --surface:#1d292e; --muted:#26373b; --text:#ebf4ee; --sub:#bfcec6;
  --line:#43565a; --accent:#9af0cf; --accent-text:#102a22; --focus:#9af0cf; --error:#ffb1a8;
  --pre-bg:#4a3a10; --pre-tx:#ffe2a0; --pre-ln:#e0b04a;
  --conf-bg:#14483b; --conf-tx:#bff5df; --conf-ln:#9af0cf;
  --hosp-bg:#1f3a66; --hosp-tx:#cfe0ff; --hosp-ln:#8fb3ef;
  --fin-bg:#33454b; --fin-tx:#d7e2e6; --fin-ln:#9fb0b6;
  --bloq-bg:#3b3328; --bloq-tx:#f1e4d2; --bloq-ln:#b89c7a;
  --sair-bg:#4a2521; --sair-tx:#ffd7d1; --sair-ln:#ffb1a8;
}
@media(prefers-color-scheme:dark) {
  :root:not([data-tema=claro]) {
    color-scheme:dark;
    --bg:#111b20; --surface:#1d292e; --muted:#26373b; --text:#ebf4ee; --sub:#bfcec6;
    --line:#43565a; --accent:#9af0cf; --accent-text:#102a22; --focus:#9af0cf; --error:#ffb1a8;
    --pre-bg:#4a3a10; --pre-tx:#ffe2a0; --pre-ln:#e0b04a;
    --conf-bg:#14483b; --conf-tx:#bff5df; --conf-ln:#9af0cf;
    --hosp-bg:#1f3a66; --hosp-tx:#cfe0ff; --hosp-ln:#8fb3ef;
    --fin-bg:#33454b; --fin-tx:#d7e2e6; --fin-ln:#9fb0b6;
    --bloq-bg:#3b3328; --bloq-tx:#f1e4d2; --bloq-ln:#b89c7a;
    --sair-bg:#4a2521; --sair-tx:#ffd7d1; --sair-ln:#ffb1a8;
  }
}
* { box-sizing:border-box }
[hidden] { display:none!important }
body { margin:0; background:var(--bg); color:var(--text); min-width:0; overflow-x:hidden }
main { display:flex; flex-direction:column; gap:12px; padding:12px var(--gap); min-width:0; max-width:100% }
h1,h2,h3,p { margin:0; overflow-wrap:anywhere }
h1 { font-size:24px; line-height:1.2; letter-spacing:-.03em }
h2 { font-size:18px; line-height:1.3 }
h3 { font-size:15px; line-height:1.35 }
small,.sub,.ajuda { color:var(--sub); font-size:12px }
.sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%) }
button,input,select,textarea { font:inherit; color:var(--text); background:var(--surface); border:1px solid var(--line); border-radius:8px; min-height:var(--control) }
button { padding:8px 14px; font-weight:650; cursor:pointer }
button:hover:not(:disabled) { border-color:var(--accent); background:var(--muted) }
button.primary { background:var(--accent); color:var(--accent-text); border-color:var(--accent) }
button.primary:hover:not(:disabled) { background:var(--accent); filter:brightness(.92) }
button.perigo { color:var(--error); border-color:var(--error) }
button:disabled { color:var(--sub); background:var(--muted); border-color:var(--line); cursor:default }
button[aria-busy=true] { cursor:progress }
:focus-visible { outline:2px solid var(--focus); outline-offset:2px }
input,select,textarea { width:100%; padding:8px 12px; min-width:0 }
select { width:auto; max-width:100% }
textarea { min-height:88px; resize:vertical }
input[type=checkbox],input[type=radio] { width:20px; min-height:20px; accent-color:var(--accent); margin:0; flex:none }
input::placeholder,textarea::placeholder { color:var(--sub); opacity:1 }
input[aria-invalid=true],select[aria-invalid=true],textarea[aria-invalid=true] { border-color:var(--error) }
label { font-size:14px; font-weight:650; display:grid; gap:4px; min-width:0 }
label.caixa { display:flex; align-items:center; gap:8px; min-height:var(--control); font-weight:650 }
.card { min-width:0; padding:var(--gap); border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); display:grid; gap:12px; align-content:start }
.cab,.linha,.acoes,.abas,.barra,.barra-mapa { display:flex; align-items:center; gap:8px; flex-wrap:wrap; min-width:0 }
.cab { justify-content:space-between }
.cab-titulo { display:grid; gap:2px; min-width:0 }
.abas { gap:2px; padding:2px; background:var(--muted); border:1px solid var(--line); border-radius:var(--radius) }
.abas button { border-color:transparent; background:transparent }
.abas button[aria-pressed=true] { background:var(--surface); border-color:var(--line); color:var(--focus) }
.barra { align-items:end }
.barra .campo { flex:1 1 180px; min-width:0 }
.barra-mapa label { display:flex; align-items:center; gap:6px; font-size:13px }
.periodo { font-weight:650; min-width:0; overflow-wrap:anywhere }
.secao { display:grid; gap:12px; min-width:0 }
.resumo { display:grid; grid-template-columns:repeat(auto-fit,minmax(120px,1fr)); gap:8px }
.resumo div { padding:8px 12px; border:1px solid var(--line); border-radius:10px; background:var(--surface); min-width:0; display:grid }
.resumo span { color:var(--sub); font-size:12px }
.resumo strong { font-size:22px; line-height:1.2 }
.estado { padding:12px; border:1px dashed var(--line); border-radius:10px; color:var(--sub); display:grid; gap:8px; justify-items:start }
.estado.erro { color:var(--error); border-style:solid }
.estado-central { display:grid; gap:12px; justify-items:start; max-width:560px; width:100%; margin:24px auto; padding:var(--gap); border:1px solid var(--line); border-radius:var(--radius); background:var(--surface) }
.aviso { margin:0; padding:8px 12px; border-radius:8px; border:1px solid var(--accent); background:var(--surface) }
.aviso.erro { color:var(--error); border-color:var(--error) }
.form-erro { color:var(--error); font-weight:650 }
.erro { color:var(--error); font-weight:650 }
.form-erro:empty { display:none }
.campo-erro { color:var(--error); font-size:13px; font-weight:650 }
.campos { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px 16px; min-width:0 }
.campos .largo { grid-column:1 / -1 }
.campo { display:grid; gap:4px; min-width:0; align-content:start }
.campo fieldset { border:0; padding:0; margin:0; display:grid; gap:6px; min-width:0 }
.campo legend { font-size:14px; font-weight:650; padding:0 0 4px }
.form { display:grid; gap:12px; min-width:0 }
.dias { display:flex; flex-wrap:wrap; gap:6px }
.dias label { display:flex; align-items:center; gap:6px; min-height:var(--control); padding:0 10px; border:1px solid var(--line); border-radius:8px; font-weight:600; cursor:pointer }
details.mais { border-top:1px solid var(--line); padding-top:8px; min-width:0 }
details summary { cursor:pointer; min-height:var(--control); display:flex; align-items:center; color:var(--focus); font-weight:650 }
details .campos { margin-top:8px }
.lista { display:grid; gap:8px; margin:0; padding:0; list-style:none; min-width:0 }
.item { width:100%; min-height:56px; padding:10px 12px; text-align:left; display:grid; gap:4px; border-radius:10px; background:var(--surface); border:1px solid var(--line) }
.item-topo { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; min-width:0 }
.item strong { overflow-wrap:anywhere }
.item-linha { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:8px 0; border-bottom:1px solid var(--line) }
.item-linha:last-child { border-bottom:0 }
.chip { display:inline-flex; align-items:center; font-size:12px; padding:2px 8px; border-radius:999px; background:var(--muted); color:var(--sub) }
.estado-chip { display:inline-flex; align-items:center; font-size:12px; font-weight:650; white-space:nowrap; padding:1px 8px; border-radius:999px; background:var(--bg-st); color:var(--tx); border:1px solid var(--ln) }
.st-pre_reserva { --bg-st:var(--pre-bg); --tx:var(--pre-tx); --ln:var(--pre-ln) }
.st-confirmada { --bg-st:var(--conf-bg); --tx:var(--conf-tx); --ln:var(--conf-ln) }
.st-hospedado { --bg-st:var(--hosp-bg); --tx:var(--hosp-tx); --ln:var(--hosp-ln) }
.st-finalizada { --bg-st:var(--fin-bg); --tx:var(--fin-tx); --ln:var(--fin-ln) }
.st-bloqueio { --bg-st:var(--bloq-bg); --tx:var(--bloq-tx); --ln:var(--bloq-ln) }
.st-cancelada,.st-expirada,.st-nao_compareceu { --bg-st:var(--sair-bg); --tx:var(--sair-tx); --ln:var(--sair-ln) }
.legenda { display:flex; flex-wrap:wrap; gap:6px 14px; margin:0; padding:0; list-style:none; color:var(--sub); font-size:12px }
.legenda li { display:flex; align-items:center; gap:6px }
.legenda i { width:16px; height:12px; border-radius:4px; border:1px solid var(--ln); background:var(--bg-st) }
.grade-wrap { overflow:auto; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); max-width:100%; min-width:0; --dias:7 }
.grade { min-width:calc(var(--col-nome) + var(--dias) * var(--col-dia)) }
.linha-grade { display:grid; grid-template-columns:var(--col-nome) repeat(var(--dias), minmax(var(--col-dia), 1fr)); position:relative }
details.recolhivel { min-width:0; display:grid; gap:8px }
details.recolhivel > summary { list-style:none; display:flex; align-items:center; gap:8px; min-height:var(--control); padding:0 12px; border:1px solid var(--line); border-radius:8px; background:var(--surface) }
details.recolhivel > summary::-webkit-details-marker { display:none }
details.recolhivel[open] > summary { color:var(--text) }
details.recolhivel > summary::after { content:"Mostrar"; margin-left:auto; color:var(--focus); font-weight:650 }
details.recolhivel[open] > summary::after { content:"Ocultar" }
@media(min-width:761px) { details.recolhivel > summary { display:none } }
.linha-grade + .linha-grade { border-top:1px solid var(--line) }
.linha-grade.em-manutencao { background:var(--muted) }
.linha-grade.em-manutencao .celula-nome { background:var(--muted); color:var(--sub) }
.cab-grade { position:sticky; top:0; z-index:3; background:var(--muted); border-bottom:1px solid var(--line); min-height:0 }
.cab-grade > div { padding:6px 4px; text-align:center; font-size:12px; color:var(--sub); display:grid; line-height:1.2 }
.cab-grade > div:first-child { text-align:left; padding-left:12px; align-content:center }
.cab-grade strong { color:var(--text); font-size:14px }
.cab-grade .hoje strong { color:var(--focus); text-decoration:underline }
.celula-nome { position:sticky; left:0; z-index:2; background:var(--surface); padding:8px 10px; border-right:1px solid var(--line); display:grid; align-content:start; gap:2px; min-width:0; grid-row:1 / -1 }
.celula-nome small { overflow-wrap:anywhere }
.celula-dia { grid-row:1 / -1; border-left:1px solid var(--line) }
.celula-dia.fds { background:var(--muted) }
.celula-dia.hoje { box-shadow:inset 0 3px var(--focus) }
.barra-r { display:flex; align-items:center; gap:6px; min-width:0; min-height:var(--faixa); padding:2px 8px; margin:3px 2px; border:1px solid var(--ln); border-left-width:5px; border-radius:8px; background:var(--bg-st); color:var(--tx); font-size:12px; text-align:left; overflow:hidden; white-space:nowrap }
button.barra-r { padding:2px 8px; font-weight:600 }
.barra-r strong { display:block; min-width:0; overflow:hidden; text-overflow:ellipsis; font-weight:650 }
.barra-r span { flex:none; font-weight:400 }
.lista-dias { display:none; margin:0; padding:0; list-style:none; gap:10px; flex-direction:column }
.dia { padding:10px 12px; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); display:grid; gap:8px }
.dia.hoje { border-color:var(--focus) }
.dia .vagas { margin:0; font-weight:650; color:var(--text); font-size:13px }
.dia-item { width:100%; min-height:44px; text-align:left; display:grid; gap:2px; padding:8px 10px }
.dia-item:disabled { color:var(--text); background:var(--surface); border-color:var(--line) }
.pix { display:grid; gap:8px }
.pix textarea { font-family:ui-monospace,Consolas,monospace; font-size:12px; min-height:96px }
.dl { display:grid; grid-template-columns:repeat(auto-fit,minmax(120px,1fr)); gap:8px; margin:0 }
.dl div { padding:8px 10px; border:1px solid var(--line); border-radius:10px; min-width:0 }
.dl dt { font-size:12px; color:var(--sub) }
.dl dd { margin:0; font-weight:650; overflow-wrap:anywhere }
.bloco { display:grid; gap:8px; min-width:0 }
.bloco + .bloco { border-top:1px solid var(--line); padding-top:12px }
.opcao { display:grid; grid-template-columns:auto minmax(0,1fr); gap:4px 12px; padding:12px; border:1px solid var(--line); border-radius:10px; background:var(--surface); cursor:pointer; min-height:var(--control) }
.opcao:has(input:checked) { border-color:var(--accent); box-shadow:inset 4px 0 var(--accent) }
.opcao .detalhes { grid-column:2; display:grid; gap:4px; font-weight:400 }
.opcao strong { font-size:15px }
.opcoes { display:grid; gap:8px; border:0; padding:0; margin:0; min-width:0 }
.opcoes legend { padding:0 0 8px; font-weight:650 }
.dlg { display:grid; gap:14px; padding:var(--gap); overflow:auto; max-height:calc(100dvh - 24px) }
#dlg-nova > .dlg { align-content:start }
.dlg-topo { display:flex; justify-content:space-between; align-items:start; gap:8px }
.passo { color:var(--sub); font-size:12px; font-weight:650 }
dialog { width:min(680px, calc(100vw - 24px)); max-width:calc(100vw - 24px); max-height:calc(100dvh - 24px); padding:0; border:1px solid var(--line); border-radius:var(--radius); background:var(--surface); color:var(--text) }
dialog::backdrop { background:#0009 }
.campos-resumo { margin:0 }
.resumo-reserva { display:grid; gap:4px; padding:10px 12px; border:1px solid var(--line); border-radius:10px; background:var(--muted) }
.ficha-bloco { display:grid; gap:10px; min-width:0 }
.ficha-acoes { display:flex; flex-wrap:wrap; gap:8px }
.confirma-caixa { display:grid; gap:8px; padding:10px; border:1px solid var(--line); border-radius:10px; background:var(--muted) }
@media(max-width:760px) {
  :root { --control:44px }
  main { padding:10px }
  h1 { font-size:20px }
  .grade-wrap { display:none }
  .lista-dias { display:flex }
  .resumo { grid-template-columns:repeat(2,minmax(0,1fr)) }
  dialog { width:100vw; max-width:100vw; height:100dvh; max-height:100dvh; border-radius:0 }
  .dlg { max-height:100dvh; height:100dvh }
  input,select,textarea { font-size:16px }
  .campos { grid-template-columns:minmax(0,1fr) }
  .barra .campo { flex-basis:100% }
  .barra-mapa select { min-height:var(--control) }
  .linha-grade { display:none }
  .abas { display:grid; grid-template-columns:repeat(var(--cols-abas, 3),minmax(0,1fr)) }
  .abas button { min-height:var(--control); padding:8px 6px; font-size:13px; white-space:nowrap }
  .resumo { grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px }
  .resumo div { padding:6px 8px }
  .resumo span { font-size:11px; line-height:1.2 }
  .resumo strong { font-size:18px }
  .barra-mapa { gap:6px }
  .barra-mapa > button { flex:1 1 0; min-width:0 }
  .periodo { flex-basis:100% }
}
@media(max-width:440px) {
  .resumo strong { font-size:20px }
}
</style>
</head>
<body>
<main id="hotel">
  <header class="cab">
    <div class="cab-titulo">
      <h1>Hotel</h1>
      <small id="hotel-nome">Quartos, reservas e pedidos</small>
    </div>
    <div class="linha">
      <button type="button" id="btn-nova" class="primary" hidden>Nova reserva</button>
    </div>
  </header>
  <p id="aviso" class="aviso" role="status" hidden></p>

  <section id="tela-carregando" class="estado-central" aria-busy="true" role="status">
    <p>Carregando o módulo Hotel…</p>
  </section>

  <section id="tela-erro" class="estado-central" role="alert" hidden>
    <h2>Não foi possível abrir o Hotel</h2>
    <p id="erro-texto"></p>
    <button type="button" id="btn-recarregar">Tentar de novo</button>
  </section>

  <section id="tela-sem-acesso" class="estado-central" hidden>
    <h2>Sem acesso ao Hotel</h2>
    <p>Peça para quem gere o painel liberar a área Hotel para o seu perfil.</p>
  </section>

  <section id="tela-desligado" class="estado-central" hidden>
    <h2>O módulo Hotel está desligado</h2>
    <p>Enquanto estiver desligado, o WhatsApp, os agentes e as automações seguem como hoje. Ligue quando quiser usar quartos, reservas e preços por aqui.</p>
    <button type="button" id="btn-ligar" class="primary" hidden>Ligar módulo Hotel</button>
    <p id="ligar-nota" class="sub" hidden>Peça para quem gere o painel ligar o módulo.</p>
    <p id="ligar-erro" class="form-erro" role="alert"></p>
  </section>

  <div id="tela-principal" class="secao" hidden>
    <nav class="abas" id="abas" aria-label="Seções do Hotel"></nav>

    <section id="sec-mapa" class="secao" aria-labelledby="t-mapa">
      <h2 id="t-mapa" class="sr-only">Mapa de quartos</h2>
      <div class="resumo" aria-label="Resumo de hoje">
        <div><span>Chegadas hoje</span><strong id="r-chegadas">-</strong></div>
        <div><span>Saídas hoje</span><strong id="r-saidas">-</strong></div>
        <div><span>Hospedados</span><strong id="r-hospedados">-</strong></div>
        <div><span>Pré-reservas</span><strong id="r-pre">-</strong></div>
        <div><span>Quartos livres hoje</span><strong id="r-livres">-</strong></div>
        <div><span>Pedidos abertos</span><strong id="r-pedidos">-</strong></div>
      </div>
      <div class="barra-mapa">
        <button type="button" id="mapa-antes">Anterior</button>
        <button type="button" id="mapa-hoje">Hoje</button>
        <button type="button" id="mapa-depois">Próximo</button>
        <strong id="periodo-texto" class="periodo" aria-live="polite"></strong>
        <details class="recolhivel" id="mapa-opcoes">
          <summary>Período e opções</summary>
          <div class="barra-mapa">
            <label>Mostrar
              <select id="mapa-dias">
                <option value="7">7 dias</option>
                <option value="14">14 dias</option>
                <option value="30">30 dias</option>
              </select>
            </label>
            <label>Começa em
              <input type="date" id="mapa-inicio" style="width:auto">
            </label>
            <button type="button" id="mapa-bloquear" hidden>Bloquear quarto</button>
          </div>
        </details>
      </div>
      <p id="mapa-estado" class="estado" role="status" hidden></p>
      <div class="grade-wrap" id="grade-wrap" tabindex="0" role="region" aria-label="Quartos por dia. Role para os lados para ver mais dias.">
        <div class="grade" id="grade"></div>
      </div>
      <ol class="lista-dias" id="lista-dias" aria-label="Reservas por dia"></ol>
      <ul class="legenda" aria-label="Legenda do mapa">
        <li><i class="st-pre_reserva"></i>Pré-reserva (com prazo)</li>
        <li><i class="st-confirmada"></i>Confirmada</li>
        <li><i class="st-hospedado"></i>Hospedado</li>
        <li><i class="st-finalizada"></i>Finalizada</li>
        <li><i class="st-bloqueio"></i>Quarto bloqueado</li>
      </ul>
    </section>

    <section id="sec-reservas" class="secao" aria-labelledby="t-reservas" hidden>
      <h2 id="t-reservas">Reservas</h2>
      <details class="recolhivel" id="reservas-filtros">
        <summary>Buscar e filtrar</summary>
        <form id="filtro-reservas" class="barra" role="search">
          <div class="campo">
            <label for="filtro-busca">Buscar</label>
            <input type="search" id="filtro-busca" maxlength="80" placeholder="Nome, código ou telefone" autocomplete="off">
          </div>
          <div class="campo">
            <label for="filtro-status">Estado</label>
            <select id="filtro-status">
              <option value="">Todos</option>
              <option value="pre_reserva">Pré-reserva</option>
              <option value="confirmada">Confirmada</option>
              <option value="hospedado">Hospedado</option>
              <option value="finalizada">Finalizada</option>
              <option value="cancelada">Cancelada</option>
              <option value="expirada">Expirada</option>
              <option value="nao_compareceu">Não compareceu</option>
            </select>
          </div>
          <button type="submit" class="primary">Buscar</button>
        </form>
      </details>
      <p id="reservas-estado" class="estado" role="status" hidden></p>
      <ul id="lista-reservas" class="lista"></ul>
      <button type="button" id="mais-reservas" hidden>Mostrar mais</button>
    </section>

    <section id="sec-pedidos" class="secao" aria-labelledby="t-pedidos" hidden>
      <div class="cab">
        <h2 id="t-pedidos">Pedidos da estadia</h2>
        <div class="linha">
          <label class="sr-only" for="filtro-pedido">Filtrar pedidos</label>
          <select id="filtro-pedido">
            <option value="">Todos</option>
            <option value="aberto">Abertos</option>
            <option value="fazendo">Em andamento</option>
            <option value="feito">Feitos</option>
          </select>
          <button type="button" id="novo-pedido" class="primary" hidden>Novo pedido</button>
        </div>
      </div>
      <p class="sub">Limpeza, manutenção, enxoval e alimentação pedidos pela recepção.</p>
      <p id="pedidos-estado" class="estado" role="status" hidden></p>
      <ul id="lista-pedidos" class="lista"></ul>
    </section>

    <section id="sec-limpeza" class="secao" aria-labelledby="t-limpeza" hidden>
      <h2 id="t-limpeza">Limpeza dos quartos</h2>
      <p class="sub">Marque como está cada quarto. Quem tem permissão de edição muda o estado com um toque.</p>
      <p id="limpeza-estado" class="estado" role="status" hidden></p>
      <ul id="lista-limpeza" class="lista"></ul>
    </section>

    <section id="sec-config" class="secao" aria-labelledby="t-config" hidden>
      <h2 id="t-config">Configuração</h2>
      <p id="cfg-estado" class="estado" role="status" hidden></p>
      <section class="card" aria-labelledby="t-cfg-dados">
        <h3 id="t-cfg-dados">Dados do hotel e Pix</h3>
        <div class="aviso" style="border-style:dashed">
          <p>O Pix é conferido por uma pessoa: o sistema gera o código, mas não confirma o pagamento sozinho.</p>
          <p>A ficha oficial de hóspedes e a nota fiscal não são enviadas por aqui.</p>
        </div>
        <div id="cfg-dados"></div>
      </section>
      <section class="card" aria-labelledby="t-cfg-tipos">
        <h3 id="t-cfg-tipos">Tipos de quarto e fotos</h3>
        <div id="cfg-tipos"></div>
      </section>
      <section class="card" aria-labelledby="t-cfg-quartos">
        <h3 id="t-cfg-quartos">Quartos</h3>
        <div id="cfg-quartos"></div>
      </section>
      <section class="card" aria-labelledby="t-cfg-tarifas">
        <h3 id="t-cfg-tarifas">Tarifas por período</h3>
        <p class="sub">Uma tarifa vale nas datas e nos dias marcados. Se mais de uma valer para a mesma noite, ganha a de maior prioridade.</p>
        <div id="cfg-tarifas"></div>
      </section>
      <section class="card" aria-labelledby="t-cfg-canais">
        <h3 id="t-cfg-canais">Canais iCal (Booking, Airbnb e outros)</h3>
        <div class="aviso" style="border-style:dashed">
          <p>iCal não é imediato: as datas ocupadas aparecem depois da sincronização.</p>
          <p>iCal traz só datas ocupadas. Não traz preço nem dados de hóspede.</p>
        </div>
        <div id="cfg-canais"></div>
      </section>
    </section>
  </div>
</main>

<dialog id="dlg-nova" aria-labelledby="nova-titulo">
  <div class="dlg">
    <header class="dlg-topo">
      <div>
        <p class="passo" id="nova-passo">Passo 1 de 3</p>
        <h2 id="nova-titulo">Nova reserva</h2>
      </div>
      <button type="button" data-fechar="dlg-nova">Fechar</button>
    </header>
    <div id="nova-p1"></div>
    <section id="nova-p2" hidden aria-labelledby="nova-t2">
      <h3 id="nova-t2">Escolha o quarto</h3>
      <div id="nova-opcoes"></div>
    </section>
    <section id="nova-p3" hidden aria-labelledby="nova-t3">
      <h3 id="nova-t3">Hóspede e resumo</h3>
      <div id="nova-resumo" class="resumo-reserva"></div>
      <div id="nova-hospede"></div>
    </section>
  </div>
</dialog>

<dialog id="dlg-ficha" aria-labelledby="ficha-titulo">
  <div class="dlg">
    <header class="dlg-topo">
      <h2 id="ficha-titulo">Ficha da reserva</h2>
      <button type="button" data-fechar="dlg-ficha">Fechar</button>
    </header>
    <p id="ficha-aviso" class="form-erro" role="alert"></p>
    <div id="ficha-corpo" class="ficha-bloco"></div>
  </div>
</dialog>

<dialog id="dlg-form" aria-labelledby="dlg-form-titulo">
  <div class="dlg">
    <header class="dlg-topo">
      <h2 id="dlg-form-titulo">Formulário</h2>
      <button type="button" data-fechar="dlg-form">Fechar</button>
    </header>
    <div id="dlg-form-corpo"></div>
  </div>
</dialog>

<dialog id="dlg-confirma" aria-labelledby="confirma-titulo">
  <form method="dialog" class="dlg" id="form-confirma">
    <h2 id="confirma-titulo">Confirmar</h2>
    <p id="confirma-texto"></p>
    <div class="campo" id="confirma-campo-box" hidden>
      <label id="confirma-campo-rotulo" for="confirma-campo">Motivo</label>
      <input id="confirma-campo" maxlength="200" autocomplete="off">
    </div>
    <div class="acoes">
      <button type="button" id="confirma-voltar">Voltar</button>
      <button type="submit" value="ok" id="confirma-ok" class="primary">Confirmar</button>
    </div>
  </form>
</dialog>

<script>
(() => {
  'use strict';
  // Conta do painel: a conta ativa de quem abriu a tela (mesma origem); fora do painel, a padrão do servidor.
  const CONTA_PADRAO = '__WA_ACCOUNT_ID__';
  function contaAtiva() {
    let c = CONTA_PADRAO;
    try {
      if (window.parent && window.parent !== window && window.parent.__WA_ACCOUNT_ID) c = String(window.parent.__WA_ACCOUNT_ID);
    } catch { /* sem acesso ao painel: usa a padrão */ }
    return /^[A-Za-z0-9_-]{1,40}$/.test(c) ? c : CONTA_PADRAO;
  }
  const CONTA = contaAtiva();
  const $ = id => document.getElementById(id);
  const sim = v => v === true || v === 1;
  const ST = {pre_reserva:'Pré-reserva', confirmada:'Confirmada', hospedado:'Hospedado', finalizada:'Finalizada',
    cancelada:'Cancelada', expirada:'Expirada', nao_compareceu:'Não compareceu'};
  const VISIVEIS = ['pre_reserva', 'confirmada', 'hospedado', 'finalizada'];
  const LIMPEZA = {limpo:'Limpo', sujo:'Sujo', limpando:'Limpando', manutencao:'Manutenção'};
  const TIPO_PEDIDO = {limpeza:'Limpeza', manutencao:'Manutenção', enxoval:'Enxoval', alimentacao:'Alimentação', outro:'Outro'};
  const STATUS_PEDIDO = {aberto:'Aberto', fazendo:'Em andamento', feito:'Feito'};
  const FORMAS = [['pix', 'Pix'], ['dinheiro', 'Dinheiro'], ['cartao', 'Cartão'], ['outro', 'Outro']];
  const DIAS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
  const DOCUMENTOS = [['cpf', 'CPF'], ['rg', 'RG'], ['passaporte', 'Passaporte'], ['outro', 'Outro']];
  const BRL = new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'});
  const reais = c => BRL.format((Number(c) || 0) / 100);
  const reaisCampo = c => ((Number(c) || 0) / 100).toFixed(2).replace('.', ',');
  let contador = 0;
  const uid = p => p + (++contador);
  const chaveUnica = () => 'h' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);

  class Erro extends Error { constructor(msg, codigo) { super(msg); this.codigo = codigo; } }

  // ---------- datas (AAAA-MM-DD, noite da saída livre) ----------
  const pad = n => String(n).padStart(2, '0');
  const hojeIso = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const dataUTC = s => { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
  const addDias = (s, n) => { const d = dataUTC(s); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
  const difDias = (a, b) => Math.round((dataUTC(b) - dataUTC(a)) / 864e5);
  const diaSemana = s => (dataUTC(s).getUTCDay() + 6) % 7;
  const dataTexto = (s, opc) => dataUTC(s).toLocaleDateString('pt-BR', Object.assign({timeZone: 'UTC'}, opc));
  const dataCurta = s => dataTexto(s, {day: '2-digit', month: '2-digit'});
  const dataLonga = s => dataTexto(s, {weekday: 'long', day: 'numeric', month: 'long'});
  const dataValida = s => /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(dataUTC(s).getTime());
  const noitesTexto = n => n === 1 ? '1 noite' : `${n} noites`;
  const epochMs = v => {
    if (typeof v === 'string' && Number.isNaN(Number(v))) return Date.parse(v);
    const n = Number(v);
    return n > 1e12 ? n : n * 1000;
  };
  const periodoReserva = r => `${dataCurta(r.entrada)} a ${dataCurta(r.saida)}, ${noitesTexto(difDias(r.entrada, r.saida))}`;
  const quando = v => {
    if (v === undefined || v === null || v === '') return '';
    if (typeof v === 'number') return new Date(epochMs(v)).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
    return String(v);
  };
  const prazoTexto = expira => {
    if (!expira) return '';
    const falta = epochMs(expira) - Date.now();
    if (falta <= 0) return 'Prazo encerrado. Confirme só se o sinal já chegou, ou cancele.';
    const min = Math.ceil(falta / 60000);
    if (min >= 60) return `Segura o quarto por mais ${Math.floor(min / 60)} h ${min % 60} min.`;
    return `Segura o quarto por mais ${min} min.`;
  };

  // ---------- dinheiro em centavos ----------
  function parseReais(texto) {
    let t = String(texto).trim().replace(/\s|R\$/g, '');
    if (!t) return NaN;
    if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
    if (!/^\d+(\.\d{1,2})?$/.test(t)) return NaN;
    return Math.round(Number(t) * 100);
  }

  // ---------- montagem segura do DOM (texto sempre por textContent) ----------
  function h(tag, attrs, ...filhos) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'texto') el.textContent = String(v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, String(v));
    }
    for (const f of filhos.flat()) {
      if (f === null || f === undefined || f === false) continue;
      el.append(f instanceof Node ? f : document.createTextNode(String(f)));
    }
    return el;
  }
  const fill = (el, ...xs) => el.replaceChildren(...xs.flat().filter(x => x !== null && x !== undefined && x !== false));

  function aviso(texto, erro = false) {
    const el = $('aviso');
    el.textContent = texto || '';
    el.className = 'aviso' + (erro ? ' erro' : '');
    el.hidden = !texto;
  }
  function bloco(el, texto, {erro = false, tentar = null, rotulo = 'Tentar de novo'} = {}) {
    el.className = 'estado' + (erro ? ' erro' : '');
    el.hidden = false;
    fill(el, h('p', {texto}), tentar ? h('button', {type: 'button', onclick: tentar, texto: rotulo}) : null);
  }
  const ocultarBloco = el => { el.hidden = true; el.replaceChildren(); };

  async function ocupar(botao, rotulo, fn) {
    const antes = botao.textContent;
    botao.disabled = true;
    botao.setAttribute('aria-busy', 'true');
    botao.textContent = rotulo;
    try { return await fn(); }
    finally {
      botao.disabled = false;
      botao.removeAttribute('aria-busy');
      botao.textContent = antes;
    }
  }

  // ---------- API ----------
  async function api(acao, params = null, dados = null) {
    if (contaAtiva() !== CONTA) {
      // A conta do painel mudou com a tela aberta: recarrega para não misturar dados de duas contas.
      limparLinkCanal();
      location.reload();
      throw new Erro('A conta mudou. Atualizando a tela…');
    }
    const headers = {'X-WhatsApp-Account-ID': CONTA};
    const op = {headers, cache: 'no-store'};
    let url = '/api/hotel';
    if (dados) {
      headers['Content-Type'] = 'application/json';
      headers['X-Painel'] = '1';
      Object.assign(op, {method: 'POST', body: JSON.stringify(Object.assign({acao}, dados))});
    } else {
      url += '?' + new URLSearchParams(Object.assign({acao}, params || {}));
    }
    let r;
    try { r = await fetch(url, op); }
    catch { throw new Erro('A conexão falhou. Tente de novo.'); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.success === false) {
      throw new Erro(d.login ? 'Entre no painel de novo.' : (d.erro || 'Não foi possível concluir. Tente de novo.'), r.status);
    }
    return d;
  }

  // ---------- estado global ----------
  const S = {
    perm: {ver: false, editar: false, gerir: false}, ativo: false, config: {}, resumo: {},
    inicio: hojeIso(), dias: 7, mapa: null, cad: null, aba: 'mapa', ficha: null, nova: null,
    reservas: {pagina: 1, mais: false}, pedidos: [], limpeza: null, canais: null,
    linkCanal: null, linkSeq: 0,
  };
  // Conta trocada com a tela aberta: some com o link já na próxima checagem, sem esperar uma ação.
  setInterval(() => {
    if (contaAtiva() !== CONTA && ($('bloco-link-canal') || S.linkCanal)) limparLinkCanal();
  }, 2000);
  const permissoes = p => ({ver: sim(p && p.ver), editar: sim(p && p.editar), gerir: sim(p && p.gerir)});

  function mostrarSecao(qual) {
    const mapa = {carregando: 'tela-carregando', erro: 'tela-erro', 'sem-acesso': 'tela-sem-acesso',
      desligado: 'tela-desligado', principal: 'tela-principal'};
    for (const [k, id] of Object.entries(mapa)) $(id).hidden = k !== qual;
    $('btn-nova').hidden = !(qual === 'principal' && S.perm.editar);
  }

  function aplicarPermissoes() {
    $('btn-nova').hidden = !S.perm.editar;
    $('mapa-bloquear').hidden = !S.perm.editar;
    $('novo-pedido').hidden = !S.perm.editar;
  }

  async function atualizarEstado() {
    const e = await api('estado');
    S.config = e.config || {};
    S.resumo = e.resumo || {};
    S.perm = permissoes(e.permissoes);
    S.ativo = sim(e.ativo);
    $('hotel-nome').textContent = S.config.nome || 'Quartos, reservas e pedidos';
    resumoPreencher();
    aplicarPermissoes();
    return e;
  }

  function resumoPreencher() {
    const r = S.resumo || {};
    const loc = S.resumoLocal || {};
    // Chegadas, saídas, hospedados e livres vêm do mapa de hoje; pré-reservas e pedidos vêm do servidor.
    const pega = k => (loc[k] !== undefined ? loc[k] : r[k]);
    const n = v => (v === undefined || v === null) ? '-' : String(v);
    $('r-chegadas').textContent = n(pega('chegadas'));
    $('r-saidas').textContent = n(pega('saidas'));
    $('r-hospedados').textContent = n(pega('hospedados'));
    $('r-pre').textContent = n(r.pre_reservas);
    $('r-livres').textContent = n(pega('livres_hoje'));
    $('r-pedidos').textContent = n(r.pedidos);
  }

  async function iniciar() {
    mostrarSecao('carregando');
    try {
      await atualizarEstado();
      if (!S.perm.ver) return mostrarSecao('sem-acesso');
      if (!S.ativo) {
        mostrarSecao('desligado');
        $('btn-ligar').hidden = !S.perm.gerir;
        $('ligar-nota').hidden = S.perm.gerir;
        return;
      }
      mostrarSecao('principal');
      montarAbas();
      abrirAba(S.aba);
    } catch (e) {
      $('erro-texto').textContent = e.message;
      mostrarSecao('erro');
    }
  }

  async function ligar(botao) {
    $('ligar-erro').textContent = '';
    try {
      await ocupar(botao, 'Ligando…', () => api('config', null, Object.assign({}, S.config, {ativo: true})));
      S.cad = null;
      await iniciar();
    } catch (e) { $('ligar-erro').textContent = e.message; }
  }

  function montarAbas() {
    const nav = $('abas');
    const lista = [['mapa', 'Mapa', true], ['reservas', 'Reservas', S.perm.ver], ['pedidos', 'Pedidos', S.perm.ver],
      ['limpeza', 'Limpeza', S.perm.ver], ['config', 'Configuração', S.perm.gerir]];
    const visiveis = lista.filter(x => x[2]);
    // No celular: até 3 abas numa linha; com mais, duas linhas equilibradas (nunca uma aba sozinha).
    const n = visiveis.length;
    nav.style.setProperty('--cols-abas', String(n <= 3 ? n : Math.ceil(n / 2)));
    fill(nav, visiveis.map(([id, rotulo]) => h('button', {
      type: 'button', id: 'aba-' + id, 'aria-pressed': 'false', texto: rotulo, onclick: () => abrirAba(id),
    })));
  }

  function abrirAba(id) {
    if (!$('aba-' + id)) id = 'mapa';
    if (id !== 'config') limparLinkCanal();
    S.aba = id;
    for (const s of ['mapa', 'reservas', 'pedidos', 'limpeza', 'config']) {
      const b = $('aba-' + s);
      if (b) b.setAttribute('aria-pressed', String(s === id));
      $('sec-' + s).hidden = s !== id;
    }
    const acoes = {mapa: carregarMapa, reservas: () => buscarReservas(true), pedidos: carregarPedidos,
      limpeza: carregarLimpeza, config: carregarConfig};
    acoes[id]();
  }

  async function cadastro(forcar = false) {
    if (forcar || !S.cad) S.cad = await api('cadastro');
    return S.cad;
  }
  const tipoNome = id => {
    const t = ((S.cad && S.cad.tipos) || []).find(x => x.id === id);
    return t ? t.nome : '';
  };
  const quartoNome = id => {
    const q = ((S.mapa && S.mapa.quartos) || []).find(x => x.id === id) || ((S.cad && S.cad.quartos) || []).find(x => x.id === id);
    return q ? q.nome : '';
  };
  const lista = v => {
    if (Array.isArray(v)) return v;
    try { const x = JSON.parse(v || '[]'); return Array.isArray(x) ? x : []; } catch { return []; }
  };

  // ---------- formulários genéricos (rótulo visível, erro perto do campo) ----------
  function erroCampo(ctl, msg) {
    const caixa = ctl.closest('.campo') || ctl.parentElement;
    caixa.querySelectorAll(':scope > .campo-erro').forEach(e => e.remove());
    if (!ctl.id) ctl.id = uid('c-');
    const idErro = ctl.id + '-erro';
    ctl.setAttribute('aria-invalid', 'true');
    const atual = (ctl.getAttribute('aria-describedby') || '').split(' ').filter(x => x && !x.endsWith('-erro'));
    ctl.setAttribute('aria-describedby', atual.concat(idErro).join(' '));
    caixa.append(h('p', {class: 'campo-erro', id: idErro, texto: msg}));
  }
  function limparErroCampo(ctl) {
    const caixa = ctl.closest('.campo') || ctl.parentElement;
    caixa.querySelectorAll(':scope > .campo-erro').forEach(e => e.remove());
    ctl.removeAttribute('aria-invalid');
    const restante = (ctl.getAttribute('aria-describedby') || '').split(' ').filter(x => x && !x.endsWith('-erro'));
    if (restante.length) ctl.setAttribute('aria-describedby', restante.join(' '));
    else ctl.removeAttribute('aria-describedby');
  }

  function faixaTexto(c) {
    if (c.min !== undefined && c.max !== undefined) return ` entre ${c.min} e ${c.max}`;
    if (c.min !== undefined) return ` de ${c.min} para cima`;
    return '';
  }

  function montarForm(spec) {
    const form = h('form', {class: 'form', id: spec.id || uid('form-'), novalidate: true});
    const controles = {};
    const principais = [];
    const avancados = [];
    for (const c of spec.campos) {
      const id = uid('c-');
      const ajuda = c.ajuda ? h('p', {class: 'ajuda', id: id + '-ajuda', texto: c.ajuda}) : null;
      const descreve = c.ajuda ? id + '-ajuda' : undefined;
      let ctl;
      let bloco;
      if (c.tipo === 'sim') {
        ctl = h('input', {type: 'checkbox', id, checked: !!c.valor, 'aria-describedby': descreve});
        bloco = h('div', {class: 'campo'}, h('label', {class: 'caixa'}, ctl, c.rotulo), ajuda);
      } else if (c.tipo === 'dias') {
        const marcados = Array.isArray(c.valor) ? c.valor : [];
        ctl = h('fieldset', {id, 'aria-describedby': descreve, 'aria-required': c.obrig ? 'true' : undefined},
          h('legend', {texto: c.rotulo}),
          h('div', {class: 'dias'}, DIAS.map((nome, i) => h('label', {}, h('input', {type: 'checkbox', value: i, checked: marcados.includes(i)}), nome))));
        bloco = h('div', {class: 'campo'}, ctl, ajuda);
      } else if (c.tipo === 'select') {
        ctl = h('select', {id, 'aria-describedby': descreve, 'aria-required': c.obrig ? 'true' : undefined},
          c.opcoes.map(([v, t]) => h('option', {value: v, texto: t, selected: String(v) === String(c.valor == null ? '' : c.valor) ? true : undefined})));
        bloco = h('div', {class: 'campo' + (c.largo ? ' largo' : '')}, h('label', {for: id, texto: c.rotulo}), ctl, ajuda);
      } else {
        const attrs = {id, 'aria-describedby': descreve, 'aria-required': c.obrig ? 'true' : undefined, maxlength: c.maxlength, placeholder: c.placeholder};
        if (c.tipo === 'area') {
          ctl = h('textarea', Object.assign(attrs, {rows: 3}));
        } else {
          const tipoInput = {texto: 'text', numero: 'number', data: 'date', hora: 'time', https: 'url', email: 'email',
            reais: 'text', busca: 'search', senha: 'password'}[c.tipo] || 'text';
          ctl = h('input', Object.assign(attrs, {
            type: tipoInput, min: c.min, max: c.max,
            inputmode: c.tipo === 'reais' ? 'decimal' : (c.tipo === 'numero' ? 'numeric' : undefined),
            autocomplete: c.autocomplete || 'off',
          }));
        }
        ctl.value = c.valor == null ? '' : String(c.valor);
        bloco = h('div', {class: 'campo' + (c.largo ? ' largo' : '')}, h('label', {for: id, texto: c.rotulo}), ctl, ajuda);
      }
      controles[c.k] = ctl;
      (c.avancado ? avancados : principais).push(bloco);
    }
    const erro = h('p', {class: 'form-erro', role: 'alert'});
    const botao = h('button', {type: 'submit', class: spec.perigo ? 'perigo' : 'primary', texto: spec.botao || 'Salvar'});
    const acoes = h('div', {class: 'acoes'}, botao,
      spec.cancelar ? h('button', {type: 'button', texto: spec.cancelar.rotulo || 'Cancelar', onclick: spec.cancelar.fn}) : null);
    form.append(...[
      principais.length ? h('div', {class: 'campos'}, principais) : null,
      avancados.length ? h('details', {class: 'mais'}, h('summary', {texto: `Mais opções (${avancados.length})`}), h('div', {class: 'campos'}, avancados)) : null,
      erro, acoes,
    ].filter(Boolean));
    form.ctl = k => controles[k];
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      erro.textContent = '';
      const v = {};
      let primeiro = null;
      for (const c of spec.campos) {
        const ctl = controles[c.k];
        limparErroCampo(ctl);
        let x = c.tipo === 'sim' ? ctl.checked
          : c.tipo === 'dias' ? [...ctl.querySelectorAll('input:checked')].map(i => Number(i.value))
          : ctl.value.trim();
        const falha = msg => {
          erroCampo(ctl, msg);
          if (!primeiro) primeiro = ctl;
        };
        const vazio = x === '' || (Array.isArray(x) && !x.length);
        if (c.obrig && vazio) { falha(c.msgObrig || (c.tipo === 'dias' ? 'Marque pelo menos um dia.' : 'Preencha este campo.')); continue; }
        if (c.tipo === 'numero' && x !== '') {
          const n = Number(x);
          if (!Number.isInteger(n) || (c.min !== undefined && n < c.min) || (c.max !== undefined && n > c.max)) {
            falha(`Use um número inteiro${faixaTexto(c)}.`); continue;
          }
          x = n;
        }
        if (c.tipo === 'reais') {
          if (x === '') x = 0;
          else {
            const cent = parseReais(x);
            if (!Number.isFinite(cent)) { falha('Digite um valor em reais, como 180,00.'); continue; }
            x = cent;
          }
        }
        if (c.tipo === 'data' && x !== '' && !dataValida(x)) { falha('Use uma data válida.'); continue; }
        if (c.tipo === 'https' && x !== '') {
          let ok = false;
          try { ok = new URL(x).protocol === 'https:'; } catch { ok = false; }
          if (!ok) { falha('Use um endereço que comece com https://'); continue; }
        }
        v[c.k] = x;
      }
      if (primeiro) {
        const det = primeiro.closest('details');
        if (det) det.open = true;
        primeiro.focus();
        return;
      }
      try { await spec.onEnviar(v, botao, form); }
      catch (e) { erro.textContent = e.message || 'Não foi possível salvar. Tente de novo.'; }
    });
    return form;
  }

  function abrirDlg(id) { const d = $(id); if (!d.open) d.showModal(); }
  function fecharDlg(id) { const d = $(id); if (d.open) d.close(); }
  document.querySelectorAll('[data-fechar]').forEach(b => b.addEventListener('click', () => fecharDlg(b.dataset.fechar)));

  function confirmar({titulo, texto, rotulo, perigo = false, campo = null}) {
    return new Promise(resolver => {
      const dlg = $('dlg-confirma');
      const input = $('confirma-campo');
      $('confirma-titulo').textContent = titulo;
      $('confirma-texto').textContent = texto;
      $('confirma-campo-box').hidden = !campo;
      $('confirma-campo-rotulo').textContent = campo || '';
      input.value = '';
      const ok = $('confirma-ok');
      ok.textContent = rotulo;
      ok.className = perigo ? 'perigo' : 'primary';
      $('confirma-voltar').onclick = () => dlg.close('cancelar');
      dlg.returnValue = '';
      dlg.addEventListener('close', () => {
        resolver(dlg.returnValue === 'ok' ? {ok: true, valor: input.value.trim()} : {ok: false});
      }, {once: true});
      dlg.showModal();
    });
  }

  function abrirFormDlg(titulo, form) {
    $('dlg-form-titulo').textContent = titulo;
    fill($('dlg-form-corpo'), form);
    abrirDlg('dlg-form');
  }

  // ---------- Mapa ----------
  async function carregarMapa() {
    const estado = $('mapa-estado');
    bloco(estado, 'Carregando o mapa…');
    try {
      S.mapa = await api('mapa', {inicio: S.inicio, dias: S.dias});
      const hoje = hojeIso();
      const cobreHoje = S.inicio <= hoje && hoje < addDias(S.inicio, S.dias);
      S.resumoLocal = resumoDoMapa(cobreHoje ? S.mapa : await api('mapa', {inicio: hoje, dias: 1}), hoje);
      resumoPreencher();
      await cadastro();
      renderMapa();
    } catch (e) {
      bloco(estado, e.message, {erro: true, tentar: carregarMapa});
      fill($('grade'));
      fill($('lista-dias'));
    }
  }

  const ocupaOuFinaliza = r => VISIVEIS.includes(r.status)
    && (r.status !== 'pre_reserva' || !r.expira_em || epochMs(r.expira_em) > Date.now());
  // Regra do backend: ocupa o quarto só confirmada, hospedado ou pré-reserva válida. Finalizada não ocupa.
  const ocupaQuarto = r => ocupaOuFinaliza(r) && r.status !== 'finalizada';
  const emManutencao = q => q.limpeza === 'manutencao';

  function atribuirFaixas(itens) {
    const fimPorFaixa = [];
    itens.sort((x, y) => x.a - y.a || x.b - y.b);
    for (const it of itens) {
      let f = fimPorFaixa.findIndex(fim => fim <= it.a);
      if (f < 0) { f = fimPorFaixa.length; fimPorFaixa.push(it.b); }
      else fimPorFaixa[f] = it.b;
      it.faixa = f;
    }
    return fimPorFaixa.length;
  }

  function renderMapa() {
    const inicio = S.inicio;
    const dias = S.dias;
    const hoje = hojeIso();
    $('periodo-texto').textContent = `${dataTexto(inicio, {day: 'numeric', month: 'short'})} a ${dataTexto(addDias(inicio, dias - 1), {day: 'numeric', month: 'short', year: 'numeric'})}`;
    $('mapa-inicio').value = inicio;
    $('mapa-dias').value = String(dias);
    const quartos = ((S.mapa && S.mapa.quartos) || []).filter(q => q.ativo !== false);
    const grade = $('grade');
    const listaDias = $('lista-dias');
    if (!quartos.length) {
      bloco(
        $('mapa-estado'),
        'Nenhum quarto ativo ainda. Cadastre os quartos em Configuração.'
      );
      fill(grade);
      fill(listaDias);
      return;
    }
    ocultarBloco($('mapa-estado'));
    const porQuarto = new Map(quartos.map(q => [q.id, []]));
    for (const r of (S.mapa.reservas || [])) {
      if (!ocupaOuFinaliza(r) || !porQuarto.has(r.quarto_id)) continue;
      porQuarto.get(r.quarto_id).push({kind: 'reserva', obj: r, ini: r.entrada, fim: r.saida, inclusivo: true});
    }
    for (const b of (S.mapa.bloqueios || [])) {
      if (!porQuarto.has(b.quarto_id)) continue;
      porQuarto.get(b.quarto_id).push({kind: 'bloqueio', obj: b, ini: b.inicio, fim: b.fim, inclusivo: false});
    }
    $('grade-wrap').style.setProperty('--dias', String(dias));
    const cab = h('div', {class: 'linha-grade cab-grade', role: 'presentation'},
      h('div', {texto: 'Quarto'}),
      Array.from({length: dias}, (_, i) => {
        const d = addDias(inicio, i);
        return h('div', {class: d === hoje ? 'hoje' : '', style: `grid-column:${i + 2}`},
          h('span', {texto: DIAS[diaSemana(d)]}), h('strong', {texto: dataTexto(d, {day: '2-digit'})}));
      }));
    const linhas = [];
    const itensDoDia = new Map();
    for (const q of quartos) {
      const itens = [];
      for (const it of porQuarto.get(q.id)) {
        const a = Math.max(difDias(inicio, it.ini), 0);
        const b = Math.min(difDias(inicio, it.fim), dias);
        if (b > a) itens.push(Object.assign({a, b}, it));
      }
      const faixas = atribuirFaixas(itens);
      const manut = emManutencao(q);
      const linha = h('div', {class: 'linha-grade' + (manut ? ' em-manutencao' : '')});
      // Cada faixa tem pelo menos a altura de uma barra, mas cresce se o nome do quarto precisar de mais linhas.
      linha.style.gridTemplateRows = `repeat(${Math.max(faixas, 1)}, minmax(var(--faixa), auto))`;
      const rotuloLimpeza = manut ? 'Em manutenção' : (LIMPEZA[q.limpeza] ? 'Limpeza: ' + LIMPEZA[q.limpeza] : '');
      linha.append(h('div', {class: 'celula-nome', style: 'grid-column:1'},
        h('strong', {texto: `Quarto ${q.nome}`}),
        h('small', {texto: [tipoNome(q.tipo_id), rotuloLimpeza].filter(Boolean).join(' · ')})));
      for (let i = 0; i < dias; i++) {
        const d = addDias(inicio, i);
        linha.append(h('div', {class: 'celula-dia' + (diaSemana(d) >= 5 ? ' fds' : '') + (d === hoje ? ' hoje' : ''),
          'aria-hidden': 'true', style: `grid-column:${i + 2}`}));
      }
      for (const it of itens) linha.append(barra(it, q));
      linhas.push(linha);
      itensDoDia.set(q.id, {q, itens: porQuarto.get(q.id)});
    }
    fill(grade, cab, linhas);
    renderListaDias(inicio, dias, hoje, itensDoDia);
  }

  function barra(it, q) {
    const r = it.obj;
    const reserva = it.kind === 'reserva';
    const estado = reserva ? r.status : 'bloqueio';
    const rotulo = reserva ? ST[r.status] || r.status : 'Bloqueado';
    const nome = reserva ? (r.nome || 'Sem nome') : (r.motivo || 'Sem motivo');
    const conteudo = [h('strong', {texto: nome}), h('span', {texto: rotulo})];
    const descricao = reserva
      ? `${nome}, quarto ${q.nome}, ${rotulo}, ${dataCurta(r.entrada)} a ${dataCurta(r.saida)}`
      : `Quarto ${q.nome} bloqueado de ${dataCurta(r.inicio)} a ${dataCurta(r.fim)}. ${r.motivo || ''}`;
    const clicavel = reserva || S.perm.editar;
    let el;
    if (clicavel) {
      el = h('button', {type: 'button', class: `barra-r st-${estado}`, 'aria-label': descricao,
        onclick: () => (reserva ? abrirFicha(r.id) : confirmarDesbloqueio(r, q))}, conteudo);
    } else {
      el = h('div', {class: `barra-r st-${estado}`}, conteudo);
    }
    el.style.gridColumn = `${it.a + 2} / ${it.b + 2}`;
    el.style.gridRow = String(it.faixa + 1);
    return el;
  }

  // Regra da noite: reserva e bloqueio ocupam as noites de início até o dia anterior ao fim.
  // O dia da saída aparece na lista, mas o quarto já está livre nele (igual ao mapa).
  function renderListaDias(inicio, dias, hoje, porQuarto) {
    const lista = $('lista-dias');
    // Livres só contam quartos operacionais (manutenção fica de fora), e cada quarto conta uma vez por dia.
    const operacionais = [...porQuarto.values()].filter(({q}) => !emManutencao(q));
    const total = operacionais.length;
    const emManut = porQuarto.size - total;
    const itens = [];
    for (let i = 0; i < dias; i++) {
      const d = addDias(inicio, i);
      const doDia = [];
      for (const {q, itens: lst} of porQuarto.values()) {
        for (const it of lst) {
          const dentro = it.inclusivo ? (it.ini <= d && d <= it.fim) : (it.ini <= d && d < it.fim);
          if (dentro) doDia.push({q, it, d});
        }
      }
      const ocupados = new Set();
      for (const {q, itens: lst} of operacionais) {
        if (lst.some(it => it.ini <= d && d < it.fim && (it.kind === 'bloqueio' || ocupaQuarto(it.obj)))) ocupados.add(q.id);
      }
      const livres = total - ocupados.size;
      const texto = `Quartos livres: ${livres} de ${total}` + (emManut ? ` · ${emManut} em manutenção` : '');
      itens.push(h('li', {class: 'dia' + (d === hoje ? ' hoje' : '')},
        h('h3', {texto: `${DIAS[diaSemana(d)]}, ${dataTexto(d, {day: 'numeric', month: 'long'})}${d === hoje ? ' (hoje)' : ''}`}),
        h('p', {class: 'vagas', texto}),
        doDia.length
          ? h('ul', {class: 'lista'}, doDia.map(({q, it, d: dia}) => itemDia(it, q, dia)))
          : h('p', {class: 'sub', texto: 'Nenhuma reserva nesta data.'})));
    }
    fill(lista, itens);
  }

  // Números de hoje do resumo, calculados com as mesmas regras do mapa (para bater com as barras).
  function resumoDoMapa(m, hoje) {
    // Mesmas regras do backend (resumo): finalizada e expirada não ocupam; manutenção e inativos não entram em livres.
    const operacionais = (m.quartos || []).filter(q => q.ativo !== false && !emManutencao(q));
    const reservas = (m.reservas || []).filter(ocupaOuFinaliza);
    const ocupadosHoje = new Set();
    for (const r of reservas) if (ocupaQuarto(r) && r.entrada <= hoje && hoje < r.saida) ocupadosHoje.add(r.quarto_id);
    for (const b of (m.bloqueios || [])) if (b.inicio <= hoje && hoje < b.fim) ocupadosHoje.add(b.quarto_id);
    return {
      chegadas: reservas.filter(r => r.entrada === hoje && (r.status === 'pre_reserva' || r.status === 'confirmada')).length,
      saidas: reservas.filter(r => r.saida === hoje && (r.status === 'confirmada' || r.status === 'hospedado')).length,
      hospedados: reservas.filter(r => r.status === 'hospedado').length,
      livres_hoje: operacionais.filter(q => !ocupadosHoje.has(q.id)).length,
    };
  }

  function itemDia(it, q, d) {
    const r = it.obj;
    if (it.kind === 'reserva') {
      const papel = d === r.entrada ? 'Chegada' : (d === r.saida ? 'Saída' : 'Pernoite');
      return h('li', {}, h('button', {type: 'button', class: 'dia-item item', onclick: () => abrirFicha(r.id),
        'aria-label': `${papel}: ${r.nome || 'Sem nome'}, quarto ${q.nome}, ${ST[r.status] || r.status}`},
        h('span', {class: 'item-topo'}, h('strong', {texto: `${papel}: ${r.nome || 'Sem nome'}`}),
          h('span', {class: `estado-chip st-${r.status}`, texto: ST[r.status] || r.status})),
        h('small', {texto: `Quarto ${q.nome} · ${periodoReserva(r)}`})));
    }
    const podeAbrir = S.perm.editar;
    const conteudo = [h('strong', {texto: `Bloqueado: quarto ${q.nome}`}),
      h('small', {texto: `${dataCurta(r.inicio)} a ${dataCurta(r.fim)}. ${r.motivo || ''}`})];
    return h('li', {}, podeAbrir
      ? h('button', {type: 'button', class: 'dia-item item', onclick: () => confirmarDesbloqueio(r, q)}, conteudo)
      : h('div', {class: 'dia-item item'}, conteudo));
  }

  async function confirmarDesbloqueio(b, q) {
    const c = await confirmar({
      titulo: 'Liberar o quarto?',
      texto: `Quarto ${q.nome} de ${dataCurta(b.inicio)} a ${dataCurta(b.fim)}. Motivo: ${b.motivo || 'sem motivo'}.`,
      rotulo: 'Liberar quarto',
    });
    if (!c.ok) return;
    try {
      await api('desbloquear', null, {id: b.id});
      aviso('Quarto liberado.');
      await depois();
    } catch (e) { aviso(e.message, true); }
  }

  function abrirBloqueio() {
    const quartos = ((S.cad && S.cad.quartos) || []).filter(q => q.ativo !== false);
    if (!quartos.length) return aviso('Cadastre um quarto antes de bloquear.', true);
    const form = montarForm({
      id: 'form-bloqueio', botao: 'Bloquear quarto', campos: [
        {k: 'quarto', rotulo: 'Quarto', tipo: 'select', opcoes: quartos.map(q => [q.id, `Quarto ${q.nome}`]), valor: quartos[0].id, obrig: true, largo: true},
        {k: 'inicio', rotulo: 'Primeira noite bloqueada', tipo: 'data', valor: S.inicio, obrig: true},
        {k: 'fim', rotulo: 'Dia da liberação', tipo: 'data', valor: addDias(S.inicio, 1), obrig: true,
          ajuda: 'A noite deste dia fica livre.'},
        {k: 'motivo', rotulo: 'Motivo', tipo: 'texto', valor: '', obrig: true, maxlength: 120, largo: true,
          placeholder: 'Ex.: manutenção do chuveiro'},
      ],
      onEnviar: async (v, botao, form) => {
        if (!(v.fim > v.inicio)) { erroCampo(form.ctl('fim'), 'A liberação precisa ser depois da primeira noite.'); return; }
        await ocupar(botao, 'Bloqueando…', () => api('bloquear', null,
          {quarto_id: v.quarto, inicio: v.inicio, fim: v.fim, motivo: v.motivo}));
        fecharDlg('dlg-form');
        aviso('Quarto bloqueado.');
        await depois();
      },
    });
    abrirFormDlg('Bloquear quarto', form);
  }

  // ---------- Nova reserva ----------
  function abrirNova() {
    S.nova = null;
    const hoje = hojeIso();
    $('nova-p1').hidden = false;
    $('nova-p2').hidden = true;
    $('nova-p3').hidden = true;
    $('nova-passo').textContent = 'Passo 1 de 3: datas e pessoas';
    const form = montarForm({
      id: 'form-datas', botao: 'Ver quartos e preços', campos: [
        {k: 'entrada', rotulo: 'Chegada', tipo: 'data', valor: hoje, obrig: true},
        {k: 'saida', rotulo: 'Saída', tipo: 'data', valor: addDias(hoje, 1), obrig: true, ajuda: 'A noite da saída fica livre.'},
        {k: 'adultos', rotulo: 'Adultos', tipo: 'numero', valor: 2, min: 1, max: 20, obrig: true},
        {k: 'pets', rotulo: 'Pets', tipo: 'numero', valor: 0, min: 0, max: 5, obrig: true},
        {k: 'criancas', rotulo: 'Idades das crianças', tipo: 'texto', valor: '', largo: true,
          placeholder: 'Ex.: 3, 8', ajuda: 'Separe por vírgula. Deixe vazio se não houver crianças.'},
      ],
      onEnviar: (v, botao, form) => cotar(v, botao, form),
    });
    fill($('nova-p1'), form);
    abrirDlg('dlg-nova');
  }

  async function cotar(v, botao, form) {
    if (v.entrada < hojeIso()) { erroCampo(form.ctl('entrada'), 'A chegada não pode ser antes de hoje.'); return; }
    if (!(v.saida > v.entrada)) { erroCampo(form.ctl('saida'), 'A saída precisa ser depois da chegada.'); return; }
    const idades = v.criancas ? v.criancas.split(',').map(s => s.trim()).filter(Boolean) : [];
    if (idades.some(x => !/^\d{1,2}$/.test(x) || Number(x) > 17)) {
      erroCampo(form.ctl('criancas'), 'Use idades de 0 a 17, separadas por vírgula.');
      return;
    }
    const dados = {entrada: v.entrada, saida: v.saida, adultos: v.adultos, criancas: idades.map(Number), pets: v.pets};
    mostrarOpcoes(dados, await buscarOpcoes(dados, botao));
  }

  // Cada busca de vagas vem do servidor. Nunca reaproveita opções de uma busca anterior.
  function buscarOpcoes(dados, botao = null) {
    const busca = () => api('cotar', {
      entrada: dados.entrada, saida: dados.saida, adultos: dados.adultos, criancas: dados.criancas.join(','), pets: dados.pets,
    });
    return botao ? ocupar(botao, 'Buscando preços…', busca) : busca();
  }

  function mostrarOpcoes(dados, cotacao, hospede = null) {
    S.nova = {dados, cotacao, escolhida: null, hospede};
    $('nova-opcoes').className = '';
    renderOpcoes();
    $('nova-passo').textContent = 'Passo 2 de 3: quarto e preço';
    $('nova-p1').hidden = true;
    $('nova-p2').hidden = false;
    $('nova-p3').hidden = true;
  }

  // Refaz a busca ao voltar ou após conflito. Se falhar, não mostra opções antigas: oferece tentar de novo.
  async function recotar(dados, hospede, botao = null) {
    S.nova = {dados, cotacao: null, escolhida: null, hospede};
    $('nova-passo').textContent = 'Passo 2 de 3: quarto e preço';
    $('nova-p1').hidden = true;
    $('nova-p2').hidden = false;
    $('nova-p3').hidden = true;
    const area = $('nova-opcoes');
    area.className = '';
    fill(area, h('p', {texto: 'Buscando quartos livres…'}));
    try {
      const cotacao = await buscarOpcoes(dados, botao);
      if (S.nova && S.nova.dados === dados) mostrarOpcoes(dados, cotacao, hospede);
    } catch (e) {
      if (!(S.nova && S.nova.dados === dados)) return;
      bloco(area, e.message || 'Não consegui buscar os quartos. Tente de novo.', {erro: true, tentar: () => recotar(dados, hospede)});
    }
  }

  function precoNoite(det) {
    const vals = (det || []).map(n => Number(n.cent) || 0);
    if (!vals.length) return '';
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    return min === max ? `${reais(min)} por noite` : `de ${reais(min)} a ${reais(max)} por noite`;
  }

  function renderOpcoes() {
    const c = S.nova.cotacao;
    const opcoes = c.opcoes || [];
    const motivos = c.motivos || [];
    const sinalPct = Number(S.config.sinal_pct) || 0;
    const area = $('nova-opcoes');
    if (!opcoes.length) {
      fill(area,
        h('p', {texto: 'Nenhum quarto livre nessas datas.'}),
        motivos.length ? h('ul', {class: 'lista'}, motivos.map(m => h('li', {class: 'sub', texto: `${m.nome}: ${m.motivo}`}))) : null,
        h('p', {class: 'sub', texto: 'Tente outras datas ou menos pessoas.'}),
        h('div', {class: 'acoes'}, h('button', {type: 'button', texto: 'Trocar datas e pessoas', onclick: voltarDatas})));
      return;
    }
    const fs = h('fieldset', {class: 'opcoes', id: 'nova-escolha', 'aria-describedby': 'nova-escolha-ajuda'},
      h('legend', {texto: 'Quartos com vaga'}),
      opcoes.map((o, i) => h('label', {class: 'opcao'},
        h('input', {type: 'radio', name: 'opcao', value: o.tipo_id, id: 'opc-' + i}),
        h('span', {class: 'detalhes'},
          h('strong', {texto: o.nome}),
          o.descricao ? h('small', {texto: o.descricao}) : null,
          h('span', {texto: `${o.livres} livre${o.livres === 1 ? '' : 's'} · ${noitesTexto(o.noites)} · ${precoNoite(o.noites_detalhe)}`}),
          h('strong', {texto: `Total ${reais(o.total_cent)}`}),
          h('small', {texto: `Sinal de ${sinalPct}%: ${reais(o.sinal_cent)}`}),
          (o.noites_detalhe && o.noites_detalhe.length > 1) ? h('details', {}, h('summary', {texto: 'Preço de cada noite'}),
            h('ul', {class: 'lista'}, o.noites_detalhe.map(n => h('li', {class: 'sub', texto: `${dataCurta(n.data)}: ${reais(n.cent)}${n.tarifa ? ' (' + n.tarifa + ')' : ''}`})))) : null,
        ))));
    const motivosBox = motivos.length
      ? h('ul', {class: 'lista'}, motivos.map(m => h('li', {class: 'sub', texto: `Sem vaga para ${m.nome}: ${m.motivo}`})))
      : null;
    const ajuda = h('p', {class: 'ajuda', id: 'nova-escolha-ajuda', texto: 'Escolha um quarto para continuar.'});
    fs.addEventListener('change', () => fs.querySelectorAll('.campo-erro').forEach(e => e.remove()));
    fill(area,
      fs, ajuda, motivosBox,
      h('div', {class: 'acoes'},
        h('button', {type: 'button', id: 'nova-continuar', class: 'primary', texto: 'Continuar', onclick: continuarParaHospede}),
        h('button', {type: 'button', texto: 'Trocar datas e pessoas', onclick: voltarDatas})));
  }

  function voltarDatas() {
    $('nova-p2').hidden = true;
    $('nova-p3').hidden = true;
    $('nova-p1').hidden = false;
    S.nova = null;
    $('nova-passo').textContent = 'Passo 1 de 3: datas e pessoas';
    $('nova-p1').querySelector('input').focus();
  }

  function continuarParaHospede() {
    const escolhida = document.querySelector('input[name=opcao]:checked');
    const fs = $('nova-escolha');
    if (!escolhida) {
      if (!fs.querySelector('.campo-erro')) {
        fs.append(h('p', {class: 'campo-erro', id: 'nova-escolha-erro', texto: 'Escolha um quarto para continuar.'}));
      }
      fs.querySelector('input').focus();
      return;
    }
    const opc = S.nova.cotacao.opcoes.find(o => String(o.tipo_id) === escolhida.value);
    S.nova.escolhida = opc;
    renderHospede(opc);
    $('nova-passo').textContent = 'Passo 3 de 3: hóspede e resumo';
    $('nova-p3').hidden = false;
  }

  // Dados digitados do hóspede, guardados para não perder nada ao recotar.
  function guardarHospede() {
    const f = $('nova-hospede').querySelector('form');
    if (!f) return S.nova ? S.nova.hospede : null;
    return {nome: f.ctl('nome').value, telefone: f.ctl('telefone').value, observacoes: f.ctl('observacoes').value};
  }

  function voltarParaCotacao() {
    recotar(S.nova.dados, guardarHospede());
  }

  // Os quartos mudaram depois da cotação: some o resumo antigo e o formulário, sem reservar nada.
  function quartoIndisponivel(msg) {
    S.nova.cotacao = null;
    S.nova.escolhida = null;
    $('nova-opcoes').replaceChildren();
    $('nova-opcoes').className = '';
    $('nova-p2').hidden = true;
    $('nova-resumo').replaceChildren();
    $('nova-resumo').style.display = 'none';
    fill($('nova-hospede'),
      h('p', {class: 'form-erro', role: 'alert', texto: `${msg || 'Sem quarto livre nestas datas.'} Confira as vagas de novo. Nada foi reservado; seus dados e datas foram mantidos.`}),
      h('div', {class: 'acoes'},
        h('button', {type: 'button', class: 'primary', texto: 'Ver quartos de novo', onclick: e => recotar(S.nova.dados, S.nova.hospede, e.currentTarget)}),
        h('button', {type: 'button', texto: 'Trocar datas e pessoas', onclick: voltarDatas})));
  }

  function renderHospede(opc) {
    const d = S.nova.dados;
    const guardado = S.nova.hospede || {};
    const prazo = Number(S.config.prazo_min) || 0;
    $('nova-resumo').style.display = '';
    fill($('nova-resumo'),
      h('strong', {texto: opc.nome}),
      h('span', {texto: `${dataCurta(d.entrada)} a ${dataCurta(d.saida)} · ${noitesTexto(opc.noites)} · ${d.adultos} adulto(s)${d.criancas.length ? ', ' + d.criancas.length + ' criança(s)' : ''}`}),
      h('span', {texto: `Total ${reais(opc.total_cent)} · sinal ${reais(opc.sinal_cent)}`}),
      h('small', {texto: prazo ? `A pré-reserva segura o quarto por ${prazo} min. Depois disso, ele volta a ficar livre se o sinal não for confirmado.` : 'A pré-reserva segura o quarto até a confirmação.'}));
    const chave = chaveUnica();
    const form = montarForm({
      id: 'form-hospede', botao: 'Criar pré-reserva', cancelar: {rotulo: 'Voltar', fn: voltarParaCotacao},
      campos: [
        {k: 'nome', rotulo: 'Nome do hóspede', tipo: 'texto', valor: guardado.nome || '', obrig: true, maxlength: 120, largo: true},
        {k: 'telefone', rotulo: 'Telefone', tipo: 'texto', valor: guardado.telefone || '', autocomplete: 'tel', ajuda: 'Com DDD. Usado para falar com o hóspede.'},
        {k: 'observacoes', rotulo: 'Observações', tipo: 'area', valor: guardado.observacoes || '', avancado: true, maxlength: 500, largo: true},
      ],
      onEnviar: async (v, botao) => {
        S.nova.hospede = {nome: v.nome, telefone: v.telefone, observacoes: v.observacoes};
        let res;
        try {
          res = await ocupar(botao, 'Criando…', () => api('pre_reservar', null, {
            chave, tipo_id: opc.tipo_id, entrada: d.entrada, saida: d.saida, adultos: d.adultos,
            criancas: d.criancas, pets: d.pets, nome: v.nome, telefone: v.telefone, observacoes: v.observacoes,
          }));
        } catch (e) {
          // Conflito (409): a cotação some e nada é reservado. Outras falhas, como rede, ficam no formulário.
          if (e.codigo === 409) { quartoIndisponivel(e.message); return; }
          throw e;
        }
        const reserva = res.reserva || res;
        fecharDlg('dlg-nova');
        aviso(`Pré-reserva criada para ${v.nome}. Confirme quando o sinal chegar.`);
        S.nova = null;
        await depois();
        if (reserva && reserva.id) abrirFicha(reserva.id);
      },
    });
    fill($('nova-hospede'), form);
  }

  // ---------- Ficha da reserva ----------
  async function abrirFicha(id) {
    S.ficha = id;
    abrirDlg('dlg-ficha');
    $('ficha-aviso').textContent = '';
    bloco($('ficha-corpo'), 'Carregando a reserva…');
    try {
      const d = await api('reserva', {id});
      renderFicha(d);
    } catch (e) {
      bloco($('ficha-corpo'), e.message, {erro: true, tentar: () => abrirFicha(id)});
    }
  }

  async function recarregarFicha() {
    if (S.ficha) {
      const d = await api('reserva', {id: S.ficha});
      renderFicha(d);
    }
  }

  function ficha(titulo, ...xs) {
    return h('section', {class: 'bloco', 'aria-label': titulo}, h('h3', {texto: titulo}), xs);
  }

  function renderFicha(d) {
    const r = d.reserva || d;
    const pags = d.pagamentos || [];
    const hosp = d.hospedes || [];
    const peds = d.pedidos || [];
    const hist = d.historico || [];
    const editar = S.perm.editar;
    const gerir = S.perm.gerir;
    const st = r.status;
    const pago = pags.filter(p => !p.estornado_em).reduce((s, p) => s + (Number(p.valor_cent) || 0), 0);
    const total = Number(r.total_cent) || 0;
    const sinal = Number(r.sinal_cent) || 0;
    const saldo = Math.max(total - pago, 0);
    const noitesN = difDias(r.entrada, r.saida);
    const pessoas = `${r.adultos || 0} adulto(s)${r.criancas && lista(r.criancas).length ? ', ' + lista(r.criancas).length + ' criança(s)' : ''}${r.pets ? ', ' + r.pets + ' pet(s)' : ''}`;
    const corpo = $('ficha-corpo');
    const acoes = [];
    const mudar = (novo, rotulo, {perigo = false, pergunta = null, primaria = false} = {}) => {
      const b = h('button', {type: 'button', class: primaria ? 'primary' : (perigo ? 'perigo' : ''), texto: rotulo});
      b.addEventListener('click', async () => {
        let motivo = '';
        if (pergunta) {
          const c = await confirmar(Object.assign({rotulo: rotulo, perigo}, pergunta));
          if (!c.ok) return;
          motivo = c.valor;
        }
        $('ficha-aviso').textContent = '';
        try {
          await ocupar(b, 'Salvando…', () => api('status', null, {reserva_id: r.id, status: novo, motivo}));
          aviso('Estado da reserva atualizado.');
          await depois();
        } catch (e) { $('ficha-aviso').textContent = e.message; }
      });
      return b;
    };
    if (editar) {
      if (st === 'pre_reserva') acoes.push(mudar('confirmada', 'Confirmar reserva', {primaria: true}));
      if (st === 'confirmada') acoes.push(mudar('hospedado', 'Fazer check-in', {primaria: true}));
      if (st === 'hospedado') acoes.push(mudar('finalizada', 'Fazer check-out', {
        primaria: true,
        pergunta: saldo > 0 ? {titulo: 'Fazer check-out com saldo aberto?', texto: `Ainda faltam ${reais(saldo)} de pagamento.`} : null,
      }));
      if (st === 'confirmada') acoes.push(mudar('nao_compareceu', 'Não compareceu', {
        pergunta: {titulo: 'Marcar como não compareceu?', texto: 'O quarto volta a ficar livre nas datas desta reserva.', campo: 'Motivo (opcional)'},
      }));
      if (st === 'pre_reserva' || st === 'confirmada') acoes.push(mudar('cancelada', 'Cancelar reserva', {
        perigo: true,
        pergunta: {titulo: 'Cancelar esta reserva?', texto: 'O quarto fica livre nas datas desta reserva. Os pagamentos registrados continuam no histórico.', campo: 'Motivo (opcional)'},
      }));
    }

    const pixArea = h('div', {class: 'pix', 'aria-live': 'polite'});
    const blocoPix = (editar && (st === 'pre_reserva' || st === 'confirmada')) ? ficha('Pix do sinal',
      h('p', {class: 'sub', texto: 'Gera o código copia e cola. Depois que o dinheiro chegar, registre o pagamento abaixo.'}),
      pixArea,
      h('div', {class: 'acoes'}, h('button', {type: 'button', texto: 'Gerar código Pix', onclick: e => gerarPix(r.id, pixArea, e.currentTarget)}))) : null;

    const pagForm = (editar && OCUPA_PAG.includes(st)) ? montarForm({
      id: 'form-pagamento', botao: 'Registrar pagamento',
      campos: [
        {k: 'valor', rotulo: 'Valor recebido (R$)', tipo: 'reais', valor: saldo > 0 ? reaisCampo(saldo) : '', obrig: true},
        {k: 'forma', rotulo: 'Como pagou', tipo: 'select', opcoes: FORMAS, valor: 'pix', obrig: true},
      ],
      onEnviar: async (v, botao, form) => {
        if (!(v.valor > 0)) { erroCampo(form.ctl('valor'), 'Digite um valor maior que zero.'); return; }
        await ocupar(botao, 'Registrando…', () => api('pagamento', null, {reserva_id: r.id, valor_cent: v.valor, forma: v.forma, chave: chaveUnica()}));
        aviso('Pagamento registrado.');
        await depois();
      },
    }) : null;

    const pagLista = pags.length
      ? h('ul', {class: 'lista'}, pags.map(p => {
        const estornado = !!p.estornado_em;
        const btn = (gerir && !estornado) ? h('button', {type: 'button', class: 'perigo', texto: 'Estornar', onclick: () => estornar(p, r.id)}) : null;
        return h('li', {class: 'item-linha'},
          h('span', {}, `${quando(p.em)} · ${(FORMAS.find(f => f[0] === p.forma) || [, p.forma || ''])[1]} · ${reais(p.valor_cent)}`),
          estornado ? h('span', {class: 'chip', texto: 'Estornado'}) : btn);
      }))
      : h('p', {class: 'sub', texto: 'Nenhum pagamento registrado ainda.'});

    const hospLista = hosp.length
      ? h('ul', {class: 'lista'}, hosp.map(g => h('li', {class: 'item-linha'},
        h('span', {}, h('strong', {texto: g.nome || 'Sem nome'}), h('small', {texto: [g.telefone, g.documento_mascarado ? 'Documento: ' + g.documento_mascarado : ''].filter(Boolean).join(' · ')})))))
      : h('p', {class: 'sub', texto: 'Nenhum hóspede cadastrado.'});
    const hospForm = editar ? montarForm({
      id: 'form-hospede-novo', botao: 'Adicionar hóspede',
      campos: [
        {k: 'nome', rotulo: 'Nome', tipo: 'texto', valor: '', obrig: true, maxlength: 120},
        {k: 'nascimento', rotulo: 'Data de nascimento', tipo: 'data', valor: ''},
        {k: 'nacionalidade', rotulo: 'Nacionalidade', tipo: 'texto', valor: '', maxlength: 60},
        {k: 'telefone', rotulo: 'Telefone', tipo: 'texto', valor: '', maxlength: 30},
        {k: 'email', rotulo: 'E-mail', tipo: 'email', valor: '', maxlength: 120},
      ],
      onEnviar: async (v, botao) => {
        await ocupar(botao, 'Salvando…', () => api('hospede_salvar', null, Object.assign({reserva_id: r.id}, v)));
        aviso('Hóspede adicionado.');
        await depois();
      },
    }) : null;

    const docForm = (gerir && hosp.length) ? montarForm({
      id: 'form-documento', botao: 'Salvar documento', perigo: false,
      campos: [
        {k: 'hospede', rotulo: 'Hóspede', tipo: 'select', opcoes: hosp.map(g => [g.id, g.nome || 'Sem nome']), valor: hosp[0].id, obrig: true},
        {k: 'tipo', rotulo: 'Tipo de documento', tipo: 'select', opcoes: DOCUMENTOS, valor: 'cpf', obrig: true},
        {k: 'numero', rotulo: 'Número', tipo: 'texto', valor: '', obrig: true, maxlength: 40, autocomplete: 'off',
          ajuda: 'Dado pessoal: fica guardado de forma protegida e aparece mascarado.'},
      ],
      onEnviar: async (v, botao) => {
        // O documento é gravado por hospede_salvar. hospede_documento só consulta. O update regrava
        // todos os campos do hóspede, então manda os atuais para não apagar telefone, e-mail etc.
        const g = hosp.find(x => String(x.id) === String(v.hospede)) || {};
        await ocupar(botao, 'Salvando…', () => api('hospede_salvar', null, {reserva_id: r.id, id: v.hospede,
          nome: g.nome, nascimento: g.nascimento, nacionalidade: g.nacionalidade, telefone: g.telefone, email: g.email,
          documento_tipo: v.tipo, documento: v.numero}));
        aviso('Documento salvo.');
        await depois();
      },
    }) : null;

    const pedLista = peds.length
      ? h('ul', {class: 'lista'}, peds.map(p => h('li', {class: 'item-linha'},
        h('span', {}, h('strong', {texto: TIPO_PEDIDO[p.tipo] || p.tipo || 'Pedido'}), h('small', {texto: ' ' + (p.descricao || '')})),
        h('span', {class: 'chip', texto: STATUS_PEDIDO[p.status] || p.status || ''}))))
      : h('p', {class: 'sub', texto: 'Nenhum pedido nesta estadia.'});
    const pedForm = editar ? montarForm({
      id: 'form-pedido-reserva', botao: 'Criar pedido',
      campos: [
        {k: 'tipo', rotulo: 'Tipo', tipo: 'select', opcoes: Object.entries(TIPO_PEDIDO), valor: 'limpeza', obrig: true},
        {k: 'descricao', rotulo: 'O que precisa', tipo: 'texto', valor: '', obrig: true, maxlength: 200, largo: true},
        {k: 'responsavel', rotulo: 'Responsável', tipo: 'texto', valor: '', maxlength: 60},
      ],
      onEnviar: async (v, botao) => {
        await ocupar(botao, 'Criando…', () => api('pedido_salvar', null, {
          reserva_id: r.id, quarto_id: r.quarto_id, tipo: v.tipo, descricao: v.descricao, responsavel: v.responsavel, status: 'aberto',
        }));
        aviso('Pedido criado.');
        await depois();
      },
    }) : null;

    const histLista = hist.length
      ? h('ul', {class: 'lista'}, hist.map(e => h('li', {class: 'sub', texto: `${quando(e.em)} · ${e.evento || ''}${e.autor ? ' · ' + e.autor : ''}`})))
      : h('p', {class: 'sub', texto: 'Sem registros ainda.'});

    const editarDados = editar ? montarForm({
      id: 'form-editar-reserva', botao: 'Salvar dados',
      campos: [
        {k: 'nome', rotulo: 'Nome do hóspede', tipo: 'texto', valor: r.nome || '', obrig: true, maxlength: 120},
        {k: 'telefone', rotulo: 'Telefone', tipo: 'texto', valor: r.telefone || '', maxlength: 30},
        {k: 'observacoes', rotulo: 'Observações', tipo: 'area', valor: r.observacoes || '', maxlength: 500, largo: true},
      ],
      onEnviar: async (v, botao) => {
        await ocupar(botao, 'Salvando…', () => api('reserva_editar', null, {reserva_id: r.id, nome: v.nome, telefone: v.telefone, observacoes: v.observacoes}));
        aviso('Dados da reserva salvos.');
        await depois();
      },
    }) : null;

    const prazoEl = h('p', {class: 'sub', 'data-expira': st === 'pre_reserva' && r.expira_em ? String(r.expira_em) : undefined,
      texto: st === 'pre_reserva' ? prazoTexto(r.expira_em) : ''});

    fill(corpo,
      h('div', {class: 'linha'},
        h('span', {class: `estado-chip st-${st}`, texto: ST[st] || st}),
        h('strong', {texto: r.nome || 'Sem nome'}),
        h('span', {class: 'sub', texto: r.codigo ? 'Código ' + r.codigo : ''})),
      st === 'pre_reserva' ? prazoEl : null,
      h('p', {texto: `Quarto ${quartoNome(r.quarto_id) || '-'} · ${periodoReserva(r)} · ${pessoas}`}),
      h('dl', {class: 'dl'},
        h('div', {}, h('dt', {texto: 'Total'}), h('dd', {texto: reais(total)})),
        h('div', {}, h('dt', {texto: `Sinal (${Number(S.config.sinal_pct) || 0}%)`}), h('dd', {texto: reais(sinal)})),
        h('div', {}, h('dt', {texto: 'Já pago'}), h('dd', {texto: reais(pago)})),
        h('div', {}, h('dt', {texto: 'Falta pagar'}), h('dd', {texto: reais(saldo)}))),
      h('p', {class: 'sub', texto: pago >= sinal ? 'Sinal recebido.' : `Sinal pendente de ${reais(sinal - pago)}.`}),
      acoes.length ? ficha('Estado e ações', h('div', {class: 'ficha-acoes'}, acoes)) : null,
      blocoPix,
      pagForm ? ficha('Registrar pagamento', pagForm) : null,
      ficha('Pagamentos', pagLista),
      ficha('Hóspedes', hospLista, hospForm),
      h('details', {class: 'mais'},
        h('summary', {texto: 'Mais opções'}),
        h('div', {class: 'bloco'},
          ficha('Pedidos desta estadia', pedLista, pedForm),
          docForm ? ficha('Documento de hóspede (só quem gere)', docForm) : null,
          editarDados ? ficha('Editar dados', editarDados) : null,
          ficha('Histórico', histLista))));
  }

  const OCUPA_PAG = ['pre_reserva', 'confirmada', 'hospedado'];

  async function gerarPix(id, area, botao) {
    try {
      const p = await ocupar(botao, 'Gerando…', () => api('pix', {id}));
      const idTexto = uid('pix-');
      const msg = h('p', {class: 'sub', role: 'status', texto: ''});
      const ta = h('textarea', {id: idTexto, readonly: true, texto: p.copia_cola || ''});
      ta.value = p.copia_cola || '';
      fill(area,
        h('label', {for: idTexto, texto: 'Pix copia e cola'}),
        ta,
        h('div', {class: 'acoes'}, h('button', {type: 'button', class: 'primary', texto: 'Copiar código', onclick: () => copiarPix(ta, msg)})),
        msg,
        h('p', {class: 'sub', texto: `Valor: ${reais(p.valor_cent)}${p.recebedor ? ' · Recebedor: ' + p.recebedor : ''}`}));
    } catch (e) {
      bloco(area, e.message, {erro: true, tentar: () => gerarPix(id, area, botao)});
    }
  }

  async function copiarPix(ta, msg) {
    ta.select();
    let ok = false;
    try { await navigator.clipboard.writeText(ta.value); ok = true; }
    catch { try { ok = document.execCommand('copy'); } catch { ok = false; } }
    msg.textContent = ok ? 'Código copiado. Cole no app do banco.' : 'Não consegui copiar sozinho. Selecione o código e copie.';
  }

  async function estornar(p, reservaId) {
    const c = await confirmar({
      titulo: 'Estornar este pagamento?',
      texto: `${reais(p.valor_cent)} volta como estorno. A ação fica no histórico.`,
      rotulo: 'Estornar', perigo: true, campo: 'Motivo',
    });
    if (!c.ok) return;
    try {
      await api('pagamento_estornar', null, {pagamento_id: p.id, motivo: c.valor});
      aviso('Pagamento estornado.');
      await depois();
    } catch (e) { $('ficha-aviso').textContent = e.message; }
  }

  // ---------- Reservas (busca) ----------
  async function buscarReservas(zerar) {
    const estado = $('reservas-estado');
    const lista = $('lista-reservas');
    if (zerar) {
      S.reservas.pagina = 1;
      fill(lista);
      $('mais-reservas').hidden = true;
    }
    const params = {status: $('filtro-status').value, busca: $('filtro-busca').value.trim(), pagina: S.reservas.pagina};
    bloco(estado, 'Buscando reservas…');
    try {
      const d = await api('reservas', params);
      const itens = d.reservas || [];
      if (!itens.length && zerar) bloco(estado, 'Nenhuma reserva encontrada com esses filtros.');
      else ocultarBloco(estado);
      lista.append(...itens.map(r => h('li', {}, h('button', {type: 'button', class: 'item', onclick: () => abrirFicha(r.id),
        'aria-label': `${r.nome || 'Sem nome'}, ${ST[r.status] || r.status}, ${periodoReserva(r)}`},
        h('span', {class: 'item-topo'}, h('strong', {texto: r.nome || 'Sem nome'}), h('span', {class: `estado-chip st-${r.status}`, texto: ST[r.status] || r.status})),
        h('small', {texto: `${r.codigo || ''} · ${periodoReserva(r)} · ${reais(r.total_cent)}`})))));
      S.reservas.mais = !!(d.mais || d.proxima);
      $('mais-reservas').hidden = !S.reservas.mais;
    } catch (e) {
      bloco(estado, e.message, {erro: true, tentar: () => buscarReservas(zerar)});
    }
  }

  // ---------- Pedidos ----------
  async function carregarPedidos() {
    const estado = $('pedidos-estado');
    const lista = $('lista-pedidos');
    bloco(estado, 'Carregando pedidos…');
    try {
      await cadastro();
      const d = await api('pedidos', {status: $('filtro-pedido').value});
      S.pedidos = d.pedidos || [];
      renderPedidos();
    } catch (e) {
      bloco(estado, e.message, {erro: true, tentar: carregarPedidos});
      fill(lista);
    }
  }

  function renderPedidos() {
    const estado = $('pedidos-estado');
    const lista = $('lista-pedidos');
    if (!S.pedidos.length) {
      bloco(estado, 'Nenhum pedido aqui. Quando a equipe pedir limpeza, manutenção ou enxoval, ele aparece nesta lista.');
      fill(lista);
      return;
    }
    ocultarBloco(estado);
    fill(lista, S.pedidos.map(p => h('li', {class: 'item'},
      h('span', {class: 'item-topo'},
        h('strong', {texto: `${TIPO_PEDIDO[p.tipo] || p.tipo} · Quarto ${quartoNome(p.quarto_id) || '-'}`}),
        h('span', {class: 'chip', texto: STATUS_PEDIDO[p.status] || p.status})),
      h('span', {texto: p.descricao || ''}),
      h('small', {texto: [p.responsavel ? 'Responsável: ' + p.responsavel : '', p.reserva_codigo ? 'Reserva ' + p.reserva_codigo : ''].filter(Boolean).join(' · ')}),
      S.perm.editar ? h('label', {}, 'Mudar estado',
        h('select', {onchange: ev => mudarPedido(p, ev.currentTarget)},
          Object.entries(STATUS_PEDIDO).map(([v, t]) => h('option', {value: v, texto: t, selected: v === p.status ? true : undefined})))) : null)));
  }

  async function mudarPedido(p, sel) {
    const novo = sel.value;
    try {
      await api('pedido_salvar', null, {id: p.id, quarto_id: p.quarto_id, reserva_id: p.reserva_id, tipo: p.tipo,
        descricao: p.descricao, responsavel: p.responsavel, status: novo});
      p.status = novo;
      aviso('Estado do pedido atualizado.');
      renderPedidos();
    } catch (e) {
      sel.value = p.status;
      aviso(e.message, true);
    }
  }

  function abrirNovoPedido() {
    const quartos = ((S.cad && S.cad.quartos) || []).filter(q => q.ativo !== false);
    if (!quartos.length) return aviso('Cadastre um quarto antes de criar pedido.', true);
    const form = montarForm({
      id: 'form-pedido', botao: 'Criar pedido', campos: [
        {k: 'quarto', rotulo: 'Quarto', tipo: 'select', opcoes: quartos.map(q => [q.id, `Quarto ${q.nome}`]), valor: quartos[0].id, obrig: true},
        {k: 'tipo', rotulo: 'Tipo', tipo: 'select', opcoes: Object.entries(TIPO_PEDIDO), valor: 'limpeza', obrig: true},
        {k: 'descricao', rotulo: 'O que precisa', tipo: 'texto', valor: '', obrig: true, maxlength: 200, largo: true},
        {k: 'responsavel', rotulo: 'Responsável', tipo: 'texto', valor: '', maxlength: 60},
      ],
      onEnviar: async (v, botao) => {
        await ocupar(botao, 'Criando…', () => api('pedido_salvar', null, {quarto_id: v.quarto, tipo: v.tipo, descricao: v.descricao, responsavel: v.responsavel, status: 'aberto'}));
        fecharDlg('dlg-form');
        aviso('Pedido criado.');
        await carregarPedidos();
      },
    });
    abrirFormDlg('Novo pedido', form);
  }

  // ---------- Limpeza ----------
  async function carregarLimpeza() {
    const estado = $('limpeza-estado');
    bloco(estado, 'Carregando quartos…');
    try {
      const c = await cadastro(true);
      renderLimpeza(c.quartos || []);
    } catch (e) {
      bloco(estado, e.message, {erro: true, tentar: carregarLimpeza});
      fill($('lista-limpeza'));
    }
  }

  function renderLimpeza(quartos) {
    const estado = $('limpeza-estado');
    const lista = $('lista-limpeza');
    if (!quartos.length) {
      bloco(estado, 'Nenhum quarto cadastrado. Cadastre em Configuração.');
      fill(lista);
      return;
    }
    ocultarBloco(estado);
    fill(lista, quartos.map(q => h('li', {class: 'item'},
      h('span', {class: 'item-topo'}, h('strong', {texto: `Quarto ${q.nome}`}), h('small', {texto: tipoNome(q.tipo_id)})),
      h('div', {class: 'linha', role: 'group', 'aria-label': `Limpeza do quarto ${q.nome}`},
        Object.entries(LIMPEZA).map(([v, t]) => h('button', {type: 'button', 'aria-pressed': String(q.limpeza === v),
          class: q.limpeza === v ? 'primary' : '', disabled: !S.perm.editar, texto: t,
          onclick: () => mudarLimpeza(q, v)}))))));
  }

  async function mudarLimpeza(q, valor) {
    if (q.limpeza === valor) return;
    try {
      await api('limpeza', null, {quarto_id: q.id, limpeza: valor});
      q.limpeza = valor;
      aviso(`Quarto ${q.nome}: ${LIMPEZA[valor]}.`);
      renderLimpeza(S.cad.quartos || []);
    } catch (e) { aviso(e.message, true); }
  }

  // ---------- Configuração ----------
  async function carregarConfig() {
    const estado = $('cfg-estado');
    bloco(estado, 'Carregando a configuração…');
    fill($('cfg-canais')); // some o bloco de link antigo enquanto a Configuração recarrega
    try {
      await cadastro(true);
      S.canais = S.perm.gerir ? (await api('canais')).canais || [] : [];
      ocultarBloco(estado);
      renderCfgDados();
      renderCfgTipos();
      renderCfgQuartos();
      renderCfgTarifas();
      renderCfgCanais();
    } catch (e) {
      bloco(estado, e.message, {erro: true, tentar: carregarConfig});
    }
  }

  function renderCfgDados() {
    const c = S.config;
    const form = montarForm({
      id: 'form-dados', botao: 'Salvar dados do hotel',
      campos: [
        {k: 'nome', rotulo: 'Nome do hotel', tipo: 'texto', valor: c.nome || '', maxlength: 120, largo: true},
        {k: 'checkin', rotulo: 'Check-in a partir de', tipo: 'hora', valor: c.checkin || '14:00'},
        {k: 'checkout', rotulo: 'Check-out até', tipo: 'hora', valor: c.checkout || '12:00'},
        {k: 'sinal_pct', rotulo: 'Sinal (%)', tipo: 'numero', valor: c.sinal_pct ?? 30, min: 0, max: 100, obrig: true},
        {k: 'prazo_min', rotulo: 'Prazo da pré-reserva (min)', tipo: 'numero', valor: c.prazo_min ?? 120, min: 5, max: 1440, obrig: true,
          ajuda: 'Tempo que o quarto fica segurado até o sinal ser confirmado.'},
        {k: 'pix_chave', rotulo: 'Chave Pix', tipo: 'texto', valor: c.pix_chave || '', maxlength: 100, largo: true},
        {k: 'pix_nome', rotulo: 'Nome do recebedor', tipo: 'texto', valor: c.pix_nome || '', maxlength: 25},
        {k: 'pix_cidade', rotulo: 'Cidade do recebedor', tipo: 'texto', valor: c.pix_cidade || '', maxlength: 15},
        {k: 'crianca_gratis_ate', rotulo: 'Criança não paga até a idade', tipo: 'numero', valor: c.crianca_gratis_ate ?? 5, min: 0, max: 17, avancado: true},
        {k: 'politica', rotulo: 'Política de cancelamento', tipo: 'area', valor: c.politica || '', maxlength: 1000, avancado: true, largo: true},
        {k: 'avaliacao_url', rotulo: 'Link de avaliação', tipo: 'https', valor: c.avaliacao_url || '', avancado: true, largo: true},
        {k: 'ia_pre_reserva', rotulo: 'Deixar o agente de IA fazer pré-reserva', tipo: 'sim', valor: sim(c.ia_pre_reserva), avancado: true,
          ajuda: 'Desligado por padrão. A IA nunca confirma reserva nem pagamento.'},
      ],
      onEnviar: async (v, botao) => {
        await ocupar(botao, 'Salvando…', () => api('config', null, Object.assign({}, S.config, v)));
        aviso('Dados do hotel salvos.');
        await atualizarEstado();
      },
    });
    const desligar = S.perm.gerir ? h('button', {type: 'button', class: 'perigo', texto: 'Desligar módulo Hotel', onclick: desligarModulo}) : null;
    fill($('cfg-dados'), form, desligar ? h('div', {class: 'acoes'}, desligar) : null);
  }

  async function desligarModulo() {
    const c = await confirmar({
      titulo: 'Desligar o módulo Hotel?',
      texto: 'As reservas e os dados continuam guardados. Menu, agentes e automações voltam a funcionar como antes, sem o Hotel.',
      rotulo: 'Desligar', perigo: true,
    });
    if (!c.ok) return;
    try {
      await api('config', null, Object.assign({}, S.config, {ativo: false}));
      aviso('Módulo Hotel desligado.');
      await iniciar();
    } catch (e) { aviso(e.message, true); }
  }

  function renderCfgTipos(editando) {
    const box = $('cfg-tipos');
    const tipos = (S.cad && S.cad.tipos) || [];
    const botaoNovo = h('button', {type: 'button', class: 'primary', texto: 'Novo tipo de quarto', onclick: () => renderCfgTipos('novo')});
    const itens = tipos.length
      ? h('ul', {class: 'lista'}, tipos.map(t => h('li', {class: 'item'},
        h('span', {class: 'item-topo'}, h('strong', {texto: t.nome}), h('span', {class: 'chip', texto: t.ativo === false ? 'Inativo' : 'Ativo'})),
        h('small', {texto: `${reais(t.diaria_cent)} por noite · capacidade ${t.capacidade}`}),
        h('div', {class: 'acoes'}, h('button', {type: 'button', texto: 'Editar', onclick: () => renderCfgTipos(t.id)})))))
      : h('p', {class: 'sub', texto: 'Nenhum tipo de quarto ainda. Crie um para cadastrar quartos e tarifas.'});
    let formulario = null;
    let fotos = null;
    if (editando) {
      const t = editando === 'novo' ? {} : tipos.find(x => x.id === editando) || {};
      const com = lista(t.comodidades).join(', ');
      formulario = montarForm({
        id: 'form-tipo', botao: editando === 'novo' ? 'Criar tipo' : 'Salvar tipo',
        cancelar: {rotulo: 'Fechar', fn: () => renderCfgTipos()},
        campos: [
          {k: 'nome', rotulo: 'Nome', tipo: 'texto', valor: t.nome || '', obrig: true, maxlength: 60},
          {k: 'diaria', rotulo: 'Diária (R$)', tipo: 'reais', valor: t.diaria_cent != null ? reaisCampo(t.diaria_cent) : '', obrig: true},
          {k: 'ocupacao_base', rotulo: 'Pessoas incluídas na diária', tipo: 'numero', valor: t.ocupacao_base ?? 2, min: 1, max: 20, obrig: true},
          {k: 'capacidade', rotulo: 'Capacidade máxima', tipo: 'numero', valor: t.capacidade ?? 2, min: 1, max: 20, obrig: true},
          {k: 'aceita_pet', rotulo: 'Aceita pet', tipo: 'sim', valor: sim(t.aceita_pet)},
          {k: 'pet_cent', rotulo: 'Taxa de pet por noite (R$)', tipo: 'reais', valor: t.pet_cent ? reaisCampo(t.pet_cent) : '', ajuda: 'Só vale se aceitar pet.'},
          {k: 'descricao', rotulo: 'Descrição', tipo: 'area', valor: t.descricao || '', maxlength: 500, avancado: true, largo: true},
          {k: 'adulto_extra_cent', rotulo: 'Adulto extra por noite (R$)', tipo: 'reais', valor: t.adulto_extra_cent ? reaisCampo(t.adulto_extra_cent) : '', avancado: true},
          {k: 'crianca_cent', rotulo: 'Criança paga por noite (R$)', tipo: 'reais', valor: t.crianca_cent ? reaisCampo(t.crianca_cent) : '', avancado: true},
          {k: 'comodidades', rotulo: 'Comodidades', tipo: 'texto', valor: com, avancado: true, maxlength: 300, largo: true, ajuda: 'Separe por vírgula. Ex.: ar-condicionado, frigobar'},
          {k: 'ativo', rotulo: 'Tipo ativo (aparece nas cotações)', tipo: 'sim', valor: t.ativo !== false, avancado: true},
        ],
        onEnviar: async (v, botao) => {
          const dados = {nome: v.nome, diaria_cent: v.diaria, ocupacao_base: v.ocupacao_base, capacidade: v.capacidade,
            aceita_pet: v.aceita_pet, pet_cent: v.pet_cent, descricao: v.descricao, adulto_extra_cent: v.adulto_extra_cent,
            crianca_cent: v.crianca_cent, ativo: v.ativo,
            comodidades: v.comodidades ? v.comodidades.split(',').map(s => s.trim()).filter(Boolean) : []};
          if (t.id) dados.id = t.id;
          await ocupar(botao, 'Salvando…', () => api('tipo_salvar', null, dados));
          aviso('Tipo de quarto salvo.');
          await cadastro(true);
          renderCfgTipos();
          renderCfgQuartos();
          renderCfgTarifas();
        },
      });
      if (t.id) fotos = fotosBloco(t, tipos);
    }
    fill(box, botaoNovo, itens, formulario ? h('div', {class: 'bloco'}, h('h4', {texto: editando === 'novo' ? 'Novo tipo' : 'Editar tipo'}), formulario, fotos) : null);
  }

  function fotosDoTipo(id) {
    return ((S.cad && S.cad.fotos) || []).filter(f => f.tipo_id === id).sort((a, b) => (a.ordem || 0) - (b.ordem || 0));
  }

  function fotosBloco(t) {
    const lista_ = fotosDoTipo(t.id);
    const itens = lista_.length
      ? h('ul', {class: 'lista'}, lista_.map(f => h('li', {class: 'item-linha'},
        h('img', {src: `/api/hotel/foto?id=${encodeURIComponent(f.id)}&account_id=${encodeURIComponent(CONTA)}`, alt: f.legenda || `Foto do tipo ${t.nome}`, width: 96, height: 72,
          style: 'object-fit:cover;border-radius:8px;border:1px solid var(--line)'}),
        h('span', {texto: f.legenda || 'Sem legenda'}),
        h('button', {type: 'button', class: 'perigo', texto: 'Remover foto', onclick: () => apagarFoto(f, t)}))))
      : h('p', {class: 'sub', texto: 'Nenhuma foto. Até 12 fotos de até 1 MB cada.'});
    const arquivo = h('input', {type: 'file', accept: 'image/jpeg,image/png,image/webp', id: uid('foto-')});
    const legenda = h('input', {type: 'text', maxlength: 120, placeholder: 'Legenda, ex.: vista do quarto', id: uid('legenda-')});
    const erro = h('p', {class: 'form-erro', role: 'alert'});
    const enviar = h('button', {type: 'button', class: 'primary', texto: 'Enviar foto', onclick: () => enviarFoto(t, arquivo, legenda, enviar, erro)});
    return h('div', {class: 'bloco'}, h('h4', {texto: 'Fotos do tipo'}), itens,
      h('div', {class: 'campos'},
        h('div', {class: 'campo'}, h('label', {for: arquivo.id, texto: 'Imagem (JPG, PNG ou WebP)'}), arquivo),
        h('div', {class: 'campo'}, h('label', {for: legenda.id, texto: 'Legenda'}), legenda)),
      erro, h('div', {class: 'acoes'}, enviar));
  }

  function lerArquivo(arq) {
    return new Promise((resolver, rejeitar) => {
      const leitor = new FileReader();
      leitor.onload = () => resolver(leitor.result);
      leitor.onerror = () => rejeitar(new Erro('Não consegui ler a imagem. Escolha outro arquivo.'));
      leitor.readAsDataURL(arq);
    });
  }

  async function enviarFoto(t, arquivo, legenda, botao, erro) {
    erro.textContent = '';
    const arq = arquivo.files && arquivo.files[0];
    if (!arq) { erroCampo(arquivo, 'Escolha uma imagem.'); return; }
    limparErroCampo(arquivo);
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(arq.type)) { erroCampo(arquivo, 'Use uma imagem JPG, PNG ou WebP.'); return; }
    if (arq.size > 1024 * 1024) { erroCampo(arquivo, 'A imagem passa de 1 MB. Reduza antes de enviar.'); return; }
    const qtd = fotosDoTipo(t.id).length;
    if (qtd >= 12) { erro.textContent = 'Este tipo já tem 12 fotos. Remova uma para enviar outra.'; return; }
    try {
      const arquivoDados = await lerArquivo(arq);
      await ocupar(botao, 'Enviando…', () => api('foto_salvar', null, {tipo_id: t.id, legenda: legenda.value.trim(), ordem: qtd + 1, arquivo: arquivoDados}));
      aviso('Foto enviada.');
      await cadastro(true);
      renderCfgTipos(t.id);
    } catch (e) { erro.textContent = e.message; }
  }

  async function apagarFoto(f, t) {
    const c = await confirmar({titulo: 'Remover esta foto?', texto: f.legenda || 'Sem legenda', rotulo: 'Remover foto', perigo: true});
    if (!c.ok) return;
    try {
      await api('foto_apagar', null, {id: f.id});
      aviso('Foto removida.');
      await cadastro(true);
      renderCfgTipos(t.id);
    } catch (e) { aviso(e.message, true); }
  }

  function renderCfgQuartos(editando) {
    const box = $('cfg-quartos');
    const quartos = (S.cad && S.cad.quartos) || [];
    const tipos = (S.cad && S.cad.tipos) || [];
    const lista_ = quartos.length
      ? h('ul', {class: 'lista'}, quartos.map(q => h('li', {class: 'item'},
        h('span', {class: 'item-topo'}, h('strong', {texto: `Quarto ${q.nome}`}), h('span', {class: 'chip', texto: LIMPEZA[q.limpeza] || ''})),
        h('small', {texto: `${tipoNome(q.tipo_id) || 'Sem tipo'}${q.ativo === false ? ' · inativo' : ''}`}),
        h('div', {class: 'acoes'}, h('button', {type: 'button', texto: 'Editar', onclick: () => renderCfgQuartos(q.id)})))))
      : h('p', {class: 'sub', texto: 'Nenhum quarto ainda.'});
    let formulario = null;
    if (editando !== undefined) {
      const q = editando === 'novo' ? {} : quartos.find(x => x.id === editando) || {};
      if (!tipos.length) {
        fill(box, h('p', {class: 'aviso', texto: 'Crie um tipo de quarto antes de cadastrar quartos.'}));
        return;
      }
      formulario = montarForm({
        id: 'form-quarto', botao: editando === 'novo' ? 'Criar quarto' : 'Salvar quarto',
        cancelar: {rotulo: 'Fechar', fn: () => renderCfgQuartos()},
        campos: [
          {k: 'nome', rotulo: 'Nome ou número', tipo: 'texto', valor: q.nome || '', obrig: true, maxlength: 30, ajuda: 'Ex.: 101 ou Suíte 2'},
          {k: 'tipo', rotulo: 'Tipo', tipo: 'select', opcoes: tipos.map(t => [t.id, t.nome]), valor: q.tipo_id || tipos[0].id, obrig: true},
          {k: 'limpeza', rotulo: 'Limpeza', tipo: 'select', opcoes: Object.entries(LIMPEZA), valor: q.limpeza || 'limpo'},
          {k: 'ativo', rotulo: 'Quarto ativo (aparece no mapa e nas vagas)', tipo: 'sim', valor: q.ativo !== false},
        ],
        onEnviar: async (v, botao) => {
          const dados = {nome: v.nome, tipo_id: v.tipo, limpeza: v.limpeza, ativo: v.ativo};
          if (q.id) dados.id = q.id;
          await ocupar(botao, 'Salvando…', () => api('quarto_salvar', null, dados));
          aviso('Quarto salvo.');
          await cadastro(true);
          renderCfgQuartos();
        },
      });
    }
    fill(box, h('button', {type: 'button', class: 'primary', texto: 'Novo quarto', onclick: () => renderCfgQuartos('novo')}), lista_,
      formulario ? h('div', {class: 'bloco'}, h('h4', {texto: editando === 'novo' ? 'Novo quarto' : 'Editar quarto'}), formulario) : null);
  }

  function renderCfgTarifas(editando) {
    const box = $('cfg-tarifas');
    const tarifas = (S.cad && S.cad.tarifas) || [];
    const tipos = (S.cad && S.cad.tipos) || [];
    const lista_ = tarifas.length
      ? h('ul', {class: 'lista'}, tarifas.map(t => h('li', {class: 'item'},
        h('span', {class: 'item-topo'}, h('strong', {texto: t.nome}), h('span', {class: 'chip', texto: t.ativo === false ? 'Inativa' : 'Ativa'})),
        h('small', {texto: `${t.tipo_id ? tipoNome(t.tipo_id) : 'Todos os tipos'} · ${dataCurta(t.inicio)} a ${dataCurta(t.fim)} · ${lista(t.dias).map(i => DIAS[i]).join(', ')}`}),
        h('small', {texto: `${reais(t.diaria_cent)} por noite · mínimo ${t.min_noites || 1} noite(s) · prioridade ${t.prioridade || 0}`}),
        h('div', {class: 'acoes'}, h('button', {type: 'button', texto: 'Editar', onclick: () => renderCfgTarifas(t.id)})))))
      : h('p', {class: 'sub', texto: 'Nenhuma tarifa por período. Sem tarifa, vale a diária do tipo.'});
    let formulario = null;
    if (editando !== undefined) {
      const t = editando === 'novo' ? {} : tarifas.find(x => x.id === editando) || {};
      const hoje = hojeIso();
      formulario = montarForm({
        id: 'form-tarifa', botao: editando === 'novo' ? 'Criar tarifa' : 'Salvar tarifa',
        cancelar: {rotulo: 'Fechar', fn: () => renderCfgTarifas()},
        campos: [
          {k: 'nome', rotulo: 'Nome', tipo: 'texto', valor: t.nome || '', obrig: true, maxlength: 60, ajuda: 'Ex.: Alta temporada'},
          {k: 'tipo', rotulo: 'Tipo de quarto', tipo: 'select', opcoes: [['', 'Todos os tipos']].concat(tipos.map(x => [x.id, x.nome])), valor: t.tipo_id || ''},
          {k: 'inicio', rotulo: 'Começa em', tipo: 'data', valor: t.inicio || hoje, obrig: true},
          {k: 'fim', rotulo: 'Termina em (inclusive)', tipo: 'data', valor: t.fim || addDias(hoje, 30), obrig: true},
          {k: 'dias', rotulo: 'Dias da semana', tipo: 'dias', valor: lista(t.dias), obrig: true, msgObrig: 'Marque pelo menos um dia.', largo: true},
          {k: 'diaria', rotulo: 'Diária (R$)', tipo: 'reais', valor: t.diaria_cent != null ? reaisCampo(t.diaria_cent) : '', obrig: true},
          {k: 'min_noites', rotulo: 'Mínimo de noites', tipo: 'numero', valor: t.min_noites ?? 1, min: 1, max: 60, obrig: true, avancado: true},
          {k: 'prioridade', rotulo: 'Prioridade', tipo: 'numero', valor: t.prioridade ?? 0, min: 0, max: 100, avancado: true,
            ajuda: 'Se duas tarifas valerem na mesma noite, ganha a de maior número.'},
          {k: 'ativo', rotulo: 'Tarifa ativa', tipo: 'sim', valor: t.ativo !== false, avancado: true},
        ],
        onEnviar: async (v, botao, form) => {
          if (!(v.fim >= v.inicio)) { erroCampo(form.ctl('fim'), 'O fim precisa ser igual ou depois do começo.'); return; }
          const dados = {nome: v.nome, tipo_id: v.tipo || null, inicio: v.inicio, fim: v.fim, dias: v.dias,
            diaria_cent: v.diaria, min_noites: v.min_noites, prioridade: v.prioridade, ativo: v.ativo};
          if (t.id) dados.id = t.id;
          await ocupar(botao, 'Salvando…', () => api('tarifa_salvar', null, dados));
          aviso('Tarifa salva.');
          await cadastro(true);
          renderCfgTarifas();
        },
      });
    }
    fill(box, h('button', {type: 'button', class: 'primary', texto: 'Nova tarifa', onclick: () => renderCfgTarifas('novo')}), lista_,
      formulario ? h('div', {class: 'bloco'}, h('h4', {texto: editando === 'novo' ? 'Nova tarifa' : 'Editar tarifa'}), formulario) : null);
  }

  function renderCfgCanais() {
    const box = $('cfg-canais');
    const canais = S.canais || [];
    const quartos = (S.cad && S.cad.quartos) || [];
    const lista_ = canais.length
      ? h('ul', {class: 'lista'}, canais.map(c => h('li', {class: 'item'},
        h('span', {class: 'item-topo'}, h('strong', {texto: c.nome}), h('span', {class: 'chip', texto: c.ativo === false ? 'Inativo' : 'Ativo'})),
        h('small', {texto: `Quarto ${quartoNome(c.quarto_id) || '-'}${c.url_mascarada ? ' · ' + c.url_mascarada : ''}`}),
        c.ultimo_erro ? h('small', {class: 'erro', texto: 'Última sincronização falhou: ' + c.ultimo_erro}) : null,
        c.ultima_ok ? h('small', {texto: 'Última sincronização: ' + quando(c.ultima_ok)}) : null,
        c.conflitos ? h('small', {class: 'erro', texto: `${c.conflitos} conflito(s) com reserva existente. A reserva continua; confira no mapa.`}) : null,
        h('div', {class: 'acoes'},
          c.ativo !== false ? h('button', {type: 'button', 'aria-label': `Ver link do canal ${c.nome}`, texto: 'Ver link',
            onclick: e => verLinkCanal(c, e.currentTarget)}) : null,
          h('button', {type: 'button', texto: 'Sincronizar agora', onclick: e => sincronizarCanal(c, e.currentTarget)}),
          h('button', {type: 'button', class: 'perigo', texto: 'Apagar canal', onclick: () => apagarCanal(c)})))))
      : h('p', {class: 'sub', texto: 'Nenhum canal iCal ligado. Cadastre o endereço do Booking ou do Airbnb por quarto.'});
    const form = quartos.length ? montarForm({
      id: 'form-canal', botao: 'Adicionar canal',
      campos: [
        {k: 'quarto', rotulo: 'Quarto', tipo: 'select', opcoes: quartos.map(q => [q.id, `Quarto ${q.nome}`]), valor: quartos[0].id, obrig: true},
        {k: 'nome', rotulo: 'Nome do canal', tipo: 'texto', valor: '', obrig: true, maxlength: 60, ajuda: 'Ex.: Booking'},
        {k: 'url', rotulo: 'Endereço iCal (https)', tipo: 'https', valor: '', obrig: true, maxlength: 500,
          ajuda: 'Só endereços https públicos. Para trocar o endereço, apague o canal e crie de novo.'},
        {k: 'ativo', rotulo: 'Canal ativo', tipo: 'sim', valor: true},
      ],
      onEnviar: async (v, botao) => {
        const r = await ocupar(botao, 'Salvando…', () => api('canal_salvar', null, {quarto_id: v.quarto, nome: v.nome, url: v.url, ativo: v.ativo}));
        // Canal inativo não mostra link no cadastro; canal ativo mostra o mesmo bloco de "Ver link".
        S.linkCanal = v.ativo && r.ical_url ? {id: r.id, nome: v.nome, url: r.ical_url} : null;
        aviso('Canal iCal salvo. Sincronize para trazer as datas.');
        const d = await api('canais');
        S.canais = d.canais || [];
        renderCfgCanais();
      },
    }) : h('p', {class: 'sub', texto: 'Cadastre um quarto antes de ligar um canal.'});
    // O bloco só aparece se o canal dele ainda existe na lista.
    const aberto = S.linkCanal && canais.some(c => c.id === S.linkCanal.id) ? S.linkCanal : null;
    fill(box, aberto ? blocoLinkCanal(aberto) : null, lista_, h('div', {class: 'bloco'}, h('h4', {texto: 'Novo canal'}), form));
  }

  // "Ver link": pede o endereço ao servidor só quando o gerente quer. Resposta atrasada é descartada
  // se a aba mudou, a conta mudou, o canal foi apagado ou outro "Ver link" foi pedido depois.
  async function verLinkCanal(c, botao) {
    const seq = ++S.linkSeq;
    const conta = CONTA;
    try {
      const r = await ocupar(botao, 'Buscando…', () => api('canal_link', null, {id: c.id}));
      if (seq !== S.linkSeq || S.aba !== 'config' || contaAtiva() !== conta) return;
      S.linkCanal = {id: c.id, nome: c.nome, url: r.ical_url || ''};
      renderCfgCanais();
    } catch (e) {
      if (seq === S.linkSeq && S.aba === 'config') aviso(e.message, true);
    }
  }

  // Some com o link do estado e do DOM: ao sair da Configuração, trocar de conta ou apagar o canal.
  // Incrementa a sequência para que uma resposta atrasada não volte a mostrar o link.
  function limparLinkCanal() {
    S.linkCanal = null;
    S.linkSeq++;
    const bloco = $('bloco-link-canal');
    if (bloco) bloco.remove();
  }

  // Link de exportação (iCal). A lista de canais nunca mostra o token completo.
  function blocoLinkCanal(l) {
    const endereco = l.url ? new URL(l.url, location.origin).href : '';
    const campo = h('input', {type: 'text', readonly: true, id: 'link-canal', 'aria-label': `Link de exportação do canal ${l.nome}`});
    campo.value = endereco;
    const msg = h('p', {class: 'sub', role: 'status'});
    const copiar = h('button', {type: 'button', class: 'primary', texto: 'Copiar link', disabled: !endereco,
      onclick: async () => {
        campo.select();
        try { await navigator.clipboard.writeText(endereco); msg.textContent = 'Link copiado.'; }
        catch {
          const ok = document.execCommand('copy');
          msg.textContent = ok ? 'Link copiado.' : 'Não consegui copiar. Selecione o endereço e copie manualmente.';
        }
      }});
    return h('div', {class: 'bloco', id: 'bloco-link-canal'},
      h('h4', {texto: `Link de exportação: ${l.nome}`}),
      h('p', {class: 'erro', texto: 'Privacidade: este link mostra as datas deste quarto para quem o tiver. Envie só ao canal e não o publique.'}),
      h('p', {class: 'sub', texto: 'A lista de canais não mostra o link completo, e outros perfis não veem este bloco.'}),
      endereco
        ? [campo, h('div', {class: 'acoes'}, copiar), msg]
        : h('p', {class: 'erro', texto: 'O servidor não devolveu o endereço. Cadastre o canal de novo.'}),
      h('p', {class: 'sub', texto: 'Dependência: o canal só lê este link se o painel estiver acessível pela internet neste mesmo endereço. O sistema ainda não tem um endereço público próprio.'}));
  }

  async function sincronizarCanal(c, botao) {
    try {
      await ocupar(botao, 'Sincronizando…', () => api('canal_sincronizar', null, {id: c.id}));
      aviso(`Canal ${c.nome} sincronizado. As datas aparecem no mapa.`);
      const d = await api('canais');
      S.canais = d.canais || [];
      renderCfgCanais();
      await depois();
    } catch (e) { aviso(e.message, true); }
  }

  async function apagarCanal(c) {
    const r = await confirmar({titulo: 'Apagar este canal?', texto: `Canal ${c.nome}. As datas que ele trouxe saem do mapa.`, rotulo: 'Apagar canal', perigo: true});
    if (!r.ok) return;
    limparLinkCanal();
    try {
      await api('canal_apagar', null, {id: c.id});
      aviso('Canal apagado.');
      const d = await api('canais');
      S.canais = d.canais || [];
      renderCfgCanais();
      await depois();
    } catch (e) { aviso(e.message, true); }
  }

  // ---------- Atualização depois de cada ação ----------
  async function depois() {
    try { await atualizarEstado(); } catch { /* o resumo fica como estava */ }
    if (S.aba === 'mapa') await carregarMapa();
    if (S.aba === 'pedidos') await carregarPedidos();
    if (S.aba === 'limpeza') await carregarLimpeza();
    if (S.ficha && $('dlg-ficha').open) {
      try { await recarregarFicha(); } catch (e) { $('ficha-aviso').textContent = e.message; }
    }
  }

  // ---------- Eventos ----------
  $('btn-nova').addEventListener('click', abrirNova);
  $('btn-recarregar').addEventListener('click', iniciar);
  $('btn-ligar').addEventListener('click', e => ligar(e.currentTarget));
  $('mapa-antes').addEventListener('click', () => { S.inicio = addDias(S.inicio, -S.dias); carregarMapa(); });
  $('mapa-depois').addEventListener('click', () => { S.inicio = addDias(S.inicio, S.dias); carregarMapa(); });
  $('mapa-hoje').addEventListener('click', () => { S.inicio = hojeIso(); carregarMapa(); });
  $('mapa-dias').addEventListener('change', e => { S.dias = Number(e.currentTarget.value) || 7; carregarMapa(); });
  $('mapa-inicio').addEventListener('change', e => {
    if (dataValida(e.currentTarget.value)) { S.inicio = e.currentTarget.value; carregarMapa(); }
  });
  $('mapa-bloquear').addEventListener('click', abrirBloqueio);
  $('filtro-reservas').addEventListener('submit', ev => { ev.preventDefault(); buscarReservas(true); });
  $('filtro-status').addEventListener('change', () => buscarReservas(true));
  $('mais-reservas').addEventListener('click', () => { S.reservas.pagina += 1; buscarReservas(false); });
  $('filtro-pedido').addEventListener('change', carregarPedidos);
  $('novo-pedido').addEventListener('click', abrirNovoPedido);
  $('dlg-ficha').addEventListener('close', () => { S.ficha = null; });
  setInterval(() => {
    document.querySelectorAll('[data-expira]').forEach(el => {
      el.textContent = prazoTexto(el.getAttribute('data-expira'));
    });
  }, 30000);

  // Opções secundárias: fechadas no celular, abertas na tela grande.
  const telaGrande = window.matchMedia('(min-width:761px)');
  const ajustarRecolhiveis = () => document.querySelectorAll('details.recolhivel').forEach(d => { d.open = telaGrande.matches; });
  telaGrande.addEventListener('change', ajustarRecolhiveis);
  ajustarRecolhiveis();

  iniciar();
})();
</script>
</body>
</html>
