"""Exporta as capas SVG para WebP e JPG com Chrome headless."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from capas import HEIGHT, WIDTH

CAPAS = Path(__file__).resolve().parent.parent / "capas"


def find_chrome(explicit):
    candidates = [explicit, shutil.which("chrome"), shutil.which("google-chrome"),
                  shutil.which("chromium")]
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe")
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    raise SystemExit("Chrome não encontrado. Informe o executável em --chrome.")


def export(chrome):
    sources = sorted(CAPAS.glob("*.svg"))
    if not sources:
        raise SystemExit("Rode gerar.py para criar as capas SVG primeiro.")
    embedded = {
        path.stem: base64.b64encode(path.read_bytes()).decode("ascii") for path in sources
    }
    page = f"""<!doctype html><meta charset="utf-8"><pre id="resultado"></pre><script>
const sources = {json.dumps(embedded).replace("<", "\\u003c")};
const result = document.querySelector("#resultado");

async function render(name, source) {{
  const image = new Image();
  image.src = "data:image/svg+xml;base64," + source;
  await image.decode();
  if (image.naturalWidth !== {WIDTH} || image.naturalHeight !== {HEIGHT}) {{
    throw new Error("Tamanho incorreto: " + name);
  }}
  const canvas = document.createElement("canvas");
  canvas.width = {WIDTH};
  canvas.height = {HEIGHT};
  canvas.getContext("2d").drawImage(image, 0, 0);
  return [name, {{
    webp: canvas.toDataURL("image/webp", 0.9),
    jpg: canvas.toDataURL("image/jpeg", 0.93),
  }}];
}}

Promise.all(Object.entries(sources).map(([name, source]) => render(name, source)))
  .then(entries => result.textContent = JSON.stringify(Object.fromEntries(entries)))
  .catch(error => result.textContent = JSON.stringify({{error: error.message}}));
</script>"""
    with TemporaryDirectory(prefix="markcrm-capas-") as scratch:
        folder = Path(scratch)
        source = folder / "exportar.html"
        source.write_text(page, encoding="utf-8")
        completed = subprocess.run(
            [str(chrome), "--headless", "--disable-background-networking", "--no-first-run",
             "--user-data-dir=" + str(folder / "perfil"), "--virtual-time-budget=10000",
             "--dump-dom", source.as_uri()],
            check=True, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )
    match = re.search(r'<pre id="resultado">(.+?)</pre>', completed.stdout)
    if not match:
        raise RuntimeError("Chrome não retornou as imagens exportadas.")
    rendered = json.loads(match[1])
    if "error" in rendered or set(rendered) != set(embedded):
        raise RuntimeError(rendered.get("error", "Chrome retornou uma lista incompleta de capas."))

    files = {}
    for name, formats in rendered.items():
        for extension, mime in (("webp", "image/webp"), ("jpg", "image/jpeg")):
            header, payload = formats[extension].split(",", 1)
            if header != f"data:{mime};base64":
                raise RuntimeError(f"Formato incorreto ao exportar {name}.{extension}.")
            files[CAPAS / f"{name}.{extension}"] = base64.b64decode(payload, validate=True)
    for target, data in files.items():
        target.write_bytes(data)
    print(f"{len(sources)} capas exportadas em WebP e JPG ({WIDTH} × {HEIGHT}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="Caminho do executável do Chrome, se necessário.")
    export(find_chrome(parser.parse_args().chrome))
