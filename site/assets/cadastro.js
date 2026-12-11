const form = document.getElementById("cadastro");
const confirmar = document.getElementById("confirmar");
const enviar = form.querySelector("button[type=submit]");
const enviarCodigo = confirmar.querySelector("button[type=submit]");
const voltar = document.getElementById("voltar");
const outraPergunta = document.getElementById("outra-pergunta");
const consultar = document.getElementById("consultar");
const slugInput = form.elements.slug;
const disponibilidade = document.getElementById("disponibilidade");
const pergunta = document.getElementById("pergunta");
const mensagemCadastro = document.getElementById("mensagem-cadastro");
const mensagemConfirmar = document.getElementById("mensagem-confirmar");
const mensagemProgresso = document.getElementById("mensagem-progresso");
const sessao = "markcrm.cadastro.token";
const slugValido = /^[a-z][a-z0-9-]{1,29}[a-z0-9]$/;
const tokenValido = /^[A-Za-z0-9_-]{43}$/;

let token = "";
let captcha = "";
let config;
let verificador;
let buscandoPergunta = false;
let enviando = false;

async function api(caminho, dados) {
  const opcoes = { signal: AbortSignal.timeout(dados ? 55000 : 8000) };
  if (dados) {
    opcoes.method = "POST";
    opcoes.headers = { "Content-Type": "application/json" };
    opcoes.body = JSON.stringify(dados);
  }
  try {
    const response = await fetch("/api/cadastro/" + caminho, opcoes);
    const body = await response.json();
    if (!response.ok) throw body;
    return body;
  } catch (error) {
    if (typeof error?.erro === "string") throw error;
    throw { erro: "Não foi possível conectar ao cadastro. Tente novamente em instantes." };
  }
}

function mostrar(id) {
  for (const etapa of ["dados", "confirmacao", "progresso", "sucesso"]) {
    document.getElementById(etapa).hidden = etapa !== id;
  }
  document.getElementById("titulo-" + id)?.focus();
}

function guardarToken(novo) {
  token = novo;
  try {
    if (token) sessionStorage.setItem(sessao, token);
    else sessionStorage.removeItem(sessao);
  } catch {
    // O cadastro continua se o navegador bloquear o armazenamento da sessão.
  }
}

function erroCampo(campo, mensagem) {
  const input = document.getElementById(campo);
  const erro = document.getElementById("erro-" + campo);
  if (!input || !erro) return false;
  erro.textContent = mensagem;
  if (mensagem) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
  return true;
}

function exibirErro(error, geral) {
  if (error.campo && erroCampo(error.campo, error.erro)) {
    document.getElementById(error.campo).focus();
  } else {
    geral.textContent = error.erro;
  }
}

function validar() {
  const mensagens = {
    empresa: "Informe o nome da empresa com pelo menos 2 caracteres.",
    slug: "Use de 3 a 31 letras minúsculas, números ou hifens. Comece com uma letra e termine com letra ou número.",
    nome: "Informe seu nome com pelo menos 2 caracteres.",
    whatsapp: "Informe o WhatsApp com DDD ou com + e código do país.",
    email: "Informe um e-mail válido.",
    senha: "Use uma senha de 8 a 128 caracteres.",
    captcha_resposta: "Digite o resultado da soma.",
    aceite: "Confirme o aceite para continuar.",
  };
  const campos = form.elements;
  const correto = {
    empresa: campos.empresa.value.trim().length >= 2,
    slug: slugValido.test(campos.slug.value),
    nome: campos.nome.value.trim().length >= 2,
    whatsapp: /^\+?[0-9 ()-]{10,22}$/.test(campos.whatsapp.value.trim()),
    email: campos.email.validity.valid && campos.email.value.includes("."),
    senha: campos.senha.value.length >= 8 && Boolean(campos.senha.value.trim()),
    captcha_resposta: /^[0-9]{1,2}$/.test(campos.captcha_resposta.value.trim()),
    aceite: campos.aceite.checked,
  };
  let primeiro;
  for (const [campo, valido] of Object.entries(correto)) {
    erroCampo(campo, valido ? "" : mensagens[campo]);
    if (!valido && !primeiro) primeiro = campos[campo];
  }
  primeiro?.focus();
  return !primeiro;
}

