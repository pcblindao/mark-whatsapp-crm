import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import date, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from painel import hotel_canais as canais

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "painel"))
import hotel as hotel_base


ICAL = """BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:uid-1\r\nDTSTART;VALUE=DATE:20270102\r\nDTEND;VALUE=DATE:20270105\r\nSUMMARY:Hospede secreto\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n""".encode()


class HotelFake:
    def __init__(self, path):
        self.path = path
        self.on = True
        with self.db() as c:
            c.executescript("""
                CREATE TABLE quartos(id INTEGER PRIMARY KEY,nome TEXT,ativo INTEGER DEFAULT 1);
                CREATE TABLE canais(id INTEGER PRIMARY KEY,quarto_id INTEGER,nome TEXT,url TEXT,token_saida TEXT,
                    ultima_ok TEXT,ultimo_erro TEXT,ativo INTEGER DEFAULT 1);
                CREATE TABLE bloqueios(id INTEGER PRIMARY KEY,quarto_id INTEGER,inicio TEXT,fim TEXT,motivo TEXT,canal_id INTEGER,uid TEXT);
                CREATE TABLE reservas(id INTEGER PRIMARY KEY,codigo TEXT,quarto_id INTEGER,jid TEXT,nome TEXT,entrada TEXT,saida TEXT,
                    status TEXT,expira_em REAL,total_cent INTEGER);
                INSERT INTO quartos(id,nome,ativo) VALUES(1,'Quarto Fictício',1);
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


class FakeResponse:
    def __init__(self, status=200, body=b"", location=""):
        self.status, self.body, self.location = status, body, location
    def getheader(self, name):
        return self.location if name.lower() == "location" else None
    def read(self, n=-1):
        if n < 0:
            out, self.body = self.body, b""
            return out
        out, self.body = self.body[:n], self.body[n:]
        return out


class FakeConnection:
    responses = []
    requests = []
    def __init__(self, host, port, ip, timeout):
        self.host, self.port, self.ip, self.timeout, self.sock = host, port, ip, timeout, None
    def request(self, method, path, headers=None):
        type(self).requests.append((self.host, path))
    def getresponse(self):
        return type(self).responses.pop(0)
    def close(self):
        pass


class HotelCanaisTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.hotel = HotelFake(str(Path(self.temp.name) / "hotel.db"))
        canais._G = {"AQUI": self.temp.name, "CAD_TZ": "America/Sao_Paulo", "_hotel": self.hotel}
        canais._HOTEL = self.hotel

    def tearDown(self):
        self.temp.cleanup()

    def canal(self, *, token="t" * 48, url="https://calendar.example.test/feed"):
        encrypted = canais._url_cifrar(url)
        with self.hotel.db() as c:
            cur = c.execute("INSERT INTO canais(quarto_id,nome,url,token_saida,ativo) VALUES(1,'Airbnb teste',?,?,1)",
                            (encrypted, token))
            return cur.lastrowid

    def test_leitor_lida_com_dobradas_data_fuso_cancelamento_e_uid_repetido(self):
        corpo = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
                 "BEGIN:VEVENT\r\nUID:repetido\r\nSEQUENCE:1\r\nDTSTART;VALUE=DATE:20270101\r\nDTEND;VALUE=DATE:20270102\r\nSUMMARY:longa\r\n linha\r\nEND:VEVENT\r\n"
                 "BEGIN:VEVENT\r\nUID:repetido\r\nSEQUENCE:2\r\nDTSTART;TZID=America/New_York:20270102T230000\r\nDTEND;TZID=America/New_York:20270103T010000\r\nEND:VEVENT\r\n"
                 "BEGIN:VEVENT\r\nUID:cancelado\r\nSTATUS:CANCELLED\r\nDTSTART;VALUE=DATE:20270102\r\nDTEND;VALUE=DATE:20270103\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        saida = canais.ler_ical(corpo.encode())
        self.assertEqual(len(saida), 1)
        self.assertEqual(saida[0], {"uid": "repetido", "inicio": "2027-01-03", "fim": "2027-01-04"})
        self.assertIn("SUMMARY:longalinha", canais._desdobrar(corpo)[7])

    def test_redes_privadas_e_redirecionamento_para_http_sao_recusados(self):
        with self.assertRaises(canais.CanalErro):
            canais._baixar("https://127.0.0.1/cal", resolve=lambda h: (_ for _ in ()).throw(canais.CanalErro("privado")), conexao=FakeConnection)
        FakeConnection.responses = [FakeResponse(302, location="http://127.0.0.1/admin")]
        FakeConnection.requests = []
        with self.assertRaises(canais.CanalErro):
            canais._baixar("https://calendar.example.test/feed", resolve=lambda h: "93.184.216.34", conexao=FakeConnection)
        self.assertEqual(len(FakeConnection.requests), 1)

    def test_redirecionamento_https_para_endereco_privado_e_recusado(self):
        FakeConnection.responses = [FakeResponse(302, location="https://internal.example.test/feed")]
        resolvidos = []
        def resolver(host):
            resolvidos.append(host)
            if host == "internal.example.test":
                raise canais.CanalErro("privado")
            return "93.184.216.34"
        with self.assertRaises(canais.CanalErro):
            canais._baixar("https://calendar.example.test/feed", resolve=resolver, conexao=FakeConnection)
        self.assertEqual(resolvidos, ["calendar.example.test", "internal.example.test"])

    def test_redirecionamento_https_revalida_todos_os_enderecos(self):
        FakeConnection.responses = [FakeResponse(302, location="https://other.example.test/ical"), FakeResponse(200, body=ICAL)]
        destinos = []
        dados = canais._baixar("https://calendar.example.test/feed", resolve=lambda host: destinos.append(host) or "93.184.216.34", conexao=FakeConnection)
        self.assertEqual(dados, ICAL)
        self.assertEqual(destinos, ["calendar.example.test", "other.example.test"])

    def test_arquivo_invalido_preserva_bloqueios_anteriores(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','Airbnb teste',?,'uid-antigo')", (cid,))
        with patch.object(canais, "_baixar", return_value=b"nao e ical"):
            with self.assertRaises(canais.CanalErro):
                canais._sincronizar_seguro(cid)
        with self.hotel.db() as c:
            rows = c.execute("SELECT inicio,uid FROM bloqueios WHERE canal_id=?", (cid,)).fetchall()
        self.assertEqual([(r["inicio"], r["uid"]) for r in rows], [("2027-02-01", "uid-antigo")])

    def test_rota_desligada_retorna_404_sem_criar_banco(self):
        base = Path(self.temp.name) / "hotel-ainda-nao-criado"
        base.mkdir()
        (base / "modulos.json").write_text('{"versao": 1, "modulos": {"hotel": false}}', encoding="utf-8")
        canais._G = {"AQUI": str(base)}
        canais._HOTEL = hotel_base.Hotel(base, timezone(timedelta(hours=-3)))
        resposta = {}
        req = SimpleNamespace(path="/hotel/ical/" + "x" * 48 + ".ics",
                              enviar=lambda *args: resposta.update(status=args[0]))
        canais._acao_publica(req)
        self.assertEqual(resposta["status"], 404)
        self.assertFalse((base / "hotel.db").exists())

    def test_desativar_revoga_exportacao_e_limpa_so_bloqueios_do_canal(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','canal',?,'uid-canal')", (cid,))
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-03-01','2027-03-03','manual',NULL,'uid-manual')")
        antigo = "t" * 48
        salvo = canais.canal_salvar({"id": cid, "nome": "Airbnb teste", "quarto_id": 1, "ativo": False})
        self.assertNotEqual(salvo["token_saida"], antigo)
        self.assertIsNone(canais.exportar(antigo))
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id IS NULL").fetchone()[0], 1)

    def test_edicao_de_quarto_limpa_origem_antiga_sem_tocar_bloqueios_manuais(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO quartos(id,nome,ativo) VALUES(2,'Quarto teste 2',1)")
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','canal',?,'uid-canal')", (cid,))
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-03-01','2027-03-03','manual',NULL,'uid-manual')")
        with patch.object(canais, "_ip_publico", return_value="93.184.216.34"):
            canais.canal_salvar({"id": cid, "nome": "Airbnb teste", "quarto_id": 2})
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id IS NULL").fetchone()[0], 1)

    def test_link_sob_demanda_nao_revela_segredo_na_lista(self):
        cid = self.canal()
        self.assertEqual(canais.acoes_post["canal_link"][0], 3)
        link = canais.canal_link({"id": cid})["ical_url"]
        self.assertTrue(link.endswith("t" * 48 + ".ics"))
        self.assertNotIn("t" * 48, str(canais.canais()))
        canais.canal_salvar(dict(id=cid, nome="Teste", quarto_id=1, ativo=False))
        self.assertIs(canais.canais()["canais"][0]["ativo"], False)
        with self.assertRaises(canais.CanalErro):
            canais.canal_link({"id": cid})

    def test_trocar_quarto_revoga_link_mesmo_sem_informar_url(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO quartos(id,nome,ativo) VALUES(2,'Outro',1)")
        novo = canais.canal_salvar(dict(id=cid, nome="Outro", quarto_id=2))
        self.assertIsNone(canais.exportar("t" * 48))
        self.assertIsNotNone(canais.exportar(novo["token_saida"]))

    def test_mesma_url_preserva_bloqueios_e_link(self):
        url = "https://calendar.example.test/feed"
        cid = self.canal(url=url)
        with patch.object(canais, "_baixar", return_value=ICAL):
            n = canais.sincronizar(cid)["bloqueios"]
        self.assertGreater(n, 0)
        with patch.object(canais, "_ip_publico", return_value="93.184.216.34"):
            canal = canais.canal_salvar(dict(id=cid, nome="Outro", quarto_id=1, url=url))
        self.assertEqual(canal["token_saida"], "t" * 48)
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0], n)

    def test_reativacao_durante_download_descarta_resposta_antiga(self):
        cid = self.canal()
        def baixar(_url):
            for ativo in (False, True):
                canais.canal_salvar(dict(id=cid, nome="Teste", quarto_id=1, ativo=ativo))
            return ICAL
        with patch.object(canais, "_baixar", side_effect=baixar):
            with self.assertRaisesRegex(canais.CanalErro, "alterado durante"):
                canais.sincronizar(cid)

    def test_edicao_durante_download_nao_aplica_dados_ao_quarto_novo(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO quartos(id,nome,ativo) VALUES(2,'Quarto teste 2',1)")
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','manual',NULL,'uid-manual')")
        def baixar(_url):
            with patch.object(canais, "_ip_publico", return_value="93.184.216.34"):
                canais.canal_salvar({"id": cid, "nome": "Airbnb teste", "quarto_id": 2})
            return ICAL
        with patch.object(canais, "_baixar", side_effect=baixar):
            with self.assertRaisesRegex(canais.CanalErro, "alterado durante"):
                canais.sincronizar(cid)
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT quarto_id FROM bloqueios WHERE canal_id IS NULL").fetchone()[0], 1)

    def test_desativacao_durante_download_nao_reinsere_bloqueios(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','canal',?,'uid-antigo')", (cid,))
        def baixar(_url):
            canais.canal_salvar({"id": cid, "nome": "Airbnb teste", "quarto_id": 1, "ativo": False})
            return ICAL
        with patch.object(canais, "_baixar", side_effect=baixar):
            with self.assertRaisesRegex(canais.CanalErro, "alterado durante"):
                canais.sincronizar(cid)
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0], 0)

    def test_conflito_avisa_e_evento_removido_libera_bloqueio_do_canal(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO reservas(id,codigo,quarto_id,entrada,saida,status,total_cent) VALUES(1,'FIC-01',1,'2027-01-03','2027-01-04','confirmada',10000)")
        with patch.object(canais, "_baixar", return_value=ICAL):
            r = canais.sincronizar(cid)
        self.assertEqual((r["bloqueios"], r["conflitos"]), (1, 1))
        with self.hotel.db() as c:
            motivo = c.execute("SELECT motivo FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0]
        self.assertIn("Conflito", motivo)
        removido = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n"
        with patch.object(canais, "_baixar", return_value=removido):
            r = canais.sincronizar(cid)
        with self.hotel.db() as c:
            restantes = c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (cid,)).fetchone()[0]
        self.assertEqual((r["bloqueios"], restantes), (0, 0))
        with self.hotel.db() as c:
            self.assertEqual(c.execute("SELECT status FROM reservas WHERE id=1").fetchone()[0], "confirmada")

    def test_limite_de_tamanho_e_erro_de_parse(self):
        with self.assertRaises(canais.CanalErro):
            canais._baixar("https://calendar.example.test/feed", limite=8, resolve=lambda h: "93.184.216.34",
                           conexao=lambda host, port, ip, timeout: FakeSizedConnection(host, port, ip, timeout))
        with self.assertRaises(canais.CanalErro):
            canais.ler_ical(b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n" + b"x" * (canais.MAX_ICAL + 1))

    def test_exportacao_nao_leva_hospede_e_nao_reexporta_bloqueio_importado(self):
        cid = self.canal()
        with self.hotel.db() as c:
            c.execute("INSERT INTO reservas(id,codigo,quarto_id,jid,nome,entrada,saida,status,total_cent) VALUES(1,'RES-FAKE',1,'5511999999999@s.whatsapp.net','Nome Privado','2027-01-02','2027-01-05','confirmada',9999)")
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-02','2027-02-04','fonte externa',?,'uid-x')", (cid,))
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-03-02','2027-03-04','manual',NULL,'uid-manual')")
        corpo = canais.exportar("t" * 48).decode()
        self.assertIn("SUMMARY:Ocupado", corpo)
        self.assertNotIn("Nome Privado", corpo)
        self.assertNotIn("5511999999999", corpo)
        self.assertNotIn("9999", corpo)
        self.assertNotIn("uid-x", corpo)
        self.assertIn("DTSTART;VALUE=DATE:20270302", corpo)
        self.assertEqual(corpo.count("BEGIN:VEVENT"), 2)  # reserva + bloqueio manual; bloqueio iCal não retorna ao canal

    def test_integracao_com_banco_real_do_modulo_hotel(self):
        hotel = hotel_base.Hotel(Path(self.temp.name) / "hotel-real", timezone(timedelta(hours=-3)))
        hotel.config_salvar({"ativo": True}, "QA fictício")
        tipo = hotel.tipo_salvar({"nome": "Quarto de teste", "capacidade": 2, "ocupacao_base": 2,
                                  "diaria_cent": 10000}, "QA fictício")
        quarto = hotel.quarto_salvar({"nome": "Quarto real fictício", "tipo_id": tipo["id"]}, "QA fictício")
        canais._G = {"AQUI": str(hotel.raiz), "CAD_TZ": "America/Sao_Paulo", "_hotel": hotel}
        canais._HOTEL = hotel
        with patch.object(canais, "_ip_publico", return_value="93.184.216.34"):
            salvo = canais.canal_salvar({"nome": "iCal fictício", "quarto_id": quarto["id"],
                                         "url": "https://calendar.example.test/feed"})
        with patch.object(canais, "_baixar", return_value=ICAL):
            resultado = canais.sincronizar(salvo["id"])
        self.assertEqual(resultado["bloqueios"], 1)
        with hotel.db() as c:
            row = c.execute("SELECT id,ultima_ok FROM canais WHERE id=?", (salvo["id"],)).fetchone()
            self.assertEqual(row["id"], salvo["id"])
            self.assertIsInstance(row["ultima_ok"], int)
            self.assertEqual(c.execute("SELECT count(*) FROM bloqueios WHERE canal_id=?", (salvo["id"],)).fetchone()[0], 1)

    def test_exportacao_inclui_bloqueios_dos_outros_canais_sem_reexportar_o_proprio(self):
        cid1 = self.canal(token="1" * 48)
        cid2 = self.canal(token="2" * 48)
        with self.hotel.db() as c:
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-02-01','2027-02-03','origem 1',?,'uid-1')", (cid1,))
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-03-01','2027-03-03','origem 2',?,'uid-2')", (cid2,))
            c.execute("INSERT INTO bloqueios(quarto_id,inicio,fim,motivo,canal_id,uid) VALUES(1,'2027-04-01','2027-04-03','manual',NULL,'uid-manual')")
        corpo = canais.exportar("2" * 48).decode()
        self.assertEqual(corpo.count("BEGIN:VEVENT"), 2)
        self.assertIn("DTSTART;VALUE=DATE:20270201", corpo)
        self.assertIn("DTSTART;VALUE=DATE:20270401", corpo)
        self.assertNotIn("20270301", corpo)


class FakeSizedConnection(FakeConnection):
    def getresponse(self):
        return FakeResponse(200, b"x" * 20)


if __name__ == "__main__":
    unittest.main()
