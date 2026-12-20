const form = document.getElementById("cadastro");
const confirmar = document.getElementById("confirmar");
const enviar = form.querySelector("button[type=submit]");
const enviarCodigo = confirmar.querySelector("button[type=submit]");
const voltar = document.getElementById("voltar");
const reenviar = document.getElementById("reenviar");
const trocar = document.getElementById("trocar-email");
const corrigir = document.getElementById("corrigir-email");
const novoEmail = document.getElementById("novo-email");
const tempoReenvio = document.getElementById("tempo-reenvio");
const avisoConfirmacao = document.getElementById("aviso-confirmacao");
const consultar = document.getElementById("consultar");
const tentarConfig = document.getElementById("tentar-config");
const paisWhatsApp = form.elements.whatsapp_pais;
const segmento = form.elements.segmento;
const segmentoOutro = form.elements.segmento_outro;
const campoSegmentoOutro = document.getElementById("campo-segmento-outro");
const whatsapp = form.elements.whatsapp;
const senha = form.elements.senha;
const repetirSenha = form.elements.confirmar_senha;
const mensagemCadastro = document.getElementById("mensagem-cadastro");
const mensagemConfirmar = document.getElementById("mensagem-confirmar");
const mensagemProgresso = document.getElementById("mensagem-progresso");
const etapaPreparo = document.getElementById("etapa-preparo");
const entradaProgresso = document.getElementById("entrada-progresso");
const sessao = "markcrm.cadastro.token";
const sessaoEntrada = "markcrm.cadastro.entrada";
const sessaoLink = "markcrm.cadastro.link";
const sessaoOrigem = "markcrm.cadastro.origem";
const sessaoPixel = "markcrm.cadastro.pixel.";
// Origem da chegada que segue no envio, na ordem de importância e com os mesmos limites do servidor.
const LIMITES_ORIGEM = { fbc: 600, fbclid: 512, fbp: 64, utm_source: 200, utm_medium: 200, utm_campaign: 200,
  utm_content: 200, utm_term: 200 };
const LIMITE_ORIGEM = 2000;   // bytes: com o formulário, fica abaixo do limite de 4 KB da API
const conversoes = [];        // event_id das conversões a marcar no pixel enquanto o script da Meta carrega
const tokenValido = /^[A-Za-z0-9_-]{43}$/;
const limitePreparo = 100000;
const intervaloPreparo = 4000;

let token = "";
let chave = "";
let entradaCadastro = "";
let config;
let enviando = false;
let confirmacaoOcupada = false;
let reenvioLiberado = 0;
let intervaloReenvio;

async function api(caminho, dados, limite = dados ? 55000 : 8000) {
  const opcoes = { signal: AbortSignal.timeout(limite) };
  if (dados) {
    opcoes.method = "POST";
    opcoes.headers = { "Content-Type": "application/json" };
    opcoes.body = JSON.stringify(dados);
  }
  try {
    const response = await fetch("/api/cadastro/" + caminho, opcoes);
    const body = await response.json();
    if (!response.ok) throw { ...body, status: response.status };
    return body;
  } catch (error) {
    if (typeof error?.erro === "string") throw error;
    throw { erro: "Não foi possível conectar ao cadastro. Tente novamente em instantes." };
  }
}

function mostrar(id) {
  for (const etapa of ["dados", "confirmacao", "link", "progresso", "sucesso"]) {
    document.getElementById(etapa).hidden = etapa !== id;
  }
  if (id !== "confirmacao") clearInterval(intervaloReenvio);
  document.getElementById("titulo-" + id)?.focus();
}

function guardarSessao(campo, valor) {
  try {
    if (valor) sessionStorage.setItem(campo, valor);
    else sessionStorage.removeItem(campo);
  } catch {
    // O cadastro continua se o navegador bloquear o armazenamento da sessão.
  }
}

function lerSessao(campo) {
  try {
    return sessionStorage.getItem(campo) || "";
  } catch {
    return "";
  }
}

// ---- Origem da chegada (UTM, fbclid, cookies da Meta) e pixel da Meta ----

function origemDaUrl() {
  const parametros = new URLSearchParams(location.search);
  const origem = {};
  for (const campo of ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid"]) {
    const valor = (parametros.get(campo) || "").trim().slice(0, LIMITES_ORIGEM[campo]);
    if (valor) origem[campo] = valor;
  }
  return origem;
}

