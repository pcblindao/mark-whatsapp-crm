import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from email.message import Message
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import mapas_mentais
import mcp_servidor
from mcp_chaves import Chaves


class Modulos:
    TODOS = ("mapas", "mcp")

    def __init__(self):
        self.estado = dict(mapas=True, mcp=True)

    def ler(self, pasta):
        return self.estado.copy()

    def contratados(self):
        return set(self.TODOS)

    def ativo(self, pasta, area):
        return self.estado.get(area, False)


def contexto(pasta):
    return dict(AQUI=pasta, CONTA_ID="principal", _mapas_mod=mapas_mentais, _modulos_mod=Modulos(),
                PROXY="painel.example", PROXY_HOSTS={"painel.example", "marcos." + mcp_servidor.CENTRAL},
                ip_cliente_ok=lambda ip: True,
                _pa_confiavel=lambda: True, registrar=lambda *a, **kw: None,
                sessao_valida=lambda s: s == "titular")


class Pedido:
    client_address = ("127.0.0.1", 12345)
    https = True

    def __init__(self, path, corpo, token=None, usuario="titular", **cab):
        self.path, self.usuario = path, usuario
        self.headers = Message()
        self.headers["Host"] = "marcos." + mcp_servidor.CENTRAL
        self.headers["Content-Type"] = "application/json"
        self.headers["X-Forwarded-Proto"] = "https"
        if token:
            self.headers["Authorization"] = "Bearer " + token
        bruto = json.dumps(corpo).encode()
        self.headers["Content-Length"] = str(len(bruto))
        self.rfile = io.BytesIO(bruto)
        for k, v in cab.items():
            self.headers[k] = v

    def _token(self):
        return self.usuario

    def portaria(self, post):
        self._ac_quem = {"tipo": "dono" if self.usuario != "pessoa" else "pessoa"}
        return True

    def json(self, obj, status=200, extra=None):
        return status, obj

    def enviar(self, status, corpo, **kwargs):
        return status, corpo

    def do_GET(self):
        return 404, {}

    do_POST = do_GET


