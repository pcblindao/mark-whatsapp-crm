
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch

from asaas import Asaas, FalhaAsaas, criar_assinatura, fatura_aberta, liberar_tentativa
from cobranca import AQUI, BRASILIA, Banco, Config, Conflito, EntradaInvalida, Pedido, hoje
from encerramento import prazo_baixa, verificar_exclusao
from servico import CHECKOUT, STATUS, WEBHOOK, Conciliador, criar_servidor, receber_evento

SLUG = "firma-teste"
CLIENTE = "cus_ficticio"
ASSINATURA = "sub_ficticia"
URL = "https://sandbox.asaas.com/i/exemplo"
AGORA = datetime(2026, 12, 10, 0, 0, tzinfo=BRASILIA)


def evento(nome="PAYMENT_OVERDUE", codigo="evt_ficticio&1", cliente=CLIENTE, assinatura=ASSINATURA):
    return {"id": codigo, "event": nome, "payment": {"customer": cliente, "subscription": assinatura}}


def fatura(codigo="pay_ficticia", status="OVERDUE", vencimento="2026-12-04", meio="BOLETO"):
    return {"id": codigo, "status": status, "billingType": meio, "dueDate": vencimento, "invoiceUrl": URL}


class Caso(unittest.TestCase):
    def setUp(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        registro = pasta / "registro.tsv"
        registro.write_text(
            "slug\tplano\testado\tnumeros\tarmaz_extra_10gb\nfirma-teste\tessencial\tativo\t1\t0\n",
            encoding="utf-8",
        )
        self.config = Config("sandbox", True, pasta / "teste.db", AQUI.parent / "planos.json", registro,
                             ("markctl-ficticio",), "tok_webhook_ficticio_para_teste_local",
                             "tok_checkout_ficticio_para_teste_local", "chave_ficticia", 5, "127.0.0.1", 0)
        self.banco = Banco(self.config.banco)
        self.api = Mock(spec=Asaas)
        self.api.listar.return_value = iter([])
        self.api.requisitar.return_value = {"id": ASSINATURA}
        self.api.pagamentos.return_value = [fatura(status="PENDING")]
        self.worker = Conciliador(self.config, self.banco, self.api)
        self.worker.acionar = Mock()

    def pedido(self, **dados):
        return Pedido.montar(self.config, {"slug": SLUG, **dados})

    def criar(self, **dados):
        return criar_assinatura(self.config, self.banco, self.api, self.pedido(**dados), CLIENTE)

    def revisar(self, cobrancas, agora=AGORA):
        self.api.pagamentos.return_value = cobrancas
        self.worker.reconciliar(self.banco.obter(SLUG), agora)
        return self.banco.obter(SLUG)

    def test_preco_plano_adicionais_e_dados_invalidos(self):
        self.assertEqual(str(self.pedido().valor), "97.00")
        self.assertEqual(str(self.pedido(numeros=3, armazenamento_extra=2).valor), "250.80")
        self.assertEqual(self.pedido().assinatura(CLIENTE)["billingType"], "UNDEFINED")
        for dados in ({"plano": "addons"}, {"numeros": True}, {"armazenamento_extra": -1},
                      {"slug": "demo"}, {"vencimento": "2026-02-30"}, {"meio": []}):
            with self.subTest(dados=dados), self.assertRaises(EntradaInvalida):
                self.pedido(**dados)

    def test_gratis_nao_reserva_nem_cria_assinatura(self):
        with self.assertRaises(EntradaInvalida):
            self.criar(plano="gratis", numeros=2, armazenamento_extra=1)
        registro = self.config.registro
        registro.write_text(registro.read_text(encoding="utf-8").replace("essencial", "gratis"), encoding="utf-8")
        with self.assertRaises(Conflito):
            self.criar()
        self.assertIsNone(self.banco.obter(SLUG))
        self.assertEqual(self.api.mock_calls, [])

    def test_assinatura_mensal_usa_catalogo_e_reaproveita_o_link(self):
        resultado = self.criar()
        self.assertEqual(resultado, {"slug": SLUG, "assinatura": ASSINATURA,
                                     "valor_mensal": "97.00", "url_pagamento": URL})
        rota, dados = self.api.requisitar.call_args.args
        self.assertEqual((rota, dados["cycle"], dados["value"]), ("/subscriptions", "MONTHLY", 97.0))
        self.assertEqual(dados["externalReference"], "markcloud-markcrm-firma-teste")
        self.criar(vencimento=(hoje() - timedelta(days=1)).isoformat())
        self.api.requisitar.assert_called_once()
        with self.assertRaises(Conflito):
            self.criar(numeros=2)

    def test_checkout_pode_cadastrar_pagador_se_o_cliente_ainda_nao_existe(self):
        self.api.listar.side_effect = [[], []]
        self.api.requisitar.side_effect = [{"id": CLIENTE}, {"id": ASSINATURA}]
        dado = {"nome": "Empresa Fictícia", "cpf_cnpj": "00.000.000/0000-00"}
        resultado = criar_assinatura(self.config, self.banco, self.api, self.pedido(teste=True), dados_pagador=dado)
        self.assertEqual(resultado["url_pagamento"], URL)
        self.assertEqual(self.banco.obter(SLUG)["cliente"], CLIENTE)
        corpo_cliente = self.api.requisitar.call_args_list[0].args[1]
        self.assertEqual(corpo_cliente["cpfCnpj"], "00000000000000")

    def test_timeout_na_criacao_e_reconciliado_sem_novo_post(self):
        self.api.listar.side_effect = [[], [], [{
            "id": ASSINATURA, "customer": CLIENTE, "value": 97, "cycle": "MONTHLY",
            "status": "ACTIVE", "externalReference": self.pedido().referencia,
        }]]
        self.api.requisitar.side_effect = FalhaAsaas("Tempo limite.")
        with self.assertRaises(FalhaAsaas):
            self.criar()
        with self.assertRaises(Conflito):
            self.criar()
        self.assertEqual(self.criar()["assinatura"], ASSINATURA)
        self.api.requisitar.assert_called_once()

    def test_liberar_tentativa_exige_ausencia_do_registro_remoto(self):
        self.api.listar.side_effect = [iter([]), iter([{"id": ASSINATURA}]), iter([])]
        self.api.requisitar.side_effect = FalhaAsaas("Tempo limite.")
        with self.assertRaises(FalhaAsaas):
            self.criar()
        with self.assertRaises(Conflito):
            liberar_tentativa(self.banco, self.api, self.pedido())
        self.assertEqual(liberar_tentativa(self.banco, self.api, self.pedido()), "assinatura")
        self.assertIsNone(self.banco.obter(SLUG)["assinatura"])
        self.api.requisitar.assert_called_once()

    def test_producao_em_simulacao_rejeita_criacao(self):
        config = replace(self.config, ambiente="producao")
        with self.assertRaises(Conflito):
            criar_assinatura(config, self.banco, self.api, self.pedido(), CLIENTE)
        self.api.requisitar.assert_not_called()

    def test_eventos_sao_filtrados_deduplicados_e_persistidos(self):
        self.criar()
        inicial = self.banco.obter(SLUG)["versao"]
        receber_evento(self.banco, evento(assinatura="sub_outra"))
        receber_evento(self.banco, evento(cliente="cus_outro"))
        receber_evento(self.banco, evento(assinatura=None))
        receber_evento(self.banco, evento())
        receber_evento(self.banco, evento())
        conta = Banco(self.config.banco).obter(SLUG)
        self.assertEqual(conta["versao"], inicial + 1)
        self.assertIsNotNone(conta["revisar"])
        with self.banco.conectar() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM eventos").fetchone()[0], 1)

    def test_carencia_dispara_sem_novo_webhook_e_usando_data_do_brasil(self):
        self.criar()
        antes = AGORA - timedelta(seconds=1)
        conta = self.revisar([fatura()], antes)
        self.assertEqual(conta["revisar"], int(AGORA.timestamp()))
        self.assertEqual(len(self.banco.prontas(int(antes.timestamp()))), 0)
        self.worker.acionar.assert_not_called()
        self.revisar([fatura()])
        self.worker.acionar.assert_called_once_with("suspender", SLUG)
        self.assertEqual(self.banco.obter(SLUG)["fase"], "suspenso")

    def test_pagamento_antigo_nao_quita_outro_atraso(self):
        self.criar()
        primeira, segunda = fatura(), fatura("pay_outra")
        self.revisar([primeira, segunda])
        self.revisar([primeira | {"status": "RECEIVED"}, segunda])
        self.revisar([primeira | {"status": "RECEIVED"}])
        self.worker.acionar.assert_called_once_with("suspender", SLUG)
        conta = self.revisar([primeira | {"status": "RECEIVED"}, segunda | {"status": "CONFIRMED"}])
        self.assertEqual(conta["fase"], "ativo")
        self.worker.acionar.assert_called_with("reativar", SLUG)
        self.assertEqual(self.worker.acionar.call_count, 2)

    def test_evento_atrasado_nao_suspende_pagamento_ja_recebido(self):
        self.criar()
        receber_evento(self.banco, evento())
        self.revisar([fatura(status="RECEIVED")])
        self.worker.acionar.assert_not_called()

    def test_suspensao_manual_preexistente_nao_e_assumida_pela_cobranca(self):
        self.criar()
        self.worker.config = replace(self.config, simulacao=False)
        self.worker.situacao = Mock(return_value="suspenso")
        with patch("servico.trava_markctl"):
            self.revisar([fatura()])
            self.revisar([fatura(status="RECEIVED")])
        self.worker.acionar.assert_not_called()

    def test_primeiro_pagamento_pix_converte_teste_uma_vez(self):
        self.criar(teste=True)
        conta = self.revisar([fatura(status="CONFIRMED", meio="PIX")])
        self.assertFalse(conta["convertido"])
        conta = self.revisar([fatura(status="RECEIVED", meio="PIX")])
        self.assertTrue(conta["convertido"])
        self.assertFalse(conta["liberar_teste"])
        self.revisar([fatura(status="RECEIVED", meio="PIX")])
        self.worker.acionar.assert_called_once_with("reativar", SLUG)

    def test_reativacao_falha_preserva_conversao_e_pode_repetir(self):
        self.criar(teste=True)
        self.worker.acionar.side_effect = [OSError(), None]
        with self.assertRaises(OSError):
            self.revisar([fatura(status="RECEIVED")])
        conta = self.banco.obter(SLUG)
        self.assertTrue(conta["convertido"])
        self.assertTrue(conta["liberar_teste"])
        self.assertFalse(self.revisar([fatura(status="RECEIVED")])["liberar_teste"])

    def test_novo_evento_durante_consulta_preserva_revisao(self):
        self.criar()

        def ler(_):
            receber_evento(self.banco, evento(nome="PAYMENT_RECEIVED"))
            return [fatura()]

        self.api.pagamentos.side_effect = ler
        self.worker.reconciliar(self.banco.obter(SLUG), AGORA)
        self.worker.acionar.assert_not_called()
        self.assertIsNotNone(self.banco.obter(SLUG)["revisar"])

    def test_simulacao_nao_executa_markctl(self):
        with patch("servico.subprocess.run") as comando:
            worker = Conciliador(self.config, self.banco, self.api)
            worker.acionar("suspender", SLUG)
            worker.acionar("reativar", SLUG)
            comando.assert_not_called()

    def test_url_da_fatura_e_validada(self):
        self.assertIsNone(fatura_aberta([fatura(status="RECEIVED")]))
        with self.assertRaises(FalhaAsaas):
            fatura_aberta([fatura() | {"invoiceUrl": "https://teste.invalid/i/exemplo"}])

    def consulta_exclusao(self, instante=AGORA):
        with patch("encerramento.time.time", return_value=instante.timestamp()):
            return verificar_exclusao(self.config, self.banco, self.api, SLUG)

    def fatura_vinculada(self, **kw):
        return fatura(**kw) | {"subscription": ASSINATURA, "customer": CLIENTE}

    def test_teste_sem_pedido_pode_encerrar_e_checkout_fica_bloqueado(self):
        self.assertEqual(self.consulta_exclusao(), {"teste_convertido": False, "exclusao_autorizada": True})
        self.assertTrue(self.consulta_exclusao()["exclusao_autorizada"])
        with self.assertRaisesRegex(Conflito, "bloqueado"):
            self.criar(teste=True)
        self.api.pagamentos_para_encerramento.assert_not_called()
        self.api.cancelar_assinatura.assert_not_called()

    def test_banco_anterior_preserva_assinatura_na_migracao(self):
        self.criar(teste=True)
        with self.banco.conectar() as db:
            db.execute("DROP TABLE encerramentos")
            db.execute("DROP TABLE confirmacoes")
        self.banco = Banco(self.config.banco)
        self.assertEqual(self.banco.obter(SLUG)["assinatura"], ASSINATURA)
        self.assertIsNone(self.banco.encerramento(SLUG))

    def test_cancela_assinatura_e_fatura_residual_antes_de_autorizar(self):
        self.criar(teste=True, meio="PIX")
        aberta = self.fatura_vinculada(status="PENDING", meio="PIX")
        proxima = AGORA + timedelta(minutes=5)
        self.api.pagamentos_para_encerramento.side_effect = [[aberta], [aberta], [], []]
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        with self.assertRaisesRegex(Conflito, "bloqueado"):
            self.criar(teste=True, meio="PIX")
        self.assertFalse(self.consulta_exclusao(proxima)["exclusao_autorizada"])
        self.assertTrue(self.consulta_exclusao(proxima + timedelta(seconds=15))["exclusao_autorizada"])
        self.assertTrue(self.consulta_exclusao(proxima + timedelta(seconds=15))["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_called_once_with(ASSINATURA, self.pedido().referencia)
        self.api.cancelar_cobranca.assert_called_once_with("pay_ficticia")

    def test_boleto_aguarda_dois_dias_uteis_completos_apos_cancelamento(self):
        self.criar(teste=True)
        sexta = datetime(2026, 11, 13, 12, tzinfo=BRASILIA)
        quarta = datetime(2026, 11, 18, tzinfo=BRASILIA)
        self.api.pagamentos_para_encerramento.side_effect = [[self.fatura_vinculada()], [], []]
        self.assertFalse(self.consulta_exclusao(sexta)["exclusao_autorizada"])
        self.assertFalse(self.consulta_exclusao(quarta - timedelta(seconds=1))["exclusao_autorizada"])
        self.assertTrue(self.consulta_exclusao(quarta)["exclusao_autorizada"])
        # Sexta antes da Páscoa, fim de semana e Tiradentes não contam.
        quinta_santa = datetime(2025, 4, 17, 16, tzinfo=BRASILIA)
        fim = datetime(2025, 4, 24, tzinfo=BRASILIA)
        self.assertEqual(prazo_baixa(int(quinta_santa.timestamp()), True), int(fim.timestamp()))

    def test_pagamento_confirmado_ou_em_analise_preserva_o_teste(self):
        self.criar(teste=True)
        for status in ("AWAITING_RISK_ANALYSIS", "AUTHORIZED", "CONFIRMED"):
            with self.subTest(status=status):
                self.api.pagamentos_para_encerramento.return_value = [
                    self.fatura_vinculada(status=status, meio="PIX"),
                ]
                self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.assertTrue(self.banco.tem_confirmacao(ASSINATURA))
        self.assertIsNone(self.banco.encerramento(SLUG))
        self.api.cancelar_assinatura.assert_not_called()

    def test_pagamento_antes_da_autorizacao_reativa_teste_em_encerramento(self):
        self.criar(teste=True)
        self.api.pagamentos_para_encerramento.return_value = [self.fatura_vinculada()]
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.api.pagamentos_para_encerramento.return_value = [
            self.fatura_vinculada(status="CONFIRMED"),
            self.fatura_vinculada(codigo="pay_removida") | {"deleted": True},
        ]
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.worker.reconciliar(self.banco.obter(SLUG), AGORA)
        self.worker.acionar.assert_called_once_with("reativar", SLUG)
        self.assertTrue(self.banco.obter(SLUG)["convertido"])

    def test_webhook_confirmado_antes_do_fim_da_baixa_veta_a_exclusao(self):
        self.criar(teste=True)
        self.api.pagamentos_para_encerramento.return_value = [self.fatura_vinculada()]
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        receber_evento(self.banco, evento("PAYMENT_CONFIRMED"))
        self.api.pagamentos_para_encerramento.return_value = []
        self.assertFalse(self.consulta_exclusao(AGORA + timedelta(days=7))["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_called_once()

    def test_falha_no_cancelamento_preserva_trava_e_permite_repetir(self):
        self.criar(teste=True, meio="PIX")
        self.api.pagamentos_para_encerramento.return_value = [self.fatura_vinculada(meio="PIX")]
        self.api.cancelar_assinatura.side_effect = [FalhaAsaas("Timeout"), None]
        with self.assertRaises(FalhaAsaas):
            self.consulta_exclusao()
        self.assertIsNone(self.banco.encerramento(SLUG)["conferir_apos"])
        with self.assertRaises(Conflito):
            self.criar(teste=True)
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.api.pagamentos_para_encerramento.return_value = []
        self.assertTrue(self.consulta_exclusao(AGORA + timedelta(seconds=15))["exclusao_autorizada"])

    def test_timeout_na_baixa_de_fatura_residual_preserva_a_nova_janela(self):
        self.criar(teste=True, meio="PIX")
        pendente = self.fatura_vinculada(meio="PIX")
        proxima = AGORA + timedelta(minutes=5)
        self.api.pagamentos_para_encerramento.side_effect = [[pendente], [pendente], [], []]
        self.api.cancelar_cobranca.side_effect = FalhaAsaas("Tempo limite.")
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        with self.assertRaises(FalhaAsaas):
            self.consulta_exclusao(proxima)
        self.assertFalse(self.consulta_exclusao(proxima)["exclusao_autorizada"])
        self.assertTrue(self.consulta_exclusao(proxima + timedelta(seconds=15))["exclusao_autorizada"])

    def test_confirmacao_durante_conferencia_final_impede_a_autorizacao(self):
        self.criar(teste=True, meio="PIX")
        self.api.pagamentos_para_encerramento.return_value = []
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])

        def consultar(_):
            receber_evento(self.banco, evento("PAYMENT_RECEIVED"))
            return []

        self.api.pagamentos_para_encerramento.side_effect = consultar
        self.assertFalse(self.consulta_exclusao(AGORA + timedelta(seconds=15))["exclusao_autorizada"])

    def test_exclusao_e_checkout_compartilham_trava_por_slug(self):
        with self.banco.travar_checkout(SLUG):
            with self.assertRaisesRegex(Conflito, "em andamento"):
                self.consulta_exclusao()
        self.assertTrue(self.consulta_exclusao()["exclusao_autorizada"])

    def test_producao_em_simulacao_nao_autoriza_exclusao_nem_cancela(self):
        config = replace(self.config, ambiente="producao")
        resultado = verificar_exclusao(config, self.banco, self.api, SLUG)
        self.assertFalse(resultado["exclusao_autorizada"])
        self.assertIsNone(self.banco.encerramento(SLUG))
        self.api.cancelar_assinatura.assert_not_called()

    def test_assinatura_incerta_aguarda_confirmacao_antes_de_cancelar(self):
        self.api.requisitar.side_effect = FalhaAsaas("Timeout")
        with self.assertRaises(FalhaAsaas):
            self.criar(teste=True)
        referencia = self.pedido().referencia
        self.api.listar.side_effect = [[], [{"id": ASSINATURA, "externalReference": referencia,
                                            "customer": CLIENTE}]]
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_not_called()
        self.api.pagamentos_para_encerramento.return_value = []
        self.assertFalse(self.consulta_exclusao()["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_called_once_with(ASSINATURA, referencia)

    def test_404_do_cancelamento_depende_da_confirmacao_de_remocao(self):
        api = Asaas(self.config)
        referencia = self.pedido().referencia
        with patch.object(api, "requisitar", side_effect=FalhaAsaas("Não encontrado", 404)) as req:
            with patch.object(api, "listar", side_effect=[[], [{"id": ASSINATURA,
                                                                 "externalReference": referencia}]]):
                with self.assertRaises(FalhaAsaas):
                    api.cancelar_assinatura(ASSINATURA, referencia)
                api.cancelar_assinatura(ASSINATURA, referencia)
            req.assert_called_with("/subscriptions/sub_ficticia", metodo="DELETE", timeout=8)

    def test_cancelamento_com_resposta_vazia_concilia_assinaturas_removidas(self):
        api = Asaas(self.config)
        referencia = self.pedido().referencia
        with patch.object(api, "requisitar", return_value={}):
            with patch.object(api, "listar", return_value=[{"id": ASSINATURA,
                                                            "externalReference": referencia}]) as listar:
                api.cancelar_assinatura(ASSINATURA, referencia)
            listar.assert_called_once_with("/subscriptions", externalReference=referencia, deletedOnly="true")

    def test_http_autentica_rotas_e_retorna_checkout_e_conversao(self):
        servidor = self.enterContext(criar_servidor(self.config, self.banco, self.api))
        thread = threading.Thread(target=servidor.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(servidor.shutdown)

        def post(rota, dados, headers=None):
            http = HTTPConnection(*servidor.server_address, timeout=3)
            try:
                http.request("POST", rota, json.dumps(dados),
                             {"Content-Type": "application/json", **(headers or {})})
                resposta = http.getresponse()
                return resposta.status, json.load(resposta)
            finally:
                http.close()

        hook = {"asaas-access-token": self.config.token_webhook}
        interno = {"X-MarkCloud-Token": self.config.token_checkout}
        self.assertEqual(post(WEBHOOK, evento())[0], 403)
        self.assertEqual(post(WEBHOOK, evento(), interno)[0], 403)
        self.assertEqual(post(CHECKOUT, {"slug": SLUG}, hook)[0], 403)
        dados = {"slug": SLUG, "cliente_asaas": CLIENTE, "teste": True}
        self.assertEqual(post(CHECKOUT, dados, interno)[1]["url_pagamento"], URL)
        self.assertEqual(post(STATUS, {"slug": SLUG}, interno), (200, {"teste_convertido": False}))
        self.assertEqual(post(WEBHOOK, {"event": "PAYMENT_CONFIRMED"}, hook)[0], 400)
        self.assertEqual(post(WEBHOOK, evento("PAYMENT_CONFIRMED"), hook)[0], 200)
        self.revisar([fatura(status="CONFIRMED")])
        self.assertEqual(post(STATUS, {"slug": SLUG}, interno), (200, {"teste_convertido": True}))
        final = {"slug": SLUG, "verificar_exclusao": True}
        self.assertEqual(post(STATUS, final, hook)[0], 403)
        self.assertEqual(post(STATUS, final, interno), (200, {"teste_convertido": True, "exclusao_autorizada": False}))
        self.assertEqual(post(STATUS, final | {"verificar_exclusao": "true"}, interno)[0], 400)
        self.assertEqual(post(STATUS, final | {"slug": "outro-teste"}, interno),
                         (200, {"teste_convertido": False, "exclusao_autorizada": True}))


if __name__ == "__main__":
    unittest.main()
