"""Anexos do 'Pergunte à IA': fotos, PDFs, documentos, planilhas, áudios e gravações.

- Fotos são reprocessadas (sem metadados, no máximo 1600 px) e enviadas à IA conectada.
- Áudios, vídeos e gravações do microfone passam pelo transcritor local (Whisper).
- PDF/Word/Excel/PowerPoint são lidos em um processo e ambiente separados.
- Textos simples (txt, csv, json...) são decodificados direto.
Nada é guardado: os arquivos ficam numa pasta temporária apagada ao fim da pergunta.
"""
import base64
import hashlib
import io
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import disco_conta
import threading
import time
from pathlib import Path

MAX_ARQUIVOS = 6
MAX_ARQUIVO = 20 * 1024 * 1024
MAX_TOTAL = 25 * 1024 * 1024
MAX_TEXTO = 40_000
MAX_TEXTO_TOTAL = 90_000

IMAGEM = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}
AUDIO = {"ogg", "oga", "opus", "mp3", "m4a", "aac", "wav", "webm", "amr", "flac", "mp4", "mov", "3gp", "mkv", "m4v", "weba"}
DOCUMENTO = {"pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "xlsm": "xlsx", "pptx": "pptx"}
TEXTO = {"txt", "csv", "tsv", "md", "json", "xml", "html", "htm", "log", "ini", "yaml", "yml"}

_jobs = {}
_jobs_lock = threading.Lock()
_extrair_sem = threading.Semaphore(2)


def _ext(nome, mime):
    ext = Path(nome).suffix.lower().lstrip(".")
    if ext:
        return ext
    return {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "audio/webm": "webm",
            "audio/ogg": "ogg", "application/pdf": "pdf", "text/plain": "txt"}.get((mime or "").split(";")[0], "")


def _nome_seguro(nome):
    nome = Path(str(nome or "arquivo")).name
    nome = re.sub(r"[\x00-\x1f\\/:*?\"<>|]", "_", nome).strip() or "arquivo"
    return nome[:120]


def validar(anexos):
    """Decodifica e confere limites; devolve [(nome, ext, bytes, voz)]."""
    if not isinstance(anexos, list) or not 1 <= len(anexos) <= MAX_ARQUIVOS:
        raise ValueError(f"Envie de 1 a {MAX_ARQUIVOS} anexos por pergunta.")
    saida, total = [], 0
    for item in anexos:
        if not isinstance(item, dict) or not isinstance(item.get("dados"), str):
            raise ValueError("Anexo inválido.")
        nome = _nome_seguro(item.get("nome"))
        try:
            dados = base64.b64decode(item["dados"], validate=True)
        except (ValueError, TypeError):
            raise ValueError(f"Não consegui ler o anexo {nome}.")
        if not dados:
            raise ValueError(f"O anexo {nome} está vazio.")
        if len(dados) > MAX_ARQUIVO:
            raise ValueError(f"{nome} passa de 20 MB.")
        total += len(dados)
        if total > MAX_TOTAL:
            raise ValueError("Os anexos juntos passam de 25 MB.")
        saida.append((nome, _ext(nome, item.get("tipo")), dados, bool(item.get("voz"))))
    return saida


def _imagem(dados, destino):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 60_000_000
    with Image.open(io.BytesIO(dados)) as im:
        im.seek(0)
        im = im.convert("RGB")
        im.thumbnail((1600, 1600))
        im.save(destino, "JPEG", quality=85)
    return destino


def _whisper_python():
    padrao = Path.home() / ".local/share/mark-whatsapp-whisper/venv/bin/python"
    return os.environ.get("PAINEL_WHISPER_PYTHON") or (str(padrao) if padrao.is_file() else "")


def _transcrever(g, caminho):
    python = _whisper_python()
    if not python:
        raise RuntimeError("transcritor local indisponível")
    cmd = [python, os.path.join(g["AQUI"], "transcrever_audio.py"), caminho, os.environ.get("PAINEL_WHISPER_MODELO") or "base"]
    if shutil.which("nice"):
        cmd = ["nice", "-n", "10", *cmd]
    trabalho = g["_submeter_transcricao"](_executar_transcricao_anexo, cmd)
    if trabalho is None:
        raise RuntimeError("transcritor ocupado. Tente de novo.")
    return trabalho.result()


def _executar_transcricao_anexo(cmd):
    r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=600)
    if r.returncode == 2:
        raise RuntimeError("áudio acima de 15 minutos")
    if r.returncode:
        raise RuntimeError("o transcritor não conseguiu ler este arquivo")
    texto = re.sub(r"\s+", " ", r.stdout or "").strip()
    if not texto:
        raise RuntimeError("nenhuma fala clara encontrada")
    return texto[:MAX_TEXTO]


