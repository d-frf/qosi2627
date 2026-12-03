"""Testes unitários autónomos da VNF de Monitorização."""

import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

import sys

MONITOR_DIR = Path(__file__).resolve().parents[1]
if str(MONITOR_DIR) not in sys.path:
    sys.path.insert(0, str(MONITOR_DIR))

import exporter
import probe
import results


def _link(name="eth0", rx=1000, tx=800):
    return {
        "ifname": name,
        "stats64": {
            "rx": {"bytes": rx, "packets": 10, "dropped": 0, "errors": 0},
            "tx": {"bytes": tx, "packets": 8, "dropped": 0, "errors": 0},
        },
    }


class TestMonitor(unittest.TestCase):
    def test_parse_iperf39_udp_recupera_throughput_dos_intervalos(self):
        doc = {
            "start": {"test_start": {"protocol": "UDP"}},
            "server_output_json": {
                "intervals": [
                    {"sum": {"bytes": 1600, "sender": False}},
                    {"sum": {"bytes": 1600, "sender": False}},
                ],
                "end": {
                    "sum": {
                        "seconds": 2.0,
                        "bytes": 0,
                        "bits_per_second": 0.0,
                        "jitter_ms": 1.5,
                        "lost_packets": 1,
                        "packets": 20,
                        "sender": False,
                    }
                },
            },
        }
        proto, metrics = results.parse_iperf(doc)
        self.assertEqual(proto, "UDP")
        self.assertAlmostEqual(metrics["throughput_bits_per_second"], 12800.0)
        self.assertAlmostEqual(metrics["jitter_seconds"], 0.0015)
        self.assertAlmostEqual(metrics["packet_loss_ratio"], 0.05)

    def test_parse_ping_com_rtt_e_com_perda_total(self):
        saida = (
            "5 packets transmitted, 5 received, 0% packet loss, time 4005ms\n"
            "rtt min/avg/max/mdev = 1.200/2.500/4.100/0.800 ms\n"
        )
        proto, metrics = results.parse_ping(saida)
        self.assertEqual(proto, "ICMP")
        self.assertAlmostEqual(metrics["rtt_avg_seconds"], 0.0025)
        self.assertEqual(metrics["icmp_packet_loss_ratio"], 0.0)

        _, perda_total = results.parse_ping("5 packets transmitted, 0 received, 100% packet loss\n")
        self.assertEqual(perda_total["icmp_packet_loss_ratio"], 1.0)
        self.assertNotIn("rtt_avg_seconds", perda_total)

    def test_tc_class_vazio_iproute2_515_e_valido(self):
        vazio = mock.Mock(stdout="", stderr="", returncode=0)
        with mock.patch.object(exporter.subprocess, "run", return_value=vazio):
            self.assertEqual(exporter.command_json(["tc", "-j", "-s", "class", "show", "dev", "eth0"]), [])

    def test_sampler_updated_none_devolve_503_independentemente_do_uptime(self):
        class FakeConn:
            def __init__(self, path):
                self.req = io.BytesIO(f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
                self.resp = bytearray()

            def makefile(self, *_a, **_kw):
                return self.req

            def sendall(self, data):
                self.resp.extend(data)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = {
                "node": "monitor",
                "interfaces": ["eth0"],
                "bandwidth_bps": {"eth0": 10000000},
                "interval_seconds": 5,
                "results_dir": Path(tmp),
            }
            sampler = exporter.Sampler(cfg)
            handler = exporter.make_handler(sampler)

            for path in ("/metrics", "/healthz"):
                conn = FakeConn(path)
                handler(conn, ("127.0.0.1", 12345), object())
                self.assertIn(b"503", conn.resp)

            sampler.body, sampler.healthy, sampler.updated = b"qosi_ok 1\n", True, time.monotonic()
            conn = FakeConn("/metrics")
            handler(conn, ("127.0.0.1", 12345), object())
            self.assertIn(b"200", conn.resp)

    def test_collect_expoe_bandwidth_e_exclui_ctrl0(self):
        def fake_runner(args):
            return [_link("eth0"), _link("ctrl0")] if args[0] == "ip" else []

        with tempfile.TemporaryDirectory() as tmp:
            cfg = {
                "node": "monitor",
                "interfaces": [],
                "bandwidth_bps": {"eth0": 10000000},
                "interval_seconds": 5,
                "results_dir": Path(tmp),
            }
            body, ok = exporter.collect(cfg, runner=fake_runner)
            self.assertTrue(ok)
            self.assertIn('qosi_link_bandwidth_bits_per_second{interface="eth0",node="monitor"} 10000000', body)
            self.assertNotIn('interface="ctrl0"', body)

    def test_probe_comando_ping_paralelo_com_dscp(self):
        cmd_voip = probe.comando_ping("10.0.11.20", "voice", 60, usar_tos=True)
        self.assertIn("-Q", cmd_voip)
        self.assertIn("0xb8", cmd_voip)
        self.assertIn("58", cmd_voip)

        cmd_sem_tos = probe.comando_ping("10.0.11.20", "voice", 10, usar_tos=False)
        self.assertNotIn("-Q", cmd_sem_tos)

    def test_csv_e_tabela_resumo(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            results.save_record(
                {
                    "schema": 1, "source": "iperf3", "traffic_class": "voice",
                    "scenario": "qos-sim", "run": 1, "flow": "n1-VoIP",
                    "protocol": "UDP", "recorded_at": 1700000000.0,
                    "metrics": {
                        "throughput_bits_per_second": 64000.0,
                        "duration_seconds": 60.0,
                        "jitter_seconds": 0.002,
                        "packet_loss_ratio": 0.0,
                        "lost_packets": 0,
                        "packets": 3000,
                    },
                },
                pasta,
            )
            results.save_record(
                {
                    "schema": 1, "source": "ping", "traffic_class": "voice",
                    "scenario": "qos-sim", "run": 1, "flow": "n1-VoIP",
                    "protocol": "ICMP", "recorded_at": 1700000001.0,
                    "metrics": {"rtt_avg_seconds": 0.004, "icmp_packet_loss_ratio": 0.0},
                },
                pasta,
            )
            recs, invalid = results.load_records(pasta)
            self.assertEqual(invalid, 0)
            self.assertIn("64000.0", results.to_csv(recs))
            tabela = results.format_summary(recs)
            self.assertIn("qos-sim", tabela)
            self.assertIn("0.064", tabela)
            self.assertIn("4.00", tabela)

    def test_monitor_sh_sintaxe_e_exportacao_segura(self):
        script = MONITOR_DIR / "monitor.sh"
        check = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)

        # Testa numa cópia temporária que exportar preserva resumo.csv se houver JSON inválido
        with tempfile.TemporaryDirectory() as tmp:
            copia = Path(tmp) / "monitor"
            copia.mkdir()
            shutil.copy2(script, copia / "monitor.sh")
            shutil.copy2(MONITOR_DIR / "results.py", copia / "results.py")
            res_dir = copia / "results"
            res_dir.mkdir()
            csv_antigo = res_dir / "resumo.csv"
            csv_antigo.write_text("conteudo-anterior\n", encoding="utf-8")
            (res_dir / "corrompido.json").write_text("{invalido", encoding="utf-8")

            # Cria shim de sudo para correr sem privilégios durante o teste
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            sudo_shim = bin_dir / "sudo"
            sudo_shim.write_text("#!/bin/sh\nexec \"$@\"\n", encoding="utf-8")
            sudo_shim.chmod(0o755)
            env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}

            out = subprocess.run(["bash", str(copia / "monitor.sh"), "exportar"], env=env, capture_output=True, text=True)
            self.assertNotEqual(out.returncode, 0)
            self.assertEqual(csv_antigo.read_text(encoding="utf-8"), "conteudo-anterior\n")


if __name__ == "__main__":
    unittest.main()
