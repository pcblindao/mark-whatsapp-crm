const linkPlano = document.getElementById("escolher-plano");
const destino = new URL(linkPlano.href);
const sufixo = "." + destino.hostname;
if (location.hostname.endsWith(sufixo)) {
  const conta = location.hostname.slice(0, -sufixo.length);
  if (/^[a-z][a-z0-9-]{1,29}[a-z0-9]$/.test(conta)) {
    destino.searchParams.set("conta", conta);
    linkPlano.href = destino;
  }
}
