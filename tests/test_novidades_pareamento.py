"""Permissão das notas e troca de QR com uma ponte fictícia."""
from tests.test_saas_env import Base


class TestNovidadesPareamento(Base):
    def test_notas_seguem_a_permissao_da_pagina_saas(self):
        codigo = """
from unittest.mock import Mock, patch
import server
pedido = Mock(path="/api/novidades")
pedido.json.side_effect = lambda obj, code=200, **kw: (code, obj)
resultados = []
with patch.object(server, "_novidades_ler", return_value=["nota fictícia"]) as ler:
    for slug, dono in [("outra-conta", True), ("matriz", False), ("matriz", True)]:
        pedido._sessao_matriz.return_value = (slug, dono, True)
        code, obj = server._novidades_do_GET(pedido)
        resultados.append([code, obj.get("novidades"), ler.call_count])
print("@@" + json.dumps(resultados))
"""
        self.assertEqual(self.saida(codigo), [
            [404, None, 0], [404, None, 0], [200, ["nota fictícia"], 1],
        ])

    def test_qr_em_exibicao_consulta_a_geracao_atual(self):
        codigo = """
from unittest.mock import patch
import server
def resposta(geracao):
    obj = {"state": "qr", "has_qr": True, "generated_at": geracao, "expires_at": geracao + 20}
    return 200, json.dumps(obj).encode(), {}
with patch.object(server, "_pa_ponte", side_effect=[resposta(100), resposta(120)]):
    amostras = [server.pareamento_status() for _ in range(2)]
print("@@" + json.dumps([[a["generated_at"], a["expires_at"]] for a in amostras]))
"""
        self.assertEqual(self.saida(codigo), [[100, 120], [120, 140]])