def _extrair(tipo, caminho):
    python = Path.home() / ".local/share/mark-painel-anexos/venv/bin/python"
    script = Path(__file__).with_name("extrair_anexo.py")
    if not python.is_file():
        raise RuntimeError("leitor de documentos não instalado")
    if not _extrair_sem.acquire(timeout=120):
        raise RuntimeError("leitor de documentos ocupado")
    try:
        r = subprocess.run([str(python), "-I", str(script), tipo, caminho], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=90, cwd=os.path.dirname(caminho))
    except subprocess.TimeoutExpired:
        raise RuntimeError("o documento demorou demais para ser lido")
    finally:
        _extrair_sem.release()
    if r.returncode == 3:
        raise RuntimeError("sem texto selecionável (pode ser digitalizado; envie como foto)")
    if r.returncode:
        raise RuntimeError("arquivo corrompido, protegido por senha ou em formato inválido")
    return (r.stdout or "").strip()[:MAX_TEXTO]


def _texto(dados):
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return dados.decode(cod)[:MAX_TEXTO]
        except UnicodeDecodeError:
            continue
    return ""


def preparar(g, arquivos, pasta, aceita_imagem):
    """Devolve (contexto_para_IA, caminhos_de_imagem, resumo_para_tela, fala_da_gravacao)."""
    contexto, imagens, resumo, fala = [], [], [], ""
    usado = 0
    for i, (nome, ext, dados, voz) in enumerate(arquivos, 1):
        item = {"nome": nome}
        bruto = os.path.join(pasta, f"anexo{i}.{ext or 'bin'}")
        with open(bruto, "wb") as f:
            f.write(dados)
        try:
            if ext in IMAGEM:
                item["tipo"] = "foto"
                if not aceita_imagem:
                    raise RuntimeError("a IA conectada não recebe imagens; conecte a conta ChatGPT ou uma chave de API em Integrações")
                imagens.append(_imagem(dados, os.path.join(pasta, f"imagem{i}.jpg")))
                contexto.append({"arquivo": nome, "tipo": "foto", "conteudo": f"imagem anexada nº {len(imagens)}"})
            elif ext in AUDIO:
                item["tipo"] = "gravação" if voz else ("vídeo" if ext in {"mp4", "mov", "3gp", "mkv", "m4v"} else "áudio")
                texto = _transcrever(g, bruto)
                if voz and not fala:
                    fala = texto
                item["texto"] = texto[:400]
                contexto.append({"arquivo": nome, "tipo": item["tipo"] + " (transcrição)", "conteudo": texto})
                usado += len(texto)
            elif ext in DOCUMENTO:
                item["tipo"] = ext.upper()
                texto = _extrair(DOCUMENTO[ext], bruto)
                contexto.append({"arquivo": nome, "tipo": ext, "conteudo": texto[:max(0, MAX_TEXTO_TOTAL - usado)]})
                usado += len(texto)
            elif ext in TEXTO:
                item["tipo"] = ext.upper()
                texto = _texto(dados)
                if not texto.strip():
                    raise RuntimeError("arquivo de texto vazio ou ilegível")
                contexto.append({"arquivo": nome, "tipo": ext, "conteudo": texto[:max(0, MAX_TEXTO_TOTAL - usado)]})
                usado += len(texto)
            else:
                item["tipo"] = ext.upper() or "arquivo"
                raise RuntimeError("formato não suportado")
            item["status"] = "ok"
        except Exception as exc:
            item["status"] = "erro"
            item["detalhe"] = str(exc)[:160] if isinstance(exc, RuntimeError) else "não foi possível ler este arquivo"
            contexto.append({"arquivo": nome, "tipo": item.get("tipo", ""), "erro": item["detalhe"]})
        resumo.append(item)
    return contexto, imagens, resumo, fala


