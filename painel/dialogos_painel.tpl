<style>
dialog.mark-pergunta{box-sizing:border-box;position:fixed;inset:0;margin:auto;width:min(440px,calc(100% - 32px));max-height:calc(100dvh - 32px);padding:22px;border:1px solid var(--borda,var(--line,#d9e1e4));border-radius:14px;background:var(--painel,var(--surface,#fff));color:var(--texto,var(--text,#15232c));box-shadow:0 16px 52px #0003;font:14px/1.5 system-ui,sans-serif;overflow:auto}
.mark-pergunta::backdrop{background:#0b141a80}
.mark-pergunta h2{margin:0;font:600 19px/1.3 system-ui,sans-serif;color:inherit}
.mark-pergunta p{margin:12px 0;white-space:pre-line;overflow-wrap:anywhere;color:inherit}
.mark-pergunta label{display:grid;gap:5px;margin-top:12px;font-weight:600}
.mark-pergunta input{box-sizing:border-box;width:100%;padding:10px;color:inherit;background:inherit;font:inherit;border:1px solid var(--borda,var(--line,#c6d0d5));border-radius:8px}
.mark-pergunta form{display:block;margin:0;color:inherit;background:transparent;padding:0;border:0}
.mark-pergunta .mp-acoes{display:flex;justify-content:flex-end;align-items:stretch;gap:8px;margin-top:20px}
.mark-pergunta .mp-acoes button{box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;min-height:42px;min-width:0;width:auto;padding:8px 14px;border:1px solid var(--borda,var(--line,#c6d0d5));border-radius:9px;background:transparent;color:inherit;cursor:pointer;font:600 14px/1.2 system-ui,sans-serif;text-align:center}
.mark-pergunta .mp-acoes .mp-acao{background:#007561;border-color:#007561;color:white}
.mark-pergunta .mp-acoes .mp-perigo{background:#b42332;border-color:#b42332;color:white}
.mark-pergunta :focus-visible{outline:2px solid var(--focus,var(--verde,#00856c));outline-offset:2px}
@media(max-width:460px){dialog.mark-pergunta{padding:18px}.mark-pergunta .mp-acoes button{min-height:44px}}
</style>
<script>
const dialogosPainel = (() => {
  let cancelarAtivo;
  // O editor que está atrás do diálogo também pode usar Esc para fechar.
  window.addEventListener('keydown', evento => {
    if(cancelarAtivo && evento.key === 'Escape'){
      evento.preventDefault(); evento.stopImmediatePropagation(); cancelarAtivo();
    }
  }, true);

  function abrir({titulo, texto, acao, perigo=false, cancelar='Cancelar', rotulo, valor='', aviso=false}){
    const recusado = rotulo ? null : false;
    if(cancelarAtivo) return Promise.resolve(recusado);
    return new Promise(resolve => {
      const janela = document.createElement('dialog');
      janela.className = 'mark-pergunta';
      janela.setAttribute('aria-labelledby','mp-titulo');
      janela.innerHTML = '<form><h2 id="mp-titulo"></h2><p id="mp-texto"></p><div class="mp-acoes"><button type="button"></button><button type="submit" class="mp-acao"></button></div></form>';
      const form = janela.querySelector('form'), mensagem = janela.querySelector('p');
      const voltar = form.querySelector('[type=button]'), aceitar = form.querySelector('[type=submit]');
      janela.querySelector('h2').textContent = titulo;
      if(texto){ mensagem.textContent = texto; janela.setAttribute('aria-describedby','mp-texto'); }
      else mensagem.remove();
      let campo;
      if(rotulo){
        const label = document.createElement('label');
        label.textContent = rotulo; campo = document.createElement('input'); campo.value = valor;
        label.append(campo); form.querySelector('.mp-acoes').before(label);
      }
      voltar.textContent = cancelar; if(aviso) voltar.remove();
      aceitar.textContent = acao; aceitar.classList.toggle('mp-perigo',perigo);
      let concluido = false;
      function concluir(resultado){
        if(concluido) return;
        concluido = true; cancelarAtivo = null;
        if(janela.open) janela.close();
        janela.remove(); resolve(resultado);
      }
      cancelarAtivo = () => concluir(recusado);
      voltar.onclick = cancelarAtivo;
      form.onsubmit = evento => { evento.preventDefault(); concluir(campo ? campo.value : true); };
      janela.oncancel = evento => { evento.preventDefault(); concluir(recusado); };
      janela.onclose = () => concluir(recusado);
      janela.onkeydown = evento => evento.stopPropagation();
      const fora = evento => {
        const r = janela.getBoundingClientRect();
        return evento.target === janela && (evento.clientX < r.left || evento.clientX > r.right || evento.clientY < r.top || evento.clientY > r.bottom);
      };
      let iniciouFora = false;
      janela.onpointerdown = evento => { iniciouFora = fora(evento); };
      janela.onclick = evento => { evento.stopPropagation(); if(iniciouFora && fora(evento)) concluir(recusado); };
      const foco = perigo ? voltar : campo || (aviso ? aceitar : voltar);
      foco.autofocus = true; document.body.append(janela); janela.showModal(); foco.focus();
      if(campo && foco === campo) campo.select();
    });
  }
  return {
    confirmar: (titulo, acao, texto, cancelar) => abrir({titulo, acao, texto, cancelar}),
    perigo: (titulo, acao, texto, cancelar) => abrir({titulo, acao, texto, cancelar, perigo:true}),
    avisar: texto => abrir({titulo:'Atenção', texto, acao:'Fechar', aviso:true}),
    pedirTexto: opcoes => abrir(opcoes)
  };
})();
</script>
