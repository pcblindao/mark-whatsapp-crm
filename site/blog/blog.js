const themeButton = document.querySelector("#tema");
const root = document.documentElement;
const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");

function updateThemeButton() {
  const dark = (root.dataset.tema || (systemTheme.matches ? "escuro" : "claro")) === "escuro";
  themeButton.setAttribute("aria-pressed", String(dark));
  themeButton.textContent = dark ? "☀" : "☾";
}

updateThemeButton();
systemTheme.addEventListener("change", updateThemeButton);
themeButton.addEventListener("click", () => {
  root.dataset.tema = themeButton.getAttribute("aria-pressed") === "true" ? "claro" : "escuro";
  try {
    localStorage.setItem("mark-crm-blog-tema", root.dataset.tema);
  } catch {}
  updateThemeButton();
});

const filters = document.querySelector("#filtros");

if (filters) {
  const search = document.querySelector("#busca");
  const categories = [...filters.querySelectorAll("[data-categoria]")];
  const formats = [...filters.querySelectorAll("[data-formato]")];
  const cards = [...document.querySelectorAll("[data-categorias]")];
  const results = document.querySelector("#resultados");
  const reset = document.querySelector("#limpar");
  let currentCategory = "";
  let currentFormat = "";

  function normalize(value) {
    return value.toLocaleLowerCase("pt-BR").normalize("NFD").replace(/\p{M}/gu, "");
  }

  const searchable = cards.map(card => ({
    card,
    text: normalize(card.textContent),
    categories: card.dataset.categorias.split("|"),
  }));

  function refresh() {
    const words = normalize(search.value).trim().split(/\s+/).filter(Boolean);
    let count = 0;
    for (const entry of searchable) {
      const inCategory = !currentCategory || entry.categories.includes(currentCategory);
      const inFormat = !currentFormat || entry.card.dataset.formato === currentFormat;
      entry.card.hidden = !inCategory || !inFormat || !words.every(word => entry.text.includes(word));
      if (!entry.card.hidden) count++;
    }
    results.textContent = count === 0 ? "Nenhum artigo encontrado." :
      count === 1 ? "1 artigo encontrado." : `${count} artigos encontrados.`;
    reset.hidden = count !== 0;
  }

  function markSelected(group, selected) {
    for (const button of group) {
      button.setAttribute("aria-pressed", String(button === selected));
    }
  }

  for (const group of [categories, formats]) {
    for (const button of group) button.addEventListener("click", () => {
      if (group === categories) currentCategory = button.dataset.categoria;
      else currentFormat = button.dataset.formato;
      markSelected(group, button);
      refresh();
    });
  }
  search.addEventListener("input", refresh);
  filters.addEventListener("submit", event => event.preventDefault());
  reset.addEventListener("click", () => {
    search.value = "";
    currentCategory = currentFormat = "";
    markSelected(categories, categories[0]);
    markSelected(formats, formats[0]);
    refresh();
    search.focus();
  });
  filters.hidden = false;
  refresh();
}

for (const preview of document.querySelectorAll(".video-play")) {
  preview.hidden = false;
  preview.addEventListener("click", () => {
    const player = document.createElement("iframe");
    player.src = `https://www.youtube-nocookie.com/embed/${preview.dataset.video}?autoplay=1`;
    player.title = preview.dataset.title;
    player.allow = "autoplay; encrypted-media; picture-in-picture";
    player.allowFullscreen = true;
    player.referrerPolicy = "strict-origin-when-cross-origin";
    preview.replaceWith(player);
    player.focus();
  }, { once: true });
}
