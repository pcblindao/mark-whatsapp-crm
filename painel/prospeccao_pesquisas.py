"""Histórico, cotas e andamento das pesquisas de uma conta."""
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager, nullcontext
from datetime import date, datetime
from uuid import uuid4

import prospeccao_cnpj
import prospeccao_geo
import prospeccao_web as web

ID_WEB = re.compile(r"web-[0-9a-f]{32}")
ID_PESQUISA = re.compile(r"[0-9a-f]{32}")
EM_CURSO = "em_curso"
EXPIRADA = "A pesquisa foi interrompida pelo limite de tempo. Os resultados já encontrados foram mantidos."


def limites():
    saida = []
    for chave, padrao in (("DIA", 5), ("MES", 40)):
        try:
            valor = int(os.getenv("PAINEL_PROSPECCAO_IA_" + chave, str(padrao)))
        except ValueError:
            valor = padrao
        saida.append(max(0, min(1000, valor)))
    return saida


def limite_chamadas():
    try:
        return max(1, min(40, int(os.getenv("PAINEL_PROSPECCAO_IA_CHAMADAS", "40"))))
    except ValueError:
        return 40


def modo_provedor(config):
    provedor = config.get("provedor")
    if provedor in web.MODELOS_PADRAO:
        if not config.get("chave_" + provedor):
            raise web.Falha("Conecte a chave da IA da conta em Integrações.", 409)
        return provedor, ""
    if not provedor:
        raise web.Falha("Conecte a IA da conta em Integrações.", 409)
    return provedor, web.SEM_WEB


def dados(db):
    db.execute("""CREATE TABLE IF NOT EXISTS prospeccao_pesquisas (
        id TEXT PRIMARY KEY, titulo TEXT NOT NULL, pedido TEXT NOT NULL, autor TEXT NOT NULL,
        autor_id TEXT NOT NULL, provedor TEXT NOT NULL, inicio INTEGER NOT NULL, estado TEXT NOT NULL, aviso TEXT NOT NULL,
        etapas TEXT NOT NULL DEFAULT '[]', empresas TEXT NOT NULL DEFAULT '[]')""")
    db.execute("""CREATE TABLE IF NOT EXISTS prospeccao_pesquisa_cota (
        dia TEXT PRIMARY KEY, usos INTEGER NOT NULL)""")


def obter(db, id_pesquisa):
    if not isinstance(id_pesquisa, str) or not ID_PESQUISA.fullmatch(id_pesquisa):
        raise web.Falha("Selecione uma pesquisa.", 400)
    r = db.execute("SELECT * FROM prospeccao_pesquisas WHERE id=?", (id_pesquisa,)).fetchone()
    if not r:
        raise web.Falha("Pesquisa não encontrada nesta conta.", 404)
    return r


def empresa(db, id_pesquisa, chave):
    for item in json.loads(obter(db, id_pesquisa)["empresas"]):
        if item["cnpj"] == chave:
            return item
    raise web.Falha("Empresa não encontrada nesta pesquisa.", 404)


def _via(endereco):
    # Exige logradouro e número. CEP ou bairro isolado não confirmam CNPJ.
    rua, virgula, restante = endereco.partition(",")
    if not virgula:
        rua, _, restante = rua.rpartition(" ")
    numero = re.match(r"^\s*(?:n[º°o.]?\s*)?([1-9][0-9]{0,6}[a-z]?)\b", restante, re.I)
    palavras = prospeccao_geo.palavras(rua)
    if not numero or not palavras:
        return ()
    return (prospeccao_geo.TIPOS.get(palavras[0], palavras[0]), *palavras[1:], numero[1].upper())


@contextmanager
def catalogo_opcional(carteira):
    if not carteira.catalogo.is_file():
        yield None
        return
    try:
        conexao = carteira.fonte()
    except (OSError, sqlite3.Error):
        yield None
        return
    with conexao as fonte:
        yield fonte


