"""Importação e exportação iCal do módulo Hotel.

O arquivo publicado contém somente períodos ocupados. URLs ficam cifradas e
nunca são incluídas em respostas nem em registros de erro.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_ICAL = 2 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT = 8
ROTA = "/hotel/ical/"
_LOCK = threading.RLock()
_SYNC_LOCK = threading.Lock()
_INSTALADOS = set()
_G = {}
_HOTEL = None


class CanalErro(ValueError):
    pass


def _tz():
    try:
        return ZoneInfo(str(_G.get("CAD_TZ") or "America/Sao_Paulo"))
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _db():
    return _HOTEL.db()


def _cifra():
    from cryptography.fernet import Fernet

    base = Path(_G.get("AQUI") or Path(__file__).resolve().parent)
    chave = base / "hotel_canais.key"
    if not chave.exists():
        chave.parent.mkdir(parents=True, exist_ok=True)
        temp = chave.with_name(chave.name + "." + secrets.token_hex(8))
        try:
            with open(temp, "xb") as f:
                os.chmod(temp, 0o600)
                f.write(Fernet.generate_key())
            try:
                os.link(temp, chave)
            except FileExistsError:
                pass
        finally:
            try:
                temp.unlink()
            except OSError:
                pass
    try:
        os.chmod(chave, 0o600)
        return Fernet(chave.read_bytes())
    except Exception:
        raise CanalErro("Não foi possível abrir a URL protegida. Salve o canal novamente.") from None


def _url_cifrar(url):
    return _cifra().encrypt(url.encode("utf-8")).decode("ascii")


def _url_abrir(valor):
    try:
        return _cifra().decrypt(str(valor).encode("ascii")).decode("utf-8")
    except Exception:
        raise CanalErro("Não foi possível abrir a URL protegida. Salve o canal novamente.") from None


def _ip_publico(host):
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise CanalErro("O endereço do canal não foi encontrado.") from None
    ips = []
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
            if ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if not ip.is_global or ip.is_multicast:
                raise CanalErro("O endereço do canal precisa ser público.")
            ips.append(str(ip))
        except ValueError:
            raise CanalErro("O endereço do canal precisa ser público.") from None
    if not ips:
        raise CanalErro("O endereço do canal não foi encontrado.")
    return ips[0]


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Conecta no IP já validado sem uma segunda consulta DNS desprotegida."""
    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        raw = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _baixar(url, limite=MAX_ICAL, resolve=_ip_publico, conexao=_PinnedHTTPS, timeout=TIMEOUT):
    inicio = time.monotonic()
    atual = url
    for salto in range(MAX_REDIRECTS + 1):
        try:
            p = urlsplit(atual)
        except ValueError:
            raise CanalErro("A URL do canal é inválida.") from None
        if (p.scheme.lower() != "https" or not p.hostname or p.username or p.password or p.fragment
                or p.port not in (None, 443)):
            raise CanalErro("Use uma URL HTTPS pública e sem redirecionamento para HTTP.")
        ip = resolve(p.hostname)  # revalida cada host após redirecionamentos
        restam = timeout - (time.monotonic() - inicio)
        if restam <= 0:
            raise CanalErro("A sincronização excedeu o tempo máximo.")
        c = conexao(p.hostname, 443, ip, restam)
        try:
            caminho = (p.path or "/") + ("?" + p.query if p.query else "")
            c.request("GET", caminho, headers={"Host": p.netloc, "User-Agent": "MarkCRM-Hotel-iCal/1.0",
                                                "Accept": "text/calendar, text/plain;q=0.9", "Accept-Encoding": "identity",
                                                "Connection": "close"})
            restam = timeout - (time.monotonic() - inicio)
            if restam <= 0:
                raise CanalErro("A sincronização excedeu o tempo máximo.")
            if c.sock:
                c.sock.settimeout(restam)
            r = c.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                destino = r.getheader("Location")
                if not destino or salto >= MAX_REDIRECTS:
                    raise CanalErro("O canal redirecionou vezes demais.")
                atual = urljoin(atual, destino)
                continue
            if r.status != 200:
                raise CanalErro("O canal não respondeu com um calendário válido.")
            blocos, tamanho = [], 0
            while tamanho <= limite:
                restam = timeout - (time.monotonic() - inicio)
                if restam <= 0:
                    raise CanalErro("A sincronização excedeu o tempo máximo.")
                if c.sock:
                    c.sock.settimeout(restam)
                parte = r.read(min(65536, limite + 1 - tamanho))
                if not parte:
                    break
                blocos.append(parte)
                tamanho += len(parte)
            corpo = b"".join(blocos)
            if len(corpo) > limite:
                raise CanalErro("O calendário excede o limite de 2 MB.")
            if time.monotonic() - inicio > timeout:
                raise CanalErro("A sincronização excedeu o tempo máximo.")
            return corpo
        except (OSError, http.client.HTTPException, ssl.SSLError, TimeoutError):
            raise CanalErro("Não foi possível baixar o calendário do canal.") from None
        finally:
            c.close()
    raise CanalErro("O canal redirecionou vezes demais.")


