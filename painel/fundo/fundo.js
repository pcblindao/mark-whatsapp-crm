// [figurinhas-fundo] Tirar o fundo e pôr borda branca, no navegador de quem usa (o servidor só entrega os arquivos).
// Modelo ISNet (DIS, licença Apache 2.0) em 8 bits, rodando com o onnxruntime-web (MIT) em WebAssembly, 1 linha de execução.
// Carregado só quando alguém pede "Tirar fundo": nada disso pesa na abertura do painel.
(() => {
  "use strict";
  const BASE = "/fundo/";
  const MODELO = BASE + "isnet-q.onnx?v=1";
  const LADO = 1024;               // entrada do ISNet
  const SAIDA_MAX = 1024;          // a figurinha final é 512x512; 1024 dá folga para o recorte
  let ortPromessa = null, sessaoPromessa = null;

  function carregarOrt(){
    if(window.ort) return Promise.resolve(window.ort);
    if(ortPromessa) return ortPromessa;
    ortPromessa = new Promise((ok, erro) => {
      const s = document.createElement("script");
      s.src = BASE + "ort.wasm.min.js?v=1.31.1";
      s.onload = () => window.ort ? ok(window.ort) : erro(new Error("onnxruntime não carregou"));
      s.onerror = () => { ortPromessa = null; erro(new Error("não foi possível baixar o motor de recorte")); };
      document.head.appendChild(s);
    });
    return ortPromessa;
  }

  async function baixarModelo(progresso){
    const r = await fetch(MODELO, {credentials: "same-origin"});
    if(!r.ok) throw new Error("modelo indisponível (HTTP " + r.status + ")");
    const total = +r.headers.get("Content-Length") || 46360717;
    if(!r.body || !r.body.getReader) return new Uint8Array(await r.arrayBuffer());
    const leitor = r.body.getReader(), partes = [];
    let recebido = 0;
    for(;;){
      const {done, value} = await leitor.read();
      if(done) break;
      partes.push(value); recebido += value.length;
      if(progresso) progresso(Math.min(1, recebido / total));
    }
    const tudo = new Uint8Array(recebido);
    let p = 0; for(const x of partes){ tudo.set(x, p); p += x.length; }
    return tudo;
  }

  function sessao(progresso){
    if(sessaoPromessa) return sessaoPromessa;
    sessaoPromessa = (async () => {
      const ort = await carregarOrt();
      ort.env.wasm.wasmPaths = BASE;
      ort.env.wasm.numThreads = 1;      // sem SharedArrayBuffer na página; uma linha basta
      ort.env.wasm.proxy = false;       // a política da página não libera worker
      const bytes = await baixarModelo(progresso);
      return ort.InferenceSession.create(bytes, {executionProviders: ["wasm"], graphOptimizationLevel: "all"});
    })();
    sessaoPromessa.catch(() => { sessaoPromessa = null; });
    return sessaoPromessa;
  }

  function tela(w, h){ const c = document.createElement("canvas"); c.width = w; c.height = h; return c; }

  // Imagem (File/Blob/HTMLImageElement/ImageBitmap) -> canvas na orientação certa, lado maior até SAIDA_MAX
  async function paraCanvas(fonte){
    let bmp = fonte;
    if(fonte instanceof Blob) bmp = await createImageBitmap(fonte, {imageOrientation: "from-image"});
    const w0 = bmp.naturalWidth || bmp.width, h0 = bmp.naturalHeight || bmp.height;
    const k = Math.min(1, SAIDA_MAX / Math.max(w0, h0));
    const c = tela(Math.max(1, Math.round(w0 * k)), Math.max(1, Math.round(h0 * k)));
    const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(bmp, 0, 0, c.width, c.height);
    if(bmp !== fonte && bmp.close) bmp.close();
    return c;
  }

  // Máscara do ISNet (0..255) no tamanho do canvas
  async function mascara(c, progresso){
    const s = await sessao(progresso);
    const ort = window.ort;
    const ent = tela(LADO, LADO), ge = ent.getContext("2d", {willReadFrequently: true});
    ge.imageSmoothingQuality = "high"; ge.drawImage(c, 0, 0, LADO, LADO);
    const px = ge.getImageData(0, 0, LADO, LADO).data, N = LADO * LADO;
    let mx = 1; for(let i = 0; i < px.length; i += 4){ if(px[i] > mx) mx = px[i]; if(px[i + 1] > mx) mx = px[i + 1]; if(px[i + 2] > mx) mx = px[i + 2]; }
    const t = new Float32Array(3 * N);
    for(let i = 0, j = 0; j < N; i += 4, j++){   // como no rembg: /max, -0,5, desvio 1
      t[j] = px[i] / mx - 0.5; t[N + j] = px[i + 1] / mx - 0.5; t[2 * N + j] = px[i + 2] / mx - 0.5;
    }
    const nome = s.inputNames[0];
    const r = await s.run({[nome]: new ort.Tensor("float32", t, [1, 3, LADO, LADO])});
    const sai = r[s.outputNames[0]].data;
    let mn = Infinity, mxo = -Infinity; for(let i = 0; i < N; i++){ const v = sai[i]; if(v < mn) mn = v; if(v > mxo) mxo = v; }
    const esc = mxo - mn > 1e-6 ? 255 / (mxo - mn) : 0;
    const m = tela(LADO, LADO), gm = m.getContext("2d"), id = gm.createImageData(LADO, LADO);
    for(let i = 0, j = 0; j < N; i += 4, j++){ const v = (sai[j] - mn) * esc; id.data[i] = id.data[i + 1] = id.data[i + 2] = 255; id.data[i + 3] = v; }
    gm.putImageData(id, 0, 0);
    const final = tela(c.width, c.height), gf = final.getContext("2d");
    gf.imageSmoothingQuality = "high"; gf.drawImage(m, 0, 0, c.width, c.height);
    return final;
  }

  // Recorta as sobras transparentes, com margem
  function aparar(c, margem){
    const g = c.getContext("2d", {willReadFrequently: true}), d = g.getImageData(0, 0, c.width, c.height).data;
    let x0 = c.width, y0 = c.height, x1 = -1, y1 = -1;
    for(let y = 0; y < c.height; y++) for(let x = 0; x < c.width; x++) if(d[(y * c.width + x) * 4 + 3] > 24){
      if(x < x0) x0 = x; if(x > x1) x1 = x; if(y < y0) y0 = y; if(y > y1) y1 = y; }
    if(x1 < 0) return c;
    x0 = Math.max(0, x0 - margem); y0 = Math.max(0, y0 - margem);
    x1 = Math.min(c.width - 1, x1 + margem); y1 = Math.min(c.height - 1, y1 + margem);
    const r = tela(x1 - x0 + 1, y1 - y0 + 1); r.getContext("2d").drawImage(c, -x0, -y0);
    return r;
  }

  // Borda de figurinha: silhueta engrossada em `cor`, atrás da imagem
  function borda(c, espessura, cor){
    const e = Math.max(1, Math.round(espessura)), pad = e + 2;
    const sil = tela(c.width + 2 * pad, c.height + 2 * pad), gs = sil.getContext("2d");
    gs.drawImage(c, pad, pad);
    gs.globalCompositeOperation = "source-in"; gs.fillStyle = cor || "#fff"; gs.fillRect(0, 0, sil.width, sil.height);
    const r = tela(sil.width, sil.height), g = r.getContext("2d");
    const passos = Math.max(24, Math.round(e * 3));
    for(let raio = e; raio > 0; raio -= Math.max(1, e / 3))
      for(let i = 0; i < passos; i++){ const a = i / passos * Math.PI * 2; g.drawImage(sil, Math.cos(a) * raio, Math.sin(a) * raio); }
    g.drawImage(sil, 0, 0);
    g.drawImage(c, pad, pad);
    // a soma de cópias semitransparentes deixa a borda sólida: corta o alfa em limiar
    const id = g.getImageData(0, 0, r.width, r.height), d = id.data;
    for(let i = 3; i < d.length; i += 4) if(d[i] > 0 && d[i] < 255){ const a = d[i]; d[i] = a < 40 ? 0 : a > 140 ? 255 : Math.round((a - 40) * 2.55); }
    g.putImageData(id, 0, 0);
    return r;
  }

  function paraPng(c){ return new Promise((ok, erro) => c.toBlob(b => b ? ok(b) : erro(new Error("não foi possível gerar a imagem")), "image/png")); }

  // Uso: const r = await FUNDO.processar(arquivo, {tirarFundo: true, borda: true, progresso: f => ...})
  // Devolve {arquivo: File PNG, largura, altura}. Sem nenhuma opção, só normaliza (gira pelo EXIF, reduz).
  async function processar(fonte, op){
    op = op || {};
    let c = await paraCanvas(fonte);
    if(op.tirarFundo){
      if(op.etapa) op.etapa("modelo");
      const m = await mascara(c, op.progresso);
      if(op.etapa) op.etapa("recorte");
      const g = c.getContext("2d");
      g.globalCompositeOperation = "destination-in"; g.drawImage(m, 0, 0); g.globalCompositeOperation = "source-over";
      c = aparar(c, 2);
    }
    if(op.borda){
      const lado = Math.max(c.width, c.height);
      c = borda(c, Math.max(4, lado * 0.035), op.corBorda || "#ffffff");
      c = aparar(c, 1);
    }
    const blob = await paraPng(c);
    return {arquivo: new File([blob], "figurinha.png", {type: "image/png"}), largura: c.width, altura: c.height};
  }

  const modeloPronto = () => !!sessaoPromessa;
  // mascara(canvas, progresso) -> canvas do mesmo tamanho, branco com alfa = o que é "primeiro plano" (usado pelo editor)
  window.FUNDO = {processar, mascara, sessao, modeloPronto, TAMANHO_MODELO: 46360717};
})();
