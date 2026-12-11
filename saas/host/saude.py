"""markctl saude. O registro determina quem deveria estar ativo, mesmo com Docker parado."""
import argparse
import csv
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NIVEIS = ("ok", "atenção", "problema")
SONDA = """import sys, urllib.request
try:
    resposta = urllib.request.urlopen('http://127.0.0.1:'+sys.argv[1]+'/api/prontidao', timeout=2.5)
except urllib.error.HTTPError as erro:
    if erro.code != 503:
        raise
    resposta = erro
with resposta as r:
    sys.stdout.buffer.write(r.read(131073))
"""


def alvos(registro):
    resultado = []
    with registro.open(encoding="utf-8") as f:
        for conta in csv.DictReader(f, delimiter="\t"):
            slug = conta["slug"]
            if not re.fullmatch(r"[a-z][a-z0-9-]{2,30}", slug):
                raise ValueError("registro inválido")
            matriz = (registro.parent / "tenants" / slug / "compose.matriz.yaml").is_file()
            if conta["estado"] != "ativo" and not matriz:
                continue
            resultado.append((slug, 8780))
            if matriz:
                resultado.append((slug, 8781))
    return resultado


def consultar(slug, porta, prazo):
    saida = {"conta": slug, "painel": "conta2" if porta == 8781 else "principal"}
    for tentativa in range(2):
        restante = prazo - time.monotonic()
        if restante <= 0:
            break
        try:
            p = subprocess.run(["docker", "exec", "crm-" + slug, "python", "-c", SONDA, str(porta)],
                               capture_output=True, timeout=min(3, restante), check=True)
            if len(p.stdout) > 131072:
                raise ValueError("resposta grande")
            d = json.loads(p.stdout)
            if d["versao"] != 1 or not isinstance(d["motivos"], list) or not d["numeros"]:
                raise ValueError("resposta incompleta")
            grau = NIVEIS.index(d["estado"])
            campos = ("estado", "motivos", "medido_em", "numeros", "filas_s", "disco_percentual", "falhas")
            return grau, {**saida, **{campo: d[campo] for campo in campos}}
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            if tentativa == 0:
                time.sleep(0.15)
    return 2, dict(saida, estado="problema", motivos=["prontidão indisponível"])


def executar(registro):
    prazo = time.monotonic() + 8
    try:
        lista = alvos(registro)
        if not lista:
            raise ValueError("sem contas ativas")
    except (OSError, ValueError, KeyError, csv.Error):
        return 2, {"estado": "problema", "motivos": ["registro indisponível ou sem contas ativas"], "contas": []}
    with ThreadPoolExecutor(max_workers=8) as pool:
        tarefas = [pool.submit(consultar, slug, porta, prazo) for slug, porta in lista]
        resultados = [t.result() for t in tarefas]
    grau = max(g for g, _ in resultados)
    return grau, {"estado": NIVEIS[grau], "contas": [c for _, c in resultados]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("registro", type=Path)
    parser.add_argument("--json", action="store_true", help="omite o resumo em stderr")
    args = parser.parse_args()
    grau, resultado = executar(args.registro)
    if not args.json:
        for conta in resultado["contas"]:
            print(f"{conta['conta']}/{conta['painel']}  {conta['estado']}  " + ", ".join(conta["motivos"]), file=sys.stderr)
        for motivo in resultado.get("motivos", []):
            print(motivo, file=sys.stderr)
    print(json.dumps(resultado, ensure_ascii=False))
    return grau


if __name__ == "__main__":
    sys.exit(main())
