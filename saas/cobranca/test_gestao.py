import json
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import date, datetime
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch

from asaas import Asaas, FalhaAsaas, criar_assinatura
from cobranca import AQUI, BRASILIA, Banco, Config, Conflito, Pedido
from gestao import CANCELAR_GESTAO, PLANO_GESTAO, STATUS_GESTAO, Gestao
from servico import Conciliador, criar_servidor

SLUG = "empresa-ficticia"
CLIENTE = "cus_ficticio"
ASSINATURA = "sub_ficticia"
REFERENCIA = "markcloud-markcrm-empresa-ficticia"
HOJE = date(2026, 12, 10)
NOVO_PLANO = {"plano": "essencial", "numeros": 3, "armazenamento_extra": 2}


def pagamento(status, codigo, meio="PIX", **dados):
    return {"id": f"pay_{codigo}", "subscription": ASSINATURA, "customer": CLIENTE,
            "billingType": meio, "status": status, "dueDate": "2026-12-15", "value": 97, **dados}


class CasoGestao(unittest.TestCase):
    def setUp(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = Config("producao", False, pasta / "teste.db", AQUI.parent / "planos.json",
                             pasta / "registro.tsv", ("markctl-ficticio",), "webhook-ficticio",
                             "checkout-ficticio", "chave-ficticia", 5, "127.0.0.1", 0, "gestao-ficticia")
        self.banco = Banco(self.config.banco)
        self.pedido = Pedido.montar(self.config, {"slug": SLUG, "meio": "PIX"})
        self.banco.reservar(self.pedido)
        self.banco.trocar_id(SLUG, "cliente", None, CLIENTE)
        self.banco.trocar_id(SLUG, "assinatura", None, ASSINATURA)
        self.api = Mock(spec=Asaas)
        self.paga = pagamento("RECEIVED", "paga")
        self.aberta = pagamento("PENDING", "aberta")
        self.api.pagamentos_para_encerramento.return_value = [self.paga, self.aberta]
        self.remota = {"id": ASSINATURA, "customer": CLIENTE, "status": "ACTIVE", "cycle": "MONTHLY",
                       "externalReference": REFERENCIA, "description": self.pedido.descricao,
                       "nextDueDate": "2027-01-15", "value": 97}
        self.api.requisitar.return_value = self.remota
        self.gestao = Gestao(self.config, self.banco, self.api)

    def test_status_mostra_vencimentos_emitidos_e_proxima_geracao(self):
        self.api.pagamentos_para_encerramento.return_value += [
            pagamento("OVERDUE", "vencida"), self.aberta | {"id": "pay_removida", "deleted": True},
        ]
        with patch("gestao.hoje", return_value=HOJE):
            resultado = self.gestao.status(SLUG)
        self.assertEqual(resultado["estado"], "inadimplente")
        self.assertTrue(resultado["pagamento_confirmado"])
        self.assertEqual(resultado["proximo_vencimento"], "2027-01-15")
        self.assertEqual(resultado["vencimentos"], [{"data": "2026-12-15", "valor": "97.00"}])
        self.assertEqual(resultado["assinatura"]["valor_mensal"], "97.00")
        self.assertNotIn(CLIENTE, str(resultado))
        self.assertEqual(self.gestao.status("sem-assinatura")["estado"], "sem_assinatura")

    def test_status_recusa_vinculo_ou_preco_divergentes(self):
        self.api.requisitar.return_value = self.remota | {"customer": "cus_outro"}
        with self.assertRaises(FalhaAsaas):
            self.gestao.status(SLUG)
        self.api.requisitar.return_value = self.remota
        self.api.pagamentos_para_encerramento.return_value = [self.aberta | {"value": "NaN"}]
        with self.assertRaises(FalhaAsaas), patch("gestao.hoje", return_value=HOJE):
            self.gestao.status(SLUG)

    def test_assinatura_expirada_mostra_faturas_emitidas_sem_prever_outras(self):
        self.api.requisitar.return_value = self.remota | {"status": "EXPIRED"}
        with patch("gestao.hoje", return_value=HOJE):
            resultado = self.gestao.status(SLUG)
        self.assertEqual(resultado["estado"], "expirada")
        self.assertIsNone(resultado["proximo_vencimento"])
        self.assertEqual(resultado["vencimentos"], [{"data": "2026-12-15", "valor": "97.00"}])

    def test_altera_valor_uma_vez_e_preserva_faturas_emitidas(self):
        atualizada = self.remota | {"value": 250.80}
        self.api.requisitar.side_effect = [self.remota, atualizada, atualizada]
        resultado = self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        self.assertEqual(resultado["assinatura"], NOVO_PLANO | {"valor_mensal": "250.80"})
        self.assertEqual(self.banco.obter(SLUG)["valor"], "250.80")
        self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        chamadas = [c for c in self.api.requisitar.call_args_list if c.kwargs.get("metodo") == "PUT"]
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(chamadas[0].args, (f"/subscriptions/{ASSINATURA}", {
            "value": 250.80, "description": self.pedido.descricao, "updatePendingPayments": False,
        }))
        self.assertIsNone(self.banco.alteracao_plano(SLUG))

    def test_timeout_de_plano_so_aceita_repetir_o_mesmo_pedido(self):
        self.api.requisitar.side_effect = [self.remota, FalhaAsaas("Timeout"), self.remota | {"value": 250.80}]
        with self.assertRaises(FalhaAsaas):
            self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        self.assertEqual(self.banco.obter(SLUG)["valor"], "97.00")
        with self.assertRaises(Conflito):
            self.gestao.alterar_plano(SLUG, NOVO_PLANO | {"numeros": 2})
        self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        self.assertEqual(self.banco.obter(SLUG)["valor"], "250.80")
        self.assertEqual(self.api.requisitar.call_count, 3)

    def test_alterar_e_cancelar_exigem_primeiro_pagamento(self):
        self.api.pagamentos_para_encerramento.return_value = [self.aberta]
        with self.assertRaises(Conflito):
            self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        with self.assertRaises(Conflito):
            self.gestao.cancelar(SLUG, SLUG)
        self.api.cancelar_assinatura.assert_not_called()
        self.assertIsNone(self.banco.cancelamento(SLUG))

    def test_cancelamento_espera_baixa_e_bloqueia_reativacao_checkout_e_plano(self):
        inicio = datetime(2026, 12, 10, 12, tzinfo=BRASILIA).timestamp()
        with patch("gestao.time.time", return_value=inicio):
            resposta = self.gestao.cancelar(SLUG, SLUG)
        self.assertEqual(resposta["estado"], "cancelamento_pendente")
        self.assertFalse(resposta["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_called_once_with(ASSINATURA, REFERENCIA)
        with self.assertRaises(Conflito):
            criar_assinatura(self.config, self.banco, self.api, self.pedido, CLIENTE)
        with self.assertRaises(Conflito):
            self.gestao.alterar_plano(SLUG, NOVO_PLANO)
        worker = Conciliador(self.config, self.banco, self.api)
        worker.acionar = Mock()
        worker.reconciliar(self.banco.obter(SLUG), datetime.now(BRASILIA))
        worker.acionar.assert_not_called()
        with patch("gestao.time.time", return_value=inicio + 15):
            self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        self.api.cancelar_cobranca.assert_called_once_with("pay_aberta")
        self.api.pagamentos_para_encerramento.return_value = [self.paga]
        with patch("gestao.time.time", return_value=inicio + 29):
            self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        with patch("gestao.time.time", return_value=inicio + 30):
            self.assertTrue(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        self.assertTrue(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        self.assertEqual(self.gestao.status(SLUG)["estado"], "cancelada")
        self.api.cancelar_assinatura.assert_called_once()

    def test_pagamento_em_analise_bloqueia_cancelamento_e_exclusao(self):
        for em_analise in [pagamento("CONFIRMED", "pix_em_analise"),
                           pagamento("AWAITING_RISK_ANALYSIS", "cartao_em_analise", "CREDIT_CARD"),
                           self.aberta | {"clientPaymentDate": "2026-12-10"}]:
            self.api.pagamentos_para_encerramento.return_value = [self.paga, em_analise]
            self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        self.api.cancelar_assinatura.assert_not_called()

    def test_cancelamento_inconclusivo_pode_ser_repetido_sem_autorizar_exclusao(self):
        self.api.cancelar_assinatura.side_effect = [FalhaAsaas("Timeout"), None]
        with self.assertRaises(FalhaAsaas):
            self.gestao.cancelar(SLUG, SLUG)
        self.assertEqual(self.gestao.status(SLUG)["estado"], "cancelamento_pendente")
        self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])

    def test_cancelamento_com_boleto_aguarda_dois_dias_bancarios_completos(self):
        self.api.pagamentos_para_encerramento.return_value = [self.paga, self.aberta | {"billingType": "BOLETO"}]
        inicio = datetime(2026, 12, 10, 12, tzinfo=BRASILIA).timestamp()
        limite = datetime(2026, 12, 15, tzinfo=BRASILIA).timestamp()
        with patch("gestao.time.time", return_value=inicio):
            resposta = self.gestao.cancelar(SLUG, SLUG)
        self.assertEqual(resposta["repetir_a_partir_de"], limite)
        self.api.pagamentos_para_encerramento.return_value = [self.paga]
        with patch("gestao.time.time", return_value=limite - 1):
            self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        with patch("gestao.time.time", return_value=limite):
            self.assertTrue(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])

    def test_webhook_recebido_durante_conferencia_exige_nova_consulta(self):
        self.gestao.cancelar(SLUG, SLUG)
        self.banco.confirmar_baixa(SLUG, 0)

        def sinalizar(assinatura):
            self.banco.sinalizar("evt_pagamento", assinatura, CLIENTE, confirmado=True)
            return [self.paga]

        self.api.pagamentos_para_encerramento.side_effect = sinalizar
        self.assertFalse(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])
        self.assertTrue(self.gestao.cancelar(SLUG, SLUG)["exclusao_autorizada"])

    def test_rotas_simuladas_exigem_token_proprio_e_nao_acessam_asaas(self):
        self.banco.registrar_confirmacao(self.banco.obter(SLUG), 0)
        config = replace(self.config, simulacao=True)
        servidor = self.enterContext(criar_servidor(config, self.banco, self.api))
        thread = threading.Thread(target=servidor.serve_forever)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(servidor.shutdown)

        def enviar(rota, token, **dados):
            http = HTTPConnection(*servidor.server_address, timeout=2)
            try:
                http.request("POST", rota, json.dumps({"slug": SLUG, **dados}),
                             {"Content-Type": "application/json", "X-MarkCloud-Token": token})
                resposta = http.getresponse()
                return resposta.status, json.load(resposta)
            finally:
                http.close()

        for rota in (STATUS_GESTAO, PLANO_GESTAO, CANCELAR_GESTAO):
            status, _ = enviar(rota, config.token_checkout)
            self.assertEqual(status, 403)
        status, dados = enviar(STATUS_GESTAO, config.token_gestao)
        self.assertEqual((status, dados["estado"], dados["vencimentos"]), (200, "ativa", []))
        self.assertEqual(enviar(PLANO_GESTAO, config.token_gestao)[0], 400)
        self.assertEqual(enviar(CANCELAR_GESTAO, config.token_gestao, confirmar="outro-slug")[0], 400)
        self.assertEqual(enviar(PLANO_GESTAO, config.token_gestao, **NOVO_PLANO)[1]["assinatura"]["valor_mensal"],
                         "250.80")
        status, dados = enviar(CANCELAR_GESTAO, config.token_gestao, confirmar=SLUG)
        self.assertEqual((status, dados["estado"], dados["exclusao_autorizada"]), (200, "cancelada", False))
        self.assertEqual(self.api.mock_calls, [])
