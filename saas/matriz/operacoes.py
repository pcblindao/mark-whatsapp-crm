"""Recebe operações de provisionamento pelo socket privado da matriz."""
import csv
import http.client
import json
import os
import re
import socket
import sqlite3
import subprocess
import tempfile
from datetime import date, datetime, timezone
from functools import lru_cache
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from cobranca_matriz import Gestao, caminho_banco, ler_cobranca, resumo
from dados_matriz import CADASTROS, COBRANCA_CONF, cadastro_detalhe, conta_cobranca, detalhe, trava_cobranca
from publicar import APP, CONFIG, SAIDA, carregar_config, entradas_registro, publicar
from regras import ErroCadastro, SLUG, validar_identidade


SOQUETE = SAIDA / "operacoes.sock"
CADASTRO = "/srv/markcloud/edge/cadastro-run/cadastro.sock"
TRAVA = "/run/lock/markcloud-markcrm.lock"
MARKCTL = "/usr/local/bin/markctl"
LIMITE = 4096


def executar(*args, trava_herdada=False):
    env = os.environ | {"MARKCTL_TRAVA_COBRANCA_HERDADA": str(int(trava_herdada))}
    subprocess.run([MARKCTL, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=1800 if args[0] in ("excluir", "backup", "exportar", "atualizar") else 150, check=True, env=env)


@lru_cache(maxsize=2)
def suporta_plano(revisao):
    try:
        ajuda = subprocess.run([MARKCTL, "--help"], capture_output=True, text=True, encoding="utf-8",
                              timeout=3, check=True).stdout
        return "alterar-plano <slug>" in ajuda
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return False


def alteracao_disponivel():
    try:
        return suporta_plano(Path(MARKCTL).stat().st_mtime_ns)
    except OSError:
        return False


def sob_trava(func, *args):
    import fcntl
    with open(TRAVA, "a", encoding="utf-8") as arquivo:
        fcntl.flock(arquivo, fcntl.LOCK_EX if func is editar_registro else fcntl.LOCK_SH)
        return func(*args)


def editar_registro(registro, slug, empresa, email, vencimento, responsavel=None):
    with registro.open(encoding="utf-8", newline="") as origem:
        leitor = csv.DictReader(origem, delimiter="\t", quoting=csv.QUOTE_NONE)
        campos = list(leitor.fieldnames)
        linhas = list(leitor)
    cliente = next((linha for linha in linhas if linha["slug"] == slug), None)
    if not cliente or cliente["estado"] not in ("ativo", "suspenso"):
        raise ErroCadastro(409, "Atualize a lista antes de editar esta conta.")
    cliente.update(empresa=empresa, email=email)
    if responsavel is not None:
        if not isinstance(responsavel, str) or len(responsavel) > 100 or (responsavel and not responsavel.isprintable()):
            raise ErroCadastro(400, "Confira o nome do responsável.", "responsavel")
        if "responsavel" not in campos:
            campos.append("responsavel")
        cliente["responsavel"] = responsavel.strip()
    if vencimento is not None:
        if "vencimento_manual" not in campos:
            campos.append("vencimento_manual")
        cliente["vencimento_manual"] = vencimento
    with tempfile.NamedTemporaryFile(dir=registro.parent, delete=False, mode="w",
                                     encoding="utf-8", newline="") as saida:
        temporario = Path(saida.name)
        try:
            escritor = csv.DictWriter(saida, campos, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE)
            escritor.writeheader()
            escritor.writerows(linhas)
            if os.name == "posix":
                atributos = registro.stat()
                os.fchown(saida.fileno(), atributos.st_uid, atributos.st_gid)
                os.fchmod(saida.fileno(), atributos.st_mode & 0o777)
            saida.flush()
            os.fsync(saida.fileno())
        except BaseException:
            saida.close()
            temporario.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporario, registro)
    finally:
        temporario.unlink(missing_ok=True)


def teste_aberto(slug):
    conexao = http.client.HTTPConnection("localhost", timeout=4)
    try:
        with socket.socket(socket.AF_UNIX) as canal:
            canal.settimeout(conexao.timeout)
            canal.connect(CADASTRO)
            conexao.sock = canal
            conexao.request("GET", "/interno/acesso", headers={"X-Cadastro-Conta": slug})
            return conexao.getresponse().status == 204
    finally:
        conexao.close()


