// Destino comercial comum ao site, cadastro e tela de teste encerrado.
const WHATS_VENDAS = "5511970530923";
function makeWhatsUrl(texto) {
  return "https://wa.me/" + WHATS_VENDAS + "?text=" + encodeURIComponent(texto);
}
for (const link of document.querySelectorAll("[data-whats-text]")) {
  link.href = makeWhatsUrl(link.dataset.whatsText);
}
