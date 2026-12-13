// Teste de regressão [automacoes-v3] para os 5 desvios do AUTOMACOES-DIRETO-V2.md
import fs from "node:fs";
import assert from "node:assert/strict";

const html = fs.readFileSync("painel/index.html", "utf8");

// 1. CSS de largura toda e ocultação dos blocos antigos durante espera/erro
assert.ok(html.includes("#dlg2.cfg-full.fx-direto #dlg2-corpo>.cfg-app{grid-template-columns:minmax(0,1fr)}"));
assert.match(html, /#dlg2\.fx-direto\.fx-direto-espera \.cfg-sec:not\(\.fx-cfg\):not\(\.fx-erro-abrir\):not\(\.fx-carregando-box\)\{display:none\}/, "CSS para esconder blocos antigos na espera/erro ausente");

// 2. Título Automações e caixa Carregando automações…
assert.match(html, /if\(direto && titEl\) titEl\.textContent = "Automações";/, "Título Automações não definido na espera");
assert.match(html, /Carregando automações…/, "Texto Carregando automações… ausente");

// 3. Erro amigável no topo (sem mensagem técnica do navegador), foco em Tentar de novo, e sem || !direto
assert.match(html, /pag\.prepend\(av\);/, "Caixa de erro não é inserida no topo");
assert.match(html, /if\(!digitandoCfg && btNovo\.focus && !pag\.hidden\) btNovo\.focus\(\);/, "Foco de teclado em Tentar de novo ausente");
assert.doesNotMatch(html, /if\(ger !== FX\.gerDireto \|\| !d\.classList\.contains\("on"\) \|\| !direto\) return;/, "Bloqueio !direto no erro ainda presente");

// 4. Preserva pend (ex: cadencias) ao clicar em Tentar de novo
assert.match(html, /FX\.view = pend \? pend\.aba : "lista";/, "pend não é preservado no Tentar de novo");

// 5. navRail limpa fxConfirmando antes do próximo clique
assert.match(html, /window\.saidaFxConfirmada\(\)\.then\(ok => \{\s*delete navRail\.dataset\.fxConfirmando;/, "navRail.dataset.fxConfirmando não é limpo antes do clique");

console.log("✓ [automacoes-v3] Todos os 5 desvios cobertos e verificados");
