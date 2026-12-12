const entrada = document.getElementById("entrada");
const escolha = document.getElementById("escolha");
const conta = document.getElementById("contas");
const senha = document.getElementById("senha");
const mostrarSenha = document.getElementById("mostrar-senha");
const parametros = new URLSearchParams(location.search);
const destino = parametros.get("conta");
const etapaMfa = document.getElementById("etapa-mfa");
const codigoMfa = document.getElementById("codigo-mfa");
const contaMfa = document.getElementById("conta-mfa");
const escolhaMfa = document.getElementById("escolha-mfa");
let alvoMfa = null;

function mostrarCodigo(ativo) {
  etapaMfa.hidden = !ativo;
  codigoMfa.required = ativo;
  if (!ativo) codigoMfa.value = "";
}
escolhaMfa.addEventListener("change", () => {
  alvoMfa = escolhaMfa.value;
  mostrarCodigo(escolhaMfa.selectedOptions[0]?.dataset.codigo === "true");
});
for (const campo of [document.getElementById("email"), senha]) {
  campo.addEventListener("input", () => {
    alvoMfa = null;
    contaMfa.hidden = true;
    mostrarCodigo(false);
  });
}

if (parametros.get("aviso") === "bloqueio") {
  document.getElementById("msg").textContent = "Conta bloqueada. Fale com o suporte para regularizar o acesso.";
}

async function abrirSessaoExistente() {
  try {
    if (destino === null && parametros.get("aviso") !== "bloqueio" && !location.hash
        && getComputedStyle(entrada).visibility === "hidden") {
      entrada.dataset.verificando = "consultando";
      const resposta = await fetch("/api/entrada/sessao", {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(750),
      });
      if (resposta.status === 204) {
        location.replace("/app/");
        return;
      }
    }
  } catch {
    // A indisponibilidade da checagem não impede o login.
  }
  delete entrada.dataset.verificando;
}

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
      if (retorno.mfa === true) return retorno;
      if (caminho === "/api/entrada/login" && resposta.status === 401) {
        mensagem.textContent += " Se sua conta foi bloqueada, fale com o suporte para regularizar o acesso.";
      }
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
  if (alvoMfa || destino !== null) dados.conta = alvoMfa || destino;
  if (!etapaMfa.hidden) dados.codigo = codigoMfa.value.trim();
  const retorno = await enviar(entrada, "/api/entrada/login", dados, document.getElementById("msg"));
  if (retorno?.mfa && Array.isArray(retorno.opcoes)) {
    escolhaMfa.replaceChildren(...retorno.opcoes.map(({conta, nome, codigo}) => {
      const opcao = new Option(nome, conta);
      opcao.dataset.codigo = String(codigo);
      return opcao;
    }));
    contaMfa.hidden = false;
    alvoMfa = escolhaMfa.value;
    mostrarCodigo(escolhaMfa.selectedOptions[0].dataset.codigo === "true");
    escolhaMfa.focus();
  } else if (retorno?.mfa) {
    alvoMfa = retorno.conta || alvoMfa;
    mostrarCodigo(true);
    codigoMfa.focus();
    codigoMfa.select();
  }
  if (Array.isArray(retorno?.contas)) {
    conta.replaceChildren(...retorno.contas.map(({nome, opcao}) => new Option(nome, opcao)));
    senha.value = "";
    mostrarCodigo(false);
    entrada.hidden = true;
    escolha.hidden = false;
    conta.focus();
  }
});

escolha.addEventListener("submit", (evento) => {
  evento.preventDefault();
  enviar(escolha, "/api/entrada/escolher", {opcao: conta.value}, document.getElementById("escolha-msg"));
});

abrirSessaoExistente();
