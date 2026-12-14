import json
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from painel import hotel_estadia as estadia
from tests.test_responsavel import carregar as carregar_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import hotel as hotel_base


class HotelFake:
    def __init__(self, path):
        self.path, self.on, self.listeners = path, True, []
        with self.db() as c:
            c.executescript("""
                CREATE TABLE reservas(id INTEGER PRIMARY KEY,codigo TEXT,jid TEXT,nome TEXT,entrada TEXT,saida TEXT,status TEXT,total_cent INTEGER);
                CREATE TABLE quartos(id INTEGER PRIMARY KEY,nome TEXT);
                CREATE TABLE pedidos(id INTEGER PRIMARY KEY,reserva_id INTEGER,quarto_id INTEGER,tipo TEXT,descricao TEXT,status TEXT,responsavel TEXT,criado TEXT,alterado TEXT);
                CREATE TABLE historico(id INTEGER PRIMARY KEY,entidade TEXT,registro_id TEXT,evento TEXT,autor TEXT,em TEXT);
            """)
    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
    def ativo(self):
        return self.on
    def config(self):
        return {"checkin": "14:00", "checkout": "12:00", "avaliacao_url": "https://review.example.test/hotel"}
    def ao_mudar(self, callback):
        self.listeners.append(callback)


class HotelEstadiaTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dbpath = str(Path(self.temp.name) / "hotel.db")
        self.hotel = HotelFake(self.dbpath)
        self.calls = []
        self.flowset = {"fluxos": [{"id": "flow1", "ativo": True,
            "gatilhos": [{"tipo": x, **({"dias": 3} if x == "hotel_pos_saida" else {})} for x in
                         ("hotel_pre_reserva", "hotel_confirmada", "hotel_vespera", "hotel_saida", "hotel_pos_saida")]},
            {"id": "flow5", "ativo": True, "gatilhos": [{"tipo": "hotel_pos_saida", "dias": 5}]}]}
        def rodar(f, ctx, chave, gi=0):
            if any(x[0] == f["id"] and x[1] == chave for x in self.calls):
                return False
            self.calls.append((f["id"], chave, dict(ctx)))
            return True
        self.g = {"AQUI": self.temp.name, "CAD_TZ": "America/Sao_Paulo", "_hotel": self.hotel,
                  "_fx_dados": lambda: self.flowset, "_fx_rodar": rodar}
        estadia._G, estadia._HOTEL = self.g, self.hotel
        estadia._ATIVO_ANTES, estadia._ATIVO_DESDE = None, 0
        estadia._INSTALADOS.clear()

    def tearDown(self):
        self.temp.cleanup()

    def reserva(self, rid, status="confirmada", jid="5511999999999@s.whatsapp.net", entrada="2027-01-11", saida="2027-01-15"):
        with self.hotel.db() as c:
            c.execute("INSERT INTO reservas(id,codigo,jid,nome,entrada,saida,status,total_cent) VALUES(?,?,?,?,?,?,?,?)",
                      (rid, "FIC-%03d" % rid, jid, "Hóspede Fictício", entrada, saida, status, 12550))
        return {"id": rid, "codigo": "FIC-%03d" % rid, "jid": jid, "nome": "Hóspede Fictício", "entrada": entrada,
                "saida": saida, "status": status, "total_cent": 12550}

    def estado_ativo_desde(self, quando):
        ts = quando.timestamp()
        Path(self.temp.name, "hotel_estadia_estado.json").write_text(json.dumps({"ativo": True, "ativo_desde": ts, "visto_em": time.time()}), encoding="utf-8")
        estadia._ATIVO_ANTES = True

    def test_gatilhos_de_pre_reserva_e_confirmacao_disparam_uma_vez(self):
        r1 = self.reserva(1, "pre_reserva")
        r2 = self.reserva(2, "confirmada")
        self.assertEqual(estadia.ao_mudar("pre_reserva_criada", r1), 1)
        self.assertEqual(estadia.ao_mudar("pre_reserva_criada", r1), 0)
        self.assertEqual(estadia.ao_mudar("status_confirmada", r2), 1)
        self.assertEqual(estadia.ao_mudar("status_confirmada", r2), 0)
        self.assertEqual([c[2]["gatilho_tipo"] for c in self.calls], ["hotel_pre_reserva", "hotel_confirmada"])
        self.assertEqual([c[2]["hotel_total"] for c in self.calls], ["R$ 125,50", "R$ 125,50"])

    def test_marcador_persistente_impede_repeticao_apos_reiniciar(self):
        reserva = self.reserva(3, "confirmada")
        self.assertEqual(estadia._disparar("hotel_confirmada", reserva), 1)
        chamadas_antes = len(self.calls)
        self.hotel = HotelFake.__new__(HotelFake)
        self.hotel.path, self.hotel.on, self.hotel.listeners = self.dbpath, True, []
        estadia._HOTEL = self.hotel
        self.assertEqual(estadia._disparar("hotel_confirmada", reserva), 0)
        self.assertEqual(len(self.calls), chamadas_antes)
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM historico WHERE entidade='hotel_automacao:hotel_confirmada'").fetchone()[0], 1)

    def test_cancelada_sem_jid_ou_modulo_desligado_nao_dispara(self):
        self.assertEqual(estadia.ao_mudar("status_confirmada", self.reserva(4, "cancelada")), 0)
        self.assertEqual(estadia.ao_mudar("status_confirmada", self.reserva(5, "confirmada", jid="")), 0)
        self.hotel.on = False
        self.assertEqual(estadia.ao_mudar("status_confirmada", self.reserva(6, "confirmada")), 0)
        self.assertEqual(self.calls, [])

    def test_rotina_dispara_vespera_saida_e_dias_depois_no_fuso_local(self):
        self.reserva(10, "confirmada", entrada="2027-03-15", saida="2027-03-19")
        self.reserva(11, "finalizada", entrada="2027-03-10", saida="2027-03-14")
        self.reserva(12, "finalizada", entrada="2027-03-01", saida="2027-03-11")
        agora = datetime(2027, 3, 14, 12, 5, tzinfo=ZoneInfo("America/Sao_Paulo"))
        self.estado_ativo_desde(datetime(2027, 3, 10, 0, 0, tzinfo=ZoneInfo("America/Sao_Paulo")))
        self.assertEqual(estadia.tick(agora), 3)
        self.assertEqual({c[2]["gatilho_tipo"] for c in self.calls}, {"hotel_vespera", "hotel_saida", "hotel_pos_saida"})
        self.assertEqual(estadia.tick(agora), 0)
        self.assertEqual(len(self.calls), 3)
        depois = datetime(2027, 3, 16, 9, 5, tzinfo=ZoneInfo("America/Sao_Paulo"))
        self.assertEqual(estadia.tick(depois), 1)
        self.assertEqual(self.calls[-1][0], "flow5")

    def test_ligar_modulo_nao_dispara_evento_que_ja_passou(self):
        self.reserva(20, "confirmada", entrada="2027-01-02", saida="2027-01-05")
        agora = datetime(2027, 1, 1, 18, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
        Path(self.temp.name, "hotel_estadia_estado.json").unlink(missing_ok=True)
        with patch.object(estadia.time, "time", return_value=agora.timestamp()):
            self.assertEqual(estadia.tick(agora), 0)
        self.assertEqual(self.calls, [])

    def test_pedidos_criar_editar_e_validar(self):
        self.reserva(30)
        criado = estadia.pedido_salvar({"reserva_id": 30, "tipo": "limpeza", "descricao": "Trocar toalhas"})["pedido"]
        self.assertEqual((criado["status"], criado["descricao"]), ("aberto", "Trocar toalhas"))
        editado = estadia.pedido_salvar({"id": criado["id"], "reserva_id": 30, "tipo": "limpeza", "descricao": "Toalhas entregues", "status": "feito"})["pedido"]
        self.assertEqual(editado["status"], "feito")
        self.assertEqual(estadia.pedidos({"status": "feito"})["pedidos"][0]["id"], criado["id"])
        with self.assertRaises(estadia.EstadiaErro):
            estadia.pedido_salvar({"reserva_id": 30, "tipo": "invalido", "descricao": "x"})

    def test_server_expone_gatilhos_hotel_variaveis_e_dias_configuraveis(self):
        gatilho = carregar_server({"_fx_limpar_gatilho"}, {
            "FX_GATILHOS": {"hotel_pos_saida": "Hotel: dias após a saída"}, "FxErro": ValueError,
            "_fx_int": lambda v, a, b, campo, padrao=None: padrao if v in (None, "") else max(a, min(b, int(v)))})
        self.assertEqual(gatilho["_fx_limpar_gatilho"]({"tipo": "hotel_pos_saida", "dias": 4}),
                         {"tipo": "hotel_pos_saida", "dias": 4})
        render = carregar_server({"_fx_render"}, {
            "re": re, "_fx_agora": lambda: datetime(2027, 1, 2, 10, tzinfo=ZoneInfo("America/Sao_Paulo")),
            "_fx_primeiro": lambda n: str(n or "").split()[0] if n else "", "_camp_dow": lambda _: 0,
            "CAMP_DIAS_NOME": ["domingo"]})["_fx_render"]
        texto = render("{nome}|{codigo_reserva}|{entrada}|{saida}|{checkin}|{checkout}|{total}|{link_avaliacao}", {
            "nome": "Hóspede Fictício", "jid": "5511999999999@s.whatsapp.net", "hotel_codigo": "FIC-8",
            "hotel_entrada": "2027-01-02", "hotel_saida": "2027-01-04", "hotel_checkin": "14:00",
            "hotel_checkout": "12:00", "hotel_total": "R$ 125,50", "hotel_avaliacao_url": "https://review.example.test"})
        self.assertEqual(texto, "Hóspede|FIC-8|2027-01-02|2027-01-04|14:00|12:00|R$ 125,50|https://review.example.test")

    def test_instalador_conecta_fake_g_hotel_e_publica_acoes(self):
        class Handler:
            do_GET = lambda self: None
        with patch.object(estadia.threading, "Thread") as thread:
            estadia.instalar(Handler, self.g, self.g["_hotel"])
        self.assertEqual(len(self.hotel.listeners), 1)
        self.assertIn("pedidos", estadia.acoes_get)
        self.assertIn("pedido_salvar", estadia.acoes_post)

    def test_gatilhos_funcionam_com_o_modulo_hotel_real(self):
        hotel = hotel_base.Hotel(Path(self.temp.name) / "hotel-real", ZoneInfo("America/Sao_Paulo"))
        hotel.config_salvar({"ativo": True}, "QA fictício")
        tipo = hotel.tipo_salvar({"nome": "Quarto de integração", "capacidade": 2, "ocupacao_base": 2,
                                  "diaria_cent": 10000}, "QA fictício")
        quarto = hotel.quarto_salvar({"nome": "Quarto de integração 1", "tipo_id": tipo["id"]}, "QA fictício")
        estadia._G.update({"AQUI": str(hotel.raiz), "_hotel": hotel})
        estadia._HOTEL = hotel
        hotel.ao_mudar(estadia.ao_mudar)
        entrada = datetime.now(ZoneInfo("America/Sao_Paulo")).date() + timedelta(days=40)
        reserva = hotel.pre_reservar({"tipo_id": tipo["id"], "quarto_id": quarto["id"], "nome": "Hóspede Fictício",
                                      "jid": "5511999999999@s.whatsapp.net", "telefone": "11999999999",
                                      "entrada": entrada.isoformat(), "saida": (entrada + timedelta(days=2)).isoformat(),
                                      "adultos": 1}, "QA fictício", "recepcao", "chave-hotel-real")
        self.assertEqual(self.calls[-1][2]["gatilho_tipo"], "hotel_pre_reserva")
        hotel.mudar_status(reserva["id"], "confirmada", "QA fictício")
        self.assertEqual(self.calls[-1][2]["gatilho_tipo"], "hotel_confirmada")
        with hotel.db() as c:
            encontrados = c.execute("SELECT count(*) FROM historico WHERE entidade LIKE 'hotel_automacao:%' AND registro_id=?",
                                    (reserva["id"],)).fetchone()[0]
        self.assertEqual(encontrados, 2)


if __name__ == "__main__":
    unittest.main()