async function conferirEndereco() {
  const slug = slugInput.value;
  disponibilidade.dataset.disponivel = "false";
  if (!slugValido.test(slug)) return;
  disponibilidade.textContent = "Verificando endereço…";
  try {
    const resposta = await api("disponibilidade?slug=" + encodeURIComponent(slug));
    if (slugInput.value !== slug) return;
    disponibilidade.textContent = resposta.disponivel ? "Endereço disponível." : "";
    disponibilidade.dataset.disponivel = String(resposta.disponivel);
    erroCampo("slug", resposta.disponivel ? "" : "Esse endereço já está em uso.");
  } catch (error) {
    if (slugInput.value !== slug) return;
    disponibilidade.textContent = error.campo ? "" : "Vamos conferir o endereço ao enviar.";
    if (error.campo) erroCampo("slug", error.erro);
  }
}
slugInput.addEventListener("input", () => {
  slugInput.value = slugInput.value.toLowerCase();
  disponibilidade.textContent = "";
  clearTimeout(verificador);
  verificador = setTimeout(conferirEndereco, 350);
});
form.addEventListener("input", (event) => {
  if (event.target.name) erroCampo(event.target.name, "");
  mensagemCadastro.textContent = "";
});

async function carregarPergunta() {
  if (buscandoPergunta) return;
  buscandoPergunta = true;
  captcha = "";
  form.elements.captcha_resposta.value = "";
  pergunta.textContent = "Carregando a pergunta…";
  outraPergunta.hidden = true;
  enviar.disabled = true;
  try {
    const [desafio, versoes] = await Promise.all([api("captcha"), config || api("config")]);
    config = versoes;
    const dias = versoes.prazo_exclusao_dias;
    if (Number.isSafeInteger(dias) && dias > 0) {
      const prazo = dias === 1 ? "1 dia" : dias + " dias";
      document.getElementById("regra-teste").textContent =
        "Em 24 horas, o acesso é bloqueado. Sem pagamento confirmado, a conta e os dados do painel serão excluídos após " + prazo + " de bloqueio.";
    }
    captcha = desafio.id;
    pergunta.textContent = "Quanto é " + desafio.pergunta + "?";
  } catch (error) {
    pergunta.textContent = error.erro;
    outraPergunta.hidden = false;
  } finally {
    buscandoPergunta = false;
    enviar.disabled = enviando || !captcha;
  }
}
outraPergunta.addEventListener("click", carregarPergunta);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (enviando || !captcha || !validar()) return;
  enviando = true;
  enviar.disabled = true;
  enviar.textContent = "Enviando código…";
  mensagemCadastro.textContent = "";
  const dados = Object.fromEntries(new FormData(form));
  dados.aceite = form.elements.aceite.checked;
  dados.captcha_id = captcha;
  dados.termos_versao = config.termos_versao;
  dados.privacidade_versao = config.privacidade_versao;
  try {
    const resposta = await api("iniciar", dados);
    guardarToken(resposta.token);
    form.elements.senha.value = "";
    confirmar.elements.codigo.value = "";
    mostrar("confirmacao");
  } catch (error) {
    exibirErro(error, mensagemCadastro);
  } finally {
    enviando = false;
    enviar.textContent = "Enviar código por e-mail";
    if (!token) await carregarPergunta();
  }
});

async function completar(situacao) {
  if (situacao.estado === "teste" || situacao.estado === "pago") {
    const url = new URL(situacao.url);
    if (url.origin !== location.origin || url.pathname !== "/entrar/") return false;
    if (situacao.estado === "teste") {
      try {
        const acesso = await api("entrar", { token });
        if (acesso.url === "/app/") {
          guardarToken("");
          location.replace("/app/");
          return true;
        }
      } catch (erro) {
        if (erro.status === 425) return false;
      }
    }
    document.getElementById("acessar").href = url;
    const fim = document.getElementById("fim-teste");
    if (situacao.estado === "teste") {
      const formatar = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
      fim.textContent = "Seu painel ficará disponível até " + formatar.format(new Date(situacao.trial_expira_em)) + ".";
    } else {
      document.getElementById("titulo-sucesso").textContent = "Seu painel está pronto";
      fim.textContent = "Sua assinatura está ativa.";
    }
    mostrar("sucesso");
    return true;
  }
  if (situacao.estado === "encerrando") {
    mostrar("progresso");
    document.getElementById("titulo-progresso").textContent = "Conta em encerramento";
    mensagemProgresso.textContent = "O prazo para assinar terminou. A conta e os dados do painel serão excluídos.";
    return true;
  }
  if (situacao.estado === "bloqueado") {
    mostrar("progresso");
    document.getElementById("titulo-progresso").textContent = "Seu teste terminou";
    mensagemProgresso.replaceChildren("Assine antes do prazo de exclusão informado por e-mail. ");
    const link = document.createElement("a");
    link.href = "/planos/?teste=expirado&conta=" + encodeURIComponent(situacao.slug);
    link.textContent = "Escolher um plano";
    mensagemProgresso.append(link);
    return true;
  }
  return false;
}