function guardarOrigem() {
  // Na chegada: UTM e fbclid do endereço ficam guardados para o envio. Vale o último endereço com marcações;
  // uma volta ao formulário sem marcações (ex.: vindo de /planos/) mantém o anterior.
  const origem = origemDaUrl();
  if (Object.keys(origem).length) guardarSessao(sessaoOrigem, JSON.stringify(origem));
}

function lerCookie(nome) {
  try {
    return document.cookie.split("; ").find(linha => linha.startsWith(nome + "="))?.slice(nome.length + 1) || "";
  } catch {
    return "";
  }
}

function origemParaEnviar() {
  // UTM e fbclid guardados na chegada, mais os cookies _fbc/_fbp da Meta se existirem no navegador.
  let campos = origemDaUrl();
  const guardado = lerSessao(sessaoOrigem);
  if (guardado) {
    try {
      campos = JSON.parse(guardado) || {};
    } catch {
      campos = {};
    }
  }
  for (const [cookie, campo] of [["_fbc", "fbc"], ["_fbp", "fbp"]]) {
    const valor = lerCookie(cookie);
    if (valor) campos[campo] = valor;
  }
  const origem = {};
  let tamanho = 0;
  for (const [campo, limite] of Object.entries(LIMITES_ORIGEM)) {
    const valor = String(campos[campo] ?? "").trim().slice(0, limite);
    const bytes = valor ? new TextEncoder().encode(JSON.stringify({ [campo]: valor })).length : 0;
    if (bytes && tamanho + bytes <= LIMITE_ORIGEM) {
      origem[campo] = valor;
      tamanho += bytes;
    }
  }
  origem.url = location.origin + location.pathname;
  return origem;
}

function ligarPixel() {
  // Só com o ID do pixel na configuração da API (variável de ambiente no servidor): carrega o script da Meta e
  // marca a visita. Sem o ID, nenhum script, cookie ou pedido da Meta acontece na página.
  const id = config?.meta_pixel_id;
  if (!id || !/^[0-9]{1,30}$/.test(id) || window.fbq) return;
  // O mesmo ponto de entrada do trecho oficial da Meta: acumula as chamadas até o script carregar.
  const fbq = window.fbq = function () {
    return fbq.callMethod ? fbq.callMethod.apply(fbq, arguments) : fbq.queue.push(arguments);
  };
  if (!window._fbq) window._fbq = fbq;
  fbq.push = fbq;
  fbq.loaded = true;
  fbq.version = "2.0";
  fbq.queue = [];
  const script = document.createElement("script");
  script.async = true;
  script.src = "https://connect.facebook.net/en_US/fbevents.js";
  // Entra só depois do carregamento da página: antes disso, carregado no meio da página, o script da Meta
  // manda o PageView e descarta os eventos seguintes. As chamadas já ficam na fila do fbq até ele carregar.
  if (document.readyState === "complete") document.head.append(script);
  else window.addEventListener("load", () => document.head.append(script), { once: true });
  // Só os eventos marcados aqui: sem coleta automática de cliques e dados da página pela Meta.
  fbq("set", "autoConfig", false, id);
  fbq("init", id);
  fbq("track", "PageView");
  for (const evento of conversoes) marcar(evento);
}

function marcar(eventId) {
  window.fbq("track", "CompleteRegistration", {}, { eventID: eventId });
}

function marcarConversao(situacao) {
  // Cadastro confirmado: o event_id que a API devolve (o mesmo do aviso ao CRM) vai para o pixel, uma vez.
  const eventId = situacao?.event_id;
  if (typeof eventId !== "string" || !eventId || conversoes.includes(eventId) || lerSessao(sessaoPixel + eventId)) return;
  conversoes.push(eventId);
  guardarSessao(sessaoPixel + eventId, "1");
  if (window.fbq) marcar(eventId);
}

function guardarToken(novo) {
  if (novo !== token) {
    entradaCadastro = "";
    guardarSessao(sessaoEntrada, "");
  }
  token = novo;
  guardarSessao(sessao, novo);
}

