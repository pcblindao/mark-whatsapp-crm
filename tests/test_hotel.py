import base64
import io
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))

import hotel  # noqa: E402

TZ = timezone(timedelta(hours=-3))
T0 = datetime(2026, 12, 1, 12, 0, tzinfo=TZ).timestamp()


def pedido(**extra):
    base = {"nome": "Cliente Exemplo", "telefone": "5511999990000", "entrada": "2026-12-20",
            "saida": "2026-12-22", "adultos": 2}
    base.update(extra)
    return base


class HotelTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.relogio = [T0]
        relogio = patch("hotel_agente.datetime", wraps=datetime)
        self.addCleanup(relogio.stop)
        relogio.start().now.side_effect = lambda zona=None: datetime.fromtimestamp(self.relogio[0], zona or TZ)
        self.h = hotel.Hotel(self.raiz, TZ, agora=lambda: self.relogio[0])
        self.h.config_salvar({"ativo": True, "pix_chave": "chave-ficticia@exemplo.test",
                              "pix_nome": "Pousada Exemplo", "pix_cidade": "Sao Paulo",
                              "crianca_gratis_ate": 5, "sinal_pct": 30}, "Teste")
        self.std = self.h.tipo_salvar({"nome": "Standard", "capacidade": 4, "ocupacao_base": 2,
                                       "diaria_cent": 20000, "adulto_extra_cent": 5000,
                                       "crianca_cent": 3000, "pet_cent": 2000, "aceita_pet": True}, "Teste")
        self.suite = self.h.tipo_salvar({"nome": "Suíte", "capacidade": 2, "ocupacao_base": 2,
                                         "diaria_cent": 35000, "aceita_pet": False}, "Teste")
        self.q101 = self.h.quarto_salvar({"nome": "101", "tipo_id": self.std["id"]}, "Teste")["id"]
        self.q102 = self.h.quarto_salvar({"nome": "102", "tipo_id": self.std["id"]}, "Teste")["id"]
        self.q201 = self.h.quarto_salvar({"nome": "201", "tipo_id": self.suite["id"]}, "Teste")["id"]

    def test_recotar_depois_de_conflito_e_repetir_sem_duplicar(self):
        tipo = self.suite["id"]
        dados = pedido(tipo_id=tipo)

        def livres():
            opcoes = self.h.cotar(dados["entrada"], dados["saida"], 2)["opcoes"]
            return next((o["livres"] for o in opcoes if o["tipo_id"] == tipo), 0)

        self.assertEqual(livres(), 1)
        outra = self.h.pre_reservar(dados, "Outra equipe", "recepcao", "primeira")
        with self.assertRaises(hotel.Problema) as erro:
            self.h.pre_reservar(dados, "Teste", "recepcao", "segunda")
        self.assertEqual(erro.exception.status, 409)
        self.assertEqual(livres(), 0)
        self.h.mudar_status(outra["id"], "cancelada", "Outra equipe")
        self.assertEqual(livres(), 1)
        nova = self.h.pre_reservar(dados, "Teste", "recepcao", "nova")
        repetida = self.h.pre_reservar(dados, "Teste", "recepcao", "nova")
        self.assertEqual(nova["id"], repetida["id"])
        self.assertEqual(livres(), 0)

    def tarifa(self, **extra):
        base = {"nome": "Tarifa", "inicio": "2026-12-01", "fim": "2026-12-31", "diaria_cent": 30000,
                "dias": [], "min_noites": 1, "prioridade": 0, "ativo": True}
        base.update(extra)
        return self.h.tarifa_salvar(base, "Teste")

    # ----- preço -----

    def test_tarifa_do_tipo_com_prioridade_vence_a_geral_no_feriado(self):
        self.tarifa(nome="Geral", diaria_cent=30000)
        self.tarifa(nome="Feriado Standard", inicio="2026-12-25", fim="2026-12-25",
                    tipo_id=self.std["id"], diaria_cent=40000, prioridade=5)
        op = {o["tipo_id"]: o for o in self.h.cotar("2026-12-24", "2026-12-26", 2)["opcoes"]}
        noites = op[self.std["id"]]["noites_detalhe"]
        self.assertEqual([n["cent"] for n in noites], [30000, 40000])
        self.assertEqual(noites[1]["tarifa"], "Feriado Standard")
        self.assertEqual(op[self.suite["id"]]["noites_detalhe"][1]["cent"], 30000)

    def test_tarifa_por_dia_da_semana_e_sem_tarifa_usa_tabela(self):
        # 2026-12-19 é sábado (weekday 5); a tarifa só vale nos dias listados.
        self.tarifa(nome="Fim de semana", diaria_cent=25000, dias=[5, 6], fim="2026-12-31")
        cotacao = self.h.cotar("2026-12-18", "2026-12-21", 2)
        suite = {o["tipo_id"]: o for o in cotacao["opcoes"]}[self.suite["id"]]
        nomes = [n["tarifa"] for n in suite["noites_detalhe"]]
        # 18 sex (tabela), 19 sáb e 20 dom (fim de semana); a noite de 21 não entra
        self.assertEqual(nomes, ["Tabela do tipo", "Fim de semana", "Fim de semana"])

    def test_criancas_gratis_e_pagas_contam_na_capacidade(self):
        op = {o["tipo_id"]: o for o in self.h.cotar("2026-12-20", "2026-12-21", 2, [5, 6])["opcoes"]}
        self.assertEqual(op[self.std["id"]]["noites_detalhe"][0]["cent"], 20000 + 3000)
        motivos = self.h.cotar("2026-12-20", "2026-12-21", 2, [1, 2, 3])["motivos"]
        self.assertIn("capacidade", motivos[0]["motivo"] if motivos else "")

    def test_adulto_extra_e_pet(self):
        op = {o["tipo_id"]: o for o in self.h.cotar("2026-12-20", "2026-12-21", 3, [], 2)["opcoes"]}
        self.assertEqual(op[self.std["id"]]["noites_detalhe"][0]["cent"], 20000 + 5000 + 2 * 2000)
        motivo = [m for m in self.h.cotar("2026-12-20", "2026-12-21", 2, [], 1)["motivos"]
                  if m["tipo_id"] == self.suite["id"]][0]["motivo"]
        self.assertIn("não aceita pet", motivo)

    def test_minimo_de_noites_exclui_com_motivo(self):
        self.tarifa(nome="Mínimo 3", inicio="2026-12-28", fim="2026-12-31", min_noites=3)
        cotacao = self.h.cotar("2026-12-28", "2026-12-30", 2)
        self.assertEqual(cotacao["opcoes"], [])
        self.assertTrue(all("no mínimo 3 noites" in m["motivo"] for m in cotacao["motivos"]))
        self.assertEqual(len(self.h.cotar("2026-12-28", "2026-12-31", 2)["opcoes"]), 2)

    # ----- disponibilidade -----

    def test_troca_no_mesmo_dia_e_sobreposicao_bloqueada(self):
        self.h.pre_reservar(pedido(quarto_id=self.q101, entrada="2026-12-20", saida="2026-12-22"), "Ana", "recepcao", "a")
        seguinte = self.h.pre_reservar(pedido(quarto_id=self.q101, entrada="2026-12-22", saida="2026-12-24"), "Ana", "recepcao", "b")
        self.assertEqual(seguinte["quarto_id"], self.q101)
        with self.assertRaises(hotel.Problema) as cm:
            self.h.pre_reservar(pedido(quarto_id=self.q101, entrada="2026-12-21", saida="2026-12-23"), "Ana", "recepcao", "c")
        self.assertEqual(cm.exception.status, 409)

    def test_corrida_pelo_ultimo_quarto_so_uma_pre_reserva(self):
        barreira = threading.Barrier(2)
        resultados = []

        def tentar(chave):
            barreira.wait()
            try:
                self.h.pre_reservar(pedido(tipo_id=self.suite["id"]), "Ana", "recepcao", chave)
                resultados.append("ok")
            except hotel.Problema as exc:
                resultados.append(exc.status)

        threads = [threading.Thread(target=tentar, args=(c,)) for c in ("t1", "t2")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(map(str, resultados)), ["409", "ok"])

    def test_pre_reserva_expirada_libera_quarto_sem_rotina(self):
        r = self.h.pre_reservar(pedido(tipo_id=self.suite["id"]), "Ana", "recepcao", "x")
        with self.assertRaises(hotel.Problema):
            self.h.pre_reservar(pedido(tipo_id=self.suite["id"]), "Ana", "recepcao", "y")
        self.relogio[0] = T0 + self.h.config()["prazo_min"] * 60 + 1
        nova = self.h.pre_reservar(pedido(tipo_id=self.suite["id"]), "Ana", "recepcao", "y")
        self.assertEqual(nova["quarto_id"], self.q201)
        antiga = self.h.executar("GET", "reserva", {"id": str(r["id"])}, "Ana", 1)["reserva"]
        self.assertEqual(antiga["status"], "expirada")

    def test_chave_repetida_nao_duplica(self):
        a = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "ia", "mesma")
        b = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "ia", "mesma")
        self.assertEqual(a["id"], b["id"])
        c = sqlite3.connect(self.raiz / "hotel.db")
        try:
            self.assertEqual(c.execute("select count(*) from reservas").fetchone()[0], 1)
        finally:
            c.close()

    def test_bloqueio_nao_pode_cair_sobre_reserva(self):
        self.h.pre_reservar(pedido(quarto_id=self.q201), "Ana", "recepcao", "r")
        with self.assertRaises(hotel.Problema):
            self.h.bloquear({"quarto_id": self.q201, "inicio": "2026-12-21", "fim": "2026-12-23"}, "Ana")
        bloqueio = self.h.bloquear({"quarto_id": self.q101, "inicio": "2026-12-20", "fim": "2026-12-22"}, "Ana")
        self.assertEqual(self.h.cotar("2026-12-20", "2026-12-21", 2)["opcoes"][0]["livres"], 1)
        self.h.desbloquear(bloqueio["id"], "Ana")

    # ----- manutenção -----

    def test_manutencao_some_da_cotacao_e_da_selecao_direta(self):
        self.h.limpeza(self.q101, "manutencao", "Teste")
        op = self.h.cotar("2026-12-20", "2026-12-22", 2)["opcoes"]
        std = {o["tipo_id"]: o for o in op}[self.std["id"]]
        self.assertEqual(std["livres"], 1)
        self.assertEqual(std["quarto_id"], self.q102)
        with self.assertRaises(hotel.Problema) as cm:
            self.h.pre_reservar(pedido(quarto_id=self.q101), "Ana", "recepcao", "man1")
        self.assertEqual(cm.exception.status, 409)

    def test_cotacao_antiga_nao_vale_depois_que_quarto_vai_para_manutencao(self):
        cotado = self.h.cotar("2026-12-20", "2026-12-22", 2)
        std = {o["tipo_id"]: o for o in cotado["opcoes"]}[self.std["id"]]
        self.assertEqual(std["quarto_id"], self.q101)
        self.h.limpeza(self.q101, "manutencao", "Teste")
        # gravação pela cotação antiga (quarto 101) é recusada
        with self.assertRaises(hotel.Problema) as cm:
            self.h.pre_reservar(pedido(quarto_id=self.q101), "Ana", "recepcao", "man2")
        self.assertEqual(cm.exception.status, 409)
        # gravação pelo tipo cai no quarto que continua livre
        nova = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "man3")
        self.assertEqual(nova["quarto_id"], self.q102)

    def test_manutencao_total_do_tipo_mostra_motivo_na_cotacao(self):
        self.h.limpeza(self.q101, "manutencao", "Teste")
        self.h.limpeza(self.q102, "manutencao", "Teste")
        cotacao = self.h.cotar("2026-12-20", "2026-12-22", 2)
        self.assertNotIn(self.std["id"], [o["tipo_id"] for o in cotacao["opcoes"]])
        motivo = [m for m in cotacao["motivos"] if m["tipo_id"] == self.std["id"]][0]["motivo"]
        self.assertEqual(motivo, "Sem quarto livre nestas datas.")
        with self.assertRaises(hotel.Problema):
            self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "man4")

    def test_reserva_existente_e_preservada_ao_entrar_em_manutencao(self):
        r = self.h.pre_reservar(pedido(quarto_id=self.q101), "Ana", "recepcao", "man5")
        self.h.mudar_status(r["id"], "confirmada", "Ana")
        self.h.limpeza(self.q101, "manutencao", "Teste")
        atual = self.h.executar("GET", "reserva", {"id": str(r["id"])}, "Ana", 1)["reserva"]
        self.assertEqual((atual["status"], atual["quarto_id"], atual["entrada"], atual["saida"]),
                         ("confirmada", self.q101, "2026-12-20", "2026-12-22"))
        # a estadia existente continua ocupando o quarto nas datas dela
        outra = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "man6")
        self.assertEqual(outra["quarto_id"], self.q102)
        # mudar o quarto ou as datas dela para um quarto/data em manutenção é recusado
        with self.assertRaises(hotel.Problema) as cm:
            self.h.reserva_editar(r["id"], {"entrada": "2026-12-21", "saida": "2026-12-23"}, "Ana")
        self.assertEqual(cm.exception.status, 409)
        depois = self.h.executar("GET", "reserva", {"id": str(r["id"])}, "Ana", 1)["reserva"]
        self.assertEqual((depois["entrada"], depois["saida"], depois["status"]), ("2026-12-20", "2026-12-22", "confirmada"))

    def test_liberacao_ao_sair_de_manutencao(self):
        self.h.limpeza(self.q101, "manutencao", "Teste")
        self.assertEqual(self.h.cotar("2026-12-20", "2026-12-22", 2)["opcoes"][0]["livres"], 1)
        self.h.limpeza(self.q101, "limpo", "Teste")
        self.assertEqual(self.h.cotar("2026-12-20", "2026-12-22", 2)["opcoes"][0]["livres"], 2)
        r = self.h.pre_reservar(pedido(quarto_id=self.q101), "Ana", "recepcao", "man7")
        self.assertEqual(r["quarto_id"], self.q101)

    # ----- status, pagamentos e Pix -----

    def test_fluxo_de_status_e_limpeza_ao_finalizar(self):
        r = self.h.pre_reservar(pedido(quarto_id=self.q101), "Ana", "recepcao", "s")
        for status in ("confirmada", "hospedado", "finalizada"):
            r = self.h.mudar_status(r["id"], status, "Ana")
        self.assertEqual(r["status"], "finalizada")
        with self.assertRaises(hotel.Problema):
            self.h.mudar_status(r["id"], "confirmada", "Ana")
        with self.h.db() as c:
            self.assertEqual(c.execute("select limpeza from quartos where id = ?", (self.q101,)).fetchone()[0], "sujo")

    def test_pagamento_idempotente_estorno_e_limite(self):
        r = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "p")
        total = r["total_cent"]
        self.assertEqual(total, 40000)
        self.h.registrar_pagamento(r["id"], 12000, "pix", "Ana", "pg1")
        again = self.h.registrar_pagamento(r["id"], 12000, "pix", "Ana", "pg1")
        self.assertEqual(again["pago_cent"], 12000)
        with self.assertRaises(hotel.Problema):
            self.h.registrar_pagamento(r["id"], total, "dinheiro", "Ana", "pg2")
        with self.h.db() as c:
            pag = c.execute("select id from pagamentos where chave = 'pg1'").fetchone()[0]
        estornada = self.h.pagamento_estornar(pag, "Ana", "erro de digitação")
        self.assertEqual(estornada["pago_cent"], 0)
        with self.assertRaises(hotel.Problema):
            self.h.pagamento_estornar(pag, "Ana")

    def test_pix_com_crc_valido_e_vetor_ccitt(self):
        self.assertEqual(hex(hotel._crc16("123456789")), "0x29b1")
        r = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "pix")
        pix = self.h.pix(r["id"])
        self.assertEqual(pix["valor_cent"], 12000)
        copia = pix["copia_cola"]
        self.assertTrue(copia.startswith("000201"))
        self.assertIn("5406120.00", copia)
        self.assertEqual(copia[-4:], f"{hotel._crc16(copia[:-4]):04X}")

    # ----- permissões, documentos e módulo desligado -----

    def test_nivel_um_nao_escreve(self):
        for acao, dados in (("pre_reservar", pedido(tipo_id=self.std["id"])),
                            ("config", {"nome": "X"}), ("tipo_salvar", {"nome": "Y"})):
            with self.subTest(acao=acao), self.assertRaises(hotel.Problema) as cm:
                self.h.executar("POST", acao, dados, "Ana", 1)
            self.assertEqual(cm.exception.status, 403)

    def test_documento_mascarado_e_cifrado_no_banco(self):
        r = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "doc")
        hospede = self.h.hospede_salvar(r["id"], {"nome": "Hóspede Exemplo", "documento_tipo": "rg",
                                                  "documento": "123456789"}, "Ana")
        self.assertEqual(hospede["documento_mascarado"], "*******89")
        self.assertNotIn(b"123456789", (self.raiz / "hotel.db").read_bytes())
        self.assertEqual(self.h.hospede_documento(hospede["id"], "Ana")["documento"], "123456789")
        ficha = self.h.executar("GET", "reserva", {"id": str(r["id"])}, "Ana", 1)["reserva"]
        self.assertNotIn("123456789", str(ficha["hospedes"]))

    def test_modulo_desligado_nao_muda_nada(self):
        vazio = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(vazio, ignore_errors=True))
        (vazio / "modulos.json").write_text('{"versao": 1, "modulos": {"hotel": false}}', encoding="utf-8")
        h = hotel.Hotel(vazio, TZ, agora=lambda: T0)
        self.assertFalse(h.ativo())
        self.assertEqual(h.executar("GET", "estado", {}, "Ana", 1)["resumo"], {})
        with self.assertRaises(hotel.Problema) as cm:
            h.executar("POST", "pre_reservar", pedido(tipo_id=self.std["id"]), "Ana", 2)
        self.assertEqual(cm.exception.status, 409)
        self.assertFalse((vazio / "hotel.db").exists())

    def test_listener_com_falha_nao_desfaz_reserva(self):
        eventos = []
        self.h.ao_mudar(lambda evento, reserva: 1 / 0)
        self.h.ao_mudar(lambda evento, reserva: eventos.append(evento))
        r = self.h.pre_reservar(pedido(tipo_id=self.std["id"]), "Ana", "recepcao", "lst")
        self.assertEqual(eventos, ["pre_reserva_criada"])
        self.assertEqual(self.h.executar("GET", "reserva", {"id": str(r["id"])}, "Ana", 1)["reserva"]["status"],
                         "pre_reserva")

    def test_fotos_validas_e_rejeita_arquivo_que_nao_e_imagem(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (200, 40, 40)).save(buf, "PNG")
        foto = self.h.foto_salvar({"tipo_id": self.std["id"], "legenda": "Vista", "arquivo":
                                   "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}, "Ana")
        self.assertTrue(Path(self.h.fotos(self.std["id"])[0]["caminho"]).is_file())
        caminho, mime = self.h.foto_arquivo(foto["id"])
        self.assertEqual(mime, "image/png")
        with self.assertRaises(hotel.Problema):
            self.h.foto_salvar({"tipo_id": self.std["id"], "arquivo": base64.b64encode(b"texto").decode()}, "Ana")

    def test_saida_nao_libera_manutencao(self):
        r = self.h.pre_reservar(pedido(quarto_id=self.q101), "Teste", "recepcao", "saida")
        for status in ("confirmada", "hospedado"):
            self.h.mudar_status(r["id"], status, "Teste")
        self.h.limpeza(self.q101, "manutencao", "Teste")
        self.h.mudar_status(r["id"], "finalizada", "Teste")
        with self.h.db() as db:
            estado = db.execute("select limpeza from quartos where id = ?", (self.q101,)).fetchone()[0]
            self.assertEqual(estado, "manutencao")

    def test_ia_recusa_cotacao_antiga_em_manutencao(self):
        import hotel_agente
        self.h.config_salvar({"ia_pre_reserva": True}, "Teste")
        conversa = dict(jid="teste@s.whatsapp.net", telefone=pedido()["telefone"],
                        nome_hospede="Cliente Exemplo", enviar=None, modo="automatico")
        oferta = hotel_agente.acao(self.h, pedido(acao="consultar_quartos"),
                                   mid="consulta", texto="Duas noites", **conversa)
        oferta["cotacao_apresentada"] = True
        for quarto in (self.q101, self.q102):
            self.h.limpeza(quarto, "manutencao", "Teste")
        with self.assertRaises(hotel.Problema) as erro:
            hotel_agente.acao(self.h, dict(acao="pre_reservar", tipo_id=self.std["id"]),
                              mid="aceite", texto="Sim, aceito", quote=oferta, **conversa)
        self.assertEqual(erro.exception.status, 409)
        with self.h.db() as db:
            self.assertEqual(db.execute("select count(*) from reservas").fetchone()[0], 0)

    def test_acao_com_banco_e_pix(self):
        import hotel_agente
        self.h.config_salvar({"ia_pre_reserva": True}, "Teste")
        conversa = dict(jid="5511999990000@s.whatsapp.net", telefone=pedido()["telefone"],
                        nome_hospede="Cliente Exemplo", enviar=None, modo="automatico")
        oferta = hotel_agente.acao(self.h, pedido(acao="consultar_quartos"),
                                   mid="consulta", texto="Duas noites", **conversa)
        oferta["cotacao_apresentada"] = True
        acao = dict(acao="pre_reservar", tipo_id=self.std["id"])
        for _ in range(2):
            resposta = hotel_agente.acao(self.h, acao, mid="aceite", texto="Sim, aceito",
                                         quote=oferta, **conversa)
            self.assertEqual(resposta["sinal_cent"], 12000)
            self.assertTrue(resposta["pix_copia_cola"])
        with self.h.db() as db:
            self.assertEqual(db.execute("select count(*) from reservas").fetchone()[0], 1)

    def test_rota_com_portaria_e_nivel(self):
        class Req:
            def __init__(self, path, metodo="GET", corpo=b""):
                self.path, self.command = path, metodo
                self.headers = {"Content-Length": str(len(corpo))}
                self.rfile = io.BytesIO(corpo)
                self.saidas = []

            def portaria(self, post):
                return True

            def json(self, obj, code=200, extra=None):
                self.saidas.append((code, obj))

            def enviar(self, code, corpo, tipo="", extra=None, gz=None):
                self.saidas.append((code, corpo))

        class Acessos:
            def resumo_eu(self, quem):
                return {"success": True, "tipo": "dono", "nome": "Ana", "niveis": {"hotel": 1}}

        class Handler:
            def do_GET(self):
                return "anterior"

            def do_POST(self):
                return "anterior"

        g = {"AQUI": str(self.raiz), "CAD_TZ": TZ, "_acessos_mod": Acessos(),
             "usuarios_do_painel": lambda: ["Ana"], "csp_com_scripts": lambda html: "csp"}
        hotel.instalar(Handler, g)
        req = Req("/api/hotel?acao=estado")
        Handler.do_GET(req)
        self.assertEqual(req.saidas[0][1]["permissoes"], {"ver": True, "editar": False, "gerir": False})
        corpo = b'{"acao": "tipo_salvar", "nome": "Nova"}'
        req = Req("/api/hotel", "POST", corpo)
        Handler.do_POST(req)
        self.assertEqual(req.saidas[0][0], 403)
        if "canal_link" in g["_hotel"].acoes_post:
            with patch.object(Acessos, "resumo_eu", return_value={"success": True, "nome": "Teste", "niveis": {"hotel": 3}}), patch.object(g["_hotel"], "ativo", return_value=True):
                req = Req("/api/hotel", "POST", b'{"acao":"canal_link","id":98765}')
                Handler.do_POST(req)
                self.assertEqual(req.saidas[0][0], 400)
                self.assertEqual(req.saidas[0][1]["erro"], "Canal inativo ou inexistente.")
        req = Req("/modulos/hotel")
        Handler.do_GET(req)
        self.assertEqual(req.saidas[0][0], 200)
        self.assertIn("Hotel", req.saidas[0][1])
        with patch.object(hotel, "__file__", str(self.raiz / "hotel.py")):
            class SemTela(Handler):
                pass
            hotel.instalar(SemTela, g)
            req = Req("/modulos/hotel")
            SemTela.do_GET(req)
            self.assertEqual(req.saidas[0][0], 503)
        self.assertEqual(Handler.do_GET(Req("/outra-rota")), "anterior")


if __name__ == "__main__":
    unittest.main()
