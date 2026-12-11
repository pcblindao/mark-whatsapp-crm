const entrada = document.getElementById("entrada");
const escolha = document.getElementById("escolha");
const conta = document.getElementById("contas");
const senha = document.getElementById("senha");
const mostrarSenha = document.getElementById("mostrar-senha");
const contaSolicitada = new URLSearchParams(location.search).get("conta");

mostrarSenha.addEventListener("click", () => {
  const visivel = senha.type === "password";
  senha.type = visivel ? "text" : "password";
  mostrarSenha.setAttribute("aria-pressed", String(visivel));
  mostrarSenha.setAttribute("aria-label", visivel ? "Ocultar senha" : "Mostrar senha");
});

async function enviar(form, caminho, dados, mensagem) {
  const botao = form.querySelector("button[type=submit]");
  botao.disabled = true;
  mensagem.textContent = "";
  try {
    const resposta = await fetch(caminho, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(dados),
      signal: AbortSignal.timeout(18000),
    });
    const retorno = await resposta.json();
    if (!resposta.ok) {
      mensagem.textContent = retorno.erro || "Não foi possível entrar.";
      return null;
    }
    if (retorno.url === "/app/") location.assign(retorno.url);
    return retorno;
  } catch {
    mensagem.textContent = "Não foi possível entrar agora. Tente novamente em instantes.";
    return null;
  } finally {
    botao.disabled = false;
  }
}

entrada.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const dados = {email: document.getElementById("email").value.trim(), senha: senha.value};
  if (contaSolicitada !== null) dados.conta = contaSolicitada;
  const retorno = await enviar(entrada, "/api/entrada/login", dados, document.getElementById("msg"));
  if (Array.isArray(retorno?.contas)) {
    conta.replaceChildren(...retorno.contas.map(({nome, opcao}) => new Option(nome, opcao)));
    senha.value = "";
    entrada.hidden = true;
    escolha.hidden = false;
    conta.focus();
  }
});

escolha.addEventListener("submit", (evento) => {
  evento.preventDefault();
  enviar(escolha, "/api/entrada/escolher", {opcao: conta.value}, document.getElementById("escolha-msg"));
});