function guardarLink(novo) {
  chave = novo;
  guardarSessao(sessaoLink, novo);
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
    if (error.erro?.startsWith("O cadastro está sem vagas agora.")) {
      const contato = document.createElement("a");
      contato.href = makeWhatsUrl("Olá, quero criar uma conta no Mark CRM quando abrir uma vaga.");
      contato.target = "_blank";
      contato.rel = "noopener noreferrer";
      contato.textContent = "Falar pelo WhatsApp";
      geral.replaceChildren("O cadastro está sem vagas agora. ", contato);
    }
  }
}

function telefoneValido() {
  const pais = config.paises_whatsapp[paisWhatsApp.value];
  const numero = whatsapp.value.trim();
  if (!pais || !/^\+?[0-9 ().-]+$/.test(numero)) return false;
  let digitos = numero.replace(/\D/g, "");
  if (numero.startsWith("+")) {
    if (!digitos.startsWith(pais.codigo)) return false;
    digitos = digitos.slice(pais.codigo.length);
  }
  return pais.tamanhos.includes(digitos.length) && pais.codigo.length + digitos.length <= 15;
}

function mascaraWhatsApp(evento) {
  const pais = config?.paises_whatsapp?.[paisWhatsApp.value];
  if (!pais) return;
  const numero = whatsapp.value.trim();
  const digitos = numero.replace(/\D/g, "");
  const opcoes = Object.keys(pais.mascaras).map(Number);
  const tamanho = opcoes.find(total => total >= digitos.length) ?? opcoes[opcoes.length - 1];
  const molde = pais.mascaras[tamanho];
  whatsapp.placeholder = molde || "Número com DDD, se houver";
  if (!molde || !digitos || !/^[0-9 ().-]+$/.test(numero) || evento?.inputType?.startsWith("delete")) return;
  const antes = whatsapp.value.slice(0, whatsapp.selectionStart).replace(/\D/g, "").length;
  let indice = 0;
  let formatado = "";
  for (const caractere of molde) {
    if (indice >= digitos.length) break;
    formatado += caractere === "#" ? digitos[indice++] : caractere;
  }
  whatsapp.value = formatado + digitos.slice(indice);
  if (evento && antes < digitos.length) {
    let proximo = 0;
    let vistos = 0;
    while (proximo < whatsapp.value.length && vistos < antes) {
      if (/[0-9]/.test(whatsapp.value[proximo])) vistos++;
      proximo++;
    }
    whatsapp.setSelectionRange(proximo, proximo);
  }
}

function montarPaises() {
  const nomes = new Intl.DisplayNames(["pt-BR"], {type: "region"});
  const paises = Object.entries(config.paises_whatsapp).sort(([a], [b]) =>
    nomes.of(a).localeCompare(nomes.of(b), "pt-BR"));
  const selecionado = paisWhatsApp.value;
  paisWhatsApp.replaceChildren();
  for (const [pais, dados] of paises) {
    const bandeira = String.fromCodePoint(...Array.from(pais, letra => letra.charCodeAt(0) + 127397));
    paisWhatsApp.add(new Option(nomes.of(pais) + " " + bandeira + " +" + dados.codigo, pais));
  }
  paisWhatsApp.value = config.paises_whatsapp[selecionado] ? selecionado : "BR";
  mascaraWhatsApp();
}

function atualizarSenha() {
  const valor = senha.value;
  requisitos(valor).forEach((ok, indice) => {
    document.getElementById("requisitos-senha").children[indice].dataset.ok = String(Boolean(valor) && ok);
  });
  const forca = document.getElementById("forca-senha");
  forca.hidden = !valor;
  if (valor) {
    const grupos = [/\p{Ll}/u, /\p{Lu}/u, /[0-9]/, /[^\p{L}\p{N}\s]/u].filter(tipo => tipo.test(valor)).length;
    const nivel = !requisitos(valor).every(Boolean) ? 1 : valor.length >= 12 && grupos >= 3 ? 4 :
      valor.length >= 12 || grupos >= 3 ? 3 : 2;
    document.getElementById("nivel-senha").value = nivel;
    const rotulo = document.getElementById("rotulo-forca");
    const textoForca = "Força da senha: " + ["", "fraca", "razoável", "boa", "forte"][nivel];
    if (rotulo.textContent !== textoForca) rotulo.textContent = textoForca;
  }
  erroCampo("confirmar_senha", repetirSenha.value && repetirSenha.value !== valor ? "As senhas precisam coincidir." : "");
}

