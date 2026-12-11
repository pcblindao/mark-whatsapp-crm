"""Conexão com a IA Kimi usando credencial e transporte fictícios."""
from tests.test_saas_env import Base


class KimiIntegracaoTest(Base):
    def test_salvar_testar_ativar_e_remover(self):
        codigo = """
import httpx, openai
from unittest.mock import patch
import server

chave = "credencial-ficticia-do-teste"
requisicoes = []
respostas = iter([
    httpx.Response(200, json={
        "choices": [{"message": {"content": "Conexão simulada"}}],
        "usage": {"prompt_tokens": 6, "completion_tokens": 11, "total_tokens": 17},
    }),
    httpx.Response(401, json={"error": {"message": chave}}),
])

def responder(req):
    requisicoes.append([str(req.url), req.headers["authorization"] == "Bearer " + chave, json.loads(req.content)])
    return next(respostas)

def cliente(**opcoes):
    assert opcoes["max_retries"] == 0
    return openai_real(**opcoes, http_client=httpx.Client(transport=httpx.MockTransport(responder)))

sem_provedor = server.ia_salvar({"provedor": "kimi", "chave_kimi": chave, "manter_provedor": True})
assert sem_provedor["provedor"] == "" and not sem_provedor["ativa"]
server.ia_salvar({"provedor": "qwen", "chave_qwen": "outra-credencial-ficticia"})
status = server.ia_salvar({"provedor": "kimi", "chave_kimi": chave, "manter_provedor": True})
assert status["provedor"] == "qwen" and status["kimi"]["chave"] != chave
assert "kimi-k3.1-pro" in status["modelos"]["kimi"]
assert next(p for p in status["opcoes"] if p["id"] == "kimi")["conectada"]
openai_real = openai.OpenAI
with patch.object(openai, "OpenAI", side_effect=cliente):
    assert server.ia_testar("kimi") == "Conexão simulada"
    assert server._ia_cfg()["provedor"] == "qwen"
    assert server.ia_escolher({"principal": "kimi", "reserva": "qwen"})["provedor"] == "kimi"
    try:
        server.ia_testar("kimi")
    except server.ErroEnvio as erro:
        assert erro.code == 400 and chave not in str(erro) and "inválida" in str(erro)
    else:
        raise AssertionError("API simulada devolveu 401")
for url, auth, dados in requisicoes:
    assert (url, auth) == ("https://mock.example.com/v1/chat/completions", True)
    assert dados["model"] == "kimi-k3.1-pro"
    assert dados["reasoning_effort"] == "low"
    assert dados["max_completion_tokens"] == 500
server.ia_salvar({"provedor": "", "chave_kimi": "-"})
assert not server.ia_conectada("kimi")
print("@@" + json.dumps(len(requisicoes)))
"""
        self.assertEqual(self.saida(codigo, {"PAINEL_KIMI_BASE_URL": "https://mock.example.com/v1"}), 2)
