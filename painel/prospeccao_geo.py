"""Referência municipal de endereços do CNEFE (IBGE), usada só na importação."""

import csv
import math
import re
import unicodedata
from functools import lru_cache
from io import TextIOWrapper
from pathlib import Path
from zipfile import BadZipFile, ZipFile


CAMPOS_CNEFE = {
    "COD_MUNICIPIO", "CEP", "DSC_LOCALIDADE", "NOM_TIPO_SEGLOGR", "NOM_TITULO_SEGLOGR",
    "NOM_SEGLOGR", "NUM_ENDERECO", "DSC_MODIFICADOR", "LATITUDE", "LONGITUDE", "NV_GEO_COORD",
}
TIPOS = {"R": "RUA", "AV": "AVENIDA", "AL": "ALAMEDA", "EST": "ESTRADA", "ROD": "RODOVIA",
         "TV": "TRAVESSA", "TRAV": "TRAVESSA", "PC": "PRACA", "PCA": "PRACA"}
TITULOS = {"DR": "DOUTOR", "DRA": "DOUTORA", "PROF": "PROFESSOR", "PROFA": "PROFESSORA",
           "ENG": "ENGENHEIRO", "CEL": "CORONEL", "GEN": "GENERAL", "CAP": "CAPITAO"}
PRECISOES = {1: "IBGE CNEFE – endereço", 3: "IBGE CNEFE – endereço estimado",
            4: "IBGE CNEFE – face de quadra", 5: "IBGE CNEFE – localidade aproximada",
            6: "IBGE CNEFE – setor aproximado"}
FONTE_CEP = "IBGE CNEFE – CEP aproximado"
FONTE_MUNICIPIO = "IBGE CNEFE – município aproximado"


@lru_cache(maxsize=32768)
def palavras(valor):
    ascii_texto = unicodedata.normalize("NFKD", valor.upper()).encode("ascii", "ignore").decode("ascii")
    return tuple(re.findall(r"[A-Z0-9]+", ascii_texto))


def chave_endereco(cep, tipo, logradouro, numero, modificador=""):
    cep = re.sub(r"[ .-]", "", cep)
    if not re.fullmatch(r"[0-9]{8}", cep) or cep == "00000000":
        cep = ""
    tipo = " ".join(palavras(tipo))
    nome = palavras(logradouro)
    casa = re.fullmatch(r"0*([1-9][0-9]*)[ -]*([A-Z]{0,2})", numero.strip().upper())
    sufixo = modificador.strip().upper()
    if not (cep and nome and casa) or not re.fullmatch(r"[A-Z]{0,2}", sufixo):
        return cep, None
    sufixo = sufixo or casa[2]
    if sufixo in ("SN", "KM"):
        return cep, None
    via = (TIPOS.get(tipo, tipo), TITULOS.get(nome[0], nome[0]), *nome[1:])
    return cep, (via, casa[1], sufixo)


class Centro:
    def __init__(self, lat, lon):
        self.total = 0
        self.lat = self.lon = 0.0
        self.sul = self.norte = lat
        self.oeste = self.leste = lon

    def incluir(self, lat, lon):
        self.total += 1
        self.lat += lat
        self.lon += lon
        self.sul, self.norte = min(self.sul, lat), max(self.norte, lat)
        self.oeste, self.leste = min(self.oeste, lon), max(self.leste, lon)

    def ponto(self, fonte):
        return dict(lat=round(self.lat / self.total, 7), lon=round(self.lon / self.total, 7),
                    localizacao_fonte=fonte)

    def ambiguo(self):
        largura = (self.leste - self.oeste) * math.cos(math.radians(self.lat / self.total))
        return math.hypot(self.norte - self.sul, largura) * 111_200 > 100