function requisitos(valor) {
  const normalizar = texto => texto.normalize("NFKC").trim().replace(/\s+/g, " ").toLocaleLowerCase("pt-BR");
  const normalizada = normalizar(valor);
  const comum = config?.bases_senhas_comuns?.some(base =>
    normalizada.startsWith(base) && /^[0-9!@#$%._-]*$/.test(normalizada.slice(base.length)));
  return [
    Array.from(valor).length >= 10,
    /\p{L}/u.test(valor) && /[0-9]/.test(valor),
    !comum,
    ![form.elements.email.value, form.elements.empresa.value].map(normalizar).includes(normalizada),
  ];
}

for (const olho of form.querySelectorAll("[data-senha]")) {
  olho.addEventListener("click", () => {
    const campo = form.elements[olho.dataset.senha];
    const mostrarSenha = campo.type === "password";
    campo.type = mostrarSenha ? "text" : "password";
    const acao = mostrarSenha ? "Ocultar" : "Mostrar";
    olho.setAttribute("aria-label", acao + (campo === senha ? " senha" : " confirmação da senha"));
    olho.setAttribute("aria-pressed", String(mostrarSenha));
  });
}

function atualizarSegmento() {
  const mostrarOutro = segmento.value === "Outro";
  campoSegmentoOutro.hidden = segmentoOutro.disabled = !mostrarOutro;
  if (!mostrarOutro) erroCampo("segmento_outro", "");
}

function validar() {
  const mensagens = {
    empresa: "Informe o nome da empresa com pelo menos 2 caracteres.",
    nome: "Informe seu nome com pelo menos 2 caracteres.",
    segmento: "Selecione o segmento da empresa.",
    cargo: "Selecione seu cargo.",
    segmento_outro: "Informe o segmento em até 60 caracteres.",
    whatsapp: "Confira o número e o país do WhatsApp.",
    email: "Informe um e-mail válido.",
    senha: "Confira os requisitos da senha.",
    confirmar_senha: "As senhas precisam coincidir.",
    aceite: "Confirme o aceite para continuar.",
  };
  const campos = form.elements;
  const correto = {
    empresa: campos.empresa.value.trim().length >= 2,
    nome: campos.nome.value.trim().length >= 2,
    segmento: !segmento.validity.valueMissing,
    cargo: !campos.cargo.validity.valueMissing,
    segmento_outro: segmentoOutro.disabled || !segmentoOutro.validity.tooLong,
    whatsapp: telefoneValido(),
    email: campos.email.validity.valid && campos.email.value.includes("."),
    senha: requisitos(senha.value).every(Boolean),
    confirmar_senha: Boolean(repetirSenha.value) && repetirSenha.value === senha.value,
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

form.addEventListener("input", (event) => {
  if (event.target.name) erroCampo(event.target.name, "");
  if ([senha, repetirSenha, form.elements.empresa, form.elements.email].includes(event.target)) atualizarSenha();
  if (event.target === whatsapp) mascaraWhatsApp(event);
  // Uma falha de conexão só se resolve ao carregar a configuração.
  if (tentarConfig.hidden) mensagemCadastro.textContent = "";
});

function abrirFormulario() {
  document.getElementById("comece")?.classList.remove("cadastro-fechado");
  montarPaises();
  atualizarSegmento();
  atualizarSenha();
  tentarConfig.hidden = true;
  enviar.disabled = false;
}
paisWhatsApp.addEventListener("change", () => {
  erroCampo("whatsapp", "");
  mascaraWhatsApp();
});
segmento.addEventListener("change", atualizarSegmento);
window.addEventListener("pageshow", atualizarSegmento);
tentarConfig.addEventListener("click", retomar);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (enviando || enviar.disabled || !config || !validar()) return;
  enviando = true;
  enviar.disabled = true;
  enviar.textContent = "Enviando e-mail…";
  mensagemCadastro.textContent = "";
  const dados = Object.fromEntries(new FormData(form));
  Object.assign(dados, origemParaEnviar());
  dados.aceite = form.elements.aceite.checked;
  dados.termos_versao = config.termos_versao;
  dados.privacidade_versao = config.privacidade_versao;
  try {
    const resposta = await api("iniciar", dados);
    guardarToken(resposta.token);
    senha.value = repetirSenha.value = "";
    atualizarSenha();
    confirmar.elements.codigo.value = "";
    mostrarConfirmacao({ ...resposta, email: dados.email.trim().toLowerCase() });
  } catch (error) {
    exibirErro(error, mensagemCadastro);
  } finally {
    enviando = false;
    enviar.textContent = "Enviar e-mail de confirmação";
    enviar.disabled = false;
  }
});

async function completar(situacao, tempo = 8000) {
  marcarConversao(situacao);
  if (["gratis", "teste", "pago"].includes(situacao.estado)) {
    const url = new URL(situacao.url, location.origin);
    if (url.origin !== location.origin || url.pathname !== "/entrar/") return false;
    if (["gratis", "teste"].includes(situacao.estado) && (chave || entradaCadastro)) {
      etapaPreparo.value = 2;
      const mensagem = "Seu painel está pronto. Estamos abrindo o acesso à sua conta.";
      if (mensagemProgresso.textContent !== mensagem) mensagemProgresso.textContent = mensagem;
      try {
        const acesso = await api("entrar", chave ? { chave } : { token, entrada: entradaCadastro }, tempo);
        if (acesso.url === "/app/") {
          etapaPreparo.value = 3;
          guardarLink("");
          guardarToken("");
          location.replace("/app/");
          return true;
        }
      } catch (erro) {
        if (!erro.status || [425, 429].includes(erro.status) || erro.status >= 500) return false;
      }
    }
    document.getElementById("acessar").href = url;
    const fim = document.getElementById("fim-teste");
    if (situacao.estado === "teste") {
      const formatar = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
      fim.textContent = "Seu painel ficará disponível até " + formatar.format(new Date(situacao.trial_expira_em)) + ".";
    } else {
      document.getElementById("titulo-sucesso").textContent = "Seu painel está pronto";
      fim.textContent = situacao.estado === "gratis" ? "Sua conta grátis está ativa, sem prazo para terminar." : "Sua assinatura está ativa.";
    }
    mostrar("sucesso");
    return true;
  }
  if (situacao.estado === "encerrando") {
    mostrar("progresso");
    etapaPreparo.hidden = true;
    document.getElementById("titulo-progresso").textContent = "Conta em encerramento";
    mensagemProgresso.textContent = "O prazo para assinar terminou. A conta e os dados do painel serão excluídos.";
    return true;
  }
  if (situacao.estado === "bloqueado") {
    mostrar("progresso");
    etapaPreparo.hidden = true;
    document.getElementById("titulo-progresso").textContent = "Seu teste terminou";
    mensagemProgresso.replaceChildren("Assine antes do prazo de exclusão informado por e-mail. ");
    const link = document.createElement("a");
    link.href = makeWhatsUrl("Olá, meu teste do Mark CRM terminou e quero contratar o plano Essencial.");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Assinar pelo WhatsApp";
    mensagemProgresso.append(link);
    return true;
  }
  return false;
}

async function acompanhar(inicial) {
  marcarConversao(inicial);
  const dados = chave ? { chave } : { token };
  const prazo = performance.now() + limitePreparo;
  const restante = () => Math.max(0, Math.ceil(prazo - performance.now()));
  document.getElementById("titulo-progresso").textContent = "Preparando sua conta…";
  mostrar("progresso");
  consultar.hidden = entradaProgresso.hidden = true;
  etapaPreparo.hidden = false;
  etapaPreparo.value = 1;
  mensagemProgresso.textContent = "Seu e-mail foi confirmado. Estamos preparando seu painel.";
  try {
    let situacao = inicial;
    while (restante()) {
      try {
        situacao ??= await api("status", dados, Math.min(8000, restante()));
        if (restante() && await completar(situacao, Math.min(8000, restante()))) return;
      } catch (error) {
        if (error.status && error.status !== 429 && error.status < 500) throw error;
      }
      situacao = null;
      const espera = Math.min(intervaloPreparo, restante());
      if (espera) await new Promise(resolver => setTimeout(resolver, espera));
    }
    etapaPreparo.hidden = true;
    entradaProgresso.hidden = false;
    mensagemProgresso.textContent = "A preparação está demorando. Você pode voltar à tela de entrada assim que o painel estiver pronto.";
    const { enviado } = await api("link-acesso", dados, 12000);
    if (enviado) mensagemProgresso.textContent = "A preparação está demorando. Enviamos o link de acesso para o seu e-mail.";
  } catch (error) {
    if (chave && error.status === 410) {
      guardarLink("");
      exibirEtapaLink("Seu e-mail foi confirmado. Quando o painel estiver pronto, você receberá o endereço de acesso.", "entrar-link");
      return;
    }
    etapaPreparo.hidden = true;
    mensagemProgresso.textContent = error.erro;
  }
  consultar.hidden = entradaProgresso.hidden = false;
}
consultar.addEventListener("click", () => acompanhar());

function atualizarContagem() {
  const restante = Math.max(0, Math.ceil((reenvioLiberado - Date.now()) / 1000));
  reenviar.disabled = confirmacaoOcupada || restante > 0;
  tempoReenvio.textContent = restante ? "Reenvio disponível em " + restante + " s" : "";
  if (!restante) clearInterval(intervaloReenvio);
}

function mostrarConfirmacao(situacao) {
  document.getElementById("destino-confirmacao").textContent = situacao.email ? "para " + situacao.email : "ao seu e-mail";
  reenvioLiberado = Date.now() + (situacao.reenvio_em || 0) * 1000;
  clearInterval(intervaloReenvio);
  intervaloReenvio = setInterval(atualizarContagem, 250);
  atualizarContagem();
  mostrar("confirmacao");
}

function ocuparConfirmacao(ocupada) {
  confirmacaoOcupada = ocupada;
  enviarCodigo.disabled = voltar.disabled = trocar.disabled = ocupada;
  corrigir.querySelector("button").disabled = ocupada;
  atualizarContagem();
}

function mostrarTrocaEmail(visivel) {
  corrigir.hidden = !visivel;
  trocar.setAttribute("aria-expanded", String(visivel));
  if (visivel) novoEmail.focus();
}
trocar.addEventListener("click", () => mostrarTrocaEmail(corrigir.hidden));

async function atualizarEmail(rota, mudanca = {}) {
  if (confirmacaoOcupada || !token) return;
  mensagemConfirmar.textContent = avisoConfirmacao.textContent = "";
  erroCampo("codigo", "");
  erroCampo("novo-email", "");
  ocuparConfirmacao(true);
  try {
    const situacao = await api(rota, { token, ...mudanca });
    if (situacao.estado === "pendente") {
      mostrarTrocaEmail(false);
      confirmar.elements.codigo.value = "";
      mostrarConfirmacao(situacao);
      avisoConfirmacao.textContent = "Enviamos um novo e-mail de confirmação.";
    } else if (!(await completar(situacao))) acompanhar();
  } catch (error) {
    if (error.status === 503 || error.status === 429) {
      try {
        const situacao = await api("status", { token });
        if (situacao.estado !== "pendente") {
          if (!(await completar(situacao))) acompanhar();
          return;
        }
        mostrarConfirmacao(situacao);
      } catch {
        // A mensagem do envio continua visível para uma nova tentativa.
      }
    }
    if (error.campo === "email") error.campo = "novo-email";
    exibirErro(error, mensagemConfirmar);
  } finally {
    ocuparConfirmacao(false);
  }
}
reenviar.addEventListener("click", () => atualizarEmail("reenviar"));
corrigir.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!novoEmail.validity.valid || !novoEmail.value.includes(".")) {
    exibirErro({ campo: "novo-email", erro: "Informe um e-mail válido." }, mensagemConfirmar);
    return;
  }
  atualizarEmail("trocar-email", { email: novoEmail.value });
});
novoEmail.addEventListener("input", () => erroCampo("novo-email", ""));