def _desdobrar(texto):
    linhas = re.split(r"\r\n|\n|\r", texto)
    resultado = []
    for linha in linhas:
        if linha.startswith((" ", "\t")) and resultado:
            resultado[-1] += linha[1:]
        elif linha:
            resultado.append(linha)
    return resultado


def _props(texto):
    eventos, atual = [], None
    for linha in _desdobrar(texto):
        if linha.upper() == "BEGIN:VEVENT":
            atual = {}
        elif linha.upper() == "END:VEVENT":
            if atual is not None:
                eventos.append(atual)
            atual = None
        elif atual is not None and ":" in linha:
            chave, valor = linha.split(":", 1)
            partes = chave.split(";")
            nome = partes[0].upper()
            params = {}
            for p in partes[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    params[k.upper()] = v.strip('"')
            atual.setdefault(nome, []).append((params, valor))
    if not texto.lstrip("\ufeff \r\n").upper().startswith("BEGIN:VCALENDAR") or not texto.rstrip().upper().endswith("END:VCALENDAR"):
        raise CanalErro("O conteúdo não é um calendário iCal completo.")
    return eventos


def _data(prop):
    if not prop:
        raise CanalErro("O evento não tem início ou fim.")
    params, valor = prop[0]
    try:
        if params.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", valor):
            return datetime.strptime(valor, "%Y%m%d").date()
        tz = _tz()
        if valor.endswith("Z"):
            dt = datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        else:
            fmt = "%Y%m%dT%H%M%S" if len(valor) == 15 else "%Y%m%dT%H%M"
            dt = datetime.strptime(valor, fmt)
            if params.get("TZID"):
                dt = dt.replace(tzinfo=ZoneInfo(params["TZID"]))
            else:
                dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz).date()
    except (ValueError, ZoneInfoNotFoundError):
        raise CanalErro("O calendário tem uma data inválida ou fuso desconhecido.") from None