def aceita_imagem(g):
    return g["_ia_cfg"]().get("provedor") in ("chatgpt", "claude", "openai", "qwen")


def chamar(g, instrucao, conteudo, imagens):
    """Igual a ia_chamar, mas anexando imagens quando houver."""
    if not imagens:
        return g["ia_chamar"](instrucao, conteudo, 1800)
    cfg = g["_ia_cfg"]()
    prov = cfg.get("provedor")
    Erro = g["ErroEnvio"]
    if prov == "chatgpt":
        if not g["_co_logado"]():
            raise Erro("entre com a sua conta OpenAI em Integrações (IA)")
        prompt = (g["IA_SISTEMA"] + "\n\n" + conteudo + "\n\n" + instrucao +
                  "\n\nIMPORTANTE: responda apenas com o texto pedido, em português do Brasil. Não rode comandos e não leia nem crie arquivos.")
        if not g["_co_exec_sem"].acquire(timeout=90):
            raise Erro("a IA está ocupada; tente de novo em instantes", 429)
        try:
            with tempfile.TemporaryDirectory(prefix="painel-codex-") as d:
                saida = os.path.join(d, "resposta.txt")
                copias = []
                for n, caminho in enumerate(imagens, 1):
                    destino = os.path.join(d, f"imagem{n}.jpg")
                    shutil.copyfile(caminho, destino)
                    copias.append(destino)
                cmd = [g["_CO_BIN"], "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "--color", "never",
                       "-C", d, "-o", saida, "--image", ",".join(copias), "-c", 'model_reasoning_effort="low"', "-"]
                try:
                    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
                except subprocess.TimeoutExpired:
                    raise Erro("a IA demorou demais para responder; tente de novo", 504)
                txt = open(saida, encoding="utf-8", errors="replace").read().strip() if os.path.exists(saida) else ""
                if r.returncode != 0 or not txt:
                    err = ((r.stderr or "") + (r.stdout or ""))[-600:].lower()
                    print("[assistente-anexos] codex exec falhou rc=%s: %s" % (r.returncode, err[-300:].replace("\n", " ")), flush=True)
                    if "usage limit" in err or "rate limit" in err or "429" in err or "quota" in err:
                        raise Erro("limite de uso do seu plano da OpenAI atingido; tente mais tarde", 429)
                    raise Erro("a IA (conta OpenAI) não respondeu; tente de novo", 502)
                return txt
        finally:
            g["_co_exec_sem"].release()
    blocos = []
    for caminho in imagens:
        with open(caminho, "rb") as f:
            blocos.append(base64.b64encode(f.read()).decode("ascii"))
    if prov == "claude":
        import anthropic
        cli = anthropic.Anthropic(api_key=cfg.get("chave_claude"), timeout=120)
        try:
            r = cli.messages.create(
                model=cfg.get("modelo_claude", g["IA_MODELOS"]["claude"][0]), max_tokens=1800, system=g["IA_SISTEMA"],
                messages=[{"role": "user", "content": [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in blocos),
                                                       {"type": "text", "text": conteudo + "\n\n" + instrucao}]}])
        except anthropic.APIStatusError as e:
            raise Erro(f"erro no Claude ({e.status_code}); tente de novo", 502)
        except anthropic.APIConnectionError:
            raise Erro("sem conexão com o Claude (internet?)", 502)
        if "_ia_uso_tokens" in g:
            g["_ia_uso_tokens"](r)
        return "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
    if prov in ("openai", "qwen"):
        import openai
        cli = (openai.OpenAI(api_key=cfg.get("chave_qwen"), base_url=g["QWEN_BASE_URL"], timeout=120) if prov == "qwen"
               else openai.OpenAI(api_key=cfg.get("chave_openai"), timeout=120))
        try:
            r = cli.chat.completions.create(
                model=cfg.get("modelo_" + prov, g["IA_MODELOS"][prov][0]),
                messages=[{"role": "system", "content": g["IA_SISTEMA"]},
                          {"role": "user", "content": [*({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}} for b in blocos),
                                                       {"type": "text", "text": conteudo + "\n\n" + instrucao}]}])
        except openai.APIStatusError as e:
            raise Erro(f"erro {'no Qwen' if prov == 'qwen' else 'na OpenAI'} ({e.status_code}); o modelo escolhido pode não ler imagens", 502)
        except openai.APIConnectionError:
            raise Erro("sem conexão com a IA (internet?)", 502)
        if "_ia_uso_tokens" in g:
            g["_ia_uso_tokens"](r)
        return (r.choices[0].message.content or "").strip()
    return g["ia_chamar"](instrucao, conteudo, 1800)