confirmar.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (enviarCodigo.disabled) return;
  if (!/^[0-9]{6}$/.test(confirmar.elements.codigo.value.trim())) {
    exibirErro({ campo: "codigo", erro: "Digite os seis números do código." }, mensagemConfirmar);
    return;
  }
  erroCampo("codigo", "");
  mensagemConfirmar.textContent = "";
  ocuparConfirmacao(true);
  enviarCodigo.textContent = "Confirmando…";
  try {
    const situacao = await api("confirmar", { token, codigo: confirmar.elements.codigo.value });
    if (tokenValido.test(situacao.entrada || "")) {
      entradaCadastro = situacao.entrada;
      guardarSessao(sessaoEntrada, entradaCadastro);
    }
    confirmar.elements.codigo.value = "";
    acompanhar(situacao);
  } catch (error) {
    exibirErro(error, mensagemConfirmar);
  } finally {
    ocuparConfirmacao(false);
    enviarCodigo.textContent = "Confirmar e criar painel";
  }
});

voltar.addEventListener("click", async () => {
  ocuparConfirmacao(true);
  try {
    await api("cancelar", { token });
    guardarToken("");
    mostrarTrocaEmail(false);
    mostrar("dados");
  } catch (error) {
    try {
      const situacao = await api("status", { token });
      if (situacao.estado === "pendente") mensagemConfirmar.textContent = error.erro;
      else if (!(await completar(situacao))) acompanhar();
    } catch (statusError) {
      if (statusError.status === 404) {
        guardarToken("");
        mostrar("dados");
      } else {
        mensagemConfirmar.textContent = error.erro;
      }
    }
  } finally {
    ocuparConfirmacao(false);
  }
});