def ler_ical(conteudo):
    try:
        texto = bytes(conteudo).decode("utf-8-sig")
    except (UnicodeDecodeError, TypeError):
        raise CanalErro("O calendário precisa estar codificado em UTF-8.") from None
    eventos = _props(texto)
    por_uid = {}
    for ordem, ev in enumerate(eventos):
        uid = (ev.get("UID") or [({}, "")])[0][1].strip()
        if not uid:
            raise CanalErro("O evento não tem identificador UID.")
        status = (ev.get("STATUS") or [({}, "")])[0][1].strip().upper()
        seq = (ev.get("SEQUENCE") or [({}, "0")])[0][1]
        lm = (ev.get("LAST-MODIFIED") or [({}, "")])[0][1]
        try:
            rank = (int(seq), lm, ordem)
        except ValueError:
            raise CanalErro("O calendário tem uma sequência de evento inválida.") from None
        por_uid[uid] = max((por_uid.get(uid) or (None, (-1, "", -1))), (ev, rank), key=lambda x: x[1])
    saida = []
    for uid, (ev, _) in por_uid.items():
        if (ev.get("STATUS") or [({}, "")])[0][1].strip().upper() == "CANCELLED":
            continue
        ini = _data(ev.get("DTSTART"))
        fim = _data(ev.get("DTEND"))
        for prop in (ev.get("DTSTART") or []) + (ev.get("DTEND") or []):
            if prop[0].get("VALUE", "").upper() != "DATE" and "T" in prop[1]:
                # iCal usa horário; a ocupação do Hotel trabalha com noites.
                # Se um evento curto cair no mesmo dia local, bloqueia esse dia.
                if fim == ini:
                    fim += timedelta(days=1)
                break
        if fim <= ini:
            raise CanalErro("O calendário tem uma estadia sem duração válida.")
        saida.append({"uid": uid[:240], "inicio": ini.isoformat(), "fim": fim.isoformat()})
    return saida


def _conflito(c, quarto_id, inicio, fim):
    r = c.execute("""SELECT codigo FROM reservas WHERE quarto_id=? AND status IN ('confirmada','hospedado','pre_reserva')
        AND entrada < ? AND saida > ? AND (status!='pre_reserva' OR expira_em > ?) LIMIT 1""",
                  (quarto_id, fim, inicio, time.time())).fetchone()
    return bool(r)


def sincronizar(canal_id):
    if not _HOTEL.ativo():
        raise CanalErro("Ligue o módulo Hotel antes de sincronizar canais.")
    with _SYNC_LOCK:
        with _db() as c:
            canal = c.execute("SELECT * FROM canais WHERE id=? AND ativo=1", (canal_id,)).fetchone()
            if not canal:
                raise CanalErro("Canal não encontrado ou desativado.")
            canal = dict(canal)
        # A rede fica fora da transação. Depois do download, confirmamos que o
        # canal ainda aponta para o mesmo quarto e calendário antes de trocar dados.
        identidade = (canal["quarto_id"], canal["url"], canal["token_saida"])
        url = _url_abrir(canal["url"])
        eventos = ler_ical(_baixar(url))
        agora = int(time.time())
        conflito_n = 0
        with _db() as c:
            atual = c.execute("SELECT quarto_id,url,ativo,token_saida FROM canais WHERE id=?", (canal_id,)).fetchone()
            if (not atual or not atual["ativo"]
                    or (atual["quarto_id"], atual["url"], atual["token_saida"]) != identidade):
                raise CanalErro("O canal foi alterado durante a sincronização. Tente novamente.")
            c.execute("DELETE FROM bloqueios WHERE canal_id=?", (canal_id,))
            for ev in eventos:
                conflito = _conflito(c, canal["quarto_id"], ev["inicio"], ev["fim"])
                motivo = ("Conflito com reserva existente · " if conflito else "") + (canal.get("nome") or "Canal")[:80]
                c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(?,?,?,?,?,?)",
                          (canal["quarto_id"], ev["inicio"], ev["fim"], motivo[:120], canal_id, ev["uid"]))
                conflito_n += int(conflito)
            c.execute("UPDATE canais SET ultima_ok=?,ultimo_erro='' WHERE id=?", (agora, canal_id))
        return {"bloqueios": len(eventos), "conflitos": conflito_n, "ultima_ok": agora}


def _sincronizar_seguro(canal_id):
    try:
        return sincronizar(canal_id)
    except Exception as e:
        # Erro sem URL ou detalhes de rede: dados anteriores seguem intactos.
        msg = str(e)[:180] if isinstance(e, CanalErro) else "Falha ao sincronizar o calendário."
        with _db() as c:
            c.execute("UPDATE canais SET ultimo_erro=? WHERE id=?", (msg, canal_id))
        raise CanalErro(msg) from None


