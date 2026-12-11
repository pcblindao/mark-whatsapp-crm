<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prospecção</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.css" integrity="sha256-qx5w1Z7EBGW65+cDDaLzzPKBM/1QLmK9WY7vut/XpzI=" crossorigin="anonymous">
<script defer src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.js" integrity="sha256-RamwepGJzlYFTGIKlHzPQeKR5YyV6bYVM7dAqqZe5cs=" crossorigin="anonymous"></script>
<style>
:root{color-scheme:light;--bg:#f0eeea;--surface:#fff;--muted:#eef3f0;--text:#182822;--sub:#496158;--line:#c8d4cd;--accent:#007861;--accent-text:#fff;--focus:#007861;--error:#952e24;--radius:12px;--gap:14px;--control:42px;font-family:system-ui,sans-serif}
:root[data-tema=escuro]{color-scheme:dark;--bg:#111b20;--surface:#1d292e;--muted:#26373b;--text:#ebf4ee;--sub:#bfcec6;--line:#43565a;--accent:#9af0cf;--accent-text:#102a22;--focus:#9af0cf;--error:#ffb1a8}
@media(prefers-color-scheme:dark){:root:not([data-tema=claro]){color-scheme:dark;--bg:#111b20;--surface:#1d292e;--muted:#26373b;--text:#ebf4ee;--sub:#bfcec6;--line:#43565a;--accent:#9af0cf;--accent-text:#102a22;--focus:#9af0cf;--error:#ffb1a8}}
*{box-sizing:border-box} [hidden]{display:none!important} body{margin:0;background:var(--bg);color:var(--text)}
main{width:min(100%,1420px);margin:auto;padding:clamp(14px,2.5vw,30px)} h1,h2,h3,p{margin:0} h1{font-size:clamp(25px,3vw,34px);letter-spacing:-.035em} h2{font-size:17px} h3{font-size:15px}
small,.muted{color:var(--sub)} small{font-size:13px} a{color:var(--focus)} button,input,select,textarea{font:inherit}
button,input,select,textarea{border:1px solid var(--line);border-radius:8px;min-height:var(--control);color:var(--text);background:var(--surface)}
button{padding:7px 13px;font-weight:650;white-space:nowrap;cursor:pointer}
button:hover:not(:disabled){border-color:var(--accent);background:var(--muted)}
button.primary,.pin.active{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
button.primary:hover:not(:disabled){background:var(--accent);filter:brightness(.93)}
button:disabled{opacity:.58;cursor:default} :focus-visible{outline:2px solid var(--focus);outline-offset:2px}
input,select,textarea{width:100%;padding:8px 10px;min-width:0} textarea{min-height:98px;resize:vertical}
input[type=checkbox]{width:18px;min-height:18px;accent-color:var(--accent);margin:0} summary{width:fit-content;cursor:pointer;font-weight:650;color:var(--focus)}
label{font-size:13px;font-weight:650;display:grid;gap:5px;min-width:0} label.check{display:flex;align-items:center;gap:8px} .card{min-width:0;padding:var(--gap);border:1px solid var(--line);border-radius:var(--radius);background:var(--surface)}
.cab,.linha,.paginacao,.acoes{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.cab{justify-content:space-between;margin-bottom:15px;gap:var(--gap)}
.abas{display:flex;gap:4px;padding:3px;background:var(--muted);border:1px solid var(--line);border-radius:10px}
.abas button{border-color:transparent;background:transparent;min-height:36px}.abas button[aria-pressed=true]{background:var(--surface);border-color:var(--line);color:var(--focus)}
.filtros{display:grid;grid-template-columns:2fr 1.5fr minmax(82px,.65fr) auto;gap:10px;align-items:end}
.grade{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:10px}
.filtros-extra,.consulta-ia{margin-top:12px}.filtros-extra .linha{margin:10px 0}.ia-busca{display:grid;grid-template-columns:1fr auto;gap:8px;align-items:end;margin-top:10px}
.chip{font-size:12px;padding:3px 8px;border-radius:99px;background:var(--muted);color:var(--sub)}
.status{margin:10px 0;color:var(--sub);font-size:13px;min-height:19px}.erro{color:var(--error)!important}
.area{display:grid;grid-template-columns:minmax(260px,.9fr) minmax(0,1.55fr);gap:var(--gap);align-items:start}
.resultados{padding:0}.resultados header,.mapa-cab{padding:12px var(--gap);border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:8px}
.lista{display:grid;max-height:530px;overflow:auto;overscroll-behavior:contain}
.resultado{width:100%;min-height:64px;text-align:left;white-space:normal;border:0;border-radius:0;border-bottom:1px solid var(--line);padding:10px var(--gap);display:grid;gap:3px;position:relative}
.resultado[aria-pressed=true]{background:var(--muted);box-shadow:inset 4px 0 var(--accent)}
.resultado span,.resultado strong,dd,p{overflow-wrap:anywhere}.resultado small{font-weight:400}
.paginacao{padding:9px var(--gap);justify-content:space-between}.paginacao button{min-height:34px;font-size:13px}.vazio{padding:17px var(--gap);color:var(--sub);font-size:14px}
.painel{display:grid;gap:var(--gap);min-width:0}.mapa-card{padding:0;overflow:hidden}.mapa-cab{flex-wrap:wrap}
#mapa{height:clamp(245px,34vh,385px);background:var(--muted);z-index:0} #mapa-falha{height:120px;display:grid;place-items:center}.mapa-rodape{padding:7px var(--gap)}
.pin{width:28px;height:28px;min-height:0;padding:0;border:2px solid #fff;border-radius:50%;background:#007861;color:white;box-shadow:0 1px 4px #0007;font-size:12px}
.pin.active{outline:2px solid #182822;background:#182822;color:#fff}
.maplibregl-ctrl-attrib button,.maplibregl-ctrl-group button{padding:0;min-height:0}
.ficha h2{font-size:20px} .ficha header{display:grid;gap:5px} dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:12px 0} dt{font-size:12px;color:var(--sub)} dd{margin:2px 0 0;font-size:14px}
.acoes{margin-top:10px;align-items:end}.acoes button,.acoes select{min-height:var(--control)}.acoes select{width:auto}
.ficha details{margin-top:15px}.ficha details>div,.ficha details>form{display:grid;gap:8px;margin-top:9px}
#ia-resultado{display:grid;gap:8px;margin-top:10px} #detalhe-status{margin:8px 0 0}
@media(max-width:720px){ .area{grid-template-columns:1fr}.lista{max-height:250px}.filtros{grid-template-columns:minmax(0,1fr) minmax(75px,.45fr)}
.filtros label:first-child{grid-column:1/-1}.filtros>button{grid-column:1/-1}.grade{grid-template-columns:repeat(2,minmax(0,1fr))}
.ia-busca{grid-template-columns:1fr}.acoes{display:grid;grid-template-columns:1fr}.acoes select{width:100%} }
@media(max-width:400px){.grade{grid-template-columns:1fr}.mapa-cab button{font-size:12px;padding-inline:8px}}
</style>
</head>
<body>
<main>
<header class="cab"><h1>Prospecção</h1><nav class="abas" aria-label="Prospecção"><button id="buscar-aba" type="button" aria-pressed="true">Buscar</button><button id="salvas-aba" type="button" aria-pressed="false">Empresas salvas</button></nav></header>
<form id="buscar" class="card">
  <div class="filtros">
    <label>Segmento ou CNAE<input name="segmento" placeholder="Ex. Padaria" maxlength="100"></label>
    <label>Cidade<input name="cidade" placeholder="Ex. Campinas" maxlength="100"></label>
    <label>UF<select name="uf" id="uf"><option value="">Todas</option></select></label>
    <button id="buscar-bt" type="submit" class="primary">Buscar empresas</button>
  </div>
  <details class="filtros-extra">
    <summary>Mais filtros <span id="total-filtros" class="chip" hidden></span></summary>
    <div class="grade">
      <label>Porte<select name="porte"><option value="">Todos</option><option value="micro">Microempresa</option><option value="pequena">Pequeno porte</option><option value="demais">Demais</option></select></label>
      <label>Idade mínima (anos)<input name="idade" type="number" min="0" max="200" step="1"></label>
      <label>Raio (km)<input name="raio" type="number" min="1" max="200" step="any" aria-describedby="centro-texto"></label>
    </div>
    <div class="linha"><label class="check"><input name="telefone" type="checkbox">Com telefone</label><label class="check"><input name="email" type="checkbox">Com e-mail</label></div>
    <small id="centro-texto">Para buscar por raio, defina o centro no mapa.</small>
  </details>
  <details id="consulta-ia" class="consulta-ia" hidden>
    <summary>Buscar com IA</summary>
    <div class="ia-busca"><label>Que tipo de empresa você procura?<input id="pergunta" maxlength="400" placeholder="Padarias em Campinas com mais de 5 anos"></label>
    <button id="sugerir" type="button">Preencher filtros</button></div>
  </details>
</form>
<p id="status" class="status" role="status"></p>
<div class="area">
  <section class="card resultados" aria-labelledby="resultado-titulo">
    <header><h2 id="resultado-titulo">Resultados</h2><small id="quantidade"></small></header>
    <div class="lista" id="resultados"></div>
    <div class="paginacao" id="paginacao" hidden>
      <button type="button" id="anterior">Anterior</button><small id="pagina"></small><button type="button" id="proxima">Próxima</button>
    </div>
  </section>
  <div class="painel">
    <section class="card mapa-card" aria-labelledby="mapa-titulo">
      <div class="mapa-cab"><h2 id="mapa-titulo">Mapa</h2><button id="definir-centro" type="button" aria-pressed="false" disabled>Usar centro do mapa</button></div>
      <div id="mapa" aria-label="Localização das empresas encontradas"></div>
      <p class="vazio" id="mapa-falha" hidden>Mapa indisponível. Use a lista para consultar os endereços.</p>
      <small id="mapa-aviso" class="mapa-rodape">Empresas sem coordenadas aparecem na lista.</small>
    </section>
    <section id="ficha" class="card ficha" hidden aria-labelledby="empresa-nome">
      <header><h2 id="empresa-nome" tabindex="-1"></h2><small id="empresa-cnae"></small></header>
      <dl id="empresa-dados"></dl>
      <p id="empresa-bloqueio" class="erro" hidden>Não contatar. Há um bloqueio para este CNPJ ou telefone.</p>
      <div class="acoes" id="acoes">
        <button id="salvar" class="primary" type="button">Salvar empresa</button>
        <label id="situacao-label" hidden>Situação<select id="situacao"><option value="novo">Novo</option><option value="contatado">Contatado</option><option value="respondeu">Respondeu</option><option value="descartado">Descartado</option></select></label>
        <button id="crm" type="button">Criar oportunidade no CRM</button>
        <button id="conversa" type="button">Iniciar conversa</button>
      </div>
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
  const pai = window.parent === window ? null : window.parent;
  const preferencia = new URLSearchParams(location.search).get('preferencias') || '';
  const chave = /^(markcrm\.[a-z0-9-]+\.)?painel\.prospeccao\.filtros$/.test(preferencia) ? preferencia : 'painel.prospeccao.filtros';
  const uf = 'AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split(' ');
  const portes = {micro:'Microempresa', pequena:'Pequeno porte', demais:'Demais'};
  const estados = {novo:'Novo', contatado:'Contatado', respondeu:'Respondeu', descartado:'Descartado'};
  const nomes = ['segmento','cidade','uf','porte','idade','raio','telefone','email'];
  uf.forEach(u => $('uf').add(new Option(u,u)));
  let permissoes = {}, catalogo = false, itens = [], atual = null, selecionados = new Map();
  let modo = 'buscar', pagina = 1, mais = false, aplicada = null, centro = null, mapa, marcadores = [];
  let erroMapa = false;
  let ocupado = false, editando = false, esperando = '';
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
  form.addEventListener('input', atualizarFiltros);
  async function api(url, dados) {
    const headers = {'X-WhatsApp-Account-ID':pai?.__WA_ACCOUNT_ID || '__WA_ACCOUNT_ID__'};
    const op = {headers, cache:'no-store'};
    if (dados) {
      headers['Content-Type'] = 'application/json';
      headers['X-Painel'] = '1';
      Object.assign(op,{method:'POST', body:JSON.stringify(dados)});
    }
    const r = await fetch(url, op);
    const d = await r.json().catch(()=>({}));
    if (!r.ok || d.success === false) throw new Error(d.login ? 'Entre no painel novamente.' : d.erro || 'A página não conseguiu concluir o pedido.');
    return d;
  }
  function botoes() {
    $('buscar-bt').disabled = ocupado || !catalogo;
    $('buscar-aba').disabled = $('salvas-aba').disabled = ocupado;
    $('anterior').disabled = ocupado || pagina <= 1;
    $('proxima').disabled = ocupado || !mais || pagina >= 100;
    $('sugerir').disabled = Boolean(esperando);
  }
  function escreverResultados() {
    const lista = $('resultados');
    lista.replaceChildren();
    $('quantidade').textContent = itens.length ? itens.length + ' nesta página' : '';
    if (!itens.length) {
      const p = document.createElement('p');
      p.className = 'vazio';
      p.textContent = modo === 'salvas' ? 'Você ainda não tem empresas nesta página.' :
        aplicada ? 'Nenhuma empresa encontrada. Confira a região e os filtros.' : 'Informe o segmento e a região para ver as empresas.';
      lista.append(p);
    }
    itens.forEach(item => {
      const b = document.createElement('button'), nome = document.createElement('strong'), linha = document.createElement('small');
      b.type = 'button'; b.className = 'resultado'; b.dataset.cnpj = item.cnpj;
      b.setAttribute('aria-pressed', String(item.cnpj === atual?.cnpj));
      nome.textContent = item.nome;
      linha.textContent = [item.cidade + ' · ' + item.uf, item.segmento, item.bloqueado ? 'Não contatar' : item.salvo ? estados[item.situacao] : ''].filter(Boolean).join(' · ');
      b.append(nome,linha);
      b.onclick = () => selecionar(item, true);
      lista.append(b);
    });
    $('paginacao').hidden = pagina === 1 && !mais;
    $('pagina').textContent = 'Página ' + pagina;
    botoes();
  }
  function selecionar(item, levar) {
    if (editando) return;
    atual = item;
    $('qualificar').open = $('contato').open = false;
    $('ia-resultado').hidden = true;
    $('origem').value = '';
    status('', false, true);
    document.querySelectorAll('.resultado').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.cnpj===item.cnpj)));
    for (const [cnpj,b] of selecionados) b.classList.toggle('active',cnpj===item.cnpj);
    ficha();
    if (mapa && item.lat !== null && !mapa.getBounds().contains([item.lon,item.lat]))
      mapa.panTo([item.lon,item.lat],{duration:0});
    if (levar) {
      $('empresa-nome').focus({preventScroll:true});
      if (matchMedia('(max-width:720px)').matches || $('ficha').getBoundingClientRect().bottom > innerHeight)
        $('ficha').scrollIntoView({block:'nearest',behavior:'instant'});
    }
  }
  function ficha() {
    $('ficha').hidden = !atual;
    if (!atual) return;
    const d = atual;
    $('empresa-nome').textContent = d.nome;
    $('empresa-cnae').textContent = d.segmento + ' · CNAE ' + d.cnae;
    const linhas = [
      ['CNPJ',d.cnpj.replace(/^(..)(...)(...)(....)(..)$/, '$1.$2.$3/$4-$5')],
      ['Porte',portes[d.porte]],
      ['Endereço',[d.endereco,d.cidade,d.uf].filter(Boolean).join(', ')],
      ['Em atividade desde',d.abertura && d.abertura.split('-').reverse().join('/')],
      ['Telefone',d.telefone ? '+' + d.telefone : ''],
      ['E-mail',d.email], ['Site',d.site], ['Fonte cadastral','Receita Federal · ' + d.edicao],
      ['Fonte da coordenada', d.localizacao_fonte]
    ];
    const lista = $('empresa-dados'); lista.replaceChildren();
    for (const [rotulo,valor] of linhas) {
      if (rotulo === 'Fonte da coordenada' && !valor) continue;
      const box = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = rotulo; dd.textContent = valor || 'Não informado'; box.append(dt,dd); lista.append(box);
    }
    $('empresa-bloqueio').hidden = !d.bloqueado;
    $('salvar').hidden = d.salvo || !permissoes.salvar;
    $('situacao-label').hidden = !d.salvo;
    $('situacao').disabled = !permissoes.salvar || editando;
    if (!editando) $('situacao').value = d.situacao;
    $('crm').hidden = !pai || !permissoes.crm;
    $('conversa').hidden = !pai || !permissoes.conversar;
    $('conversa').disabled = editando || !d.permissao || d.bloqueado;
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
  function desenharMapa(ajustar) {
    if (!mapa) return;
    for (const marca of marcadores) marca.remove();
    marcadores = [];
    selecionados = new Map();
    const locais = itens.filter(x=>x.lat !== null && x.lon !== null);
    for (const [i,item] of locais.entries()) {
      const bt = document.createElement('button');
      bt.type = 'button'; bt.className = 'pin'; bt.textContent = i+1; bt.setAttribute('aria-label',item.nome);
      bt.classList.toggle('active',atual?.cnpj===item.cnpj);
      bt.onclick = () => selecionar(item,true);
      marcadores.push(new maplibregl.Marker({element:bt}).setLngLat([item.lon,item.lat]).addTo(mapa));
      selecionados.set(item.cnpj,bt);
    }
    if (ajustar && locais.length) {
      const limites = new maplibregl.LngLatBounds();
      locais.forEach(x=>limites.extend([x.lon,x.lat]));
      mapa.fitBounds(limites,{padding:35,maxZoom:15,duration:0});
    }
    $('mapa-aviso').textContent = (erroMapa ? 'Mapa base temporariamente indisponível. ' : '') +
      (itens.length ? locais.length + ' de ' + itens.length + ' empresas desta página no mapa.' : 'Empresas sem coordenadas aparecem na lista.');
  }
  function marcarCentro() {
    if (!mapa || !centro) return;
    const fonte = mapa.getSource('raio-prospeccao');
    if (!fonte) return;
    const [lat,lon] = centro;
    const raio = Number(campos.raio.value);
    const dados = [{type:'Feature',geometry:{type:'Point',coordinates:[lon,lat]}}];
    if (raio >= 1 && raio <= 200) {
      const borda = [];
      const p = lat * Math.PI / 180, r = raio / 6371;
      for (let i = 0; i <= 48; i++) {
        const a = i % 48 * 2 * Math.PI / 48;
        const y = Math.asin(Math.sin(p)*Math.cos(r) + Math.cos(p)*Math.sin(r)*Math.cos(a));
        const x = Math.atan2(Math.sin(a)*Math.sin(r)*Math.cos(p), Math.cos(r)-Math.sin(p)*Math.sin(y));
        borda.push([lon+x*180/Math.PI,y*180/Math.PI]);
      }
      dados.push({type:'Feature',geometry:{type:'Polygon',coordinates:[borda]}});
    }
    fonte.setData({type:'FeatureCollection',features:dados});
  }
  function iniciarMapa() {
    try {
      if (!window.maplibregl) throw new Error();
      mapa = new maplibregl.Map({container:'mapa',style:'https://tiles.openfreemap.org/styles/positron',
        center:centro ? [centro[1],centro[0]] : [-52.4,-14.3],zoom:centro ? 10 : 3,
        maxZoom:19, dragRotate:false, pitchWithRotate:false, locale:{'AttributionControl.ToggleAttribution':'Créditos do mapa',
          'NavigationControl.ZoomIn':'Aproximar','NavigationControl.ZoomOut':'Afastar','Map.Title':'Mapa das empresas'}});
    } catch {
      $('mapa').hidden = true; $('mapa-falha').hidden = false; return;
    }
    mapa.addControl(new maplibregl.NavigationControl({showCompass:false}),'top-left');
    mapa.scrollZoom.disable();
    mapa.on('error', () => {
      if (erroMapa) return;
      erroMapa = true;
      $('mapa-aviso').textContent = 'Mapa base temporariamente indisponível. A lista continua disponível.';
    });
    mapa.on('style.load', () => {
      erroMapa = false;
      mapa.addSource('raio-prospeccao',{type:'geojson', data:{type:'FeatureCollection',features:[]}});
      mapa.addLayer({id:'raio-area', type:'fill',source:'raio-prospeccao',filter:['==','$type','Polygon'],
        paint:{'fill-color':'#2055a1','fill-opacity':.12,'fill-outline-color':'#2055a1'}});
      mapa.addLayer({id:'raio-centro',type:'circle',source:'raio-prospeccao',filter:['==','$type','Point'],
        paint:{'circle-color':'#2055a1','circle-radius':6,'circle-stroke-width':2,'circle-stroke-color':'#fff'}});
      marcarCentro();
    });
    $('definir-centro').disabled = false;
    $('definir-centro').onclick = () => {
      const p = mapa.getCenter().wrap();
      centro = [p.lat,p.lng];
      marcarCentro(); atualizarFiltros();
      form.querySelector('details').open = true; campos.raio.focus();
    };
    campos.raio.addEventListener('input', marcarCentro);
    marcarCentro(); desenharMapa(true);
  }
  window.addEventListener('DOMContentLoaded',iniciarMapa);
  async function carregar(destino, numero, pesquisa) {
    if (ocupado || editando) return;
    ocupado = true; botoes();
    status(destino === 'salvas' ? 'Carregando empresas salvas…' : 'Buscando empresas…');
    try {
      const r = destino === 'salvas' ? await api(rota+'?pagina='+numero) : await api(rota+'/buscar',{...pesquisa,pagina:numero});
      modo = destino; pagina = numero; mais = r.mais; aplicada = pesquisa;
      $('buscar-aba').setAttribute('aria-pressed',String(modo==='buscar'));
      $('salvas-aba').setAttribute('aria-pressed',String(modo==='salvas'));
      $('resultado-titulo').textContent = modo === 'salvas' ? 'Empresas salvas' : 'Resultados';
      form.hidden = modo === 'salvas';
      itens = r.empresas; atual = null; ficha(); escreverResultados(); desenharMapa(true);
      status(itens.length ? (modo === 'salvas' ? 'Lista compartilhada nesta conta.' : 'Mostrando empresas da Receita Federal.') : '');
    } catch(e) { status(e.message,true); }
    finally { ocupado = false; botoes(); }
  }
  $('buscar-aba').onclick = () => {
    if (modo === 'buscar' || editando) return;
    modo = 'buscar'; pagina = 1; mais = false; aplicada = null; itens = []; atual = null;
    form.hidden = false;
    $('buscar-aba').setAttribute('aria-pressed','true'); $('salvas-aba').setAttribute('aria-pressed','false');
    $('resultado-titulo').textContent = 'Resultados';
    ficha(); escreverResultados(); desenharMapa(false); status(catalogo ? '' : 'A conta ainda precisa de um recorte do CNPJ.');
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
      form.querySelector('details').open = Boolean(porte || idade !== undefined || telefone || email);
      status('Confira os filtros sugeridos e clique em Buscar empresas.');
    } catch(e) { status(e.message,true); }
    finally { esperando = ''; botoes(); }
  };
  async function acao(nome, dados={}) {
    if (!atual || editando) return;
    editando = true; ficha(); status('Processando…',false,true);
    try {
      const r = await api(rota,{acao:nome,cnpj:atual.cnpj,...dados});
      if (r.empresa) {
        itens = itens.map(x=>{
          if(x.cnpj === r.empresa.cnpj) return r.empresa;
          if(x.telefone && x.telefone === r.empresa.telefone)
            return {...x,bloqueado:x.bloqueio_proprio || r.empresa.telefone_bloqueado};
          return x;
        });
        atual = r.empresa; escreverResultados();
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
    finally { editando = false; ficha(); }
  }
  window.addEventListener('message',e=>{
    if (e.source === pai && e.origin === location.origin && e.data?.tipo === 'mark-prospeccao-retorno')
      status(e.data.texto,Boolean(e.data.erro),true);
  });
  if (pai) {
    const tema = () => document.documentElement.dataset.tema = pai.document.documentElement.dataset.tema || 'auto';
    tema();
    new MutationObserver(tema).observe(pai.document.documentElement,{attributes:true,attributeFilter:['data-tema']});
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') pai.postMessage({tipo:'mark-prospeccao-fechar'},location.origin);
    });
  }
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
  escreverResultados();
  api(rota).then(r=>{
    permissoes = r.permissoes; catalogo = r.catalogo; botoes(); $('consulta-ia').hidden = !permissoes.ia;
    if (!catalogo) status('A conta ainda precisa de um recorte do CNPJ. Você pode abrir as empresas já salvas.');
  }).catch(e=>status(e.message,true));
})();
</script>
</body>
</html>
