import unittest

from backend.playback import _credencial_midia, _qualidade_permitida


class PoliticaReproducaoTest(unittest.TestCase):
    def test_credencial_reutilizavel_apenas_no_mesmo_escopo(self):
        credencial = _credencial_midia("sessao original", "chave-1")
        self.assertEqual(len(credencial), 43)
        self.assertEqual(credencial, _credencial_midia("sessao original", "chave-1"))
        self.assertNotEqual(credencial, _credencial_midia("outra sessao", "chave-1"))
        self.assertNotEqual(credencial, _credencial_midia("sessao original", "chave-2"))

    def test_qualidades_por_plano(self):
        for limite in ("SD", "HD", "FULL_HD", "4K"):
            with self.subTest(limite=limite):
                plano = {"qualidade_maxima": limite}
                self.assertTrue(_qualidade_permitida(plano, "SD"))
                self.assertEqual(_qualidade_permitida(plano, "HD"), limite != "SD")
                self.assertEqual(_qualidade_permitida(plano, "4K"), limite == "4K")