class Referencias:
    def __init__(self, fonte, normalizar, numero, centros, campos):
        self.fonte, self.saida = fonte, campos
        self.normalizar, self.numero, self.centros = normalizar, numero, centros
        self.regioes = {}
        self.ufs = {uf for uf, _ in centros}
        try:
            r = fonte.execute("SELECT edicao FROM empresas LIMIT 1").fetchone() if fonte else None
            self.edicao = r[0] if r else ""
        except sqlite3.Error:
            self.fonte, self.edicao = None, ""

    def consultar_local(self, cnpj):
        if not self.fonte:
            return None
        if r := self.fonte.execute("SELECT " + ",".join(self.saida) + " FROM empresas WHERE cnpj=?", (cnpj,)).fetchone():
            return dict(r, ativo=True, cadastro_fonte="Receita Federal")

    def enriquecer(self, e, oficial=None):
        verificacao = oficial and oficial.get("validacao_sem_ficha")
        if oficial and not verificacao:
            e = dict(e, **{k: oficial[k] for k in ("endereco", "cidade", "uf", "telefone", "segmento") if oficial.get(k)})
        if e["uf"] not in self.ufs:
            e = dict(e, uf="")
        uf, cidade = e["uf"], self.normalizar(e["cidade"])
        local = self.centros.get((uf, cidade))
        chave_via = _via(e["endereco"])
        nome = self.normalizar(e["nome"])
        tel = self.numero(e["telefone"])
        busca = (uf, cidade, chave_via)
        if self.fonte and chave_via and busca not in self.regioes:
            try:
                linhas = self.fonte.execute(
                    "SELECT " + ",".join(self.saida) + " FROM empresas "
                    "WHERE uf=? AND cidade_busca=? AND instr(upper(endereco),?)>0",
                    (uf, cidade, chave_via[-1]))
                self.regioes[busca] = [r for r in linhas if _via(r["endereco"]) == chave_via]
            except sqlite3.Error:
                self.fonte = None
        candidatos = self.regioes.get(busca, [])
        compativeis = [r for r in candidatos if self.normalizar(r["nome"]) == nome or tel and r["telefone"] == tel]
        cadastrado = dict(compativeis[0]) if len(compativeis) == 1 else {}
        if oficial:
            for candidato in candidatos:
                if candidato["cnpj"] == oficial["cnpj"]:
                    cadastrado = dict(candidato)
                    break
            else:
                if cadastrado.get("cnpj") != oficial["cnpj"]:
                    cadastrado = {}
            campos = ("cnpj", "cadastro_fonte", "cadastro_consultado") if verificacao else (
                "cnpj", "cadastro_fonte", "cadastro_consultado", "edicao", "cnae", "porte", "abertura", "email")
            cadastrado.update({k: oficial[k] for k in campos if oficial.get(k)})
        lat, lon, geo = (None, None, "")
        if cadastrado.get("lat") is not None and cadastrado.get("lon") is not None:
            lat, lon, geo = (cadastrado[k] for k in ("lat", "lon", "localizacao_fonte"))
        elif pontos := {(r["lat"], r["lon"], r["localizacao_fonte"]) for r in candidatos
                         if r["lat"] is not None and r["lon"] is not None
                         and r["localizacao_fonte"] == prospeccao_geo.PRECISOES[1]}:
            if len(pontos) == 1:
                lat, lon, geo = next(iter(pontos))
        if lat is None and local and e["endereco"]:
            lon, lat = local
            geo = "IBGE – município aproximado"
        identidade = repr((uf, cidade, nome, chave_via or self.normalizar(e["endereco"])))
        id_web = "web-" + hashlib.sha256(identidade.encode()).hexdigest()[:32]
        return dict(cadastrado, **{k: e[k] for k in ("nome", "fonte", "endereco", "cidade", "uf")},
                    cnpj=cadastrado.get("cnpj", id_web), confirmado=bool(cadastrado),
                    lat=lat, lon=lon, localizacao_fonte=geo,
                    telefone=tel or cadastrado.get("telefone", ""), site=e["site"] or cadastrado.get("site", ""),
                    segmento=e["segmento"] or cadastrado.get("segmento", ""), email=cadastrado.get("email", ""),
                    **{k: cadastrado.get(k, "") for k in ("cnae", "porte", "abertura", "edicao")})


