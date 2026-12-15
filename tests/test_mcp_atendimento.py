"""Contrato dos adaptadores MCP. Os exemplos e bancos são descartáveis."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import agentes
import canais_sociais
import mcp_atendimento
import whatsapp_oficial


PESSOA = "550000000001@s.whatsapp.net"
OCULTA = "550000000002@s.whatsapp.net"
GRUPO = "120363000000000001@g.us"
OFICIAL = "a" * 32
OUTRO = "b" * 32
TELEFONE = "550000000001"


def sem_efeito(*args, **kwargs):
    raise AssertionError("Operação externa ou de outra área")


def catalogo(g):
    ferramentas = mcp_atendimento.ferramentas(g)
    return {f["name"]: f for f in ferramentas}


class AtendimentoMCPTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.g = {"AQUI": pasta.name, "_agentes_mod": agentes, "_social_mod": canais_sociais,
                  "cn_lista": sem_efeito, "ia_chamar": sem_efeito, "enviar_mensagem": sem_efeito,
                  "fx_testar": sem_efeito, "campanhas_enviar_proximo": sem_efeito}
        self.ferramentas = catalogo(self.g)

    def chamar(self, ferramenta, **args):
        retorno = self.ferramentas[ferramenta]["executar"](args)
        json.dumps(retorno, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return retorno

    def carregar_conversas(self):
        self.g["api_chats"] = lambda: [
            {"jid": PESSOA, "nome": "Exemplo", "ficha": {"saldo": 1000}, "previa": "prévia"},
            {"jid": GRUPO, "nome": "Grupo exemplo"}, {"jid": OCULTA, "oculto": True},
        ]
        self.g["jid_conhecido"] = lambda jid: jid in (PESSOA, GRUPO, OCULTA)

    def test_contrato_e_campos_invalidos(self):
        ferramentas = mcp_atendimento.ferramentas(self.g)
        nomes = {x["name"] for x in ferramentas}
        self.assertEqual(len(ferramentas), len(nomes))
        self.assertEqual({x["area"] for x in ferramentas},
                         {"conversas", "agentes", "ia", "automacoes", "campanhas", "oficial", "sociais"})
        self.assertEqual({x["name"] for x in ferramentas if x["escrita"]}, {
            "conversas_rascunho_criar", "conversas_rascunho_editar",
            "agentes_rascunho_criar", "agentes_rascunho_editar",
            "automacoes_rascunho_criar", "campanhas_rascunho_criar",
        })
        for f in ferramentas:
            self.assertEqual(set(f), {"name", "description", "inputSchema", "area", "escrita", "executar"})
            self.assertFalse(f["inputSchema"]["additionalProperties"])
            for args in (None, [], {"conta": "outro-painel"}, {"acao": "enviar"}):
                with self.subTest(ferramenta=f["name"], args=args), self.assertRaises(ValueError):
                    f["executar"](args)
        invalidos = [
            ("conversas_listar", {"inicio": -1}), ("conversas_listar", {"limite": True}),
            ("conversas_mensagens", {"jid": PESSOA, "limite": 51}),
            ("conversas_mensagens", {"jid": "../outra-conta"}),
            ("conversas_rascunho_criar", {"jid": PESSOA, "texto": " "}),
            ("conversas_rascunho_criar", {"jid": PESSOA, "texto": "x" * 4001}),
            ("conversas_rascunho_criar", {"jid": PESSOA, "texto": "\ud800"}),
            ("agentes_rascunho_editar", {"id": OFICIAL, "revisao": 1, "perfil": {"ativo": True}}),
            ("oficial_mensagens", {"numero_id": OFICIAL, "telefone": TELEFONE, "antes": 2**63}),
        ]
        for nome, args in invalidos:
            with self.subTest(nome=nome), self.assertRaises(ValueError):
                self.chamar(nome, **args)

    def test_conversas_paginam_e_limpa_campos_de_outras_areas(self):
        self.carregar_conversas()
        self.assertEqual(self.chamar("conversas_listar", limite=1),
                         {"itens": [{"jid": PESSOA, "nome": "Exemplo"}], "proximo_inicio": 1})
        self.assertEqual(self.chamar("conversas_listar", busca="gRuPo")["itens"][0]["jid"], GRUPO)
        self.g["_lg_am0"] = Mock(return_value={"total": 3, "mensagens": [
            {"id": "gravacao", "ligacao": True, "texto": "registro de ligação"},
            {"id": "m1", "texto": "X" * 4010, "extra": {"privado": "sintético"}, "arquivo": "/privado"},
            {"id": "m2", "apagada": True, "texto": "apagado", "transcricao": "apagada"},
        ]})
        self.assertEqual(self.chamar("conversas_mensagens", jid=PESSOA, limite=2, antes="m3"), {
            "jid": PESSOA, "mais": True, "mensagens": [
                {"id": "m1", "texto": "X" * 4000}, {"id": "m2", "apagada": True, "texto": "", "transcricao": ""},
            ],
        })
        self.g["_lg_am0"].assert_called_once_with(PESSOA, 2, "", "m3")
        with self.assertRaises(FileNotFoundError):
            self.chamar("conversas_mensagens", jid=OCULTA)
        self.g["_lg_am0"].assert_called_once()

    def test_rascunhos_tem_acoes_fixas_e_respeitam_conversas_visiveis(self):
        self.carregar_conversas()
        a = {"id": "1" * 12, "jid": PESSOA, "texto": "Exemplo", "chave": "uso interno"}
        b = {"id": "2" * 12, "jid": OCULTA, "texto": "Oculto"}
        self.g["rascunhos_listar"] = lambda: {"rascunhos": [a, b], "cobranca": {"modelo": "privado"}}
        self.g["rascunhos_salvar"] = Mock(return_value={"rascunho": a, "novo": True})
        self.assertEqual(self.chamar("conversas_rascunhos_listar", jid=PESSOA)["itens"],
                         [{"id": a["id"], "jid": PESSOA, "texto": "Exemplo"}])
        for nome, args in (
            ("conversas_rascunho_editar", {"id": b["id"], "texto": "Atualizado"}),
            ("conversas_rascunho_criar", {"jid": OCULTA, "texto": "Oculto"}),
        ):
            with self.assertRaises(FileNotFoundError):
                self.chamar(nome, **args)
        self.g["rascunhos_salvar"].assert_not_called()
        self.chamar("conversas_rascunho_criar", jid=PESSOA, texto="Novo")
        self.g["rascunhos_salvar"].assert_called_once_with(
            {"jid": PESSOA, "texto": "Novo", "acao": "criar", "origem": "mcp"})
        self.g["rascunhos_salvar"].reset_mock()
        self.chamar("conversas_rascunho_editar", id=a["id"], texto="Atualizado")
        self.g["rascunhos_salvar"].assert_called_once_with(
            {"id": a["id"], "texto": "Atualizado", "acao": "editar"})

    def test_agentes_usam_banco_da_instancia_e_edicao_valida_revisao(self):
        self.assertEqual(self.chamar("agentes_listar")["itens"], [])
        self.assertFalse((self.pasta / "agentes.db").exists())
        novo = self.chamar("agentes_rascunho_criar", nome="Atendimento", objetivo="Explicar produtos")["agente"]
        self.assertFalse(novo["ativo"])
        self.assertEqual(novo["modo"], "revisao")
        novo = self.chamar("agentes_rascunho_editar", id=novo["id"], revisao=novo["revisao"],
                           perfil={"tom": "Direto"})["agente"]
        self.assertEqual(self.chamar("agentes_perfil", id=novo["id"])["agente"]["tom"], "Direto")
        with self.assertRaises(ValueError):
            self.chamar("agentes_rascunho_editar", id=novo["id"], revisao=novo["revisao"] - 1,
                        perfil={"nome": "Vencido"})
        outro = self.pasta / "outro"
        outro.mkdir()
        tools = catalogo({**self.g, "AQUI": str(outro)})
        with self.assertRaises(FileNotFoundError):
            tools["agentes_perfil"]["executar"]({"id": novo["id"]})

    def test_agentes_preservam_numero_modelo_e_bloqueiam_agente_ativo(self):
        store = agentes.Agentes(self.pasta / "agentes.db")
        modelo = {"provedor": "openai", "modelo": "modelo-sintetico"}
        numero = "550000000003"
        cfg = agentes.validar({"nome": "Agente", "objetivo": "Atender",
                              "modo": "automatico", "numero_whatsapp": numero, **modelo}, [modelo])
        novo = store.salvar(cfg, "", 0, conexao=lambda: numero)
        editado = self.chamar("agentes_rascunho_editar", id=novo["id"], revisao=1, perfil={"tom": "Curto"})
        self.assertEqual(editado["agente"]["numero_whatsapp"], numero)
        self.assertEqual(store.listar()[0]["modelo"], modelo["modelo"])
        ativo = store.ativar(novo["id"], 2, True, [modelo], conexao=lambda: numero)
        with self.assertRaises(ValueError):
            self.chamar("agentes_rascunho_editar", id=ativo["id"], revisao=ativo["revisao"],
                        perfil={"tom": "Não deve ser salvo"})
        self.assertEqual(store.listar()[0]["tom"], "Curto")

    def test_ia_omite_config_privada_e_retorna_estado(self):
        self.g["ia_config_publica"] = lambda: {
            "provedor": "openai", "reserva": "", "ativa": True, "openai": {"chave": "mascara"},
            "ultima_reserva": {"erro": "interno"}, "opcoes": [
                {"id": "openai", "nome": "OpenAI", "conectada": True, "segredo": "credencial"},
            ],
        }
        self.assertEqual(self.chamar("ia_status"), {"provedor": "openai", "reserva": "", "ativa": True,
                         "opcoes": [{"id": "openai", "nome": "OpenAI", "conectada": True}]})

    def test_automacao_omite_webhooks_e_so_cria_fluxo_desligado(self):
        fluxo = {"id": "1" * 10, "nome": "Exemplo", "ativo": True,
                 "gatilhos": [{"tipo": "webhook", "token": "segredo"}],
                 "nos": [{"acao": {"tipo": "webhook", "url": "https://example.invalid/segredo"}}]}
        self.g["_fx_dados"] = lambda: {"fluxos": [fluxo], "migrado": {"privado": True}}
        self.g["fx_post"] = Mock(return_value={"fluxo": {"id": "2" * 10, "ativo": False}})
        self.assertEqual(self.chamar("automacoes_listar")["itens"],
                         [{"id": fluxo["id"], "nome": "Exemplo", "ativo": True, "gatilhos": ["webhook"], "blocos": 1}])
        pedido = {"nome": "Exemplo", "palavras": ["pedido"], "texto": "Retornaremos."}
        for extra in ({"ativo": True}, {"token": "segredo"}, {"palavras": []}):
            with self.assertRaises(ValueError):
                self.chamar("automacoes_rascunho_criar", **{**pedido, **extra})
        self.g["fx_post"].assert_not_called()
        self.chamar("automacoes_rascunho_criar", **pedido)
        self.g["fx_post"].assert_called_once_with({"acao": "salvar", "fluxo": {
            "nome": "Exemplo", "ativo": False, "envio": {"permitido": False},
            "gatilho": {"tipo": "mensagem", "palavras": ["pedido"]},
            "acoes": [{"tipo": "rascunho", "para": "cliente", "texto": "Retornaremos."}],
        }})

    def test_campanha_omite_caminho_de_midia_e_so_cria_rascunho_textual(self):
        campanha = {"id": "3" * 12, "nome": "Campanha exemplo", "ativo": False,
                    "grupos": [GRUPO], "midia": {"path": "/privado"}, "horarios": ["12:00"]}
        self.g["_camp_ro"] = lambda: {"lista": [campanha], "fila": ["job"]}
        self.g["campanhas_post"] = Mock(return_value={"campanha": campanha})
        self.assertEqual(self.chamar("campanhas_listar")["itens"], [{
            "id": campanha["id"], "nome": "Campanha exemplo", "ativo": False,
            "horarios": ["12:00"], "quantidade_grupos": 1,
        }])
        detalhe = self.chamar("campanhas_detalhar", id=campanha["id"])["campanha"]
        self.assertTrue(detalhe["tem_midia"])
        self.assertNotIn("midia", detalhe)
        pedido = {"nome": "Campanha", "variacoes": ["Texto"], "grupos": [GRUPO], "horarios": ["12:00"]}
        for extra in ({"ativo": True}, {"midia_acao": "upload"}, {"horarios": ["29:00"]}, {"grupos": [PESSOA]}):
            with self.assertRaises(ValueError):
                self.chamar("campanhas_rascunho_criar", **{**pedido, **extra})
        self.g["campanhas_post"].assert_not_called()
        self.chamar("campanhas_rascunho_criar", **pedido)
        self.g["campanhas_post"].assert_called_once_with({**pedido, "acao": "criar", "ativo": False})

    def test_oficial_isola_historico_por_numero_e_nao_consulta_meta(self):
        db = whatsapp_oficial.Oficial(self.pasta, pedir=sem_efeito)
        self.g["_whatsapp_oficial"] = db
        with db.db() as c:
            for id_, tel, texto in ((OFICIAL, "11111", "Primeiro"), (OUTRO, "22222", "Segundo")):
                c.execute("INSERT INTO numeros(id,nome,phone_id,credenciais,verificacao,criado) VALUES(?,?,?,?,?,?)",
                          (id_, texto, tel, b"segredo-sintetico", "gancho-privado", 0))
                c.execute("INSERT INTO eventos(numero_id,phone_id,tipo,de,texto,quando,recebido) VALUES(?,?,?,?,?,?,?)",
                          (id_, tel, "mensagem", TELEFONE, texto, 1, 1))
        numeros = self.chamar("oficial_numeros_listar")["itens"]
        self.assertEqual(numeros, [{"id": OFICIAL, "nome": "Primeiro"}, {"id": OUTRO, "nome": "Segundo"}])
        conversas = self.chamar("oficial_conversas_listar", numero_id=OFICIAL)["itens"]
        self.assertEqual([(x["numero_id"], x["telefone"]) for x in conversas], [(OFICIAL, TELEFONE)])
        msgs = self.chamar("oficial_mensagens", numero_id=OUTRO, telefone=TELEFONE)["mensagens"]
        self.assertEqual([x["texto"] for x in msgs], ["Segundo"])
        with self.assertRaises(FileNotFoundError):
            self.chamar("oficial_mensagens", numero_id="f" * 32, telefone=TELEFONE)

    def test_sociais_so_lista_conexoes_do_titular_sem_renovar_tokens(self):
        sociais = canais_sociais.CanaisSociais(self.pasta)
        with sociais.db() as c:
            c.executemany("INSERT INTO social_contas VALUES(?,?,?,?,?,?,?,?)", [
                (OFICIAL, "dono", "instagram", "9988", "Perfil titular", b"invalido", b"invalido", 1),
                (OUTRO, "p:2", "instagram", "7788", "Perfil de terceiro", b"invalido", b"invalido", 0),
            ])
        estado = self.chamar("sociais_canais_listar")
        self.assertEqual(estado["itens"], [{"id": OFICIAL, "canal": "instagram", "nome": "Perfil titular", "expira": 1}])
        self.assertFalse(sociais.chave.exists())
        self.assertTrue(all(set(c) == {"id", "nome", "configurado"} for c in estado["canais"]))


class ServicosLocaisTest(unittest.TestCase):
    def test_adaptadores_com_globals_reais_do_painel(self):
        codigo = """
