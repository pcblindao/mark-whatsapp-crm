// Links antigos podem conter uma chave. Não a encaminhe ao WhatsApp.
(() => {
  if (location.hash) history.replaceState(null, "", location.pathname + location.search);
  const expirado = new URLSearchParams(location.search).get("teste") === "expirado";
  document.getElementById("fim-teste").hidden = !expirado;
  const numeros = document.getElementById("whatsapp_extra");
  const blocos = document.getElementById("armazenamento_extra");
  const total = document.getElementById("total");
  const link = document.getElementById("assinar-whatsapp");
  const real = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  function atualizar() {
    if (!numeros.validity.valid || !blocos.validity.valid) {
      total.value = "Confira as quantidades";
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
      return;
    }
    const wa = numeros.valueAsNumber, disco = blocos.valueAsNumber;
    total.value = real.format((9700 + 4700 * wa + 2990 * disco) / 100);
    const pedido = ["Olá, quero contratar o plano Essencial do Mark CRM."];
    if (wa) pedido.push(wa + " × número de WhatsApp adicional");
    if (disco) pedido.push(disco + " × bloco de 10 GB");
    pedido.push("Total mensal: " + total.value);
    link.href = makeWhatsUrl(pedido.join("\n"));
    link.removeAttribute("aria-disabled");
  }
  document.getElementById("planos").addEventListener("input", atualizar);
  atualizar();
})();
