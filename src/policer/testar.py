"""Testa o algoritmo sem Docker, permissões de root ou pacotes reais."""

import unittest

from token_bucket import TokenBucket


class TestesTokenBucket(unittest.TestCase):
    def setUp(self):
        self.tempo = 0.0
        self.balde = TokenBucket(6, 3000, relogio=self.relogio)

    def relogio(self):
        return self.tempo

    def test_consumo_e_reposicao(self):
        self.assertTrue(self.balde.permitir(1500))
        self.assertTrue(self.balde.permitir(1500))
        self.assertFalse(self.balde.permitir(1500))
        self.tempo = 0.001
        self.assertFalse(self.balde.permitir(1500))
        self.tempo = 0.002
        self.assertTrue(self.balde.permitir(1500))

    def test_saldo_nao_ultrapassa_burst(self):
        self.tempo = 100
        self.assertTrue(self.balde.permitir(3000))
        self.assertFalse(self.balde.permitir(1))

    def test_pacote_maior_que_burst(self):
        self.assertFalse(self.balde.permitir(3001))
        self.assertEqual(self.balde.saldo, 3000)

    def test_clientes_independentes(self):
        outro_cliente = TokenBucket(6, 3000, relogio=self.relogio)
        self.assertTrue(self.balde.permitir(3000))
        self.assertFalse(self.balde.permitir(1))
        self.assertTrue(outro_cliente.permitir(3000))

    def test_valores_invalidos(self):
        with self.assertRaises(ValueError):
            TokenBucket(0, 3000)
        with self.assertRaises(ValueError):
            TokenBucket(6, 0)
        with self.assertRaises(ValueError):
            self.balde.permitir(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
