"""Check inline JavaScript with the parser used by Node."""

import subprocess
from html.parser import HTMLParser
from pathlib import Path


class ScriptParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        if tag != "script":
            return
        attrs = dict(attrs)
        if "src" in attrs:
            return
        kind = (attrs.get("type") or "").split(";", 1)[0].strip().lower()
        if kind in {"", "module", "text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript"}:
            self.script = self.getpos()[0], kind, []

    def handle_data(self, data):
        if self.script is not None:
            self.script[2].append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.scripts.append(self.script)
            self.script = None


def main():
    checked = 0
    failed = False
    for html in sorted(Path("painel").rglob("*.html")):
        parser = ScriptParser()
        parser.feed(html.read_text(encoding="utf-8-sig"))
        parser.close()
        if parser.script is not None:
            print(f"{html}:{parser.script[0]}: script sem fechamento", flush=True)
            failed = True
        for line, kind, chunks in parser.scripts:
            mode = "module" if kind == "module" else "commonjs"
            result = subprocess.run(
                ["node", "--check", f"--input-type={mode}"],
                input=("\n" * (line - 1) + "".join(chunks)).encode(),
                capture_output=True,
                check=False,
            )
            checked += 1
            if result.returncode:
                print(f"{html}:{line}: {result.stderr.decode(errors='replace')}", flush=True)
                failed = True
    print(f"{checked} scripts verificados.")
    return 1 if failed or checked == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