async function acompanhar() {
  mostrar("progresso");
  consultar.hidden = true;
  mensagemProgresso.textContent = "Seu e-mail foi confirmado. Estamos preparando seu painel.";
  try {
    for (let i = 0; i < 25; i += 1) {
      const situacao = await api("status", { token });
      if (await completar(situacao)) return;
      await new Promise((resolver) => setTimeout(resolver, 4000));
    }
    await api("link-acesso", { token });
    mensagemProgresso.textContent = "A preparação está demorando um pouco mais. Enviamos o link de acesso para o seu e-mail.";
  } catch (error) {
    mensagemProgresso.textContent = error.erro;
  }
  consultar.hidden = false;
}
consultar.addEventListener("click", acompanhar);

confirmar.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (enviarCodigo.disabled) return;
  if (!/^[0-9]{6}$/.test(confirmar.elements.codigo.value.trim())) {
    exibirErro({ campo: "codigo", erro: "Digite os seis números do código." }, mensagemConfirmar);
    return;
  }
  erroCampo("codigo", "");
  mensagemConfirmar.textContent = "";
  enviarCodigo.disabled = voltar.disabled = true;
  enviarCodigo.textContent = "Confirmando…";
  try {
    const situacao = await api("confirmar", { token, codigo: confirmar.elements.codigo.value });
    confirmar.elements.codigo.value = "";
    if (!(await completar(situacao))) acompanhar();
  } catch (error) {
    exibirErro(error, mensagemConfirmar);
  } finally {
    enviarCodigo.disabled = voltar.disabled = false;
    enviarCodigo.textContent = "Confirmar e criar painel";
  }
});

voltar.addEventListener("click", async () => {
  enviarCodigo.disabled = voltar.disabled = true;
  try {
    await api("cancelar", { token });
    guardarToken("");
    mostrar("dados");
    carregarPergunta();
  } catch (error) {
    try {
      const situacao = await api("status", { token });
      if (situacao.estado === "pendente") mensagemConfirmar.textContent = error.erro;
      else if (!(await completar(situacao))) acompanhar();
    } catch (statusError) {
      if (statusError.erro.startsWith("Cadastro não encontrado")) {
        guardarToken("");
        mostrar("dados");
        carregarPergunta();
      } else {
        mensagemConfirmar.textContent = error.erro;
      }
    }
  } finally {
    enviarCodigo.disabled = voltar.disabled = false;
  }
});

async function retomar() {
  try {
    config = await api("config");
    if (config.simulacao || config.cadastro_abre_em_breve) {
      const contato = document.createElement("a");
      contato.href = "https://wa.me/5511970530923";
      contato.textContent = "Fale no WhatsApp";
      mensagemCadastro.replaceChildren("O cadastro abre em breve. ", contato, ".");
      for (const campo of form.elements) campo.disabled = true;
      return;
    }
    const salvo = sessionStorage.getItem(sessao) || "";
    if (tokenValido.test(salvo)) {
      guardarToken(salvo);
      const situacao = await api("status", { token });
      if (await completar(situacao)) return;
      if (situacao.estado === "pendente") mostrar("confirmacao");
      else acompanhar();
      return;
    }
  } catch (error) {
    if (token && !error.erro?.startsWith("Cadastro não encontrado")) {
      mostrar("confirmacao");
      mensagemConfirmar.textContent = error.erro || "Não foi possível consultar o cadastro. Tente novamente.";
      return;
    }
    guardarToken("");
  }
  carregarPergunta();
}
retomar();