function exibirEtapaLink(mensagem, acao) {
  mostrar("link");
  document.getElementById("mensagem-link").textContent = mensagem;
  for (const id of ["tentar-link", "voltar-link", "entrar-link"]) {
    document.getElementById(id).hidden = id !== acao;
  }
}

async function confirmarPeloLink() {
  exibirEtapaLink("Confirmando seu cadastro…");
  try {
    const situacao = await api("confirmar-link", { chave });
    acompanhar(situacao);
  } catch (error) {
    if (error.status === 410) {
      guardarLink("");
      exibirEtapaLink(error.erro, "voltar-link");
    } else {
      exibirEtapaLink(error.erro, "tentar-link");
    }
  }
}
document.getElementById("tentar-link").addEventListener("click", confirmarPeloLink);

async function retomar() {
  tentarConfig.hidden = true;
  mensagemCadastro.textContent = "";
  guardarOrigem();
  const fragmento = new URLSearchParams(location.hash.slice(1));
  if (fragmento.has("homologacao")) {
    history.replaceState(history.state, "", location.pathname + location.search);
    try {
      await api("homologacao", { token: fragmento.get("homologacao") });
    } catch (error) {
      mensagemCadastro.textContent = error.erro;
      return;
    }
  }
  if (fragmento.has("confirmar")) {
    const recebido = fragmento.get("confirmar");
    history.replaceState(history.state, "", location.pathname + location.search);
    if (tokenValido.test(recebido)) guardarLink(recebido);
    else {
      guardarLink("");
      exibirEtapaLink("O link está incompleto. Volte ao cadastro para solicitar um novo e-mail.", "voltar-link");
      return;
    }
  }
  chave = chave || lerSessao(sessaoLink);
  if (tokenValido.test(chave)) {
    // Pelo link do e-mail a configuração não seria lida; busca-a só para o pixel, sem atrasar a confirmação.
    api("config").then(resposta => { config = resposta; ligarPixel(); }, () => {});
    await confirmarPeloLink();
    return;
  }
  try {
    config = await api("config");
    if (config.simulacao || config.cadastro_abre_em_breve) {
      document.getElementById("comece")?.classList.add("cadastro-fechado");
      const contato = document.createElement("a");
      contato.href = makeWhatsUrl("Olá, quero criar minha conta no Mark CRM.");
      contato.textContent = "Fale no WhatsApp";
      mensagemCadastro.replaceChildren("O cadastro abre em breve. ", contato, ".");
      for (const campo of form.elements) campo.disabled = true;
      return;
    }
    if (!config.paises_whatsapp) throw { erro: "O cadastro está sendo atualizado. Tente novamente em instantes." };
    ligarPixel();
    abrirFormulario();
    const salvo = lerSessao(sessao);
    if (tokenValido.test(salvo)) {
      const prova = lerSessao(sessaoEntrada);
      guardarToken(salvo);
      if (tokenValido.test(prova)) {
        entradaCadastro = prova;
        guardarSessao(sessaoEntrada, prova);
      }
      const situacao = await api("status", { token });
      if (situacao.estado === "pendente") mostrarConfirmacao(situacao);
      else acompanhar(situacao);
      return;
    }
  } catch (error) {
    if (token && error.status !== 404) {
      mostrar("confirmacao");
      mensagemConfirmar.textContent = error.erro || "Não foi possível consultar o cadastro. Tente novamente.";
      return;
    }
    guardarToken("");
    if (!config?.paises_whatsapp) {
      mensagemCadastro.textContent = error.erro || "Não foi possível iniciar o cadastro.";
      tentarConfig.hidden = false;
    }
  }
}
retomar();