def linhas_cnefe(caminho):
    if caminho.suffix.lower() == ".zip":
        with ZipFile(caminho) as zipado:
            arquivos = [nome for nome in zipado.namelist() if nome.lower().endswith(".csv")]
            if len(arquivos) != 1:
                raise ValueError("Informe o ZIP municipal do CNEFE com um único CSV.")
            with zipado.open(arquivos[0]) as arquivo, TextIOWrapper(arquivo, encoding="utf-8-sig", newline="") as texto:
                yield from ler_cnefe(texto)
    else:
        with caminho.open(encoding="utf-8-sig", newline="") as texto:
            yield from ler_cnefe(texto)


def ler_cnefe(arquivo):
    leitor = csv.DictReader(arquivo, delimiter=";")
    if not CAMPOS_CNEFE.issubset(leitor.fieldnames or ()):
        raise ValueError("Confira o cabeçalho do CSV municipal do CNEFE.")
    for linha in leitor:
        if None in linha or any(linha[campo] is None for campo in CAMPOS_CNEFE):
            raise ValueError(f"Confira o CSV do CNEFE na linha {leitor.line_num}.")
        yield linha


def incluir(indice, chave, lat, lon):
    centro = indice.get(chave)
    if centro is None:
        centro = indice[chave] = Centro(lat, lon)
    centro.incluir(lat, lon)


class Geocodificador:
    def __init__(self, caminho, municipio, chaves):
        if not re.fullmatch(r"[0-9]{7}", municipio):
            raise ValueError("Informe o código IBGE de sete dígitos do município do CNEFE.")
        self.enderecos, self.ceps, self.bairros = {}, {}, {}
        cidade = {}
        try:
            for linha in linhas_cnefe(Path(caminho)):
                if linha["COD_MUNICIPIO"] != municipio:
                    raise ValueError("O arquivo do CNEFE deve conter apenas o município IBGE informado.")
                try:
                    nivel = int(linha["NV_GEO_COORD"])
                    lat = float(linha["LATITUDE"].replace(",", "."))
                    lon = float(linha["LONGITUDE"].replace(",", "."))
                except ValueError:
                    continue
                if nivel not in range(1, 7) or not (-34 <= lat <= 6 and -74 <= lon <= -28):
                    continue
                cep, endereco = chave_endereco(
                    linha["CEP"], linha["NOM_TIPO_SEGLOGR"],
                    linha["NOM_TITULO_SEGLOGR"] + " " + linha["NOM_SEGLOGR"],
                    linha["NUM_ENDERECO"], linha["DSC_MODIFICADOR"])
                if nivel <= 2:
                    incluir(cidade, municipio, lat, lon)
                    if cep:
                        incluir(self.ceps, cep, lat, lon)
                    bairro = palavras(linha["DSC_LOCALIDADE"])
                    if bairro:
                        incluir(self.bairros, bairro, lat, lon)
                chave = (cep, endereco)
                if endereco and chave in chaves:
                    incluir(self.enderecos, (chave, 1 if nivel == 2 else nivel), lat, lon)
        except BadZipFile as erro:
            raise ValueError("O ZIP do CNEFE está inválido ou incompleto.") from erro
        if municipio not in cidade:
            raise ValueError("O recorte do CNEFE não contém coordenadas de endereço válidas para o município.")
        self.municipio = cidade[municipio].ponto(FONTE_MUNICIPIO)

    def localizar(self, chave, bairro):
        cep, _ = chave
        for nivel in (1, 3, 4):
            centro = self.enderecos.get((chave, nivel))
            if centro:
                if not centro.ambiguo():
                    return centro.ponto(PRECISOES[nivel])
                break
        if cep in self.ceps:
            return self.ceps[cep].ponto(FONTE_CEP)
        for nivel in (5, 6):
            centro = self.enderecos.get((chave, nivel))
            if centro and not centro.ambiguo():
                return centro.ponto(PRECISOES[nivel])
        centro = self.bairros.get(palavras(bairro))
        if centro:
            return centro.ponto(PRECISOES[5])
        return self.municipio