class Operacoes:
    def __init__(self, app=APP, config=CONFIG, comando=executar, trava=sob_trava,
                 verificar_teste=teste_aberto, atualizar=publicar, banco_cadastro=CADASTROS,
                 cobranca_conf=COBRANCA_CONF, travar_cobranca=trava_cobranca, gestao=Gestao.configurar):
        self.app, self.config = app, config
        self.comando, self.trava = comando, trava
        self.verificar_teste, self.atualizar = verificar_teste, atualizar
        self.banco_cadastro, self.cobranca_conf, self.travar_cobranca = banco_cadastro, cobranca_conf, travar_cobranca
        self.gestao = gestao

    def agir(self, matriz, dados):
        config = carregar_config(self.config)
        if matriz != config["matriz"]:
            raise ErroCadastro(404, "Rota inexistente.")
        acao = dados.get("acao")
        if acao == "sincronizar-quotas":
            from quotas import sincronizar
            sincronizar(self.app, self.config)
            return 200, {"mensagem": "Limites distribuídos."}
        if acao not in ("detalhar", "backup", "exportar", "atualizar", "criar", "editar", "pausar", "bloquear", "suspender", "reativar", "excluir", "alterar-plano"):
            raise ErroCadastro(400, "Escolha uma operação válida.")
        slug = dados.get("slug")
        if not isinstance(slug, str):
            raise ErroCadastro(400, "Informe o endereço da conta.", "slug")
        slug = slug.strip().lower()
        if not SLUG.fullmatch(slug):
            raise ErroCadastro(400, "Confira o endereço da conta.", "slug")
        if slug in (matriz, "marcos"):
            raise ErroCadastro(409, "A matriz é gerenciada na instalação.")
        cobranca = ler_cobranca(self.cobranca_conf)
        config["banco_cobranca"] = config["banco_cobranca"] or caminho_banco(cobranca)
        if config["alterar_plano"] is None and acao in ("detalhar", "alterar-plano"):
            config["alterar_plano"] = alteracao_disponivel()
        registro = self.app / "registro.tsv"
        entradas = self.trava(entradas_registro, registro, matriz, config["dominio"])
        cliente = next((um for um in entradas if um["slug"] == slug), None)

        if acao == "criar":
            _, empresa, _, email = validar_identidade({**dados, "nome": "Conta criada pela matriz"})
            if cliente:
                raise ErroCadastro(409, "Esse endereço já possui uma conta.", "slug")
            comando = ("novo", slug, "--plano", "essencial", "--email", email, "--empresa", empresa)
            if any(campo in dados for campo in ("numeros", "armazenamento_extra")):
                comando += self.adicionais(dados)
            estado = 201
            mensagem = "Conta criada. As credenciais iniciais ficam disponíveis ao responsável pelo servidor."
        else:
            if not cliente:
                raise ErroCadastro(404, "Conta não encontrada.")
            if acao == "detalhar":
                return 200, self.detalhar(cliente, config, cobranca)
            if acao in ("backup", "exportar", "atualizar"):
                if dados.get("confirmar") != slug:
                    raise ErroCadastro(400, "Confirme a operação para esta conta.")
                if cliente["estado"] not in ("ativo", "suspenso"):
                    raise ErroCadastro(409, "Conta em manutenção.")
                if acao == "backup":
                    self.comando("backup", slug)
                    mensagem = "Cópia local concluída. O horário aparecerá na próxima coleta."
                elif acao == "exportar":
                    if cliente["estado"] != "suspenso":
                        raise ErroCadastro(409, "Suspenda a conta antes de exportar.")
                    self.comando("exportar", slug)
                    mensagem = "Exportação concluída. O arquivo fica com o responsável pelo servidor."
                else:
                    versao = self.versao_disponivel()
                    if (cliente["estado"] != "ativo" or not versao or versao != dados.get("versao")
                            or versao == cliente.get("versao")):
                        raise ErroCadastro(409, "Confira a situação e a versão disponível antes de atualizar.")
                    self.comando("atualizar", versao, slug, "--somente-ativo")
                    mensagem = "Versão da subconta atualizada."
                return self.sincronizar(registro, matriz, config, 200, mensagem)
            if acao == "editar":
                _, empresa, _, email = validar_identidade({**dados, "nome": "Contato da conta"})
                vencimento = dados.get("vencimento_manual")
                if vencimento is not None:
                    if not self.detalhar(cliente, config, cobranca)["pode_editar_vencimento"]:
                        raise ErroCadastro(409, "O vencimento desta conta segue o cadastro ou a cobrança.")
                    if vencimento != "":
                        try:
                            if date.fromisoformat(vencimento).isoformat() != vencimento:
                                raise ValueError
                        except (ValueError, TypeError):
                            raise ErroCadastro(400, "Informe uma data válida.", "vencimento_manual") from None
                self.trava(editar_registro, registro, slug, empresa, email, vencimento, dados.get("responsavel"))
                return self.sincronizar(registro, matriz, config, 200, "Dados do cliente atualizados.")
            if acao in ("excluir", "alterar-plano"):
                return self.manutencao(cliente, config, dados, registro, cobranca)
            novo_estado = "ativo" if acao == "reativar" else "suspenso"
            if acao in ("pausar", "bloquear") and cliente["estado"] != "ativo":
                raise ErroCadastro(409, "A conta precisa estar ativa para esta ação.")
            if cliente["estado"] == novo_estado:
                return 200, {"mensagem": "A conta já está no estado solicitado."}
            if cliente["estado"] not in ("ativo", "suspenso"):
                raise ErroCadastro(409, "Esta conta está em manutenção.")
            if acao == "reativar":
                marcadores = self.app / "tenants" / slug
                if (marcadores / "suspensao-teste").is_file():
                    raise ErroCadastro(409, "O teste venceu. A liberação depende do pagamento.")
                if cliente["plano"] == "teste" and not self.verificar_teste(slug):
                    raise ErroCadastro(409, "O teste não está ativo. Confira a situação no cadastro.")
                gestao = self.gestao(cobranca)
                if gestao:
                    status = gestao.status(slug)
                    if status.get("estado") not in ("sem_assinatura", "ativa", "aguardando_pagamento"):
                        raise ErroCadastro(409, "A liberação depende da regularização da cobrança.")
                elif self.cobranca_instalada(config):
                    try:
                        conta = conta_cobranca(slug, config["banco_cobranca"])
                    except (sqlite3.Error, OSError, ValueError):
                        raise ErroCadastro(503, "Não foi possível verificar a cobrança. Tente novamente.") from None
                    if conta and (conta["fase"] != "ativo" or json.loads(conta["bloqueios"])):
                        raise ErroCadastro(409, "A liberação depende da regularização da cobrança.")
            comando = (acao, slug)
            if acao in ("pausar", "bloquear"):
                comando = ("suspender", slug, "--motivo", "pausa" if acao == "pausar" else "bloqueio")
            estado = 200
            mensagem = {"reativar": "Conta reativada.", "bloquear": "Conta bloqueada.",
                        "pausar": "Conta pausada.", "suspender": "Conta suspensa."}[acao]

        self.comando(*comando)
        return self.sincronizar(registro, matriz, config, estado, mensagem)

    def adicionais(self, dados):
        numeros, armazenamento = dados.get("numeros"), dados.get("armazenamento_extra")
        if type(numeros) is not int or not 1 <= numeros <= 999 or type(armazenamento) is not int or not 0 <= armazenamento <= 999:
            raise ErroCadastro(400, "Informe um total de 1 a 999 WhatsApps e até 999 blocos de 10 GB.")
        return ("--numeros", str(numeros), "--armazenamento-extra", str(armazenamento))

    def cobranca_instalada(self, config):
        return self.cobranca_conf.is_file() or config["banco_cobranca"] is not None

    def cadastro_comercial(self, cliente):
        slug = cliente["slug"]
        return (cliente["plano"] == "teste" or (self.app / "pedidos-cadastro" / slug).is_file()
                or bool(cadastro_detalhe(slug, self.banco_cadastro)))

    def pode_cancelar_assinatura(self, status):
        return status.get("pagamento_confirmado") is True or status.get("estado") in (
            "cancelamento_pendente", "cancelada",
        )

    def versao_disponivel(self):
        try:
            versao = (self.app / "releases" / "atual").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            return None
        return versao if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", versao) else None

    def detalhar(self, cliente, config, cobranca):
        dados = detalhe(cliente, self.app, self.banco_cadastro, config["banco_cobranca"],
                        self.cobranca_instalada(config))
        status = {}
        try:
            gestao = self.gestao(cobranca)
            manual = not self.cadastro_comercial(cliente)
            if gestao:
                status = gestao.status(cliente["slug"])
                dados["cobranca"] = resumo(status)
                manual = manual and status["estado"] == "sem_assinatura"
            elif self.cobranca_instalada(config):
                manual = manual and not conta_cobranca(cliente["slug"], config["banco_cobranca"])
            dados["manutencao_mensagem"] = ("Alterações desta conta seguem o fluxo comercial." if not manual else "")
        except (ErroCadastro, KeyError, sqlite3.Error, OSError, ValueError):
            manual = False
            dados["manutencao_mensagem"] = "A situação da cobrança precisa ser confirmada para alterar ou excluir a conta."
        dados["versao_disponivel"] = self.versao_disponivel()
        dados["pode_editar_vencimento"] = manual
        dados["pode_excluir"] = (manual or self.pode_cancelar_assinatura(status)) and cliente["estado"] == "suspenso"
        dados["pode_alterar_plano"] = (config["alterar_plano"]
                                      and (manual or status.get("pagamento_confirmado") is True)
                                      and cliente["estado"] in ("ativo", "suspenso"))
        dados["exclusao_com_cobranca"] = not manual
        if (manual or status.get("pagamento_confirmado") is True) and not config["alterar_plano"]:
            dados["manutencao_mensagem"] = "Alterações de plano ainda estão indisponíveis nesta instalação."
        elif dados["pode_excluir"] and not manual:
            dados["manutencao_mensagem"] = "A exclusão começa pelo cancelamento da assinatura."
        elif dados["pode_alterar_plano"]:
            dados["manutencao_mensagem"] = ""
        return dados

    def manutencao(self, cliente, config, dados, registro, cobranca):
        slug, acao = cliente["slug"], dados["acao"]
        if acao == "excluir":
            if not dados.get("confirmar") or dados.get("confirmar") not in (slug, cliente["empresa"]):
                raise ErroCadastro(400, "Digite o nome ou o código da conta para confirmar a exclusão.", "confirmar")
            if cliente["estado"] != "suspenso":
                raise ErroCadastro(409, "Suspenda a conta antes de excluir.")
            comando = ("excluir", slug, "--confirmar", slug)
            mensagem = "Conta excluída. O sistema guardou a cópia final no servidor."
        else:
            if not config["alterar_plano"]:
                raise ErroCadastro(503, "A alteração de plano está indisponível nesta instalação.")
            if dados.get("plano") != "essencial" or cliente["estado"] not in ("ativo", "suspenso"):
                raise ErroCadastro(409, "Selecione um plano disponível para esta conta.")
            comando = ("alterar-plano", slug, "--plano", "essencial", *self.adicionais(dados))
            mensagem = "Plano e adicionais atualizados."
        gestao = self.gestao(cobranca)
        status = gestao.status(slug) if gestao else {}
        if status.get("estado") not in (None, "sem_assinatura"):
            if acao == "excluir":
                if not self.pode_cancelar_assinatura(status):
                    raise ErroCadastro(409, "Esta conta segue o encerramento do teste ou da cobrança.")
                cancelamento = gestao.cancelar(slug)
                if cancelamento.get("estado") == "cancelamento_pendente":
                    return 202, {"mensagem": "Cancelamento solicitado. Confirme novamente após a cobrança verificar o encerramento.",
                                 "repetir_a_partir_de": cancelamento.get("repetir_a_partir_de")}
                if cancelamento.get("exclusao_autorizada") is not True or cancelamento.get("simulacao") is not False:
                    raise ErroCadastro(409, "A cobrança ainda não autorizou a exclusão da conta.")
            else:
                desejado = {campo: dados[campo] for campo in ("plano", "numeros", "armazenamento_extra")}
                retorno = gestao.alterar(slug, **desejado)
                assinatura = retorno.get("assinatura")
                if (retorno.get("simulacao") is not False or retorno.get("aplicacao") != "proximas_faturas_a_gerar"
                        or not isinstance(assinatura, dict) or any(assinatura.get(c) != v for c, v in desejado.items())):
                    raise ErroCadastro(409, "A cobrança ainda não confirmou a mudança de plano.")
            try:
                self.comando(*comando)
            except (OSError, subprocess.SubprocessError):
                raise ErroCadastro(503, "A cobrança confirmou a solicitação. Repita a mesma operação para concluir no CRM.") from None
            return self.sincronizar(registro, config["matriz"], config, 200, mensagem)

        with self.travar_cobranca(self.cobranca_instalada(config)) as herdada:
            faturado = self.cobranca_instalada(config) and conta_cobranca(slug, config["banco_cobranca"])
            if self.cadastro_comercial(cliente) or faturado:
                raise ErroCadastro(409, "Conclua esta operação pelo fluxo de cobrança da conta.")
            if herdada:
                self.comando(*comando, trava_herdada=True)
            else:
                self.comando(*comando)
        return self.sincronizar(registro, config["matriz"], config, 200, mensagem)

    def sincronizar(self, registro, matriz, config, estado, mensagem):
        try:
            self.trava(self.atualizar, registro, matriz, config["dominio"],
                       self.app / "matriz" / "catalogo", config["entrada_unica"], config["banco_cobranca"])
        except (OSError, ValueError):
            mensagem += " A lista será atualizada em instantes."
        return estado, {"mensagem": mensagem}


