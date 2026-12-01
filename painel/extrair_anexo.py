"""Extrai texto de um documento enviado ao 'Pergunte à IA'.

Roda em processo e ambiente separados do painel (venv mark-painel-anexos),
com tempo limitado pelo chamador. Uso: python -I extrair_anexo.py TIPO CAMINHO
Imprime o texto (UTF-8) e sai com 0; 3 = sem texto legível; 4 = formato inválido.
"""
import sys

LIMITE = 60_000


def pdf(caminho):
    from pypdf import PdfReader
    leitor = PdfReader(caminho)
    if leitor.is_encrypted:
        try:
            leitor.decrypt("")
        except Exception:
            raise ValueError("PDF protegido por senha")
    partes, total = [], 0
    for i, pagina in enumerate(leitor.pages[:200], 1):
        t = (pagina.extract_text() or "").strip()
        if t:
            partes.append(f"[página {i}]\n{t}")
            total += len(t)
            if total > LIMITE:
                break
    return "\n\n".join(partes)


def docx(caminho):
    import docx as d
    doc = d.Document(caminho)
    linhas = [p.text for p in doc.paragraphs if p.text.strip()]
    for tabela in doc.tables:
        for linha in tabela.rows:
            linhas.append(" | ".join(c.text.strip() for c in linha.cells))
    return "\n".join(linhas)


def xlsx(caminho):
    from openpyxl import load_workbook
    wb = load_workbook(caminho, read_only=True, data_only=True)
    partes, total = [], 0
    for ws in wb.worksheets[:20]:
        partes.append(f"[planilha {ws.title}]")
        for linha in ws.iter_rows(values_only=True, max_row=3000):
            if any(v is not None and str(v).strip() for v in linha):
                t = " | ".join("" if v is None else str(v) for v in linha).rstrip(" |")
                partes.append(t)
                total += len(t)
                if total > LIMITE:
                    return "\n".join(partes)
    return "\n".join(partes)


def pptx(caminho):
    from pptx import Presentation
    partes = []
    for i, slide in enumerate(Presentation(caminho).slides, 1):
        textos = [s.text_frame.text for s in slide.shapes if getattr(s, "has_text_frame", False) and s.text_frame.text.strip()]
        if textos:
            partes.append(f"[slide {i}]\n" + "\n".join(textos))
    return "\n\n".join(partes)


def main(tipo, caminho):
    leitor = {"pdf": pdf, "docx": docx, "xlsx": xlsx, "pptx": pptx}.get(tipo)
    if not leitor:
        return 4
    try:
        texto = leitor(caminho)
    except Exception as exc:  # arquivo corrompido, protegido ou com extensão trocada
        print(type(exc).__name__ + ": " + str(exc)[:200], file=sys.stderr)
        return 4
    texto = (texto or "").strip()
    if not texto:
        return 3
    sys.stdout.write(texto[:LIMITE])
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(*sys.argv[1:3]))
