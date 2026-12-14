"""Testes unitários da VNF Policer (Token Bucket, DSCP UDP+TCP, tc HTB e scripts) sem Docker/CORE."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

POLICER_DIR = Path(__file__).resolve().parent
if str(POLICER_DIR) not in sys.path:
    sys.path.insert(0, str(POLICER_DIR))

from policer import EstadoPolicer, classe_por_dscp, comandos_agendamento, pasta_resultados
from token_bucket import TokenBucket


class FakePacket:
    def __init__(self, payload):
        self._payload = payload
        self.verdict = None

    def get_payload(self):
        return self._payload

    def accept(self):
        self.verdict = "accept"

    def drop(self):
        self.verdict = "drop"


def ipv4_sintetico(dscp, tamanho=100, ecn=0, protocolo=17):
    hdr = bytearray(20)
    hdr[0] = 0x45
    hdr[1] = ((dscp & 0x3F) << 2) | (ecn & 0x03)
    hdr[2:4] = tamanho.to_bytes(2, "big")
    hdr[9] = protocolo
    return bytes(hdr) + bytes(tamanho - 20)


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

    def test_baldes_independentes(self):
        outro = TokenBucket(6, 3000, relogio=self.relogio)
        self.assertTrue(self.balde.permitir(3000))
        self.assertFalse(self.balde.permitir(1))
        self.assertTrue(outro.permitir(3000))

    def test_valores_invalidos(self):
        with self.assertRaises(ValueError):
            TokenBucket(0, 3000)
        with self.assertRaises(ValueError):
            TokenBucket(6, 0)
        with self.assertRaises(ValueError):
            self.balde.permitir(0)


class TestesPolicerDSCPeHTB(unittest.TestCase):
    def setUp(self):
        self.tempo = 0.0

    def relogio(self):
        return self.tempo

    def test_mapeamento_dscp(self):
        self.assertEqual(classe_por_dscp(46), "voip")
        self.assertEqual(classe_por_dscp(26), "video")
        self.assertEqual(classe_por_dscp(0), "dados")
        self.assertEqual(classe_por_dscp(10), "dados")

    def test_policiamento_por_dscp_udp_tcp_e_ecn(self):
        politicas = {
            "voip":  {"dscp": 46, "taxa_mbps": 1.0, "burst_bytes": 1000, "fila_mbps": 1.0, "prio": 0, "limite_fila": 20},
            "video": {"dscp": 26, "taxa_mbps": 6.5, "burst_bytes": 1000, "fila_mbps": 6.5, "prio": 1, "limite_fila": 50},
            "dados": {"dscp": 0,  "taxa_mbps": 3.0, "burst_bytes": 1000, "fila_mbps": 2.5, "prio": 2, "limite_fila": 50},
        }
        estado = EstadoPolicer(politicas=politicas, relogio=self.relogio)

        # Vídeo (AF31, UDP) esgota o seu balde sem afetar VoIP (EF)
        p_v1 = FakePacket(ipv4_sintetico(26, 1000, protocolo=17))
        p_v2 = FakePacket(ipv4_sintetico(26, 500, protocolo=17))
        estado.processar(p_v1)
        estado.processar(p_v2)
        self.assertEqual((p_v1.verdict, p_v2.verdict), ("accept", "drop"))

        # VoIP (EF) com bits ECN definidos continua a ser reconhecido como DSCP 46
        p_voip = FakePacket(ipv4_sintetico(46, 200, ecn=3, protocolo=17))
        estado.processar(p_voip)
        self.assertEqual(p_voip.verdict, "accept")

        # Dados (DF, TCP) também são policiados
        p_t1 = FakePacket(ipv4_sintetico(0, 1000, protocolo=6))
        p_t2 = FakePacket(ipv4_sintetico(0, 500, protocolo=6))
        estado.processar(p_t1)
        estado.processar(p_t2)
        self.assertEqual((p_t1.verdict, p_t2.verdict), ("accept", "drop"))

        # Pacote curto/inválido é descartado e contabilizado
        p_inv = FakePacket(b"\x45\x00\x00")
        estado.processar(p_inv)
        self.assertEqual(p_inv.verdict, "drop")
        self.assertEqual(estado.outros["invalidos"], 1)

    def test_comandos_agendamento_htb(self):
        texto = "\n".join(" ".join(c) for c in comandos_agendamento())
        self.assertIn("htb default 30", texto)
        self.assertIn("classid 1:10 htb rate 1000kbit ceil 10000kbit prio 0", texto)
        self.assertIn("classid 1:20 htb rate 6500kbit ceil 10000kbit prio 1", texto)
        self.assertIn("classid 1:30 htb rate 2500kbit ceil 10000kbit prio 2", texto)
        self.assertIn("dsfield 0xb8 0xfc flowid 1:10", texto)
        self.assertIn("dsfield 0x68 0xfc flowid 1:20", texto)

    def test_pasta_resultados_docker_e_direto(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho_docker = Path(tmp)
            self.assertEqual(pasta_resultados(caminho_docker), caminho_docker)
            self.assertEqual(pasta_resultados(caminho_docker / "inexistente"), POLICER_DIR / "resultados")

    def test_sintaxe_scripts_shell(self):
        for script in ("iniciar.sh", "parar.sh"):
            res = subprocess.run(["bash", "-n", str(POLICER_DIR / script)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{script}: {res.stderr}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
