# Arquivos do editor de figurinhas (`/fundo/`)

O painel entrega estes arquivos pela rota `/fundo/<nome>` (lista fechada em `server.py`, só com login).

Neste repositório:

- `editor.js`: o editor completo de figurinhas (recorte, texto, emoji, desenho, formatos, contorno, vídeo e GIF).
- `fundo.js`: tirar o fundo da foto no navegador de quem usa.
- `fonte-*.woff2`: fontes do editor (Anton, Bangers, Caveat, Lobster, Luckiest Guy, Montserrat, Pacifico, Permanent Marker), todas com licença livre (SIL OFL). Ficam no próprio painel porque a política de segurança da página só aceita fontes do mesmo endereço.

Não estão no repositório por causa do tamanho. Sem eles, "Tirar fundo" não funciona e o resto do editor segue normal:

- `isnet-q.onnx` (cerca de 46 MB): modelo ISNet de uso geral (DIS, licença Apache 2.0, o mesmo do rembg) convertido para 8 bits.
- `ort.wasm.min.js`, `ort-wasm-simd-threaded.mjs`, `ort-wasm-simd-threaded.wasm`: onnxruntime-web 1.31.1 (licença MIT).

Coloque os cinco arquivos nesta pasta. O modelo roda no navegador (uma linha de execução, uns 10 segundos por imagem) e só baixa na primeira vez.