class Handler(BaseHTTPRequestHandler):
    timeout = 12

    def log_message(self, *_):
        pass

    def auditar(self, matriz, dados, resultado):
        slug = dados.get("slug")
        slug = slug if isinstance(slug, str) and SLUG.fullmatch(slug) else None
        print(json.dumps({"quando": datetime.now(timezone.utc).isoformat(), "ator": "dono",
                          "matriz": matriz, "acao": dados["acao"], "cliente": slug,
                          "resultado": resultado}), flush=True)

    def do_POST(self):
        auditar = False
        try:
            if self.path != "/interno/clientes":
                raise ErroCadastro(404, "Rota inexistente.")
            tamanhos = self.headers.get_all("Content-Length") or []
            if (self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding") or len(tamanhos) != 1
                    or not tamanhos[0].isascii() or not tamanhos[0].isdigit()
                    or len(tamanhos[0]) > 4 or not 0 < int(tamanhos[0]) <= LIMITE):
                raise ErroCadastro(400, "Confira os dados do pedido.")
            dados = json.loads(self.rfile.read(int(tamanhos[0])))
            if not isinstance(dados, dict):
                raise ErroCadastro(400, "Confira os dados do pedido.")
            matriz = self.headers.get("X-MarkCRM-Matriz")
            auditar = dados.get("acao") in ("backup", "exportar", "atualizar", "criar", "editar", "pausar", "bloquear", "reativar",
                                            "suspender", "alterar-plano", "excluir")
            if auditar:
                self.auditar(matriz, dados, "solicitada")
            codigo, retorno = self.server.operacoes.agir(matriz, dados)
        except ErroCadastro as erro:
            codigo, retorno = erro.status, {"erro": erro.mensagem, "campo": erro.campo}
        except (json.JSONDecodeError, UnicodeDecodeError):
            codigo, retorno = 400, {"erro": "Confira os dados do pedido."}
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, http.client.HTTPException, subprocess.SubprocessError):
            codigo, retorno = 503, {"erro": "Não foi possível confirmar a operação. Atualize a lista antes de tentar novamente."}
        if auditar:
            self.auditar(matriz, dados, codigo)
        corpo = json.dumps(retorno, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def main():
    from socketserver import UnixStreamServer
    os.umask(0o077)
    if SOQUETE.is_socket():
        SOQUETE.unlink()
    with UnixStreamServer(str(SOQUETE), Handler) as servidor:
        os.chown(SOQUETE, 0, 10001)
        os.chmod(SOQUETE, 0o660)
        servidor.operacoes = Operacoes()
        servidor.serve_forever()


if __name__ == "__main__":
    main()
