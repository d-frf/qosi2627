"""Testes unitários autónomos da VNF de Monitorização."""

import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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

    def test_collect_expoe_bandwidth_e_exclui_ctrl0(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {
                "node": "monitor",
                "interfaces": [],
                "bandwidth_bps": {"eth0": 10000000},
                "results_dir": Path(tmp),
            }
            body = exporter.collect(cfg, listar_links=lambda: [_link("eth0"), _link("ctrl0")])
            self.assertIn('qosi_link_bandwidth_bits_per_second{interface="eth0",node="monitor"} 10000000', body)
            self.assertNotIn('interface="ctrl0"', body)

    def test_http_handler_metrics_healthz_e_404(self):
        class FakeConn:
            def __init__(self, path):
                self.req = io.BytesIO(f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
                self.resp = bytearray()

            def makefile(self, *_a, **_kw):
                return self.req

            def sendall(self, data):
                self.resp.extend(data)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"node": "monitor", "interfaces": ["eth0"], "bandwidth_bps": {}, "results_dir": Path(tmp)}
            handler = exporter.make_handler(cfg, listar_links=lambda: [_link("eth0")])

            for path, codigo in (("/metrics", b"200"), ("/healthz", b"200"), ("/invalido", b"404")):
                conn = FakeConn(path)
                handler(conn, ("127.0.0.1", 12345), object())
                self.assertIn(codigo, conn.resp)

    def test_probe_comando_ping_paralelo_com_dscp(self):
        cmd = probe.comando_ping("10.0.13.20", "voice", 60, usar_tos=True)
        self.assertIn("-Q", cmd)
        self.assertIn("0xb8", cmd)
        self.assertIn("58", cmd)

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
            recs = results.load_records(pasta)
            self.assertEqual(len(recs), 2)
            self.assertIn("64000.0", results.to_csv(recs))
            tabela = results.format_summary(recs)
            self.assertIn("qos-sim", tabela)
            self.assertIn("0.064", tabela)
            self.assertIn("4.00", tabela)

    def test_monitor_sh_sintaxe(self):
        check = subprocess.run(["bash", "-n", str(MONITOR_DIR / "monitor.sh")], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)


if __name__ == "__main__":
    unittest.main()
