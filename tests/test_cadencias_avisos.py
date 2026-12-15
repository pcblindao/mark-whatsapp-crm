from tests.test_saas_env import Base


class TestAvisosCadencias(Base):
    def executar(self, lista, avisos, codigo):
        return self.saida(f"""
import server
e = {{"cadencias": {{"lista": {lista!r}, "avisos": {avisos!r}}}}}
server.estado_gravar(e)
def listar():
    d = server.cad_api_listar()
    return [d["resumo"]["avisos_nao_lidos"], [a["id"] for a in d["avisos"]]]
{codigo}
""")

    def test_apagar_remove_aviso_e_zera_contador(self):
        resultado = self.executar([{"id": "c1", "status": "cancelada"}],
                                  [{"id": "a1", "cadencia_id": "c1"}], """
antes = listar()
server.cad_api_post({"acao": "apagar", "id": "c1"})
print("@@" + json.dumps([antes, listar(), server._cad_ro()["avisos"]]))
""")
        self.assertEqual(resultado, [[1, ["a1"]], [0, []], []])

    def test_orfao_preexistente_nao_aparece(self):
        self.assertEqual(self.executar([], [{"id": "antigo", "cadencia_id": "apagada"}],
                                       'print("@@" + json.dumps(listar()))'), [0, []])

    def test_preserva_avisos_de_outra_cadencia_e_permite_dispensar(self):
        resultado = self.executar(
            [{"id": "fim", "status": "cancelada"}, {"id": "atual", "status": "ativa"}],
            [{"id": i, "cadencia_id": "atual"} for i in ("a", "b")], """
server.cad_api_post({"acao": "apagar", "id": "fim"})
antes = listar()
server.cad_api_post({"acao": "dispensar_aviso", "id": "a"})
depois = listar()
server.cad_api_post({"acao": "dispensar_aviso", "todos": True})
print("@@" + json.dumps([antes, depois, listar()]))
""")
        self.assertEqual(resultado, [[2, ["a", "b"]], [1, ["b"]], [0, []]])