def _limpar_canal(dados, autor):
    d = dados if isinstance(dados, dict) else {}
    nome = re.sub(r"[\x00-\x1f\x7f]", "", str(d.get("nome") or "")).strip()[:80]
    url = str(d.get("url") or "").strip()
    if not nome:
        raise CanalErro("Informe um nome para o canal.")
    try:
        quarto_id = int(d.get("quarto_id"))
    except (TypeError, ValueError):
        raise CanalErro("Escolha um quarto.") from None
    ativo = bool(d.get("ativo", True))
    canal_id = d.get("id")
    old = None
    if canal_id:
        try:
            canal_id = int(canal_id)
        except (TypeError, ValueError):
            raise CanalErro("Canal inválido.") from None
    with _db() as c:
        if not c.execute("SELECT 1 FROM quartos WHERE id=? AND ativo=1", (quarto_id,)).fetchone():
            raise CanalErro("Quarto não encontrado ou inativo.")
        if canal_id:
            old = c.execute("SELECT id,quarto_id,url,token_saida FROM canais WHERE id=?", (canal_id,)).fetchone()
            if not old:
                raise CanalErro("Canal não encontrado.")
        if url:
            if len(url) > 2048 or re.search(r"[\x00-\x20\x7f]", url):
                raise CanalErro("A URL do canal é longa demais ou contém espaços inválidos.")
            try:
                p = urlsplit(url)
            except ValueError:
                raise CanalErro("A URL do canal é inválida.") from None
            if (p.scheme.lower() != "https" or not p.hostname or p.username or p.password or p.fragment
                    or p.port not in (None, 443)):
                raise CanalErro("Informe uma URL HTTPS pública, sem usuário, senha ou fragmento.")
            # Resolve já no cadastro e novamente em cada conexão e redirecionamento.
            _ip_publico(p.hostname)
            mesma_url = False
            if old:
                try:
                    mesma_url = _url_abrir(old["url"]) == url
                except CanalErro:
                    pass  # Permite substituir um link cuja chave foi perdida.
            if mesma_url:
                cifrada, token = old["url"], old["token_saida"]
            else:
                cifrada, token = _url_cifrar(url), secrets.token_urlsafe(36)
        elif old:
            cifrada, token = old["url"], old["token_saida"]
        else:
            raise CanalErro("Informe a URL HTTPS do calendário.")
        if canal_id:
            mudou_fonte = old and (quarto_id != old["quarto_id"] or (url and cifrada != old["url"]))
            # Desativar ou trocar quarto/feed revoga o endereço antigo e remove
            # apenas os bloqueios pertencentes a este canal.
            if mudou_fonte or not ativo:
                c.execute("DELETE FROM bloqueios WHERE canal_id=?", (canal_id,))
                token = secrets.token_urlsafe(36)
            c.execute("UPDATE canais SET quarto_id=?,nome=?,url=?,token_saida=?,ativo=? WHERE id=?",
                      (quarto_id, nome, cifrada, token, int(ativo), canal_id))
        else:
            cur = c.execute("INSERT INTO canais(quarto_id,nome,url,token_saida,ativo) VALUES(?,?,?,?,?)",
                            (quarto_id, nome, cifrada, token, int(ativo)))
            canal_id = cur.lastrowid
    return {"id": canal_id, "nome": nome, "quarto_id": quarto_id, "ativo": ativo,
            "url_mascarada": "URL protegida", "token_saida": token, "ical_url": ROTA + token + ".ics"}


def canal_salvar(dados, autor=""):
    return _limpar_canal(dados, autor)


def canal_link(dados, autor=""):
    """Recupera o link apenas a pedido do gerente, sem renovar o segredo."""
    with _db() as c:
        canal = c.execute("SELECT token_saida FROM canais WHERE id=? AND ativo=1",
                          (dados.get("id"),)).fetchone()
    if not canal or not canal["token_saida"]:
        raise CanalErro("Canal inativo ou inexistente.")
    return {"ical_url": ROTA + canal["token_saida"] + ".ics"}