import os
import sqlite3
import sys
import types
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

if os.name == 'nt':
    for nome in ('pty', 'fcntl', 'termios'):
        sys.modules.setdefault(nome, types.ModuleType(nome))

def bloqueado(*args, **kwargs):
    raise AssertionError('Rede, processo externo ou envio na prova local.')

pasta = Path.cwd()
env = {'ACCOUNT_ID': 'sintetica', 'BRIDGE_STORE': str(pasta / 'store'),
       'TRANSCRICOES_DB': str(pasta / 'audios.db'), 'PAINEL_ACCOUNT_BACKENDS_JSON': '{}'}
with patch.dict(os.environ, env, clear=True), patch('socket.socket.connect', bloqueado), patch('subprocess.run', bloqueado):
    import server
import mcp_atendimento

server._CO_BIN = ''
server.chamar_ponte = server.enviar_mensagem = server.ia_chamar = bloqueado
server._whatsapp_oficial.pedir = bloqueado
server.MSG_DB = str(pasta / 'mensagens.db')
jid = '120363000000000001@g.us'
with closing(sqlite3.connect(server.MSG_DB)) as db, db:
    db.execute('CREATE TABLE chats (jid TEXT PRIMARY KEY, name TEXT, last_message_time TEXT)')
    db.execute('CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TEXT, '
               'is_from_me INTEGER, media_type TEXT, filename TEXT, revoked INTEGER)')
    hora = '2026-01-01T10:00:00'
    db.execute('INSERT INTO chats VALUES (?, ?, ?)', (jid, 'Grupo exemplo', hora))
    db.execute('INSERT INTO messages VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0)',
               ('m1', jid, '550000000001@s.whatsapp.net', 'Mensagem exemplo', hora, '', ''))

