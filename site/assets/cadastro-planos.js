"use strict";

const exemplosDeUso = {
  solo: {},
  loja: { usuario: 2, contatos: 1, disco: 1, numero: 1, estoque: 1, financeiro: 1 },
  hotel: { usuario: 4, contatos: 2, disco: 2, numero: 1, hotel: 1, agentes: 1 },
};

function mensalidadeEmCentavos(itens) {
  return itens.reduce((soma, { quantidade, centavos }) => soma + quantidade * centavos, 0);
}

function ligarSimulador(raiz) {
  const campos = Array.from(raiz.querySelectorAll("[data-item]"));
  const exemplos = raiz.querySelector("[data-exemplo]");
  const total = raiz.querySelector("[data-total]");
  const escolhas = raiz.querySelector("[data-escolhas]");
  const reais = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  const pedido = raiz.querySelector(".uso-cta");
  function atualizar() {
    const itens = campos.map(campo => ({
      quantidade: campo.type === "checkbox" ? Number(campo.checked) : Number(campo.value),
      centavos: Number(campo.dataset.centavos),
    }));
    if (campos.some(campo => !campo.validity.valid)) {
      pedido.removeAttribute("href");
      pedido.setAttribute("aria-disabled", "true");
      total.textContent = "Revise a quantidade";
      escolhas.textContent = "Use números inteiros entre 0 e 999.";
      return;
    }
    total.textContent = reais.format(mensalidadeEmCentavos(itens) / 100);
    const selecionados = campos.flatMap((campo, i) => {
      if (!itens[i].quantidade) return [];
      const rotulo = campo.closest("label")?.querySelector("span")?.firstChild.textContent
        || campo.getAttribute("aria-label").replace(/^Incluir /, "");
      return [itens[i].quantidade + " × " + rotulo];
    });
    escolhas.textContent = selecionados.length ? selecionados.join(" · ") : "Somente o núcleo base.";
    const linhas = [
      selecionados.length ? "Olá, quero contratar os seguintes itens do Mark CRM." : "Quero implantar IA na minha empresa",
      ...selecionados,
      "Total mensal: " + total.textContent,
    ];
    pedido.href = makeWhatsUrl(linhas.join("\n"));
    pedido.textContent = selecionados.length ? "Contratar pelo WhatsApp" : "Tirar dúvidas pelo WhatsApp";
    pedido.removeAttribute("aria-disabled");
  }
  exemplos.addEventListener("change", () => {
    const exemplo = exemplosDeUso[exemplos.value];
    for (const campo of campos) {
      const unidades = exemplo[campo.dataset.item] || 0;
      if (campo.type === "checkbox") campo.checked = Boolean(unidades);
      else campo.value = unidades;
    }
    atualizar();
  });
  for (const campo of campos) campo.addEventListener("input", () => {
    exemplos.value = "personalizado";
    atualizar();
  });
  atualizar();
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { exemplosDeUso, mensalidadeEmCentavos };
}
if (typeof document !== "undefined") {
  const legado = document.getElementById("assinatura-anterior");
  const parametros = new URLSearchParams(location.search);
  if (legado && (parametros.has("conta") || parametros.get("teste") === "expirado")) {
    document.getElementById("oferta-atual").hidden = true;
    legado.hidden = false;
    const script = document.createElement("script");
    script.src = "/assets/cadastro-planos-legado.js";
    document.head.append(script);
  } else {
    document.querySelectorAll("[data-simulador]").forEach(ligarSimulador);
  }
}
