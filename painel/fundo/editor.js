// [figurinhas-editor] Editor completo de figurinha do painel: enquadrar (zoom, giro, espelho), tirar fundo (IA no
// navegador + borracha/restaurar à mão), ajustes de cor e filtros prontos, texto (8 fontes, cor, contorno, caixa,
// sombra), emoji, desenho à mão, formato (círculo, coração, estrela, balão...), contorno e sombra da figurinha,
// trecho do vídeo, desfazer/refazer e prévia no fundo claro/escuro do WhatsApp.
// Imagem parada: tudo é montado aqui e vai pronto (PNG 512x512) para /api/figurinhas/criar.
// Vídeo, GIF e WebP animado: vai o arquivo original + as camadas paradas (formato, contorno, texto/emoji/desenho)
// para /api/figurinhas/compor, que repete a mesma conta quadro a quadro.
(() => {
  "use strict";
  if(window.FGEDITOR) return;
  const L = 512, VID_MAX = 8, MAX_IMG = 10 * 1024 * 1024, MAX_VID = 64 * 1024 * 1024, HIST_MAX = 25;
  const TIPOS_IMG = ["image/png", "image/jpeg", "image/webp", "image/gif"], TIPOS_VID = ["video/mp4", "video/webm", "video/quicktime"];
  const FONTES = [["montserrat", "Montserrat", "800"], ["anton", "Anton", "400"], ["bangers", "Bangers", "400"], ["luckiest-guy", "Luckiest Guy", "400"],
    ["permanent-marker", "Permanent Marker", "400"], ["pacifico", "Pacifico", "400"], ["lobster", "Lobster", "400"], ["caveat", "Caveat", "700"]];
  const CORES = ["#ffffff", "#000000", "#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00c7be", "#007aff", "#5856d6", "#af52de", "#ff2d55", "#8e8e93"];
  const EMOJIS = "😂🤣😍🥰😘😎🤩🥳😅😊😉😜🤪😇🙏👍👎👏🙌👌✌️🤞🤝💪👀🔥❤️🧡💛💚💙💜🖤💔💯✨⭐🌟💥💫🎉🎊🎁🎂🏆⚽💰💸🚀😭😢😡🤬😱🤯🥶🥵🤔🙄😴🤤🤡💀👻👽🤖💩🙈🙉🙊🐶🐱🦁🐷🐵🦄🐸🌹🌻🍀🌈☀️🌙⚡❄️🍕🍔🍟🍺🍻☕🍷🎶🎵📢📣📸💡⏰✅❌⚠️❓❗💬💭👑💎🎯🔔🛒📦🏠🚗✈️🇧🇷";
  const FILTROS = [["Normal", 1, 1, 1], ["Vívido", 1.05, 1.15, 1.5], ["P&B", 1, 1.1, 0], ["Suave", 1.08, 0.85, 0.8], ["Contraste", 1, 1.4, 1.1], ["Escuro", 0.8, 1.2, 1], ["Claro", 1.25, 0.95, 1], ["Neon", 1.1, 1.3, 2]];
  const FORMATOS = [["livre", "Livre"], ["quadrado", "Quadrado"], ["arredondado", "Arredondado"], ["circulo", "Círculo"], ["coracao", "Coração"], ["estrela", "Estrela"], ["balao", "Balão"]];
  const segmentar = s => (window.Intl && Intl.Segmenter) ? [...new Intl.Segmenter("pt", {granularity: "grapheme"}).segment(s)].map(x => x.segment) : Array.from(s);
  const $e = s => document.querySelector("#fge " + s);
  const escH = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const tela = (w, h) => { const c = document.createElement("canvas"); c.width = Math.max(1, w | 0); c.height = Math.max(1, h | 0); return c; };
  const ic = (d, t) => `<svg viewBox="0 0 24 24" width="${t || 18}" height="${t || 18}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const I = {
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>', undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>', check: '<path d="M20 6 9 17l-5-5"/>',
    move: '<path d="M5 9l-3 3 3 3"/><path d="M9 5l3-3 3 3"/><path d="M15 19l-3 3-3-3"/><path d="M19 9l3 3-3 3"/><path d="M2 12h20"/><path d="M12 2v20"/>',
    eraser: '<path d="M21 21H8a2 2 0 0 1-1.42-.587l-3.994-3.999a2 2 0 0 1 0-2.828l10-10a2 2 0 0 1 2.829 0l5.999 6a2 2 0 0 1 0 2.828L12.834 21"/><path d="m5.082 11.09 8.828 8.828"/>',
    sliders: '<line x1="4" x2="4" y1="21" y2="14"/><line x1="4" x2="4" y1="10" y2="3"/><line x1="12" x2="12" y1="21" y2="12"/><line x1="12" x2="12" y1="8" y2="3"/><line x1="20" x2="20" y1="21" y2="16"/><line x1="20" x2="20" y1="12" y2="3"/><line x1="2" x2="6" y1="14" y2="14"/><line x1="10" x2="14" y1="8" y2="8"/><line x1="18" x2="22" y1="16" y2="16"/>',
    type: '<polyline points="4 7 4 4 20 4 20 7"/><line x1="9" x2="15" y1="20" y2="20"/><line x1="12" x2="12" y1="4" y2="20"/>',
    smile: '<circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><line x1="9" x2="9.01" y1="9" y2="9"/><line x1="15" x2="15.01" y1="9" y2="9"/>',
    brush: '<path d="m9.06 11.9 8.07-8.06a2.85 2.85 0 1 1 4.03 4.03l-8.06 8.08"/><path d="M7.07 14.94c-1.66 0-3 1.35-3 3.02 0 1.33-2.5 1.52-2 2.02 1.08 1.1 2.49 2.02 4 2.02 2.2 0 4-1.8 4-4.04a3.01 3.01 0 0 0-3-3.02z"/>',
    shapes: '<path d="M8.3 10a.7.7 0 0 1-.626-1.079L11.4 3a.7.7 0 0 1 1.198-.043L16.3 8.9a.7.7 0 0 1-.572 1.1Z"/><rect x="3" y="14" width="7" height="7" rx="1"/><circle cx="17.5" cy="17.5" r="3.5"/>',
    circle: '<circle cx="12" cy="12" r="10" stroke-dasharray="3 3"/>', film: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/><path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/><path d="M17 16.5h4"/>',
    rotl: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>', rotr: '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    fliph: '<path d="M8 3H5a2 2 0 0 0-2 2v14c0 1.1.9 2 2 2h3"/><path d="M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-3"/><path d="M12 20v2"/><path d="M12 14v2"/><path d="M12 8v2"/><path d="M12 2v2"/>',
    flipv: '<path d="M21 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v3"/><path d="M21 16v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3"/><path d="M4 12H2"/><path d="M10 12H8"/><path d="M16 12h-2"/><path d="M22 12h-2"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
    copy: '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>', up: '<path d="m18 15-6-6-6 6"/>',
    wand: '<path d="m21.64 3.64-1.28-1.28a1.21 1.21 0 0 0-1.72 0L2.36 18.64a1.21 1.21 0 0 0 0 1.72l1.28 1.28a1.2 1.2 0 0 0 1.72 0L21.64 5.36a1.2 1.2 0 0 0 0-1.72"/><path d="m14 7 3 3"/><path d="M5 6v4"/><path d="M19 14v4"/><path d="M10 2v2"/><path d="M7 8H3"/><path d="M21 16h-4"/><path d="M11 3H9"/>',
    plus: '<path d="M5 12h14"/><path d="M12 5v14"/>', upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
    camera: '<rect x="2" y="5" width="14" height="14" rx="2"/><path d="m16 10 5-3v10l-5-3"/>',
    play: '<polygon points="6 3 20 12 6 21 6 3"/>', pause: '<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>',
    restore: '<path d="M12 3v18"/><path d="M3 12h18"/><circle cx="12" cy="12" r="9"/>'
  };

  // ---------------- estado ----------------
  let E = null;
  function novoEstado(){
    return {fonte: null, base: {x: L / 2, y: L / 2, escala: 1, rot: 0, fh: false, fv: false}, ajustes: {brilho: 1, contraste: 1, saturacao: 1},
      formato: "livre", contorno: {on: false, cor: "#ffffff", esp: 12}, sombra: false, camadas: [], sel: -1,
      desenho: tela(L, L), mascara: null, mascVer: 0, desVer: 0, pincel: {cor: "#ff3b30", tam: 14, ferramenta: "mover", recorte: 30},
      trecho: {ini: 0, dur: 6}, aba: "enquadrar", fundoPrevia: "xadrez", hist: [], fut: [], ultHist: {tipo: "", t: 0},
      mudou: false, ocupado: false, opc: {}, cache: {}, rodando: false, ptrs: new Map(), gesto: null, cursor: null, gravacao: null};
  }

  // ---------------- estilo (CSS da página permite estilo embutido) ----------------
  function estilo(){
    if(document.getElementById("fge-estilo")) return;
    const s = document.createElement("style"); s.id = "fge-estilo";
    s.textContent = `
body:has(#fge) #toasts{z-index:70!important}
#fge{position:fixed;inset:0;z-index:60;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;font-size:14px}
#fge .fge-cx{background:var(--painel,#fff);color:var(--texto,#111);width:min(1100px,100vw);height:min(760px,100dvh);border-radius:14px;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.4)}
#fge .fge-topo{display:flex;align-items:center;gap:6px;padding:10px 12px;border-bottom:1px solid var(--borda,#ddd)}
#fge .fge-tit{font-weight:600;font-size:15px;margin-right:auto;margin-left:4px}
#fge button{font:inherit;color:inherit;cursor:pointer}
#fge .fge-ib{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:0;background:none;border-radius:8px;padding:7px 9px;color:var(--texto,#111)}
#fge .fge-ib:hover:not(:disabled){background:var(--sel,#eee)}
#fge .fge-ib:disabled{opacity:.35;cursor:default}
#fge .fge-salvar{background:var(--verde,#00a884);color:#fff;border:0;border-radius:999px;padding:8px 16px;font-weight:600;display:inline-flex;gap:6px;align-items:center}
#fge .fge-salvar:disabled{opacity:.5;cursor:default}
#fge .fge-corpo{flex:1;display:flex;min-height:0}
#fge .fge-esq{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:14px;min-width:0;background:var(--sel,#f3f3f3)}
#fge .fge-palco{position:relative;width:var(--lado,480px);height:var(--lado,480px);border-radius:12px;overflow:hidden;touch-action:none;box-shadow:0 0 0 1px var(--borda,#ddd)}
#fge .fge-palco.xadrez{background-color:#fff;background-image:linear-gradient(45deg,#e4e4e4 25%,transparent 25%,transparent 75%,#e4e4e4 75%),linear-gradient(45deg,#e4e4e4 25%,transparent 25%,transparent 75%,#e4e4e4 75%);background-size:20px 20px;background-position:0 0,10px 10px}
#fge .fge-palco.claro{background:#efeae2}
#fge .fge-palco.escuro{background:#0b141a}
#fge .fge-camera{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#0b141a}
#fge .fge-grava{border:0;margin:0;padding:0;display:grid;gap:10px;min-width:0}
#fge .fge-grava legend{font-weight:600;margin-bottom:8px}
#fge .fge-grava label{display:flex;align-items:center;gap:8px;min-height:36px}
#fge .fge-grava input{accent-color:var(--verde,#00a884)}
#fge .fge-grava .fge-bt{min-height:44px}
#fge .fge-grava .fge-bt.on{background:#006b56;border-color:#006b56;color:#fff}
#fge .fge-grava .fge-bt.on:hover{background:#005645;border-color:#005645}
#fge .fge-grava a{color:inherit;text-decoration:underline;text-underline-offset:3px}
#fge .fge-grava button:focus-visible,#fge .fge-grava a:focus-visible,#fge .fge-grava input:focus-visible{outline:2px solid currentColor;outline-offset:2px}
#fge .fge-grava-erro{margin:0;border-left:3px solid var(--erro,#d33);padding-left:8px;line-height:1.4}
#fge canvas.fge-tela{width:100%;height:100%;display:block;cursor:grab}
#fge canvas.fge-tela.pincel{cursor:crosshair}
#fge .fge-solte{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;text-align:center;padding:20px;color:#4a5a63;background:rgba(255,255,255,.88);cursor:pointer}
#fge .fge-solte[hidden],#fge [hidden]{display:none!important}
#fge .fge-prog{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;background:rgba(0,0,0,.58);color:#fff;text-align:center;padding:16px;font-size:13px}
#fge .fge-prog i{width:30px;height:30px;border:3px solid rgba(255,255,255,.35);border-top-color:#fff;border-radius:50%;animation:fge-gira .8s linear infinite}
@keyframes fge-gira{to{transform:rotate(360deg)}}
#fge .fge-previa{display:flex;gap:6px;align-items:center;font-size:12.5px;color:var(--sub,#666)}
#fge .fge-seg{display:inline-flex;background:var(--painel,#fff);border-radius:999px;padding:2px;gap:2px;box-shadow:0 0 0 1px var(--borda,#ddd)}
#fge .fge-seg button{border:0;background:none;padding:4px 10px;border-radius:999px;font-size:12.5px;color:var(--sub,#666)}
#fge .fge-seg button.on{background:var(--verde,#00a884);color:#fff}
#fge .fge-dir{width:360px;display:flex;flex-direction:column;border-left:1px solid var(--borda,#ddd);min-height:0}
#fge .fge-abas{display:grid;grid-template-columns:repeat(5,1fr);gap:2px;padding:6px;border-bottom:1px solid var(--borda,#ddd)}
#fge .fge-abas button{border:0;background:none;border-radius:8px;padding:6px 2px;display:flex;flex-direction:column;align-items:center;gap:3px;font-size:11.5px;color:var(--sub,#666)}
#fge .fge-abas button:hover:not(:disabled){background:var(--sel,#eee)}
#fge .fge-abas button.on{background:var(--sel,#eee);color:var(--verde,#00a884);font-weight:600}
#fge .fge-abas button:disabled{opacity:.35;cursor:default}
#fge .fge-painel{flex:1;overflow-y:auto;padding:12px 14px;display:flex;flex-direction:column;gap:12px;overscroll-behavior:contain}
#fge .fge-painel h4{margin:0;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--sub,#666);font-weight:600}
#fge .fge-linha{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
#fge .fge-bt{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--borda,#ddd);background:none;border-radius:999px;padding:6px 11px;font-size:13px}
#fge .fge-bt:hover:not(:disabled){background:var(--sel,#eee)}
#fge .fge-bt.on{background:var(--verde,#00a884);border-color:var(--verde,#00a884);color:#fff}
#fge .fge-bt:disabled{opacity:.4;cursor:default}
#fge .fge-bt.grande{width:100%;justify-content:center;padding:9px 12px;font-weight:600}
#fge .fge-bt.perigo{color:var(--erro,#d33)}
#fge label.fge-faixa{display:grid;grid-template-columns:86px 1fr 46px;align-items:center;gap:8px;font-size:13px}
#fge label.fge-faixa input{width:100%;accent-color:var(--verde,#00a884)}
#fge label.fge-faixa b{font-weight:500;text-align:right;font-size:12.5px}
#fge .fge-cores{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
#fge .fge-cor{width:26px;height:26px;border-radius:50%;border:2px solid var(--painel,#fff);box-shadow:0 0 0 1px var(--borda,#ccc);padding:0}
#fge .fge-cor.on{box-shadow:0 0 0 2px var(--verde,#00a884)}
#fge input[type=color]{width:30px;height:28px;border:0;padding:0;background:none;cursor:pointer}
#fge textarea{width:100%;box-sizing:border-box;min-height:62px;resize:vertical;font:inherit;font-size:15px;padding:8px 10px;border:1px solid var(--borda,#ddd);border-radius:8px;background:var(--painel,#fff);color:var(--texto,#111)}
#fge .fge-fontes{display:grid;grid-template-columns:repeat(2,1fr);gap:6px}
#fge .fge-fontes button{border:1px solid var(--borda,#ddd);background:none;border-radius:8px;padding:7px 6px;font-size:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#fge .fge-fontes button.on{border-color:var(--verde,#00a884);box-shadow:0 0 0 1px var(--verde,#00a884)}
#fge .fge-emojis{display:grid;grid-template-columns:repeat(8,1fr);gap:2px;font-family:"Noto Color Emoji","Apple Color Emoji","Segoe UI Emoji",sans-serif}
#fge .fge-emojis button{border:0;background:none;font-size:24px;padding:4px 0;border-radius:8px;line-height:1.2}
#fge .fge-emojis button:hover{background:var(--sel,#eee)}
#fge .fge-formas{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
#fge .fge-formas button{border:1px solid var(--borda,#ddd);background:none;border-radius:10px;padding:8px 4px;display:flex;flex-direction:column;align-items:center;gap:4px;font-size:11.5px}
#fge .fge-formas button.on{border-color:var(--verde,#00a884);color:var(--verde,#00a884);box-shadow:0 0 0 1px var(--verde,#00a884)}
#fge .fge-filtros{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
#fge .fge-filtros button{border:1px solid var(--borda,#ddd);background:none;border-radius:10px;padding:4px;display:flex;flex-direction:column;align-items:center;gap:3px;font-size:11.5px}
#fge .fge-filtros button.on{border-color:var(--verde,#00a884);box-shadow:0 0 0 1px var(--verde,#00a884)}
#fge .fge-filtros canvas{width:100%;aspect-ratio:1;border-radius:6px;background:#ddd}
#fge .fge-dica{font-size:12.5px;color:var(--sub,#666);line-height:1.4;margin:0}
#fge .fge-rodape{border-top:1px solid var(--borda,#ddd);padding:10px 14px;display:flex;flex-direction:column;gap:8px}
#fge .fge-rodape input[type=text]{width:100%;box-sizing:border-box;padding:8px 10px;border:1px solid var(--borda,#ddd);border-radius:8px;background:var(--painel,#fff);color:var(--texto,#111);font:inherit;font-size:13.5px}
#fge .fge-rodape label{display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer}
#fge .fge-rodape input[type=checkbox]{accent-color:var(--verde,#00a884);width:16px;height:16px}
@media (max-width:820px){
 #fge .fge-cx{width:100vw;height:100dvh;border-radius:0}
 #fge .fge-corpo{flex-direction:column;overflow-y:auto}
 #fge .fge-esq{flex:none;padding:10px}
 #fge .fge-dir{width:auto;border-left:0;border-top:1px solid var(--borda,#ddd);flex:none;min-height:auto}
 #fge .fge-abas{grid-template-columns:none!important;grid-auto-flow:column;grid-auto-columns:minmax(62px,1fr);overflow-x:auto}
 #fge .fge-painel{overflow:visible}
 #fge .fge-tit{display:none}
}
@media (prefers-reduced-motion:reduce){#fge .fge-prog i{animation-duration:2s}}`;
    document.head.appendChild(s);
  }

  // ---------------- fontes ----------------
  let fontesProm = null;
  function carregarFontes(){
    if(fontesProm) return fontesProm;
    fontesProm = Promise.all(FONTES.map(([id, nome, peso]) => {
      const f = new FontFace("FGE " + nome, `url(/fundo/fonte-${id}.woff2?v=1) format("woff2")`, {weight: peso, display: "swap"});
      document.fonts.add(f); return f.load().catch(() => null);
    })).then(() => { if(E) agendar(); });
    return fontesProm;
  }
  const familia = id => { const f = FONTES.find(x => x[0] === id) || FONTES[0]; return {css: `"FGE ${f[1]}"`, peso: f[2], nome: f[1]}; };
  const FONTE_EMOJI = '"Noto Color Emoji","Apple Color Emoji","Segoe UI Emoji",sans-serif';

  // ---------------- histórico (desfazer/refazer) ----------------
  function foto(){
    const ult = E.hist[E.hist.length - 1];
    const copia = (c, ver, campo) => { if(!c) return null; if(ult && ult[campo + "Ver"] === ver && ult[campo]) return ult[campo];
      const n = tela(c.width, c.height); n.getContext("2d").drawImage(c, 0, 0); return n; };
    return {json: JSON.stringify({base: E.base, ajustes: E.ajustes, formato: E.formato, contorno: E.contorno, sombra: E.sombra, camadas: E.camadas, trecho: E.trecho, semFundo: !!E.semFundo}),
      desenho: copia(E.desenho, E.desVer, "desenho"), desenhoVer: E.desVer, mascara: copia(E.mascara, E.mascVer, "mascara"), mascaraVer: E.mascVer};
  }
  function antes(tipo){   // guarda o estado ANTES de uma mudança (agrupa mudanças seguidas do mesmo tipo)
    const agora = Date.now();
    if(tipo && tipo === E.ultHist.tipo && agora - E.ultHist.t < 900){ E.ultHist.t = agora; return; }
    E.ultHist = {tipo, t: agora};
    E.hist.push(foto()); if(E.hist.length > HIST_MAX) E.hist.shift();
    E.fut = []; E.mudou = true; botoesHist();
  }
  function aplicarFoto(f){
    const j = JSON.parse(f.json);
    Object.assign(E, {base: j.base, ajustes: j.ajustes, formato: j.formato, contorno: j.contorno, sombra: j.sombra, camadas: j.camadas, trecho: j.trecho, semFundo: !!j.semFundo});
    const repor = (alvo, origem) => { const g = alvo.getContext("2d"); g.clearRect(0, 0, alvo.width, alvo.height); if(origem) g.drawImage(origem, 0, 0); };
    repor(E.desenho, f.desenho); E.desVer = f.desenhoVer;
    if(E.mascara){ repor(E.mascara, f.mascara); E.mascVer = f.mascaraVer; }
    if(E.sel >= E.camadas.length) E.sel = -1;
    E.cache = {}; painel(); agendar();
  }
  function desfazer(){ if(!E.hist.length) return; E.fut.push(foto()); aplicarFoto(E.hist.pop()); E.ultHist = {tipo: "", t: 0}; botoesHist(); }
  function refazer(){ if(!E.fut.length) return; E.hist.push(foto()); aplicarFoto(E.fut.pop()); E.ultHist = {tipo: "", t: 0}; botoesHist(); }
  function botoesHist(){ const d = $e("[data-a=desfazer]"), r = $e("[data-a=refazer]"); if(d) d.disabled = !E.hist.length; if(r) r.disabled = !E.fut.length; }

  // ---------------- carregar a imagem/vídeo ----------------
  const ehVideo = f => TIPOS_VID.includes(f.type) || /^video\//.test(f.type || "") || /\.(mp4|m4v|mov|webm)$/i.test(f.name || "");
  async function temAnimacao(f){
    if(!/gif|webp/.test(f.type)) return false;
    try { const b = new Uint8Array(await f.slice(0, Math.min(f.size, 4 * 1024 * 1024)).arrayBuffer());
      if(f.type === "image/webp") return b.length > 20 && b[12] === 86 && b[15] === 88 && !!(b[20] & 2);
      let n = 0; for(let i = 0; i + 2 < b.length; i++) if(b[i] === 0x21 && b[i + 1] === 0xF9 && b[i + 2] === 0x04 && ++n > 1) return true;
    } catch(e){}
    return false; }
  function avisar(t){ const p = $e(".fge-prog"); if(!p) return; p.hidden = !t; p.querySelector("span").textContent = t || ""; }

  async function carregar(f, captura = null){
    if(!E || E.ocupado || (E.gravacao && E.gravacao !== captura)) return;
    const estado = E;
    let url;
    const video = ehVideo(f);
    if(!video && !TIPOS_IMG.includes(f.type)){ E.opc.toast("Use imagem (PNG, JPG, WebP, GIF) ou vídeo (MP4, MOV, WebM)", "erro"); return; }
    if(f.size > (video ? MAX_VID : MAX_IMG)){ E.opc.toast(video ? "Vídeo maior que 64 MB" : "Imagem maior que 10 MB", "erro"); return; }
    avisar("Abrindo…");
    try {
      const somOrigem = f === E.opc.arquivoComSom ? E.opc.somOrigem : "";
      const anim = !video && (somOrigem || await temAnimacao(f));
      let fonte;
      if(video){
        url = URL.createObjectURL(f); const v = document.createElement("video");
        v.muted = true; v.playsInline = true; v.preload = "auto"; v.loop = false;
        await new Promise((ok, erro) => { v.onloadedmetadata = () => v.videoWidth ? ok() : erro(new Error("sem imagem")); v.onerror = () => erro(new Error("formato")); v.src = url; });
        await new Promise(ok => { if(v.readyState >= 2) return ok(); v.onloadeddata = ok; setTimeout(ok, 3000); });
        v.addEventListener("timeupdate", () => { if(!E || E.fonte?.el !== v) return; const fim = E.trecho.ini + E.trecho.dur;
          if(v.currentTime >= fim - 0.03 || v.currentTime < E.trecho.ini - 0.3){ v.currentTime = E.trecho.ini; } atualizarTempo(); });
        v.addEventListener("ended", () => { v.currentTime = E.trecho.ini; v.play().catch(() => {}); });
        fonte = {tipo: "video", el: v, url, w: v.videoWidth, h: v.videoHeight, dur: isFinite(v.duration) ? v.duration : captura?.duracao || 0, arquivo: f};
      } else if(anim){
        url = URL.createObjectURL(f); const im = new Image();
        await new Promise((ok, erro) => { im.onload = ok; im.onerror = () => erro(new Error("imagem")); im.src = url; });
        fonte = {tipo: "anim", el: im, url, w: im.naturalWidth, h: im.naturalHeight, arquivo: f, somOrigem};
      } else {
        const bmp = await createImageBitmap(f, {imageOrientation: "from-image"});
        const k = Math.min(1, 1024 / Math.max(bmp.width, bmp.height));   // imagem parada: até 1024 px (a figurinha é 512)
        const c = tela(Math.round(bmp.width * k), Math.round(bmp.height * k)), g = c.getContext("2d");
        g.imageSmoothingQuality = "high"; g.drawImage(bmp, 0, 0, c.width, c.height); if(bmp.close) bmp.close();
        fonte = {tipo: "img", el: c, w: c.width, h: c.height, arquivo: f};
      }
      if(E !== estado || E.gravacao !== captura) return;
      if(captura) liberarGravacao();
      liberarFonte();
      E.fonte = fonte; E.semFundo = false; E.hist = []; E.fut = []; E.cache = {}; E.camadas = []; E.sel = -1; E.mudou = false;
      url = null;
      E.desenho.getContext("2d").clearRect(0, 0, L, L);
      E.mascara = null;
      if(fonte.tipo === "img"){ E.mascara = tela(fonte.w, fonte.h); const g = E.mascara.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, fonte.w, fonte.h); }
      E.base = {x: L / 2, y: L / 2, escala: L / Math.max(fonte.w, fonte.h), rot: 0, fh: false, fv: false, };
      E.trecho = {ini: 0, dur: Math.min(captura ? VID_MAX : 6, Math.max(0.5, fonte.dur || 6)), comSom: !!captura?.som};
      if(fonte.tipo === "video"){ fonte.el.currentTime = 0; fonte.el.play().catch(() => {}); }
      $e(".fge-solte").hidden = true; $e(".fge-salvar").disabled = false;
      if(captura){ E.aba = "trecho"; E.mudou = true; }
      else if(fonte.tipo !== "img" && E.aba === "recorte") E.aba = "enquadrar";
      if(!E.opc.nomeFixo && !$e("#fge-nome").value) $e("#fge-nome").value = "";
      abas(); painel(); botoesHist(); laco();
      if(fonte.tipo === "img" && E.opc.tirarFundo !== false && !temTransparencia(fonte.el)) setTimeout(() => { if(E && E.fonte === fonte) tirarFundo(); }, 0);
      return true;
    } catch(err){
      if(E === estado) E.opc.toast(video ? "Este vídeo não abre no navegador; use MP4 (H.264) ou WebM" : "Não foi possível ler a imagem", "erro");
    } finally {
      if(url) URL.revokeObjectURL(url);
      if(E === estado) avisar("");
    }
  }
  function liberarFonte(){ const f = E && E.fonte; if(!f) return; if(f.tipo === "video") f.el.pause(); if(f.url) URL.revokeObjectURL(f.url); }

  // O compartilhamento só fornece a faixa de áudio. Os quadros sempre vêm da câmera.
  const pararFaixas = fluxo => fluxo?.getTracks().forEach(f => f.stop());
  const gravacaoAtual = g => E?.gravacao === g;

  function liberarGravacao(){
    const g = E?.gravacao;
    if(!g) return;
    E.gravacao = null;
    if(g.gravador?.state === "recording") g.gravador.stop();
    clearTimeout(g.limite);
    clearInterval(g.relogio);
    pararFaixas(g.camera);
    pararFaixas(g.compartilhamento);
    if(g.url) URL.revokeObjectURL(g.url);
    const v = $e(".fge-camera");
    v.pause(); v.srcObject = null; v.removeAttribute("src"); v.load(); v.hidden = true;
  }

  function fecharGravacao(){
    const carregando = E.gravacao?.fase === "abrindo";
    liberarGravacao();
    if(carregando) avisar("");
    painel();
    $e('[data-a="camera"]')?.focus();
  }

  function abrirGravacao(){
    if(E.ocupado || E.gravacao) return;
    E.gravacao = {fase: "configurar", som: false};
    painel();
    $e('[data-a="gravar"]').focus();
  }

  function erroGravacao(g, mensagem){
    if(!gravacaoAtual(g)) return;
    liberarGravacao();
    E.gravacao = {fase: "configurar", som: g.som, erro: mensagem};
    painel();
    $e('[data-a="gravar"]').focus();
  }

  async function gravar(g){
    const midia = navigator.mediaDevices;
    if(!midia?.getUserMedia || !window.MediaRecorder)
      return erroGravacao(g, "Este navegador não oferece gravação pela câmera. Tente no Chrome ou Edge.");
    if(g.som && !midia.getDisplayMedia)
      return erroGravacao(g, "Este navegador não oferece compartilhamento de áudio. Desmarque o som do PC para gravar só com a câmera.");
    g.fase = "permissao";
    painel();
    $e('[data-a="cancelar-gravacao"]').focus();
    let origem = "som";
    try {
      if(g.som){
        const compartilhamento = await midia.getDisplayMedia({video: true, audio: true, systemAudio: "include"});
        if(!gravacaoAtual(g)){ pararFaixas(compartilhamento); return; }
        g.compartilhamento = compartilhamento;
        if(!compartilhamento.getAudioTracks().some(f => f.readyState === "live"))
          return erroGravacao(g, "O navegador não compartilhou áudio. Escolha uma tela ou aba com áudio e marque a opção para compartilhar o som.");
        compartilhamento.getTracks().forEach(f => f.addEventListener("ended", () => {
          if(!gravacaoAtual(g)) return;
          if(g.fase === "gravando") pararGravacao(g);
          else if(g.fase === "permissao") erroGravacao(g, "O compartilhamento de áudio foi encerrado. Inicie a gravação novamente.");
        }, {once: true}));
      }
      origem = "camera";
      const camera = await midia.getUserMedia({video: {facingMode: "user", width: {ideal: 640}, height: {ideal: 480}}, audio: false});
      if(!gravacaoAtual(g)){ pararFaixas(camera); return; }
      g.camera = camera;
      const imagem = camera.getVideoTracks()[0];
      if(!imagem || imagem.readyState !== "live") return erroGravacao(g, "A câmera não forneceu imagem. Confira se ela está conectada.");
      imagem.addEventListener("ended", () => {
        if(gravacaoAtual(g)) pararGravacao(g);
      }, {once: true});
      origem = "gravador";
      const fluxo = new MediaStream([imagem, ...(g.compartilhamento?.getAudioTracks() || [])]);
      const formatos = g.som ? ["video/webm;codecs=vp8,opus", "video/mp4", "video/webm"] : ["video/webm;codecs=vp8", "video/mp4", "video/webm"];
      const mimeType = formatos.find(tipo => MediaRecorder.isTypeSupported(tipo));
      const gravador = g.gravador = new MediaRecorder(fluxo, mimeType ? {mimeType} : {});
      const partes = [];
      gravador.ondataavailable = ev => { if(ev.data.size) partes.push(ev.data); };
      gravador.onerror = () => erroGravacao(g, "A gravação foi interrompida. Tente novamente.");
      gravador.onstop = () => gravacaoPronta(g, partes, gravador.mimeType || mimeType);
      const v = $e(".fge-camera");
      v.controls = false; v.muted = true; v.hidden = false;
      v.srcObject = camera;
      v.play().catch(() => {});
      gravador.start();
      g.inicio = performance.now();
      g.fase = "gravando";
      g.limite = setTimeout(() => pararGravacao(g), VID_MAX * 1000);
      g.relogio = setInterval(() => {
        const tempo = $e(".fge-grava-tempo");
        if(tempo && gravacaoAtual(g)) tempo.value = Math.min(VID_MAX, Math.floor((performance.now() - g.inicio) / 1000));
      }, 200);
      painel();
      $e('[data-a="parar-gravacao"]').focus();
    } catch(err){
      const mensagem = origem === "som" ? "O compartilhamento de áudio não foi autorizado ou não está disponível. Tente novamente ou desmarque o som do PC."
        : origem === "camera" ? (err.name === "NotFoundError" ? "Nenhuma câmera foi encontrada." : "Não foi possível abrir a câmera. Confira a permissão no navegador e se outro aplicativo está usando a câmera.")
        : "Não foi possível iniciar a gravação neste navegador.";
      erroGravacao(g, mensagem);
    }
  }

  function pararGravacao(g){
    if(!gravacaoAtual(g) || g.gravador?.state !== "recording") return;
    g.fase = "finalizando";
    g.duracao = (performance.now() - g.inicio) / 1000;
    g.gravador.stop();
    painel();
  }

  function gravacaoPronta(g, partes, formato){
    if(!gravacaoAtual(g)) return;
    clearTimeout(g.limite);
    clearInterval(g.relogio);
    pararFaixas(g.camera);
    pararFaixas(g.compartilhamento);
    const tipo = (formato || partes[0]?.type || "video/webm").split(";")[0];
    const ext = tipo === "video/mp4" ? "mp4" : "webm";
    g.duracao ||= (performance.now() - g.inicio) / 1000;
    g.arquivo = new File(partes, "gravacao-webcam." + ext, {type: tipo});
    if(!g.arquivo.size || g.duracao < 0.5) return erroGravacao(g, "Grave pelo menos meio segundo para usar o vídeo.");
    g.url = URL.createObjectURL(g.arquivo);
    g.fase = "previa";
    const v = $e(".fge-camera");
    v.srcObject = null; v.controls = true; v.muted = false; v.src = g.url;
    painel();
    $e('[data-a="usar-gravacao"]').focus();
  }

  async function usarGravacao(g){
    if(g.fase !== "previa" || (E.mudou && !confirm("Substituir a figurinha que está em edição?"))) return;
    g.fase = "abrindo";
    $e(".fge-camera").pause();
    painel();
    if(await carregar(g.arquivo, g)){
      $e('[data-aba="trecho"]')?.focus();
    } else if(gravacaoAtual(g)){
      g.fase = "previa";
      painel();
      $e('[data-a="usar-gravacao"]').focus();
    }
  }

  function painelGravacao(g){
    const cancelar = '<button type="button" class="fge-bt" data-a="cancelar-gravacao">Cancelar</button>';
    let conteudo;
    if(g.fase === "configurar"){
      conteudo = `<label><input type="checkbox" data-som-pc ${g.som ? "checked" : ""}>Gravar som do PC</label>
        <p class="fge-dica">Para incluir som, ative o áudio ao escolher a tela ou aba no navegador. O vídeo usa a imagem da webcam.</p>
        <p class="fge-dica">O trecho de áudio será anexado à figurinha do WhatsApp.</p>
        ${g.erro ? `<p class="fge-grava-erro" role="alert">${escH(g.erro)}</p>` : ""}
        <div class="fge-linha"><button type="button" class="fge-bt on" data-a="gravar">Iniciar gravação</button>${cancelar}</div>`;
    } else if(g.fase === "gravando"){
      conteudo = `<p class="fge-dica" role="status">Gravando${g.som ? " com som do PC" : ""}</p>
        <div class="fge-linha"><progress class="fge-grava-tempo" max="${VID_MAX}" value="0" aria-label="Tempo de gravação"></progress><span>até ${VID_MAX} s</span></div>
        <div class="fge-linha"><button type="button" class="fge-bt on" data-a="parar-gravacao">Parar gravação</button>${cancelar}</div>`;
    } else if(g.fase === "previa"){
      conteudo = `<p class="fge-dica" role="status">Gravação pronta. ${g.som ? "A figurinha vai incluir o som gravado." : "Use o vídeo para criar uma figurinha animada."}</p>
        <div class="fge-linha"><button type="button" class="fge-bt on" data-a="usar-gravacao">Usar na figurinha</button>${cancelar}</div>
        <a href="${escH(g.url)}" download="${escH(g.arquivo.name)}">Baixar vídeo${g.som ? " com som" : ""}</a>`;
    } else {
      const texto = g.fase === "permissao" ? (g.som ? "Autorize o compartilhamento de áudio e o acesso à câmera." : "Autorize o acesso à câmera.")
        : g.fase === "finalizando" ? "Preparando a prévia…" : "Abrindo o vídeo no editor…";
      conteudo = `<p class="fge-dica" role="status">${texto}</p>${cancelar}`;
    }
    return `<fieldset class="fge-grava"><legend>Gravar com webcam</legend>${conteudo}</fieldset>`;
  }

  // ---------------- contas de posição ----------------
  function paraFonte(x, y){   // ponto do quadro 512 -> ponto da imagem original (desfaz posição, giro, zoom e espelho)
    const b = E.base, r = b.rot * Math.PI / 180, c = Math.cos(r), s = Math.sin(r), dx = x - b.x, dy = y - b.y;
    return {x: (c * dx + s * dy) / (b.escala * (b.fh ? -1 : 1)) + E.fonte.w / 2, y: (-s * dx + c * dy) / (b.escala * (b.fv ? -1 : 1)) + E.fonte.h / 2}; }
  function transformarBase(g){ const b = E.base; g.translate(b.x, b.y); g.rotate(b.rot * Math.PI / 180); g.scale(b.escala * (b.fh ? -1 : 1), b.escala * (b.fv ? -1 : 1)); }
  function encaixar(cobrir){ if(!E.fonte) return; antes("enquadrar");
    const f = E.fonte, r = E.base.rot * Math.PI / 180, W = Math.abs(f.w * Math.cos(r)) + Math.abs(f.h * Math.sin(r)), H = Math.abs(f.w * Math.sin(r)) + Math.abs(f.h * Math.cos(r));
    E.base.escala = cobrir ? L / Math.min(W, H) : L / Math.max(W, H); E.base.x = L / 2; E.base.y = L / 2; agendar(); painel(); }
  function enquadrarConteudo(){   // depois de tirar o fundo: aproxima no que sobrou, com margem
    if(!E.mascara) return;
    const m = E.mascara, d = m.getContext("2d", {willReadFrequently: true}).getImageData(0, 0, m.width, m.height).data;
    let x0 = m.width, y0 = m.height, x1 = -1, y1 = -1;
    for(let y = 0; y < m.height; y += 2) for(let x = 0; x < m.width; x += 2) if(d[(y * m.width + x) * 4 + 3] > 40){ if(x < x0) x0 = x; if(x > x1) x1 = x; if(y < y0) y0 = y; if(y > y1) y1 = y; }
    if(x1 < 0) return;
    const bw = x1 - x0 + 2, bh = y1 - y0 + 2, cx = (x0 + x1) / 2 - E.fonte.w / 2, cy = (y0 + y1) / 2 - E.fonte.h / 2;
    E.base.rot = 0; E.base.escala = (L - 48) / Math.max(bw, bh);
    E.base.x = L / 2 - cx * E.base.escala * (E.base.fh ? -1 : 1); E.base.y = L / 2 - cy * E.base.escala * (E.base.fv ? -1 : 1); }

  // ---------------- formatos ----------------
  function caminhoFormato(g, f, m){
    m = m ?? 8; const a = m, b = L - m, w = b - a, c = L / 2;
    g.beginPath();
    if(f === "quadrado") g.rect(a, a, w, w);
    else if(f === "arredondado"){ if(g.roundRect) g.roundRect(a, a, w, w, w * 0.18); else g.rect(a, a, w, w); }
    else if(f === "circulo") g.arc(c, c, w / 2, 0, Math.PI * 2);
    else if(f === "coracao"){ const k = w / 100, x = a, y = a + 4 * k;
      g.moveTo(x + 50 * k, y + 92 * k); g.bezierCurveTo(x + 20 * k, y + 70 * k, x, y + 50 * k, x, y + 28 * k);
      g.bezierCurveTo(x, y + 8 * k, x + 15 * k, y - 4 * k, x + 28 * k, y - 4 * k); g.bezierCurveTo(x + 40 * k, y - 4 * k, x + 47 * k, y + 4 * k, x + 50 * k, y + 12 * k);
      g.bezierCurveTo(x + 53 * k, y + 4 * k, x + 60 * k, y - 4 * k, x + 72 * k, y - 4 * k); g.bezierCurveTo(x + 85 * k, y - 4 * k, x + 100 * k, y + 8 * k, x + 100 * k, y + 28 * k);
      g.bezierCurveTo(x + 100 * k, y + 50 * k, x + 80 * k, y + 70 * k, x + 50 * k, y + 92 * k); }
    else if(f === "estrela"){ for(let i = 0; i < 10; i++){ const r = i % 2 ? w * 0.22 : w / 2, t = -Math.PI / 2 + i * Math.PI / 5; const px = c + r * Math.cos(t), py = c + 6 + r * Math.sin(t); i ? g.lineTo(px, py) : g.moveTo(px, py); } }
    else if(f === "balao"){ const h = w * 0.8, rr = w * 0.16;
      if(g.roundRect) g.roundRect(a, a, w, h, rr); else g.rect(a, a, w, h);
      g.moveTo(a + w * 0.22, a + h - 2); g.lineTo(a + w * 0.12, b); g.lineTo(a + w * 0.42, a + h - 2); }
    g.closePath(); }
  function telaFormato(){
    if(E.formato === "livre") return null;
    if(E.cache.formato && E.cache.formatoNome === E.formato) return E.cache.formato;
    const c = tela(L, L), g = c.getContext("2d"); g.fillStyle = "#fff"; caminhoFormato(g, E.formato); g.fill();
    E.cache.formato = c; E.cache.formatoNome = E.formato; return c; }

  // ---------------- ajustes de cor (mesma conta do servidor: brilho, contraste, saturação do CSS) ----------------
  function ajustarPixels(g){
    const {brilho: br, contraste: ct, saturacao: s} = E.ajustes;
    if(Math.abs(br - 1) < 1e-3 && Math.abs(ct - 1) < 1e-3 && Math.abs(s - 1) < 1e-3) return;
    const id = g.getImageData(0, 0, L, L), d = id.data;
    const m = [0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s, 0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s, 0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s];
    const cl = v => v < 0 ? 0 : v > 1 ? 1 : v;
    for(let i = 0; i < d.length; i += 4){ if(!d[i + 3]) continue;
      const r = cl((d[i] / 255 * br - 0.5) * ct + 0.5), gg = cl((d[i + 1] / 255 * br - 0.5) * ct + 0.5), b = cl((d[i + 2] / 255 * br - 0.5) * ct + 0.5);
      d[i] = Math.round(cl(r * m[0] + gg * m[1] + b * m[2]) * 255); d[i + 1] = Math.round(cl(r * m[3] + gg * m[4] + b * m[5]) * 255); d[i + 2] = Math.round(cl(r * m[6] + gg * m[7] + b * m[8]) * 255); }
    g.putImageData(id, 0, 0); }

  // ---------------- montar a figurinha ----------------
  function fonteRecortada(){   // imagem parada com a máscara (fundo tirado / borracha) aplicada; refeita só quando muda
    const f = E.fonte;
    if(f.tipo !== "img" || !E.mascara) return f.el;
    if(E.cache.recorte && E.cache.recorteVer === E.mascVer) return E.cache.recorte;
    const c = tela(f.w, f.h), g = c.getContext("2d"); g.drawImage(f.el, 0, 0); g.globalCompositeOperation = "destination-in"; g.drawImage(E.mascara, 0, 0);
    E.cache.recorte = c; E.cache.recorteVer = E.mascVer; return c; }
  function camadaBase(){   // a imagem/quadro atual já posicionada, com cor ajustada e formato aplicado
    const c = E.cache.baseTela || (E.cache.baseTela = tela(L, L)), g = c.getContext("2d", {willReadFrequently: true});
    g.setTransform(1, 0, 0, 1, 0, 0); g.globalCompositeOperation = "source-over"; g.clearRect(0, 0, L, L);
    g.save(); transformarBase(g); g.imageSmoothingQuality = "high"; g.drawImage(fonteRecortada(), -E.fonte.w / 2, -E.fonte.h / 2, E.fonte.w, E.fonte.h); g.restore();
    ajustarPixels(g);
    const fm = telaFormato(); if(fm){ g.globalCompositeOperation = "destination-in"; g.drawImage(fm, 0, 0); g.globalCompositeOperation = "source-over"; }
    return c; }
  function silhueta(base){   // o que recebe contorno: imagem parada = o recorte de verdade; vídeo/GIF = retângulo posicionado com o formato
    if(E.fonte.tipo === "img") return base;
    const c = tela(L, L), g = c.getContext("2d"); g.save(); transformarBase(g); g.fillStyle = "#fff"; g.fillRect(-E.fonte.w / 2, -E.fonte.h / 2, E.fonte.w, E.fonte.h); g.restore();
    const fm = telaFormato(); if(fm){ g.globalCompositeOperation = "destination-in"; g.drawImage(fm, 0, 0); }
    return c; }
  function camadaSob(base){   // contorno e sombra (atrás da imagem)
    if(!E.contorno.on && !E.sombra) return null;
    const chave = JSON.stringify([E.base, E.formato, E.contorno, E.sombra, E.mascVer, E.fonte.tipo === "img" ? E.ajustes : 0]);
    if(E.cache.sob && E.cache.sobChave === chave) return E.cache.sob;
    const sil = silhueta(base), out = tela(L, L), g = out.getContext("2d");
    let forma = sil;
    if(E.contorno.on){
      const e = E.contorno.esp, tint = tela(L, L), gt = tint.getContext("2d");
      gt.drawImage(sil, 0, 0); gt.globalCompositeOperation = "source-in"; gt.fillStyle = E.contorno.cor; gt.fillRect(0, 0, L, L);
      const gr = tela(L, L), gg = gr.getContext("2d"), passos = Math.max(24, Math.round(e * 3));
      for(let raio = e; raio > 0; raio -= Math.max(1, e / 3)) for(let i = 0; i < passos; i++){ const a = i / passos * Math.PI * 2; gg.drawImage(tint, Math.cos(a) * raio, Math.sin(a) * raio); }
      gg.drawImage(tint, 0, 0);
      const id = gg.getImageData(0, 0, L, L), d = id.data;
      for(let i = 3; i < d.length; i += 4) if(d[i] > 0 && d[i] < 255){ const v = d[i]; d[i] = v < 40 ? 0 : v > 140 ? 255 : Math.round((v - 40) * 2.55); }
      gg.putImageData(id, 0, 0); forma = gr;
    }
    if(E.sombra){   // só a sombra: desenha a forma fora do quadro e desloca a sombra de volta para dentro
      g.save(); g.shadowColor = "rgba(0,0,0,.38)"; g.shadowBlur = 14; g.shadowOffsetX = 5 + 4 * L; g.shadowOffsetY = 8;
      g.drawImage(forma, -4 * L, 0); g.restore(); }
    if(E.contorno.on) g.drawImage(forma, 0, 0);
    E.cache.sob = out; E.cache.sobChave = chave; return out; }

  function medirTexto(g, c){
    const f = familia(c.fonte), linhas = String(c.texto || " ").split("\n"), lh = c.tam * 1.18;
    g.font = `${f.peso} ${c.tam}px ${f.css}`;
    const larg = Math.max(...linhas.map(l => g.measureText(l || " ").width));
    return {f, linhas, lh, w: larg, h: lh * linhas.length}; }
  function desenharCamada(g, c){
    g.save(); g.translate(c.x, c.y); g.rotate(c.rot || 0);
    if(c.tipo === "emoji"){
      g.font = `${c.tam}px ${FONTE_EMOJI}`; g.textAlign = "center"; g.textBaseline = "middle";
      if(c.sombra){ g.shadowColor = "rgba(0,0,0,.45)"; g.shadowBlur = c.tam * 0.12; g.shadowOffsetY = c.tam * 0.05; }
      g.fillText(c.texto, 0, c.tam * 0.04); const w = g.measureText(c.texto).width; c._w = Math.max(w, c.tam * 0.9); c._h = c.tam * 1.05;
    } else {
      const m = medirTexto(g, c), al = c.alinha || "center", x0 = al === "left" ? -m.w / 2 : al === "right" ? m.w / 2 : 0;
      g.textAlign = al; g.textBaseline = "middle"; g.lineJoin = "round"; g.miterLimit = 2;
      const topo = -m.h / 2 + m.lh / 2, pad = c.tam * 0.28;
      if(c.caixa){ g.fillStyle = c.caixaCor || "#000"; g.beginPath();
        if(g.roundRect) g.roundRect(-m.w / 2 - pad, -m.h / 2 - pad * 0.6, m.w + pad * 2, m.h + pad * 1.2, c.tam * 0.3); else g.rect(-m.w / 2 - pad, -m.h / 2 - pad * 0.6, m.w + pad * 2, m.h + pad * 1.2);
        g.fill(); }
      if(c.sombra){ g.shadowColor = "rgba(0,0,0,.5)"; g.shadowBlur = c.tam * 0.15; g.shadowOffsetY = c.tam * 0.06; }
      if(c.contornoEsp > 0){ g.strokeStyle = c.contornoCor || "#000"; g.lineWidth = c.contornoEsp * 2;
        m.linhas.forEach((l, i) => g.strokeText(l, x0, topo + i * m.lh)); g.shadowColor = "transparent"; }
      g.fillStyle = c.cor || "#fff"; m.linhas.forEach((l, i) => g.fillText(l, x0, topo + i * m.lh));
      c._w = m.w + (c.caixa ? pad * 2 : c.contornoEsp * 2); c._h = m.h + (c.caixa ? pad * 1.2 : c.contornoEsp * 2);
    }
    g.restore(); }
  function camadaSobre(){   // texto, emoji e desenho (por cima)
    const c = E.cache.sobreTela || (E.cache.sobreTela = tela(L, L)), g = c.getContext("2d");
    g.clearRect(0, 0, L, L); E.camadas.forEach(x => desenharCamada(g, x)); g.drawImage(E.desenho, 0, 0); return c; }

  function montar(g, final){
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, L, L);
    if(!E.fonte) return;
    const base = camadaBase(), sob = camadaSob(base);
    if(sob) g.drawImage(sob, 0, 0);
    g.drawImage(base, 0, 0);
    g.drawImage(camadaSobre(), 0, 0);
    if(final) return;
    // guia do formato, seleção e pincel (só na tela)
    if(E.formato !== "livre"){ g.save(); g.setLineDash([6, 6]); g.strokeStyle = "rgba(0,168,132,.55)"; g.lineWidth = 1.5; caminhoFormato(g, E.formato); g.stroke(); g.restore(); }
    const s = E.camadas[E.sel];
    if(s && s._w){ g.save(); g.translate(s.x, s.y); g.rotate(s.rot || 0); const w = s._w + 16, h = s._h + 12;
      g.strokeStyle = "#00a884"; g.lineWidth = 2; g.setLineDash([7, 5]); g.strokeRect(-w / 2, -h / 2, w, h); g.setLineDash([]);
      g.fillStyle = "#00a884"; g.beginPath(); g.arc(w / 2, h / 2, 11, 0, 7); g.fill();
      g.strokeStyle = "#fff"; g.lineWidth = 2; g.beginPath(); g.arc(w / 2, h / 2, 5, -2.2, 1.2); g.stroke();
      g.fillStyle = "#e53935"; g.beginPath(); g.arc(w / 2, -h / 2, 11, 0, 7); g.fill();
      g.strokeStyle = "#fff"; g.beginPath(); g.moveTo(w / 2 - 4, -h / 2 - 4); g.lineTo(w / 2 + 4, -h / 2 + 4); g.moveTo(w / 2 + 4, -h / 2 - 4); g.lineTo(w / 2 - 4, -h / 2 + 4); g.stroke();
      g.restore(); }
    if(E.cursor && ferramentaPincel()){ g.save(); g.strokeStyle = "rgba(255,255,255,.95)"; g.lineWidth = 2; g.beginPath(); g.arc(E.cursor.x, E.cursor.y, tamPincel() / 2, 0, 7); g.stroke();
      g.strokeStyle = "rgba(0,0,0,.6)"; g.lineWidth = 1; g.stroke(); g.restore(); }
  }

  let pedido = 0;
  function agendar(){ if(!E || pedido) return; pedido = requestAnimationFrame(() => { pedido = 0; desenharTela(); }); }
  function desenharTela(){ const c = $e("canvas.fge-tela"); if(!c || !E) return; montar(c.getContext("2d"), false); }
  function laco(){   // vídeo e GIF: redesenha a cada quadro enquanto o editor está aberto
    if(!E || E.rodando) return; if(!E.fonte || E.fonte.tipo === "img"){ agendar(); return; }
    E.rodando = true;
    const passo = () => { if(!E || !E.fonte || E.fonte.tipo === "img" || !document.getElementById("fge")){ if(E) E.rodando = false; return; } desenharTela(); requestAnimationFrame(passo); };
    requestAnimationFrame(passo); }

  // ---------------- ponteiro: mover camada/imagem, girar e escalar, pincéis ----------------
  const ferramentaPincel = () => ["desenhar", "borracha", "apagar", "restaurar"].includes(E.pincel.ferramenta);
  const tamPincel = () => ["apagar", "restaurar"].includes(E.pincel.ferramenta) ? E.pincel.recorte : E.pincel.tam;
  function ponto(ev){ const c = $e("canvas.fge-tela"), r = c.getBoundingClientRect(); return {x: (ev.clientX - r.left) * L / r.width, y: (ev.clientY - r.top) * L / r.height}; }
  function local(c, p){ const dx = p.x - c.x, dy = p.y - c.y, r = -(c.rot || 0); return {x: dx * Math.cos(r) - dy * Math.sin(r), y: dx * Math.sin(r) + dy * Math.cos(r)}; }
  function acharCamada(p){ for(let i = E.camadas.length - 1; i >= 0; i--){ const c = E.camadas[i]; if(!c._w) continue; const q = local(c, p);
      if(Math.abs(q.x) <= c._w / 2 + 10 && Math.abs(q.y) <= c._h / 2 + 8) return i; } return -1; }
  function alca(p){ const s = E.camadas[E.sel]; if(!s || !s._w) return ""; const q = local(s, p), w = s._w + 16, h = s._h + 12;
    if(Math.hypot(q.x - w / 2, q.y - h / 2) < 16) return "girar"; if(Math.hypot(q.x - w / 2, q.y + h / 2) < 16) return "apagar"; return ""; }
  function traco(p0, p1){
    const t = E.pincel.ferramenta;
    if(t === "desenhar" || t === "borracha"){
      const g = E.desenho.getContext("2d"); g.save(); g.globalCompositeOperation = t === "borracha" ? "destination-out" : "source-over";
      g.strokeStyle = E.pincel.cor; g.lineWidth = E.pincel.tam; g.lineCap = "round"; g.lineJoin = "round";
      g.beginPath(); g.moveTo(p0.x, p0.y); g.lineTo(p1.x + 0.01, p1.y); g.stroke(); g.restore(); E.desVer++;
    } else if(E.mascara){
      const a = paraFonte(p0.x, p0.y), b = paraFonte(p1.x, p1.y), g = E.mascara.getContext("2d");
      g.save(); g.globalCompositeOperation = t === "apagar" ? "destination-out" : "source-over"; g.strokeStyle = "#fff";
      g.lineWidth = E.pincel.recorte / E.base.escala; g.lineCap = "round"; g.lineJoin = "round";
      g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x + 0.01, b.y); g.stroke(); g.restore(); E.mascVer++;
    }
    agendar(); }
  function ligarPonteiro(c){
    c.addEventListener("pointerdown", ev => {
      if(!E.fonte || E.ocupado || E.gravacao) return; ev.preventDefault(); try { c.setPointerCapture(ev.pointerId); } catch(e){}
      const p = ponto(ev); E.ptrs.set(ev.pointerId, p);
      if(E.ptrs.size === 2){ const [a, b] = [...E.ptrs.values()], alvo = E.sel >= 0 ? E.camadas[E.sel] : E.base;
        antes(E.sel >= 0 ? "camada" : "enquadrar");
        E.gesto = {tipo: "pinca", d0: Math.hypot(b.x - a.x, b.y - a.y), a0: Math.atan2(b.y - a.y, b.x - a.x), alvo,
          tam0: alvo.tam || alvo.escala, rot0: E.sel >= 0 ? (alvo.rot || 0) : alvo.rot, cx0: (a.x + b.x) / 2, cy0: (a.y + b.y) / 2, x0: alvo.x, y0: alvo.y}; return; }
      if(ferramentaPincel()){ antes(["apagar", "restaurar"].includes(E.pincel.ferramenta) ? "mascara" + Date.now() : "desenho" + Date.now()); E.gesto = {tipo: "pincel", ult: p}; traco(p, p); return; }
      const h = alca(p);
      if(h === "apagar"){ antes("camada"); E.camadas.splice(E.sel, 1); E.sel = -1; painel(); agendar(); E.gesto = null; return; }
      if(h === "girar"){ const s = E.camadas[E.sel]; antes("camada"); E.gesto = {tipo: "girar", s, d0: Math.hypot(p.x - s.x, p.y - s.y), a0: Math.atan2(p.y - s.y, p.x - s.x), tam0: s.tam, rot0: s.rot || 0}; return; }
      const i = acharCamada(p);
      if(i >= 0){ if(E.sel !== i){ E.sel = i; const t = E.camadas[i].tipo === "emoji" ? "emoji" : "texto"; if(E.aba !== t){ E.aba = t; abas(); } painel(); }
        antes("camada"); E.gesto = {tipo: "camada", s: E.camadas[i], dx: p.x - E.camadas[i].x, dy: p.y - E.camadas[i].y}; agendar(); return; }
      if(E.sel >= 0){ E.sel = -1; painel(); }
      antes("enquadrar"); E.gesto = {tipo: "base", dx: p.x - E.base.x, dy: p.y - E.base.y}; agendar(); });
    c.addEventListener("pointermove", ev => {
      if(!E.fonte) return; const p = ponto(ev);
      if(ferramentaPincel()){ E.cursor = p; if(!E.gesto) agendar(); }
      if(!E.ptrs.has(ev.pointerId)) return; E.ptrs.set(ev.pointerId, p); const G = E.gesto; if(!G) return;
      if(G.tipo === "pinca" && E.ptrs.size >= 2){ const [a, b] = [...E.ptrs.values()], k = Math.hypot(b.x - a.x, b.y - a.y) / (G.d0 || 1), da = Math.atan2(b.y - a.y, b.x - a.x) - G.a0;
        if(G.alvo === E.base){ E.base.escala = Math.max(0.01, G.tam0 * k); E.base.rot = G.rot0 + da * 180 / Math.PI; }
        else { G.alvo.tam = Math.max(8, Math.min(600, G.tam0 * k)); G.alvo.rot = G.rot0 + da; }
        G.alvo.x = G.x0 + (a.x + b.x) / 2 - G.cx0; G.alvo.y = G.y0 + (a.y + b.y) / 2 - G.cy0; agendar(); return; }
      if(G.tipo === "pincel"){ traco(G.ult, p); G.ult = p; return; }
      if(G.tipo === "girar"){ const k = Math.hypot(p.x - G.s.x, p.y - G.s.y) / (G.d0 || 1); G.s.tam = Math.max(8, Math.min(600, G.tam0 * k)); G.s.rot = G.rot0 + Math.atan2(p.y - G.s.y, p.x - G.s.x) - G.a0; agendar(); return; }
      if(G.tipo === "camada"){ G.s.x = p.x - G.dx; G.s.y = p.y - G.dy; agendar(); return; }
      if(G.tipo === "base"){ E.base.x = p.x - G.dx; E.base.y = p.y - G.dy; agendar(); } });
    const fim = ev => { E.ptrs.delete(ev.pointerId); if(E.ptrs.size < 2 && E.gesto && E.gesto.tipo === "pinca") E.gesto = null; if(!E.ptrs.size){ const t = E.gesto && E.gesto.tipo; E.gesto = null; if(t === "girar" || t === "camada" || t === "pinca") painel(true); if(t === "base") painel(true); } };
    c.addEventListener("pointerup", fim); c.addEventListener("pointercancel", fim);
    c.addEventListener("pointerleave", () => { E.cursor = null; agendar(); });
    c.addEventListener("wheel", ev => { if(!E.fonte || E.gravacao) return; ev.preventDefault(); const k = ev.deltaY < 0 ? 1.06 : 1 / 1.06, s = E.camadas[E.sel];
      if(s){ antes("camada"); s.tam = Math.max(8, Math.min(600, s.tam * k)); } else { antes("enquadrar"); E.base.escala = Math.max(0.01, E.base.escala * k); }
      agendar(); painel(true); }, {passive: false});
    c.addEventListener("dblclick", ev => { if(E.gravacao) return; const i = acharCamada(ponto(ev)); if(i >= 0 && E.camadas[i].tipo === "texto"){ E.sel = i; E.aba = "texto"; abas(); painel(); const t = $e("#fge-txt"); if(t){ t.focus(); t.select(); } } });
  }

  // ---------------- camadas de texto e emoji ----------------
  function novoTexto(){ antes("camada" + Date.now());
    const c = {tipo: "texto", texto: "Seu texto", fonte: "montserrat", tam: 64, cor: "#ffffff", contornoCor: "#000000", contornoEsp: 7, caixa: false, caixaCor: "#000000", sombra: false, alinha: "center", x: L / 2, y: L * 0.82, rot: 0};
    E.camadas.push(c); E.sel = E.camadas.length - 1; painel(); agendar(); setTimeout(() => { const t = $e("#fge-txt"); if(t){ t.focus(); t.select(); } }, 30); }
  function novoEmoji(ch){ antes("camada" + Date.now());
    const n = E.camadas.filter(x => x.tipo === "emoji").length;
    E.camadas.push({tipo: "emoji", texto: ch, tam: 110, x: L / 2 + ((n % 3) - 1) * 70, y: L * 0.3 + Math.floor(n / 3) * 60, rot: 0, sombra: false});
    E.sel = E.camadas.length - 1;
    if(document.fonts && document.fonts.load) document.fonts.load(`110px "Noto Color Emoji"`, ch).then(agendar).catch(() => {});
    painel(); agendar(); }

  // ---------------- tirar fundo (IA) ----------------
  let fundoProm = null;
  function carregarFundo(){
    if(window.FUNDO && window.FUNDO.mascara) return Promise.resolve(window.FUNDO);
    if(fundoProm) return fundoProm;
    fundoProm = new Promise((ok, erro) => { const s = document.createElement("script"); s.src = "/fundo/fundo.js?v=2";
      s.onload = () => (window.FUNDO && window.FUNDO.mascara) ? ok(window.FUNDO) : erro(new Error("recortador não carregou"));
      s.onerror = () => { fundoProm = null; erro(new Error("não foi possível baixar o recortador")); }; document.head.appendChild(s); });
    return fundoProm; }
  function temTransparencia(c){   // imagem que já vem sem fundo (PNG recortado, figurinha) não passa pela IA
    const d = c.getContext("2d", {willReadFrequently: true}).getImageData(0, 0, c.width, c.height).data;
    let n = 0, t = 0; for(let i = 3; i < d.length; i += 4 * 7){ t++; if(d[i] < 200) n++; } return n > t * 0.02; }
  async function tirarFundo(){
    if(!E.fonte || E.fonte.tipo !== "img" || E.ocupado) return;
    E.ocupado = true; painel();
    try {
      avisar("Preparando…");
      const F = await carregarFundo();
      if(!F.modeloPronto()) avisar("Baixando o recortador (46 MB, só na primeira vez)…");
      const m = await F.mascara(E.fonte.el, p => avisar(`Baixando o recortador: ${Math.round(p * 100)}% (46 MB, só na primeira vez)`))
        .then(x => x, e => { throw e; });
      if(!E) return;
      antes("ia" + Date.now());
      const g = E.mascara.getContext("2d"); g.clearRect(0, 0, E.mascara.width, E.mascara.height); g.drawImage(m, 0, 0); E.mascVer++;
      enquadrarConteudo(); E.semFundo = true; E.opc.toast("Fundo tirado. Não gostou? Desfazer (Ctrl+Z) ou \"Pôr o fundo de volta\". Detalhes na aba Recorte.", "ok");
    } catch(err){ E && E.opc.toast("Não foi possível tirar o fundo: " + err.message, "erro"); }
    finally { if(E){ E.ocupado = false; avisar(""); painel(); agendar(); } } }

  // ---------------- painéis ----------------
  const ABAS = [["enquadrar", "Enquadrar", I.move], ["recorte", "Recorte", I.eraser], ["ajustes", "Cores", I.sliders], ["texto", "Texto", I.type], ["emoji", "Emoji", I.smile],
    ["desenhar", "Desenhar", I.brush], ["formato", "Formato", I.shapes], ["contorno", "Contorno", I.circle], ["trecho", "Trecho", I.film]];
  function abas(){
    const n = $e(".fge-abas"); if(!n) return; const t = E.fonte && E.fonte.tipo;
    n.innerHTML = ABAS.map(([id, nome, svg]) => { const off = (id === "recorte" && t && t !== "img") || (id === "trecho" && t !== "video");
      if(id === "trecho" && t !== "video") return "";
      return `<button type="button" data-aba="${id}" class="${E.aba === id ? "on" : ""}" ${off ? "disabled title='Só para imagem parada'" : ""} aria-pressed="${E.aba === id}">${ic(svg, 20)}${nome}</button>`; }).join("");
    n.style.gridTemplateColumns = `repeat(${t === "video" ? 5 : 4},1fr)`; }
  const faixa = (id, rot, min, max, passo, val, txt) => `<label class="fge-faixa"><span>${rot}</span><input type="range" data-f="${id}" min="${min}" max="${max}" step="${passo}" value="${val}"><b data-fv="${id}">${txt}</b></label>`;
  const cores = (alvo, atual) => `<div class="fge-cores">${CORES.map(c => `<button type="button" class="fge-cor${c.toLowerCase() === String(atual).toLowerCase() ? " on" : ""}" style="background:${c}" data-cor="${alvo}" data-v="${c}" aria-label="Cor ${c}"></button>`).join("")}<input type="color" data-cor-livre="${alvo}" value="${/^#[0-9a-f]{6}$/i.test(atual) ? atual : "#ffffff"}" aria-label="Outra cor"></div>`;
  const pct = v => Math.round(v * 100) + "%";

  function rotuloSalvar(){
    const salvar = $e(".fge-salvar");
    const texto = E.trecho.comSom || E.fonte?.somOrigem ? "Salvar figurinha com som" : "Salvar figurinha";
    if(salvar.textContent !== texto) salvar.innerHTML = ic(I.check, 16) + texto;
  }

  function painel(soValores){
    const p = $e(".fge-painel"); if(!p || !E) return;
    const gravacao = E.gravacao;
    const salvar = $e(".fge-salvar");
    if(!E.ocupado){
      salvar.disabled = !E.fonte || !!gravacao;
      rotuloSalvar();
    }
    $e(".fge-abas").inert = !!gravacao;
    $e(".fge-previa").inert = !!gravacao;
    $e(".fge-solte").hidden = !!E.fonte || !!gravacao;
    if(gravacao){ if(!soValores) p.innerHTML = painelGravacao(gravacao); return; }
    const t = E.fonte && E.fonte.tipo, s = E.camadas[E.sel];
    if(soValores){   // durante o arrasto: só atualiza os números, sem refazer o painel (não perde foco)
      const set = (id, v, txt) => { const i = p.querySelector(`[data-f="${id}"]`); if(i && document.activeElement !== i) i.value = v; const b = p.querySelector(`[data-fv="${id}"]`); if(b) b.textContent = txt; };
      set("zoom", E.base.escala * 100, Math.round(E.base.escala * 100) + "%"); set("giro", Math.round(E.base.rot), Math.round(E.base.rot) + "°");
      if(s) set("tam", Math.round(s.tam), Math.round(s.tam));
      return; }
    let h = "";
    if(!E.fonte){ h = `<p class="fge-dica">Escolha uma imagem, GIF ou vídeo para começar. Também dá para colar (Ctrl+V) ou arrastar o arquivo para o quadro.</p>
      <button type="button" class="fge-bt grande" data-a="escolher">${ic(I.upload)}Escolher arquivo</button>
      <button type="button" class="fge-bt grande" data-a="camera">${ic(I.camera)}Gravar com webcam</button>`; p.innerHTML = h; return; }
    if(E.aba === "enquadrar"){
      h = (t === "img" ? (E.ocupado ? `<button type="button" class="fge-bt grande" disabled>${ic(I.wand)}Tirando o fundo…</button>`
        : E.semFundo ? `<button type="button" class="fge-bt" data-a="mascara-limpa">${ic(I.rotl, 16)}Pôr o fundo de volta</button>`
        : `<button type="button" class="fge-bt grande" data-a="ia">${ic(I.wand)}Tirar fundo</button>`) : "") +
      `<h4>Posição</h4><p class="fge-dica">Arraste a imagem no quadro. Roda do mouse ou pinça (dois dedos) dá zoom e gira.</p>
      <div class="fge-linha"><button type="button" class="fge-bt" data-a="encaixar">Inteira</button><button type="button" class="fge-bt" data-a="cobrir">Preencher</button><button type="button" class="fge-bt" data-a="centralizar">Centralizar</button></div>
      ${faixa("zoom", "Zoom", 2, 800, 1, Math.min(800, E.base.escala * 100), Math.round(E.base.escala * 100) + "%")}
      ${faixa("giro", "Girar", -180, 180, 1, Math.round(E.base.rot), Math.round(E.base.rot) + "°")}
      <div class="fge-linha"><button type="button" class="fge-bt" data-a="rotl">${ic(I.rotl, 16)}90°</button><button type="button" class="fge-bt" data-a="rotr">${ic(I.rotr, 16)}90°</button>
        <button type="button" class="fge-bt${E.base.fh ? " on" : ""}" data-a="fh">${ic(I.fliph, 16)}Espelhar</button><button type="button" class="fge-bt${E.base.fv ? " on" : ""}" data-a="fv">${ic(I.flipv, 16)}Virar</button></div>
      <div class="fge-linha"><button type="button" class="fge-bt" data-a="escolher">${ic(I.upload, 16)}Trocar arquivo</button>
        <button type="button" class="fge-bt" data-a="camera">${ic(I.camera, 16)}Gravar com webcam</button></div>`;
    } else if(E.aba === "recorte"){
      const f = E.pincel.ferramenta;
      h = `<h4>Tirar o fundo</h4><button type="button" class="fge-bt grande" data-a="ia" ${E.ocupado ? "disabled" : ""}>${ic(I.wand)}Tirar fundo automático</button>
      <p class="fge-dica">Roda no seu navegador. Na primeira vez baixa 46 MB; depois leva alguns segundos.</p>
      <h4>Ajuste à mão</h4><div class="fge-linha">
        <button type="button" class="fge-bt${f === "mover" ? " on" : ""}" data-ferr="mover">${ic(I.move, 16)}Mover</button>
        <button type="button" class="fge-bt${f === "apagar" ? " on" : ""}" data-ferr="apagar">${ic(I.eraser, 16)}Apagar</button>
        <button type="button" class="fge-bt${f === "restaurar" ? " on" : ""}" data-ferr="restaurar">${ic(I.restore, 16)}Restaurar</button></div>
      ${faixa("recorte", "Pincel", 4, 120, 1, E.pincel.recorte, E.pincel.recorte)}
      <p class="fge-dica">Apagar some com partes da foto; Restaurar traz de volta o que a IA tirou demais.</p>
      <button type="button" class="fge-bt" data-a="mascara-limpa">${ic(I.rotl, 16)}Voltar a foto inteira</button>`;
    } else if(E.aba === "ajustes"){
      const a = E.ajustes;
      h = `<h4>Filtros</h4><div class="fge-filtros">${FILTROS.map(([n, b, c, s2], i) => `<button type="button" data-filtro="${i}" class="${Math.abs(a.brilho - b) < .01 && Math.abs(a.contraste - c) < .01 && Math.abs(a.saturacao - s2) < .01 ? "on" : ""}"><canvas width="64" height="64" data-mini="${i}"></canvas>${n}</button>`).join("")}</div>
      <h4>Ajuste fino</h4>${faixa("brilho", "Brilho", 0, 200, 1, Math.round(a.brilho * 100), pct(a.brilho))}${faixa("contraste", "Contraste", 0, 200, 1, Math.round(a.contraste * 100), pct(a.contraste))}${faixa("saturacao", "Saturação", 0, 300, 1, Math.round(a.saturacao * 100), pct(a.saturacao))}`;
    } else if(E.aba === "texto"){
      const c = s && s.tipo === "texto" ? s : null;
      h = `<button type="button" class="fge-bt grande" data-a="novo-texto">${ic(I.plus)}Adicionar texto</button>`;
      if(c){ h += `<textarea id="fge-txt" maxlength="200" aria-label="Texto">${escH(c.texto)}</textarea>
        <h4>Fonte</h4><div class="fge-fontes">${FONTES.map(([id, nome, peso]) => `<button type="button" data-fonte="${id}" class="${c.fonte === id ? "on" : ""}" style="font-family:'FGE ${nome}';font-weight:${peso}">${nome}</button>`).join("")}</div>
        ${faixa("tam", "Tamanho", 12, 300, 1, Math.round(c.tam), Math.round(c.tam))}
        <h4>Cor do texto</h4>${cores("cor", c.cor)}
        <h4>Contorno das letras</h4>${faixa("contornoEsp", "Espessura", 0, 20, 1, c.contornoEsp, c.contornoEsp)}${cores("contornoCor", c.contornoCor)}
        <div class="fge-linha"><button type="button" class="fge-bt${c.caixa ? " on" : ""}" data-a="caixa">Fundo atrás</button><button type="button" class="fge-bt${c.sombra ? " on" : ""}" data-a="sombra-txt">Sombra</button>
          <div class="fge-seg" role="group" aria-label="Alinhamento">${[["left", "Esq."], ["center", "Centro"], ["right", "Dir."]].map(([v, n]) => `<button type="button" data-alinha="${v}" class="${(c.alinha || "center") === v ? "on" : ""}">${n}</button>`).join("")}</div></div>
        ${c.caixa ? `<h4>Cor do fundo</h4>${cores("caixaCor", c.caixaCor)}` : ""}`; }
      else h += `<p class="fge-dica">Toque num texto do quadro para editar. Dois cliques também abrem o texto.</p>`;
      if(s) h += acoesCamada();
    } else if(E.aba === "emoji"){
      const c = s && s.tipo === "emoji" ? s : null;
      h = `<div class="fge-emojis">${segmentar(EMOJIS).filter(x => x.trim()).map(x => `<button type="button" data-emoji="${x}" aria-label="${x}">${x}</button>`).join("")}</div>
      <label class="fge-faixa" style="grid-template-columns:86px 1fr"><span>Outro</span><input type="text" id="fge-emoji-livre" maxlength="8" placeholder="Cole um emoji" style="padding:6px 8px;border:1px solid var(--borda,#ddd);border-radius:8px;background:var(--painel,#fff);color:var(--texto,#111)"></label>`;
      if(c) h += `${faixa("tam", "Tamanho", 20, 400, 1, Math.round(c.tam), Math.round(c.tam))}<div class="fge-linha"><button type="button" class="fge-bt${c.sombra ? " on" : ""}" data-a="sombra-txt">Sombra</button></div>` + acoesCamada();
    } else if(E.aba === "desenhar"){
      const f = E.pincel.ferramenta;
      h = `<div class="fge-linha"><button type="button" class="fge-bt${f === "mover" ? " on" : ""}" data-ferr="mover">${ic(I.move, 16)}Mover</button>
        <button type="button" class="fge-bt${f === "desenhar" ? " on" : ""}" data-ferr="desenhar">${ic(I.brush, 16)}Pincel</button>
        <button type="button" class="fge-bt${f === "borracha" ? " on" : ""}" data-ferr="borracha">${ic(I.eraser, 16)}Borracha</button></div>
      <h4>Cor</h4>${cores("pincel", E.pincel.cor)}${faixa("pincelTam", "Espessura", 2, 80, 1, E.pincel.tam, E.pincel.tam)}
      <button type="button" class="fge-bt perigo" data-a="limpar-desenho">${ic(I.trash, 16)}Apagar todo o desenho</button>`;
    } else if(E.aba === "formato"){
      h = `<h4>Formato da figurinha</h4><div class="fge-formas">${FORMATOS.map(([id, n]) => `<button type="button" data-formato="${id}" class="${E.formato === id ? "on" : ""}"><canvas width="44" height="44" data-forma="${id}"></canvas>${n}</button>`).join("")}</div>
      <p class="fge-dica">O formato corta a imagem (o texto e o desenho ficam por cima, sem corte).</p>`;
    } else if(E.aba === "contorno"){
      h = `<div class="fge-linha"><button type="button" class="fge-bt${E.contorno.on ? " on" : ""}" data-a="contorno">Contorno</button><button type="button" class="fge-bt${E.sombra ? " on" : ""}" data-a="sombra">Sombra</button></div>
      ${E.contorno.on ? `${faixa("contornoFig", "Espessura", 2, 40, 1, E.contorno.esp, E.contorno.esp)}<h4>Cor do contorno</h4>${cores("contornoFig", E.contorno.cor)}` : ""}
      <p class="fge-dica">O contorno segue o recorte (com o fundo tirado, fica em volta da pessoa ou do objeto), como nas figurinhas do WhatsApp.</p>`;
    } else if(E.aba === "trecho" && t === "video"){
      const dur = E.fonte.dur || 0, maxIni = Math.max(0, dur - 0.3);
      h = `<p class="fge-dica">Escolha o pedaço do vídeo (até ${VID_MAX} s). A prévia toca só esse trecho.</p>
      ${faixa("ini", "Começa em", 0, maxIni.toFixed(1), 0.1, E.trecho.ini, seg(E.trecho.ini))}
      ${faixa("dur", "Duração", 0.5, Math.max(0.5, Math.min(VID_MAX, dur - E.trecho.ini)).toFixed(1), 0.1, E.trecho.dur, seg(E.trecho.dur))}
      <label class="fge-linha"><input type="checkbox" data-incluir-som ${E.trecho.comSom ? "checked" : ""}>Incluir o som deste trecho</label>
      <div class="fge-linha"><button type="button" class="fge-bt" data-a="tocar">${E.fonte.el.paused ? ic(I.play, 16) + "Tocar" : ic(I.pause, 16) + "Pausar"}</button><span class="fge-dica" id="fge-tempo"></span></div>`;
    }
    p.innerHTML = h;
    p.querySelectorAll("canvas[data-forma]").forEach(c => { const g = c.getContext("2d"); g.scale(44 / L, 44 / L); g.fillStyle = "#00a884"; if(c.dataset.forma === "livre"){ g.globalAlpha = .35; g.fillRect(40, 40, L - 80, L - 80); } else { caminhoFormato(g, c.dataset.forma, 30); g.fill(); } });
    if(E.aba === "ajustes") miniaturasFiltros();
    if(E.aba === "trecho") atualizarTempo();
    const lona = $e("canvas.fge-tela"); if(lona) lona.classList.toggle("pincel", ferramentaPincel());
  }
  const seg = v => (Math.round(v * 10) / 10).toFixed(1).replace(".", ",") + " s";
  function atualizarTempo(){ const t = $e("#fge-tempo"); if(t && E.fonte && E.fonte.tipo === "video") t.textContent = seg(Math.max(0, E.fonte.el.currentTime - E.trecho.ini)) + " de " + seg(E.trecho.dur); }
  const acoesCamada = () => `<div class="fge-linha"><button type="button" class="fge-bt" data-a="duplicar">${ic(I.copy, 16)}Duplicar</button><button type="button" class="fge-bt" data-a="frente">${ic(I.up, 16)}Para frente</button><button type="button" class="fge-bt perigo" data-a="remover-camada">${ic(I.trash, 16)}Remover</button></div>`;
  function miniaturasFiltros(){
    if(!E.fonte) return;
    const amostra = tela(64, 64), ga = amostra.getContext("2d"), f = E.fonte, k = 64 / Math.max(f.w, f.h);
    ga.drawImage(f.tipo === "img" ? fonteRecortada() : f.el, (64 - f.w * k) / 2, (64 - f.h * k) / 2, f.w * k, f.h * k);
    const base = ga.getImageData(0, 0, 64, 64);
    $e(".fge-painel").querySelectorAll("canvas[data-mini]").forEach(c => { const [, br, ct, s] = FILTROS[+c.dataset.mini];
      const g = c.getContext("2d"), id = new ImageData(new Uint8ClampedArray(base.data), 64, 64), d = id.data;
      const m = [0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s, 0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s, 0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s], cl = v => v < 0 ? 0 : v > 1 ? 1 : v;
      for(let i = 0; i < d.length; i += 4){ const r = cl((d[i] / 255 * br - .5) * ct + .5), gg = cl((d[i + 1] / 255 * br - .5) * ct + .5), b = cl((d[i + 2] / 255 * br - .5) * ct + .5);
        d[i] = cl(r * m[0] + gg * m[1] + b * m[2]) * 255; d[i + 1] = cl(r * m[3] + gg * m[4] + b * m[5]) * 255; d[i + 2] = cl(r * m[6] + gg * m[7] + b * m[8]) * 255; }
      g.putImageData(id, 0, 0); }); }

  function ligarPainel(p){
    p.addEventListener("change", ev => {
      if(ev.target.matches("[data-som-pc]") && E?.gravacao?.fase === "configurar") E.gravacao.som = ev.target.checked;
      if(ev.target.matches("[data-incluir-som]") && E?.fonte?.tipo === "video"){
        antes("som" + Date.now());
        E.trecho.comSom = ev.target.checked;
        rotuloSalvar();
      }
    });
    p.addEventListener("click", ev => {
      const b = ev.target.closest("button"); if(!b || b.disabled || !E) return;
      const s = E.camadas[E.sel], d = b.dataset;
      const g = E.gravacao;
      if(g){
        if(d.a === "cancelar-gravacao") return fecharGravacao();
        if(d.a === "gravar" && g.fase === "configurar") return gravar(g);
        if(d.a === "parar-gravacao") return pararGravacao(g);
        if(d.a === "usar-gravacao") return usarGravacao(g);
        return;
      }
      if(d.ferr){ E.pincel.ferramenta = d.ferr; painel(); agendar(); return; }
      if(d.emoji){ novoEmoji(d.emoji); return; }
      if(d.fonte && s){ antes("camada"); s.fonte = d.fonte; painel(); agendar(); return; }
      if(d.alinha && s){ antes("camada"); s.alinha = d.alinha; painel(); agendar(); return; }
      if(d.filtro !== undefined){ antes("ajustes"); const [, br, ct, sat] = FILTROS[+d.filtro]; E.ajustes = {brilho: br, contraste: ct, saturacao: sat}; painel(); agendar(); return; }
      if(d.formato){ antes("formato"); E.formato = d.formato; E.cache.formato = null; painel(); agendar(); return; }
      if(d.cor){ mudarCor(d.cor, d.v); return; }
      const a = d.a; if(!a) return;
      if(a === "camera") return abrirGravacao();
      if(a === "escolher") return escolher();
      if(a === "encaixar") return encaixar(false);
      if(a === "cobrir") return encaixar(true);
      if(a === "centralizar"){ antes("enquadrar"); E.base.x = L / 2; E.base.y = L / 2; agendar(); return; }
      if(a === "rotl" || a === "rotr"){ antes("enquadrar"); E.base.rot = ((Math.round(E.base.rot / 90) * 90 + (a === "rotl" ? -90 : 90) + 540) % 360) - 180; painel(); agendar(); return; }
      if(a === "fh" || a === "fv"){ antes("enquadrar"); E.base[a] = !E.base[a]; painel(); agendar(); return; }
      if(a === "ia") return tirarFundo();
      if(a === "mascara-limpa" && E.mascara){ antes("mascara"); E.semFundo = false; setTimeout(() => E && painel(), 0); const g = E.mascara.getContext("2d"); g.globalCompositeOperation = "source-over"; g.fillStyle = "#fff"; g.fillRect(0, 0, E.mascara.width, E.mascara.height); E.mascVer++; agendar(); return; }
      if(a === "novo-texto") return novoTexto();
      if(a === "caixa" && s){ antes("camada"); s.caixa = !s.caixa; painel(); agendar(); return; }
      if(a === "sombra-txt" && s){ antes("camada"); s.sombra = !s.sombra; painel(); agendar(); return; }
      if(a === "duplicar" && s){ antes("camada" + Date.now()); const c = JSON.parse(JSON.stringify(s)); c.x += 24; c.y += 24; E.camadas.push(c); E.sel = E.camadas.length - 1; painel(); agendar(); return; }
      if(a === "frente" && s){ antes("camada"); E.camadas.splice(E.sel, 1); E.camadas.push(s); E.sel = E.camadas.length - 1; agendar(); return; }
      if(a === "remover-camada" && s){ antes("camada" + Date.now()); E.camadas.splice(E.sel, 1); E.sel = -1; painel(); agendar(); return; }
      if(a === "limpar-desenho"){ antes("desenho" + Date.now()); E.desenho.getContext("2d").clearRect(0, 0, L, L); E.desVer++; agendar(); return; }
      if(a === "contorno"){ antes("contorno"); E.contorno.on = !E.contorno.on; painel(); agendar(); return; }
      if(a === "sombra"){ antes("contorno"); E.sombra = !E.sombra; painel(); agendar(); return; }
      if(a === "tocar" && E.fonte.tipo === "video"){ const v = E.fonte.el; if(v.paused) v.play().catch(() => {}); else v.pause(); painel(); return; }
    });
    p.addEventListener("input", ev => {
      const i = ev.target; if(!E) return; const s = E.camadas[E.sel];
      if(i.id === "fge-txt" && s){ antes("texto"); s.texto = i.value || ""; agendar(); return; }
      if(i.id === "fge-emoji-livre"){ const ch = segmentar(i.value.trim())[0]; if(ch && /\p{Extended_Pictographic}|\p{Regional_Indicator}/u.test(ch)){ i.value = ""; novoEmoji(ch); } return; }
      if(i.dataset.corLivre){ mudarCor(i.dataset.corLivre, i.value, true); return; }
      const f = i.dataset.f; if(!f) return; const v = +i.value, out = p.querySelector(`[data-fv="${f}"]`);
      if(f === "zoom"){ antes("enquadrar"); E.base.escala = v / 100; out.textContent = Math.round(v) + "%"; }
      else if(f === "giro"){ antes("enquadrar"); E.base.rot = v; out.textContent = v + "°"; }
      else if(["brilho", "contraste", "saturacao"].includes(f)){ antes("ajustes"); E.ajustes[f] = v / 100; out.textContent = Math.round(v) + "%"; p.querySelectorAll("[data-filtro]").forEach(x => x.classList.remove("on")); }
      else if(f === "tam" && s){ antes("camada"); s.tam = v; out.textContent = v; }
      else if(f === "contornoEsp" && s){ antes("camada"); s.contornoEsp = v; out.textContent = v; }
      else if(f === "recorte"){ E.pincel.recorte = v; out.textContent = v; }
      else if(f === "pincelTam"){ E.pincel.tam = v; out.textContent = v; }
      else if(f === "contornoFig"){ antes("contorno"); E.contorno.esp = v; out.textContent = v; }
      else if(f === "ini"){ antes("trecho"); E.trecho.ini = v; E.trecho.dur = Math.min(E.trecho.dur, Math.max(0.5, (E.fonte.dur || VID_MAX) - v)); out.textContent = seg(v);
        const dd = p.querySelector('[data-f="dur"]'); if(dd){ dd.max = Math.max(0.5, Math.min(VID_MAX, (E.fonte.dur || VID_MAX) - v)).toFixed(1); dd.value = E.trecho.dur; p.querySelector('[data-fv="dur"]').textContent = seg(E.trecho.dur); }
        E.fonte.el.currentTime = v; E.fonte.el.play().catch(() => {}); }
      else if(f === "dur"){ antes("trecho"); E.trecho.dur = v; out.textContent = seg(v); }
      agendar(); });
  }
  function mudarCor(alvo, v, livre){
    const s = E.camadas[E.sel];
    if(alvo === "pincel") E.pincel.cor = v;
    else if(alvo === "contornoFig"){ antes("contorno"); E.contorno.cor = v; }
    else if(s){ antes("camada" + alvo); s[alvo] = v; }
    if(!livre) painel(); else document.querySelectorAll(`#fge [data-cor="${alvo}"]`).forEach(b => b.classList.toggle("on", b.dataset.v.toLowerCase() === v.toLowerCase()));
    agendar(); }

  // ---------------- salvar ----------------
  const paraPng = c => new Promise((ok, erro) => c.toBlob(b => b ? ok(b) : erro(new Error("não foi possível gerar a imagem")), "image/png"));
  async function salvar(){
    if(!E || !E.fonte || E.ocupado || E.gravacao) return;
    const bt = $e(".fge-salvar"), txt = bt.innerHTML; bt.disabled = true; E.ocupado = true;
    const nome = ($e("#fge-nome").value || "").trim().slice(0, 60), arqNome = (E.fonte.arquivo && E.fonte.arquivo.name || "figurinha").slice(0, 80);
    const sel = E.sel; E.sel = -1;
    try {
      let r;
      if(E.fonte.tipo === "img"){
        bt.textContent = "Salvando…";
        const c = tela(L, L); montar(c.getContext("2d"), true);
        const qs = new URLSearchParams({modo: "inteira", x: 0, y: 0, lado: 0, nome: arqNome, rotulo: nome});
        r = await fetch("/api/figurinhas/criar?" + qs, {method: "POST", headers: {"X-Painel": "1", "Content-Type": "application/octet-stream"}, body: await paraPng(c)});
      } else {
        bt.textContent = E.fonte.tipo === "video" ? "Convertendo o vídeo…" : "Montando a animação…";
        const partes = [["fonte", E.fonte.arquivo]];
        const fm = telaFormato(); if(fm) partes.push(["mascara", await paraPng(fm)]);
        const base = camadaBase(), sob = camadaSob(base); if(sob) partes.push(["sob", await paraPng(sob)]);
        if(E.camadas.length || E.desVer){ partes.push(["sobre", await paraPng(camadaSobre())]); }
        const cfg = {w: E.fonte.w, h: E.fonte.h, base: E.base, ajustes: E.ajustes, trecho: E.fonte.tipo === "video" ? {inicio: E.trecho.ini, duracao: E.trecho.dur} : null,
          com_som: !!E.trecho.comSom, som_origem: E.fonte.somOrigem || "",
          nome: arqNome, rotulo: nome, partes: partes.map(([n, b]) => ({nome: n, tam: b.size}))};
        const j = new TextEncoder().encode(JSON.stringify(cfg)), cab = new Uint8Array(8);
        cab.set([70, 71, 67, 49]); new DataView(cab.buffer).setUint32(4, j.length);
        r = await fetch("/api/figurinhas/compor", {method: "POST", headers: {"X-Painel": "1", "Content-Type": "application/octet-stream"}, body: new Blob([cab, j, ...partes.map(x => x[1])])});
      }
      if(E.opc.exigeLogin && E.opc.exigeLogin(r)) throw new Error("login");
      let j = {}; try { j = await r.json(); } catch(e){}
      if(!r.ok || !j.success) throw new Error(j.erro || ("HTTP " + r.status));
      const enviar = !!($e("#fge-enviar") && $e("#fge-enviar").checked);
      E.mudou = false; fechar(true);
      if(typeof E_opc_salvo === "function") E_opc_salvo(j, enviar);
    } catch(err){
      if(E){ E.sel = sel; E.opc.toast("Não foi possível salvar: " + err.message, "erro"); bt.innerHTML = txt; bt.disabled = false; agendar(); }
    } finally { if(E) E.ocupado = false; } }
  let E_opc_salvo = null;

  // ---------------- abrir / fechar ----------------
  const entrada = document.createElement("input"); entrada.type = "file"; entrada.hidden = true; entrada.accept = TIPOS_IMG.concat(TIPOS_VID).join(",");
  entrada.addEventListener("change", () => { const f = entrada.files && entrada.files[0]; entrada.value = ""; if(f) carregar(f); });
  function escolher(){ if(E?.gravacao) return; if(!entrada.isConnected) document.body.appendChild(entrada); entrada.click(); }
  function teclas(ev){
    if(!E || !document.getElementById("fge")) return;
    const emCampo = /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName);
    if(ev.key === "Escape"){ ev.preventDefault(); ev.stopPropagation(); E.gravacao ? fecharGravacao() : fechar(); return; }
    if(E.gravacao) return;
    if(emCampo) return;
    const ctrl = ev.ctrlKey || ev.metaKey;
    if(ctrl && ev.key.toLowerCase() === "z"){ ev.preventDefault(); ev.shiftKey ? refazer() : desfazer(); return; }
    if(ctrl && ev.key.toLowerCase() === "y"){ ev.preventDefault(); refazer(); return; }
    const s = E.camadas[E.sel];
    if(s && (ev.key === "Delete" || ev.key === "Backspace")){ ev.preventDefault(); antes("camada" + Date.now()); E.camadas.splice(E.sel, 1); E.sel = -1; painel(); agendar(); return; }
    const passo = ev.shiftKey ? 10 : 2, mv = {ArrowLeft: [-passo, 0], ArrowRight: [passo, 0], ArrowUp: [0, -passo], ArrowDown: [0, passo]}[ev.key];
    if(mv && E.fonte){ ev.preventDefault(); const alvo = s || E.base; antes(s ? "camada" : "enquadrar"); alvo.x += mv[0]; alvo.y += mv[1]; agendar(); } }
  function colar(ev){ if(!E || !document.getElementById("fge")) return; if(/^(INPUT|TEXTAREA)$/.test(ev.target.tagName)) return;
    const f = [...(ev.clipboardData && ev.clipboardData.files || [])][0]; if(!f) return; ev.preventDefault(); ev.stopPropagation(); carregar(f); }
  function tamanhoPalco(){ const esq = $e(".fge-esq"), p = $e(".fge-palco"); if(!esq || !p) return;
    const lado = Math.max(220, Math.min(560, esq.clientWidth - 28, (innerWidth <= 820 ? innerHeight * 0.55 : esq.clientHeight - 70)));
    p.style.setProperty("--lado", Math.floor(lado) + "px"); }

  function fechar(forcado){
    if(!E) return;
    if(!forcado && E.mudou && !confirm("Sair sem salvar a figurinha?")) return;
    liberarGravacao(); liberarFonte(); const n = document.getElementById("fge"); if(n) n.remove();
    document.removeEventListener("keydown", teclas, true); document.removeEventListener("paste", colar, true); removeEventListener("resize", tamanhoPalco); removeEventListener("pagehide", encerrarCaptura);
    const depois = forcado ? null : E.opc.aoCancelar; E = null; if(depois) setTimeout(depois, 0); }

  function encerrarCaptura(){ if(E?.gravacao) fecharGravacao(); }

  function abrir(arquivo, opc){
    if(E) fechar(true);
    estilo(); carregarFontes();
    E = novoEstado(); E.opc = Object.assign({toast: (m) => alert(m)}, opc || {}); E_opc_salvo = E.opc.aoSalvar || null;
    const n = document.createElement("div"); n.id = "fge";
    n.innerHTML = `<div class="fge-cx" role="dialog" aria-modal="true" aria-label="Editor de figurinha">
      <div class="fge-topo"><button type="button" class="fge-ib" data-a="fechar" title="Fechar (Esc)">${ic(I.x)}</button><div class="fge-tit">Editor de figurinha</div>
        <button type="button" class="fge-ib" data-a="desfazer" title="Desfazer (Ctrl+Z)" disabled>${ic(I.undo)}</button><button type="button" class="fge-ib" data-a="refazer" title="Refazer (Ctrl+Y)" disabled>${ic(I.redo)}</button>
        <button type="button" class="fge-salvar" data-a="salvar" disabled>${ic(I.check, 16)}Salvar figurinha</button></div>
      <div class="fge-corpo"><div class="fge-esq">
        <div class="fge-palco xadrez"><canvas class="fge-tela" width="${L}" height="${L}" aria-label="Figurinha: arraste para posicionar"></canvas>
          <div class="fge-solte" data-a="escolher">${ic(I.upload, 30)}<span>Escolha uma imagem, GIF ou vídeo<br>cole (Ctrl+V) ou arraste para cá</span><small>Imagem até 10 MB · vídeo até 64 MB</small></div>
          <video class="fge-camera" aria-label="Prévia da gravação" playsinline hidden></video>
          <div class="fge-prog" hidden><i></i><span></span></div></div>
        <div class="fge-previa">Ver em: <div class="fge-seg" role="group" aria-label="Fundo da prévia"><button type="button" data-prev="xadrez" class="on">Transparente</button><button type="button" data-prev="claro">Claro</button><button type="button" data-prev="escuro">Escuro</button></div></div>
      </div><div class="fge-dir"><nav class="fge-abas" aria-label="Ferramentas"></nav><div class="fge-painel"></div>
        <div class="fge-rodape"><input type="text" id="fge-nome" maxlength="60" placeholder="Nome (opcional, para achar depois)" autocomplete="off">
          ${E.opc.podeEnviar ? `<label><input type="checkbox" id="fge-enviar" checked>Enviar nesta conversa depois de salvar</label>` : ""}</div></div></div></div>`;
    document.body.appendChild(n);
    if(E.opc.nome) $e("#fge-nome").value = E.opc.nome;
    n.addEventListener("click", ev => { const b = ev.target.closest("[data-a],[data-prev],[data-aba]"); if(!b || !E) return;
      if(b.closest(".fge-painel")) return;   // o painel tem o próprio tratamento
      if(b.dataset.prev){ E.fundoPrevia = b.dataset.prev; const p = $e(".fge-palco"); p.classList.remove("xadrez", "claro", "escuro"); p.classList.add(b.dataset.prev);
        n.querySelectorAll("[data-prev]").forEach(x => x.classList.toggle("on", x === b)); return; }
      if(b.dataset.aba){ if(b.disabled) return; E.aba = b.dataset.aba; if(!["desenhar", "recorte"].includes(E.aba)) E.pincel.ferramenta = "mover"; abas(); painel(); agendar(); return; }
      const a = b.dataset.a;
      if(a === "fechar") return fechar();
      if(E.gravacao) return;
      if(a === "desfazer") return desfazer(); if(a === "refazer") return refazer();
      if(a === "salvar") return salvar(); if(a === "escolher") return escolher(); });
    n.addEventListener("mousedown", ev => { if(ev.target === n) fechar(); });
    const palco = $e(".fge-palco");
    palco.addEventListener("dragover", ev => { if(ev.dataTransfer && ev.dataTransfer.types.includes("Files")) ev.preventDefault(); });
    palco.addEventListener("drop", ev => { ev.preventDefault(); const f = ev.dataTransfer.files && ev.dataTransfer.files[0]; if(f) carregar(f); });
    ligarPonteiro($e("canvas.fge-tela")); ligarPainel($e(".fge-painel"));
    document.addEventListener("keydown", teclas, true); document.addEventListener("paste", colar, true); addEventListener("resize", tamanhoPalco); addEventListener("pagehide", encerrarCaptura);
    abas(); painel(); tamanhoPalco(); requestAnimationFrame(tamanhoPalco);
    if(arquivo) carregar(arquivo);
  }

  window.FGEDITOR = {abrir, fechar, aberto: () => !!E};
})();