def canal_apagar(dados, autor=""):
    canal_id = (dados or {}).get("id")
    with _db() as c:
        if not c.execute("DELETE FROM canais WHERE id=?", (canal_id,)).rowcount:
            raise CanalErro("Canal não encontrado.")
        c.execute("DELETE FROM bloqueios WHERE canal_id=?", (canal_id,))
    return {"apagado": True}


def canal_sincronizar(dados, autor=""):
    try:
        cid = int((dados or {}).get("id"))
    except (TypeError, ValueError):
        raise CanalErro("Canal inválido.") from None
    return _sincronizar_seguro(cid)


def canais(dados=None, autor=""):
    with _db() as c:
        rows = c.execute("""SELECT c.id,c.quarto_id,c.nome,c.ultima_ok,c.ultimo_erro,c.ativo,
            q.nome quarto FROM canais c LEFT JOIN quartos q ON q.id=c.quarto_id ORDER BY c.nome,c.id""").fetchall()
    return {"canais": [{**dict(r), "ativo": bool(r["ativo"]), "url_mascarada": "URL protegida", "token_saida": ""} for r in rows]}


def exportar(token):
    # Compara todos os segredos em tempo constante e não inclui dados pessoais.
    # Sem módulo ativo não abrimos nem criamos o banco.
    if not _HOTEL or not _HOTEL.ativo():
        return None
    with _db() as c:
        rows = c.execute("SELECT id,quarto_id,token_saida FROM canais WHERE ativo=1").fetchall()
        canal = next((dict(r) for r in rows if hmac.compare_digest(str(r["token_saida"] or ""), str(token or ""))), None)
        if not canal:
            return None
        reservas = [dict(r) for r in c.execute("""SELECT id,entrada,saida FROM reservas WHERE quarto_id=?
            AND status IN ('confirmada','hospedado','pre_reserva') AND (status!='pre_reserva' OR expira_em>?)""",
            (canal["quarto_id"], time.time()))]
        # Exporta bloqueios manuais e recebidos dos outros canais. O canal de
        # destino nunca recebe de volta os próprios eventos importados.
        bloqueios = [dict(r) for r in c.execute("""SELECT id,inicio,fim FROM bloqueios
            WHERE quarto_id=? AND (canal_id IS NULL OR canal_id != ?)""",
                                               (canal["quarto_id"], canal["id"]))]
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Mark CRM//Hotel//PT", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    eventos = [("r", x) for x in reservas] + [("b", x) for x in bloqueios]
    for tipo, item in eventos:
        uid = hashlib.sha256((tipo + ":" + str(item["id"])).encode()).hexdigest()[:32] + "@markcrm.hotel"
        ini = str(item.get("entrada") or item.get("inicio") or "").replace("-", "")
        fim = str(item.get("saida") or item.get("fim") or "").replace("-", "")
        if re.fullmatch(r"\d{8}", ini) and re.fullmatch(r"\d{8}", fim):
            linhas.extend(["BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                           "DTSTART;VALUE=DATE:" + ini, "DTEND;VALUE=DATE:" + fim, "SUMMARY:Ocupado", "END:VEVENT"])
    linhas.append("END:VCALENDAR")
    return ("\r\n".join(linhas) + "\r\n").encode("utf-8")


REPASSE_ICAL = "X-Hotel-Ical-Repasse"  # marca o pedido que outra conta local já está procurando
_REPASSE_NEG_TTL = 60.0
_REPASSE_NEG_MAX = 512
_REPASSE_NEG_LOCK = threading.Lock()
_REPASSE_NEG = {}


def _pedir_em_outra_conta(caminho):
    """O token de saída não diz a conta: pergunta às outras instâncias locais, uma de cada vez.

    Só fala com as contas do mapa do gateway (loopback). O pedido repassado traz REPASSE_ICAL,
    então a conta que recebe não pergunta de novo: sem laço. Resposta acima de MAX_ICAL é ignorada.
    Tokens inexistentes ficam em cache negativo temporário (por digest) somente se todos os
    destinos confirmarem 404.
    """
    destinos = sorted(_G.get("PAINEL_ACCOUNT_BACKENDS", {}).items())
    if not destinos:
        return None
    chave = hashlib.sha256(caminho.encode("utf-8")).hexdigest()
    agora = time.monotonic()
    with _REPASSE_NEG_LOCK:
        exp = _REPASSE_NEG.get(chave)
        if exp is not None:
            if exp > agora:
                return None
            _REPASSE_NEG.pop(chave, None)

    todos_404 = True
    for _conta, base in destinos:
        alvo = urlsplit(base)
        conexao = http.client.HTTPConnection(alvo.hostname, alvo.port, timeout=TIMEOUT)
        try:
            conexao.request("GET", caminho, headers={"Host": alvo.netloc, "Connection": "close", REPASSE_ICAL: "1"})
            resposta = conexao.getresponse()
            if resposta.status == 200:
                corpo = resposta.read(MAX_ICAL + 1)
                if len(corpo) <= MAX_ICAL:
                    with _REPASSE_NEG_LOCK:
                        _REPASSE_NEG.pop(chave, None)
                    return corpo
                todos_404 = False
            elif resposta.status != 404:
                todos_404 = False
        except (OSError, http.client.HTTPException, ValueError):
            todos_404 = False
            continue
        finally:
            conexao.close()

    if todos_404:
        with _REPASSE_NEG_LOCK:
            if len(_REPASSE_NEG) >= _REPASSE_NEG_MAX:
                for k in [k for k, v in _REPASSE_NEG.items() if v <= agora]:
                    _REPASSE_NEG.pop(k, None)
                if len(_REPASSE_NEG) >= _REPASSE_NEG_MAX:
                    _REPASSE_NEG.pop(next(iter(_REPASSE_NEG)), None)
            _REPASSE_NEG[chave] = agora + _REPASSE_NEG_TTL
    return None


def _acao_publica(req):
    caminho = urlsplit(req.path).path
    m = re.fullmatch(r"/hotel/ical/([A-Za-z0-9_-]{32,100})\.ics", caminho)
    if not m:
        req.enviar(404, b"", "text/plain; charset=utf-8", {"Cache-Control": "no-store"})
        return
    corpo = exportar(m.group(1)) if _HOTEL and _HOTEL.ativo() else None
    if corpo is None and _G.get("PAINEL_ACCOUNT_BACKENDS") and not req.headers.get(REPASSE_ICAL):
        corpo = _pedir_em_outra_conta(caminho)
    if corpo is None:
        req.enviar(404, b"", "text/plain; charset=utf-8", {"Cache-Control": "no-store"})
        return
    req.enviar(200, corpo, "text/calendar; charset=utf-8", {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def _tick():
    if not _HOTEL or not _HOTEL.ativo():
        return 0
    with _db() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM canais WHERE ativo=1")]
    total = 0
    for cid in ids:
        try:
            _sincronizar_seguro(cid)
            total += 1
        except CanalErro:
            pass
    return total


def _loop():
    time.sleep(20)
    while True:
        try:
            _tick()
        except Exception:
            pass
        time.sleep(15 * 60)


acoes_get = {"canais": (1, canais)}
acoes_post = {"canal_link": (3, canal_link), "canal_salvar": (3, canal_salvar), "canal_sincronizar": (3, canal_sincronizar), "canal_apagar": (3, canal_apagar)}


def instalar(Handler, g, hotel):
    global _G, _HOTEL
    _G, _HOTEL = g, hotel
    chave = (Handler, id(hotel))
    with _LOCK:
        if chave in _INSTALADOS:
            return
        _INSTALADOS.add(chave)
    get0 = Handler.do_GET

    def do_get(self):
        if urlsplit(self.path).path.startswith(ROTA):
            return _acao_publica(self)
        return get0(self)

    Handler.do_GET = do_get
    if not any(t.name == "hotel-canais-sync" and t.is_alive() for t in threading.enumerate()):
        threading.Thread(target=_loop, daemon=True, name="hotel-canais-sync").start()