with patch.dict(os.environ, env, clear=True), patch('socket.socket.connect', bloqueado), patch('subprocess.run', bloqueado):
    f = {x['name']: x['executar'] for x in mcp_atendimento.ferramentas(vars(server))}
    assert f['conversas_listar']({})['itens'][0]['jid'] == jid
    assert f['conversas_mensagens']({'jid': jid})['mensagens'][0]['id'] == 'm1'
    r = f['conversas_rascunho_criar']({'jid': jid, 'texto': 'Rascunho exemplo'})
    f['conversas_rascunho_editar']({'id': r['rascunho']['id'], 'texto': 'Texto atualizado'})
    assert f['conversas_rascunhos_listar']({})['itens'][0]['texto'] == 'Texto atualizado'
    agente = f['agentes_rascunho_criar']({'nome': 'Agente exemplo', 'objetivo': 'Responder perguntas'})
    assert not agente['agente']['ativo']
    assert f['ia_status']({})['ativa'] is False
    fluxo = f['automacoes_rascunho_criar'](
        {'nome': 'Fluxo exemplo', 'palavras': ['pedido'], 'texto': 'Rascunho exemplo'})
    assert not fluxo['fluxo']['ativo'] and not server._fx_dados()['fluxos'][0]['envio']['permitido']
    campanha = f['campanhas_rascunho_criar'](
        {'nome': 'Campanha exemplo', 'variacoes': ['Rascunho exemplo'], 'grupos': [jid], 'horarios': ['10:00']})
    assert not campanha['campanha']['ativo'] and not server._camp_ro()['fila']
    assert f['campanhas_detalhar']({'id': campanha['campanha']['id']}) == campanha
    assert f['oficial_numeros_listar']({})['itens'] == []
    assert f['sociais_canais_listar']({})['itens'] == []
"""
        with tempfile.TemporaryDirectory() as temp:
            painel = Path(temp) / "painel"
            fonte = Path(mcp_atendimento.__file__).parent
            painel.mkdir()
            for arquivo in fonte.glob("*.py"):
                shutil.copy2(arquivo, painel / arquivo.name)
            shutil.copy2(fonte / "saas_catalogo.json", painel / "saas_catalogo.json")
            resultado = subprocess.run([sys.executable, "-c", codigo], cwd=painel,
                                       capture_output=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)


if __name__ == "__main__":
    unittest.main()