class TestMCP(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.g = contexto(pasta.name)
        self.logs = []
        self.g["registrar"] = lambda *a, **kw: self.logs.append((a, kw))
        self.req = type("Req", (Pedido,), {})
        with patch.dict(os.environ, MARK_TENANT_SLUG="marcos"):
            self.s = mcp_servidor.instalar(self.req, self.g)
        self.token = self.criar("editar")

    def criar(self, modo):
        r = self.req("/api/mcp", dict(acao="criar", nome="IA", permissoes={"mapas": modo})).do_POST()
        self.assertEqual(r[0], 200, r[1].get("erro"))
        return r[1]["token"]

    def rpc(self, metodo, p=None, token=None, **cab):
        d = dict(jsonrpc="2.0", id=1, method=metodo, params=p or {})
        return self.req("/mcp", d, self.token if token is None else token, **cab).do_POST()

    def usar(self, nome, **args):
        r = self.rpc("tools/call", dict(name="mapas_" + nome, arguments=args))[1]["result"]
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_inicializacao_e_transporte(self):
        self.assertEqual(self.req("/mcp", {}).do_GET()[0], 405)
        self.assertEqual(self.req("/outra", {}).do_POST()[0], 404)
        r = self.rpc("initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(r[1]["result"]["protocolVersion"], "2025-06-18")
        aviso = dict(jsonrpc="2.0", method="notifications/initialized")
        self.assertEqual(self.req("/mcp", aviso, self.token).do_POST(), (202, b""))
        self.assertEqual(self.rpc("ping")[1]["result"], {})
        self.assertEqual(self.rpc("nao_existe")[1]["error"]["code"], -32601)
        self.assertEqual(self.rpc("ping", **{"MCP-Protocol-Version": "x"})[0], 400)
        self.assertEqual(self.rpc("ping", **{"Content-Length": "7"})[0], 400)
        self.assertEqual(self.rpc("ping", **{"Transfer-Encoding": "chunked"})[0], 400)

    def test_sessao_e_chave_sao_separadas(self):
        for u in ("pessoa", "", "expirada"):
            self.assertEqual(self.req("/api/mcp", {}, self.token, u).do_GET()[0], 403)
            self.assertEqual(self.req("/api/mcp", {}, self.token, u).do_POST()[0], 403)
        for t in ("", "invalida", self.token + "x"):
            self.assertEqual(self.rpc("ping", token=t)[0], 401)
        self.assertEqual(self.rpc("ping", Origin="https://outro.example")[0], 403)
        legado = self.req("/mcp", {}, self.token)
        legado.headers.replace_header("Host", "painel.example")
        self.assertEqual(legado.do_POST()[0], 403)
        self.assertEqual(self.rpc("ping", **{"X-WhatsApp-Account-ID": "outra"})[0], 403)
        self.assertEqual(self.req("/mcp?token=x", {}, self.token).do_POST()[0], 403)
        self.assertEqual(self.rpc("ping", Authorization="Bearer outra")[0], 401)
        self.g["_pa_confiavel"] = lambda: False
        self.assertEqual(self.rpc("ping")[0], 403)

    def test_revogacao_e_isolamento(self):
        self.rpc("ping")
        info = self.req("/api/mcp", {}).do_GET()[1]
        self.assertEqual(info["url"], "https://" + mcp_servidor.CENTRAL + "/mcp/marcos")
        self.assertTrue(info["chaves"][0]["ultimo_uso"])
        self.assertNotIn(self.token, str(info) + str(self.logs))
        self.assertNotIn(self.token.encode(), self.s.chaves.arquivo.read_bytes())
        outra = Chaves(self.g["AQUI"], "loja")
        self.assertIsNone(outra.autenticar("Bearer " + self.token))
        self.assertEqual(outra.listar(), [])
        self.req("/api/mcp", dict(acao="revogar", id=info["chaves"][0]["id"])).do_POST()
        self.assertEqual(self.rpc("ping")[0], 401)

    def test_sem_empresa_ou_em_worker_nao_publica_mcp(self):
        self.g["CONTA_ID"] = "secundario"
        self.assertEqual(self.rpc("ping")[0], 403)
        self.g["CONTA_ID"] = "principal"
        self.s.empresa = ""
        self.assertEqual(self.rpc("ping")[0], 403)

    def test_escopos_e_desativacao_imediata(self):
        for p in ({}, {"mapas": "total"}, {"saas": "ler"}):
            self.assertEqual(self.req("/api/mcp", dict(acao="criar", nome="teste", permissoes=p)).do_POST()[0], 400)
        leitura = self.criar("ler")
        tools = self.rpc("tools/list", token=leitura)[1]["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"mapas_ler", "mapas_listar"})
        params = dict(name="mapas_criar", arguments={"titulo": "vendas"})
        self.assertIn("error", self.rpc("tools/call", params, token=leitura)[1])
        self.g["_modulos_mod"].estado["mapas"] = False
        self.assertEqual(self.rpc("tools/list")[1]["result"]["tools"], [])
        self.assertIn("error", self.rpc("tools/call", params)[1])
        self.g["_modulos_mod"].estado["mcp"] = False
        self.assertEqual(self.rpc("tools/list")[0], 403)

    def test_mapa_real_edicao_parcial_e_concorrencia(self):
        novo = self.usar("criar", titulo="Plano", ramos=["Antes", "Depois"])
        id_ = novo["id"]
        self.assertEqual(len(self.usar("listar")), 1)
        banco = mapas_mentais.MapasMentais(Path(self.g["AQUI"]) / "mapas_mentais.db")
        banco.alterar("dono", dict(acao="compartilhar", **novo))
        self.assertNotIn("partilha", self.usar("ler", id=id_))
        acoes = [dict(tipo="criar_topico", id="novo", pai="centro", titulo="Hoje"),
                 dict(tipo="editar_topico", id="novo", nota="Conferir"),
                 dict(tipo="conectar", a="novo", b="ramo-1"),
                 dict(tipo="renomear_mapa", titulo="Plano atualizado")]
        self.assertEqual(self.usar("editar", **novo, acoes=acoes)["revisao"], 2)
        antigo = self.rpc("tools/call", dict(name="mapas_editar", arguments=dict(**novo, acoes=acoes)))
        self.assertTrue(antigo[1]["result"]["isError"])
        mapa = self.usar("ler", id=id_)
        self.assertEqual(mapa["titulo"], "Plano atualizado")
        self.assertEqual([n["titulo"] for n in mapa["nos"]], ["Plano", "Antes", "Depois", "Hoje"])
        self.assertEqual(mapa["nos"][-1]["nota"], "Conferir")
        self.assertEqual(len(mapa["ligacoes"]), 1)
        self.assertTrue(banco.obter("dono", id_)["partilha"])
        self.assertEqual(banco.listar("p:outra"), [])

    def test_argumentos_rejeitados_sem_gravar(self):
        for d in ({"titulo": "Exemplo", "dono": "p:1"}, {"titulo": "A", "ramos": [True]},
                  {"titulo": "A", "acao": "excluir"}, {"titulo": "A" * 121}):
            self.assertIn("error", self.rpc("tools/call", dict(name="mapas_criar", arguments=d))[1])
        self.assertEqual(self.usar("listar"), [])
