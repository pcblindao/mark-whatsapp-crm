const form = document.getElementById("planos");
const total = document.getElementById("total");
const mensagem = document.getElementById("mensagem-planos");
const acesso = document.getElementById("acesso-assinatura");
const enviarLink = document.getElementById("enviar-link");
const submit = form.querySelector("button[type=submit]");
const campos = form.elements;
const query = new URLSearchParams(location.search);
const slug = query.get("conta") || "";
const contaValida = /^[a-z][a-z0-9-]{1,29}[a-z0-9]$/;
const tokenValido = /^[A-Za-z0-9_-]{43}$/;
const chave = new URLSearchParams(location.hash.slice(1)).get("chave") || "";
const real = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

let checkout;
let pedindoFatura = false;
if (contaValida.test(slug)) campos.conta.value = slug;
if (location.hash) history.replaceState(null, "", location.pathname + location.search);
document.getElementById("fim-teste").hidden = query.get("teste") !== "expirado";

function tokenDaConta(conta) {
  if (conta === slug && tokenValido.test(chave)) return chave;
  try {
    return sessionStorage.getItem("markcrm.cadastro.token") || "";
  } catch {
    return "";
  }
}

function avisarAcesso() {
  const temToken = tokenValido.test(tokenDaConta(campos.conta.value));
  acesso.textContent = temToken ? "" : "Confirme o acesso com um link enviado ao e-mail do cadastro.";
  submit.disabled = !checkout || !temToken || pedindoFatura;
}

function quantidade(campo) {
  return campo.validity.valid ? campo.valueAsNumber : null;
}

function atualizarTotal() {
  const wa = quantidade(campos.whatsapp_extra);
  const disco = quantidade(campos.armazenamento_extra);
  total.value = wa === null || disco === null ? "Confira as quantidades" : real.format((9700 + 4700 * wa + 2990 * disco) / 100);
}
form.addEventListener("input", atualizarTotal);
for (const campo of [campos.whatsapp_extra, campos.armazenamento_extra]) {
  campo.addEventListener("input", () => { campos.aceite_mensal.checked = false; });
}
campos.conta.addEventListener("input", (event) => {
  event.target.value = event.target.value.toLowerCase();
  if (checkout) avisarAcesso();
});

async function requisitar(path, dados) {
  const options = { signal: AbortSignal.timeout(dados ? 24000 : 8000) };
  if (dados) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(dados);
  }
  try {
    const resposta = await fetch(path, options);
    const body = await resposta.json();
    if (!resposta.ok) throw { ...body, status: resposta.status };
    return body;
  } catch (error) {
    if (error.erro) throw error;
    throw { erro: "Não foi possível consultar a assinatura. Tente novamente em instantes." };
  }
}

enviarLink.addEventListener("click", async () => {
  if (!campos.conta.reportValidity()) return;
  enviarLink.disabled = true;
  mensagem.textContent = "";
  acesso.textContent = "Solicitando o link…";
  try {
    await requisitar("/api/cadastro/link-assinatura", { slug: campos.conta.value });
    acesso.textContent = "Se o endereço estiver cadastrado, o link chegará ao e-mail da conta. Ele vale por 30 minutos.";
  } catch (error) {
    acesso.textContent = error.erro;
  } finally {
    enviarLink.disabled = false;
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pedindoFatura || !checkout) return;
  pedindoFatura = true;
  submit.disabled = true;
  submit.textContent = "Preparando fatura…";
  mensagem.textContent = "";
  const dados = {
    slug: campos.conta.value,
    token: tokenDaConta(campos.conta.value),
    whatsapp_extra: campos.whatsapp_extra.valueAsNumber,
    armazenamento_extra: campos.armazenamento_extra.valueAsNumber,
    pagador_nome: campos.pagador_nome.value,
    cpf_cnpj: campos.cpf_cnpj.value,
    aceite_mensal: campos.aceite_mensal.checked,
  };
  try {
    for (let i = 0; i < 20; i += 1) {
      const resposta = await requisitar(checkout, dados);
      if (resposta.estado === "fatura") {
        const fatura = new URL(resposta.url_pagamento);
        if (fatura.protocol !== "https:" || !["asaas.com", "www.asaas.com", "sandbox.asaas.com"].includes(fatura.host)) {
          throw { erro: "Não foi possível abrir a fatura do Asaas." };
        }
        location.assign(fatura.href);
        return;
      }
      if (resposta.estado === "pago" || resposta.estado === "pagamento_confirmado") {
        mensagem.textContent = "Pagamento identificado. Abra o painel para conferir o acesso.";
        return;
      }
      await new Promise((resolver) => setTimeout(resolver, 1500));
    }
    mensagem.textContent = "O pedido segue em preparação. Tente abrir a fatura novamente daqui a instantes.";
  } catch (error) {
    mensagem.textContent = error.erro;
    if (error.campo) campos[error.campo]?.focus();
  } finally {
    pedindoFatura = false;
    submit.textContent = "Assinar";
    submit.disabled = !tokenValido.test(tokenDaConta(campos.conta.value));
  }
});

async function ligarCheckout() {
  try {
    const dados = await requisitar("/api/cadastro/config");
    if (dados.simulacao || dados.cadastro_abre_em_breve) {
      mensagem.textContent = "A assinatura ainda não está aberta. Fale com a gente pelo WhatsApp.";
      return;
    }
    const dias = dados.prazo_exclusao_dias;
    if (Number.isSafeInteger(dias) && dias > 0) {
      const prazo = dias === 1 ? "1 dia" : dias + " dias";
      document.getElementById("regra-encerramento").textContent =
        "Sem pagamento confirmado, a conta e os dados do painel serão excluídos após " + prazo + " de bloqueio. Confira a data no e-mail.";
    }
    if (typeof dados.checkout !== "string" || !/^\/api\/cadastro\/[a-z-]+$/.test(dados.checkout)) throw new Error();
    checkout = dados.checkout;
    enviarLink.hidden = false;
    avisarAcesso();
  } catch {
    mensagem.textContent = "A assinatura está temporariamente indisponível. Fale com o suporte pelo WhatsApp.";
  }
}
atualizarTotal();
ligarCheckout();