class Pesquisas:
    def __init__(self, carteira, g):
        self.carteira, self.g = carteira, g
        self.vaga = threading.Lock()

    def _expirar(self, db):
        db.execute("UPDATE prospeccao_pesquisas SET estado='erro', aviso=? WHERE estado=? AND inicio<?",
                   (EXPIRADA, EM_CURSO, int(time.time()) - web.PRAZO - 5))

    def lista(self):
        with self.carteira.abrir() as db, db:
            self._expirar(db)
            return [dict(r) for r in db.execute("""SELECT id,titulo,autor,provedor,inicio,estado
                FROM prospeccao_pesquisas ORDER BY inicio DESC, rowid DESC LIMIT 100""")]

    def do_autor(self, id_pesquisa, autor_id):
        with self.carteira.abrir() as db:
            return bool(autor_id and obter(db, id_pesquisa)["autor_id"] == autor_id)

    def detalhe(self, id_pesquisa):
        with self.carteira.abrir() as db, db:
            self._expirar(db)
            r = dict(obter(db, id_pesquisa))
            r.pop("autor_id")
            r["empresas"] = self.carteira.info(db, json.loads(r["empresas"]))
            r["etapas"] = json.loads(r["etapas"])
            return r

    def iniciar(self, pergunta, autor, autor_id=''):
        config = dict(self.g["_ia_cfg"]())
        provedor, aviso = modo_provedor(config)
        if aviso and not self.carteira.catalogo.is_file():
            raise web.Falha(aviso + " Esta conta ainda não tem um catálogo.", 409)
        if not self.vaga.acquire(blocking=False):
            raise web.Falha("Já há uma pesquisa em andamento nesta conta. Aguarde ou cancele.", 409)
        try:
            dia = date.today().isoformat()
            id_pesquisa = uuid4().hex
            max_dia, max_mes = limites()
            with self.carteira.abrir() as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._expirar(db)
                if db.execute("SELECT 1 FROM prospeccao_pesquisas WHERE estado=?", (EM_CURSO,)).fetchone():
                    raise web.Falha("Já há uma pesquisa em andamento nesta conta. Aguarde ou cancele.", 409)
                hoje, mes = db.execute("""SELECT COALESCE(SUM(CASE WHEN dia=? THEN usos END),0), COALESCE(SUM(usos),0)
                    FROM prospeccao_pesquisa_cota WHERE dia LIKE ?""", (dia, dia[:7] + "%")).fetchone()
                if hoje >= max_dia or mes >= max_mes:
                    raise web.Falha("A conta atingiu o limite de pesquisas com IA por " +
                                    ("dia." if hoje >= max_dia else "mês."), 429)
                db.execute("""INSERT INTO prospeccao_pesquisa_cota VALUES (?,1)
                    ON CONFLICT(dia) DO UPDATE SET usos=usos+1""", (dia,))
                db.execute("""INSERT INTO prospeccao_pesquisas(id,titulo,pedido,autor,autor_id,provedor,inicio,estado,aviso)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (id_pesquisa, pergunta[:120], pergunta, autor, autor_id, provedor, int(time.time()), EM_CURSO, aviso))
            threading.Thread(target=self.trabalhar, args=(id_pesquisa, pergunta, config, aviso),
                             daemon=True, name="prospeccao-pesquisa").start()
        except BaseException:
            self.vaga.release()
            raise
        return self.detalhe(id_pesquisa)

    def alterar(self, id_pesquisa, acao, titulo=""):
        with self.carteira.abrir() as db, db:
            db.execute("BEGIN IMMEDIATE")
            r = obter(db, id_pesquisa)
            if acao == "pesquisa_cancelar":
                db.execute("""UPDATE prospeccao_pesquisas SET estado='cancelada',
                    aviso='Pesquisa cancelada. Os resultados já encontrados foram mantidos.' WHERE id=? AND estado=?""",
                           (id_pesquisa, EM_CURSO))
            elif acao == "pesquisa_renomear":
                if not titulo:
                    raise web.Falha("Informe um nome para a pesquisa.")
                db.execute("UPDATE prospeccao_pesquisas SET titulo=? WHERE id=?", (titulo, id_pesquisa))
            elif r["estado"] == EM_CURSO:
                raise web.Falha("Cancele a pesquisa antes de apagar.", 409)
            else:
                db.execute("DELETE FROM prospeccao_pesquisas WHERE id=?", (id_pesquisa,))

    def trabalhar(self, id_pesquisa, pergunta, config, aviso):
        from prospeccao import CAMPOS, Problema, centros_cidades, normalizar, numero, resposta_ia

        prazo = time.monotonic() + web.PRAZO
        etapas, empresas, pendentes = [], [], 0
        saldo = limite_chamadas()
        ultima_verificacao = 0.0

        def gravar(estado=EM_CURSO, mensagem=aviso):
            with self.carteira.abrir() as db, db:
                db.execute("""UPDATE prospeccao_pesquisas SET etapas=?, empresas=?, estado=?, aviso=?
                    WHERE id=? AND estado=?""", (json.dumps(etapas, ensure_ascii=False),
                    json.dumps(empresas, ensure_ascii=False), estado, mensagem, id_pesquisa, EM_CURSO))

        def conferir(forcar=False):
            nonlocal ultima_verificacao
            agora = time.monotonic()
            if agora >= prazo:
                raise web.Falha(EXPIRADA, 504)
            if forcar or agora - ultima_verificacao > .4:
                with self.carteira.abrir() as db:
                    if obter(db, id_pesquisa)["estado"] != EM_CURSO:
                        raise web.Interrompida
                ultima_verificacao = agora

        def consumir():
            nonlocal saldo
            if saldo <= 0:
                return False
            saldo -= 1
            return True

        def progresso(mensagem):
            conferir()
            if etapas and etapas[-1] == mensagem:
                return
            etapas.append(mensagem)
            gravar()

        try:
            progresso("Entendendo o pedido e planejando a pesquisa…")
            if aviso:
                medir = self.g.get("_ia_uso_recurso", nullcontext)
                with medir("prospeccao"):
                    f = resposta_ia(self.g["ia_chamar"], {"pergunta": pergunta})
                conferir(True)
                progresso("Buscando no catálogo: " + " · ".join(f[k] for k in ("segmento", "cidade", "uf") if f[k]))
                empresas.extend(self.carteira.pesquisa(f)["empresas"][:web.MAX_EMPRESAS])
            else:
                with catalogo_opcional(self.carteira) as fonte:
                    conferir_web = (lambda: conferir(True)) if config["provedor"] == "kimi" else conferir
                    ref = Referencias(fonte, normalizar, numero, centros_cidades(), CAMPOS)
                    cadastros = prospeccao_cnpj.Cadastros(self.carteira)
                    termo, feitos, ids, telefones = pergunta, set(), set(), set()
                    cnpjs = {}
                    pequenas = 0
                    for _ in range(web.MAX_PASSOS):
                        conferir(True)
                        max_ferramentas = min(saldo, web.MAX_FERRAMENTAS[config["provedor"]])
                        if max_ferramentas == 0:
                            break
                        # Reserve antes da rodada. O provedor pode usar até o teto enviado.
                        saldo -= max_ferramentas
                        feitos.add(normalizar(termo))
                        progresso("Buscando: " + termo)
                        encontrados, proxima = web.rodada(config, pergunta, termo, [x["nome"] for x in empresas],
                                                           progresso, conferir_web, prazo, self.g, max_ferramentas)
                        progresso("Conferindo fontes e localizando endereços…")
                        lote = []
                        for resultado in encontrados:
                            conferir()
                            nome = prospeccao_cnpj.nome_comercial(resultado["nome"])
                            if not nome:
                                continue
                            resultado = dict(resultado, nome=nome)
                            e = ref.enriquecer(resultado)
                            cnpj = prospeccao_cnpj.digitos(resultado.get("cnpj_web"))
                            if cnpj or e["confirmado"]:
                                cnpj = cnpj or e["cnpj"]
                                if cnpj not in cnpjs:
                                    oficial = ref.consultar_local(cnpj)
                                    if oficial is None:
                                        progresso("Validando CNPJ na Receita via consulta pública…")
                                        oficial = cadastros.validar(cnpj, conferir, prazo, consumir, ref.edicao)
                                    cnpjs[cnpj] = oficial
                                oficial = cnpjs[cnpj]
                                if oficial:
                                    if not oficial["ativo"]:
                                        continue
                                    mesma_cidade = not e["cidade"] or not oficial["cidade"] or (
                                        normalizar(e["cidade"]) == normalizar(oficial["cidade"]))
                                    mesma_uf = not e["uf"] or not oficial["uf"] or e["uf"] == oficial["uf"]
                                    mesma_ficha = (e["confirmado"] and e["cnpj"] == cnpj
                                                   or bool(_via(e["endereco"])) and _via(e["endereco"]) == _via(oficial.get("endereco", ""))
                                                   or bool(e["telefone"]) and e["telefone"] == numero(oficial.get("telefone", ""))
                                                   or normalizar(e["nome"]) == normalizar(oficial.get("nome", "")))
                                    if not (mesma_cidade and mesma_uf and mesma_ficha):
                                        pendentes += 1
                                        continue
                                    e = ref.enriquecer(resultado, oficial)
                                elif not e["confirmado"] or e["cnpj"] != cnpj:
                                    pendentes += 1
                                    continue
                            if e["cnpj"] not in ids and (not e["telefone"] or e["telefone"] not in telefones):
                                ids.add(e["cnpj"])
                                if e["telefone"]:
                                    telefones.add(e["telefone"])
                                lote.append(e)
                        conferir(True)
                        empresas.extend(lote)
                        progresso(f"+{len(lote)} empresas com fonte. Total: {len(empresas)}.")
                        pequenas = pequenas + 1 if len(lote) < 3 else 0
                        if len(empresas) >= web.MAX_EMPRESAS or pequenas == 2 or not proxima or normalizar(proxima) in feitos:
                            break
                        termo = proxima
            conferir(True)
            progresso(f"Pesquisa concluída. {len(empresas)} empresas encontradas.")
            aviso_final = aviso
            if not aviso:
                avisos = []
                if pendentes:
                    avisos.append(f"{pendentes} resultados ficaram de fora porque o CNPJ não pôde ser confirmado.")
                if saldo == 0:
                    avisos.append("A busca atingiu o limite de chamadas.")
                aviso_final = " ".join(avisos)
            gravar("concluida", aviso_final)
        except web.Interrompida:
            pass
        except (web.Falha, Problema) as exc:
            gravar("erro", str(exc))
        except Exception as exc:
            print(f"[prospeccao] Falha na pesquisa ({type(exc).__name__}).", flush=True)
            gravar("erro", "Não foi possível concluir a pesquisa. Tente novamente.")
        finally:
            self.vaga.release()
