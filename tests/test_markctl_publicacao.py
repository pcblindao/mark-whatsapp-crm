import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


MARKCTL = Path(__file__).resolve().parents[1] / "saas/bin/markctl"
ROTINA = r"""
RAIZ="$1"
TENANTS="$RAIZ/tenants"
MODELOS="$RAIZ/templates"
LOG="$RAIZ/operacoes.log"
REGISTRO="$RAIZ/registro.tsv"
cenario="$2"

gerar_backup_quente() {
  [ "$cenario" != sem_backup ] || return 1
  touch "$RAIZ/copia.tar.zst" "$RAIZ/copia.tar.zst.sha256"
  printf '%s\n' "$RAIZ/copia.tar.zst"
}
smtp_apply() { envset "$1" EXEMPLO versao-nova; }
docker() {
  if [ "$1" = inspect ]; then
    cat "$RAIZ/digest-rodando"
  elif [ "$4" = '{{json .RepoDigests}}' ]; then
    printf '[]\n'
  elif [ "$5" = mark-crm:antiga ]; then
    printf 'sha256:antiga\n'
  else
    printf 'sha256:nova\n'
  fi
}
dc() {
  local versao
  versao="$(envget "$1" MARK_VERSION)"
  printf 'compose %s %s\n' "$versao" "$(cat "$TENANTS/$1/compose.yaml")" >> "$RAIZ/chamadas"
  if [ "$cenario:$versao" = falha_compose:nova ]; then return 1; fi
  printf 'sha256:%s\n' "$versao" > "$RAIZ/digest-rodando"
}
aguardar_login() {
  local versao
  versao="$(envget "$1" MARK_VERSION)"
  printf 'login %s %s\n' "$versao" "$2" >> "$RAIZ/chamadas"
  case "$cenario:$versao" in
    falha_login:nova|falha_retorno:*) return 1 ;;
  esac
}
atualizar_um nova ficticio
"""


@unittest.skipIf(sys.platform == "win32", "markctl roda em Bash/Linux")
class PublicacaoTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.raiz = Path(self.temp.name)
        self.tenant = self.raiz / "tenants/ficticio"
        self.tenant.mkdir(parents=True)
        (self.tenant / "compose.yaml").write_text("anterior\n")
        (self.tenant / "compose.matriz.yaml").write_text("overlay\n")
        self.env_antigo = "MARK_VERSION=antiga\nEXEMPLO=original\n"
        (self.tenant / "tenant.env").write_text(self.env_antigo)
        (self.raiz / "templates").mkdir()
        (self.raiz / "templates/compose.tenant.yaml").write_text("novo\n")
        (self.raiz / "digest-rodando").write_text("sha256:antiga\n")
        (self.raiz / "registro.tsv").write_text("ficticio\t-\t-\t-\t-\tantiga\tativo\n")

    def publicar(self, cenario):
        definicoes = MARKCTL.read_text(encoding="utf-8").split('\n[ $# -ge 1 ]', 1)[0]
        script = self.raiz / "teste.sh"
        script.write_text(definicoes + ROTINA, encoding="utf-8")
        return subprocess.run(
            ["bash", str(script), str(self.raiz), cenario], capture_output=True, text=True, check=False,
        )

    def manifesto(self):
        caminho, = self.raiz.glob("releases/publicacoes/ficticio/*/manifesto.json")
        return caminho.parent, json.loads(caminho.read_text())

    def test_publica_com_manifesto_e_compose_exato(self):
        resultado = self.publicar("sucesso")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        pasta, dados = self.manifesto()
        self.assertEqual(dados["resultado"], "publicado")
        self.assertEqual(dados["versao"], "nova")
        self.assertEqual(dados["digest_imagem"], "sha256:nova")
        self.assertEqual(dados["backup_previo"], str(self.raiz / "copia.tar.zst"))
        self.assertEqual((self.tenant / "compose.yaml").read_text(), "novo\n")
        for item in dados["compose"] + dados["anterior"]["compose"]:
            self.assertEqual(item["sha256"], hashlib.sha256((pasta / item["arquivo"]).read_bytes()).hexdigest())
        self.assertEqual(len(dados["compose"]), 2)
        self.assertFalse((pasta / "anterior/tenant.env").exists())
        self.assertIn("\tnova\t", (self.raiz / "registro.tsv").read_text())

    def test_retorno_restaura_ambiente_compose_e_repete_prontidao(self):
        resultado = self.publicar("falha_login")
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        pasta, dados = self.manifesto()
        self.assertEqual(dados["resultado"], "retorno_pronto")
        self.assertEqual((self.tenant / "tenant.env").read_text(), self.env_antigo)
        self.assertEqual((self.tenant / "compose.yaml").read_text(), "anterior\n")
        self.assertEqual((self.tenant / "compose.matriz.yaml").read_text(), "overlay\n")
        self.assertEqual((self.raiz / "chamadas").read_text().splitlines(), [
            "compose nova novo", "login nova 120", "compose antiga anterior", "login antiga 120",
        ])
        self.assertFalse((pasta / "anterior/tenant.env").exists())
        self.assertIn("\tantiga\t", (self.raiz / "registro.tsv").read_text())

    def test_retorna_quando_compose_novo_falha(self):
        resultado = self.publicar("falha_compose")
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertEqual(self.manifesto()[1]["resultado"], "retorno_pronto")
        self.assertIn("login antiga 120", (self.raiz / "chamadas").read_text())

    def test_retorno_sem_prontidao_preserva_recuperacao(self):
        resultado = self.publicar("falha_retorno")
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        pasta, dados = self.manifesto()
        self.assertEqual(dados["resultado"], "retorno_falhou")
        self.assertEqual((pasta / "anterior/tenant.env").read_text(), self.env_antigo)
        self.assertIn("sem prontidão confirmada", resultado.stderr)

    def test_sem_backup_nao_altera_cliente(self):
        self.assertEqual(self.publicar("sem_backup").returncode, 1)
        self.assertEqual((self.tenant / "tenant.env").read_text(), self.env_antigo)
        self.assertEqual((self.tenant / "compose.yaml").read_text(), "anterior\n")
        self.assertFalse((self.raiz / "chamadas").exists())