def _dono(token):
    return hashlib.sha256((token or "local").encode()).hexdigest()


def iniciar(g, assistente, data, token):
    arquivos = validar(data.pop("anexos"))
    chave = secrets.token_urlsafe(18)
    agora = time.time()
    with _jobs_lock:
        for k in [k for k, j in _jobs.items() if agora - j["t"] > 1800]:
            _jobs.pop(k, None)
        if sum(1 for j in _jobs.values() if j["estado"] == "processando") >= 3:
            raise ValueError("A IA já está processando anexos. Aguarde e tente de novo.")
        _jobs[chave] = {"t": agora, "dono": _dono(token), "estado": "processando", "etapa": "Lendo os anexos…"}

    def rodar():
        pasta = tempfile.mkdtemp(prefix="painel-anexos-")
        try:
            with disco_conta.reservar(sum(len(dados) for _, _, dados, _ in arquivos)):
                contexto, imagens, resumo, fala = preparar(g, arquivos, pasta, aceita_imagem(g))
            with _jobs_lock:
                _jobs[chave]["etapa"] = "Consultando a IA…"
            res = assistente.ask(g, data, anexos=contexto, imagens=imagens, fala=fala)
            res.update(estado="pronto", anexos=resumo)
            if fala and not (data.get("question") or "").strip():
                res["pergunta_transcrita"] = fala
        except (ValueError, TypeError, KeyError) as exc:
            res = {"estado": "erro", "erro": str(exc)[:180]}
        except g["ErroEnvio"] as exc:
            res = {"estado": "erro", "erro": str(exc)[:180]}
        except Exception as exc:  # nunca deixar o pedido preso em "processando"
            print(f"[assistente-anexos] falha: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
            res = {"estado": "erro", "erro": "Não foi possível analisar os anexos. Tente de novo."}
        finally:
            shutil.rmtree(pasta, ignore_errors=True)
        with _jobs_lock:
            if chave in _jobs:
                _jobs[chave].update(res)

    threading.Thread(target=rodar, daemon=True, name="assistente-anexos").start()
    return {"success": True, "estado": "processando", "chave": chave}


def status(chave, token):
    with _jobs_lock:
        job = _jobs.get(chave or "")
        if not job or not secrets.compare_digest(job["dono"], _dono(token)):
            return {"success": False, "estado": "erro", "erro": "Pedido expirado. Envie de novo."}
        res = {k: v for k, v in job.items() if k not in ("t", "dono")}
        if res["estado"] != "processando":
            _jobs.pop(chave, None)
    res["success"] = res["estado"] != "erro"
    return res
