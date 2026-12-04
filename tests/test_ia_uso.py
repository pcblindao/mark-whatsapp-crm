import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'painel'))
from ia_uso import UsoIA, recurso, tokens


class TestUsoIA(unittest.TestCase):
    def test_conta_tentativas_falhas_e_tokens_somente_quando_informados(self):
        with tempfile.TemporaryDirectory() as pasta:
            uso = UsoIA(Path(pasta) / 'uso.db')
            with recurso('mapas'):
                with self.assertRaises(ValueError):
                    with uso.tentativa('chatgpt'):
                        raise ValueError('conteúdo privado')
                with uso.tentativa('qwen'):
                    tokens(SimpleNamespace(usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30)))
                with uso.tentativa('qwen'):
                    tokens(SimpleNamespace())
            with recurso('transcrever'), uso.tentativa('whisper'):
                pass
            resumo = uso.resumo(7)
            linhas = {(l['recurso'], l['provedor']): l for l in resumo['linhas']}
            self.assertEqual(linhas['mapas', 'chatgpt']['sucessos'], 0)
            self.assertEqual(linhas['mapas', 'qwen']['chamadas'], 2)
            self.assertEqual(linhas['mapas', 'qwen']['com_tokens'], 1)
            self.assertEqual(linhas['mapas', 'qwen']['entrada'] + linhas['mapas', 'qwen']['saida'], 150)
            self.assertEqual(linhas['transcrever', 'whisper']['com_tokens'], 0)
            with self.assertRaises(ValueError):
                uso.resumo(365)
