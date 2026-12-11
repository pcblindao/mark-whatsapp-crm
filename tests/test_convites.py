"""Convites com uma ponte fictícia, sem consultar o WhatsApp."""
from tests.test_saas_env import Base


class TestConvites(Base):
    def test_conta_confirmacao_e_niveis(self):
        self.assertEqual(self.saida("""
from io import BytesIO
from unittest.mock import Mock, patch
import server
def pedir(etapa, corpo, conta="oficina", header="oficina", nivel=1):
    dados = json.dumps(corpo).encode()
    h = Mock(headers={"Content-Length": str(len(dados)), "X-WhatsApp-Account-ID": header},
             rfile=BytesIO(dados), _ac_quem={"tipo":"pessoa","funcao":{"regras":{"conversas":nivel}}})
    h.json.side_effect = lambda obj, code=200, **kw: [code, obj.get("pode_participar")]
    return server._convites_post(h, "/api/convites/"+etapa, {"account_id":[conta]})
p = {"tipo":"grupo","codigo":"Oficina"}
with patch.object(server,"ACCOUNT_IDS",["oficina"]), patch.object(server,"_pa_registrar"), patch.object(server,"_cn_req",return_value=(200,b'{"success":true}')) as ponte:
    resultados = [pedir("previa",p),pedir("previa",p,nivel=2),pedir("participar",p),
                  pedir("previa",p,header="outra"),pedir("previa",p,conta="outra",header="outra"),
                  pedir("participar",dict(p,confirmar=True),nivel=1),pedir("participar",dict(p,confirmar=True),nivel=2)]
    resultados.extend([ponte.call_count, ponte.call_args.args[0]])
    resultados.extend(server._acessos_mod.classificar("POST","/api/convites/"+etapa) for etapa in ["previa","participar"])
print("@@"+json.dumps(resultados))
"""), [[200, False], [200, True], [400, None], [409, None], [404, None],
       [403, None], [200, None], 3, "oficina", ["conversas", 1], ["conversas", 2]])
