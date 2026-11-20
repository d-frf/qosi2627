"""Amostras sintéticas para verificar semântica; não são resultados do CORE."""

import copy
import io
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exporter
import results


def udp_document():
    # O emissor oferece 6 Mbit/s mas o recetor só obtém 4 Mbit/s.
    return {"start": {"test_start": {"protocol": "UDP"}}, "end": {
        "sum_sent": {"sender": True, "bits_per_second": 6000000, "seconds": 60},
        "sum_received": {"sender": False, "bits_per_second": 4000000, "seconds": 60,
                         "jitter_ms": 2.5, "lost_packets": 20, "packets": 1000}}}


def record(flow="n1-VoIP"):
    protocol, metrics = results.parse_iperf(udp_document())
    return {"schema": 1, "traffic_class": "voice", "scenario": "isolated", "run": 1,
            "flow": flow, "source": "iperf3", "protocol": protocol, "recorded_at": 1000,
            "metrics": metrics}


def link(name="eth0"):
    return {"ifname": name, "stats64": {"rx": {"bytes": 100, "packets": 2, "dropped": 0, "errors": 0},
                                       "tx": {"bytes": 80, "packets": 1, "dropped": 1, "errors": 0}}}


def config(directory):
    return {"node": "monitor", "interfaces": [], "bandwidth_bps": {},
            "results_dir": Path(directory), "interval_seconds": 5}


class ResultTests(unittest.TestCase):
    def test_udp_receiver_units_and_loss(self):
        protocol, metrics = results.parse_iperf(udp_document())
        self.assertEqual(protocol, "UDP")
        self.assertEqual(metrics["throughput_bits_per_second"], 4000000)
        self.assertEqual(metrics["jitter_seconds"], .0025)
        self.assertEqual(metrics["packet_loss_ratio"], .02)
        self.assertNotIn("tcp_retransmits", metrics)

    def test_older_receiver_json_supported(self):
        document = udp_document()
        document["end"]["sum"] = document["end"].pop("sum_received")
        self.assertEqual(results.parse_iperf(document)[1]["throughput_bits_per_second"], 4000000)

    def test_ambiguous_sender_summary_rejected(self):
        document = udp_document()
        del document["end"]["sum_received"]
        document["end"]["sum"] = {**document["end"]["sum_sent"], "jitter_ms": 0,
                                   "lost_packets": 0, "packets": 1000}
        with self.assertRaisesRegex(ValueError, "recetor"):
            results.parse_iperf(document)

    def test_server_output_fallback(self):
        original = udp_document()
        document = copy.deepcopy(original)
        del document["end"]["sum_received"]
        document["server_output_json"] = original
        self.assertEqual(results.parse_iperf(document)[1]["jitter_seconds"], .0025)

    def test_iperf39_zero_udp_summary_uses_receiver_intervals(self):
        # Formato 3.9: end.sum do servidor tem bytes/taxa a zero apesar de receber.
        # A taxa oferecida pelo cliente não pode substituir o débito recebido.
        document = udp_document()
        del document["end"]["sum_received"]
        document["start"]["test_start"]["target_bitrate"] = 64000
        document["intervals"] = [{"sum": {"sender": True, "bytes": 480000, "seconds": 60}}]
        receiver = {"sender": False, "bytes": 0, "bits_per_second": 0, "seconds": 60,
                    "jitter_ms": 2.5, "lost_packets": 200, "packets": 1000}
        document["server_output_json"] = {"end": {"sum": receiver}, "intervals": [
            {"sum": {"sender": False, "bytes": 100000, "seconds": 10, "omitted": True}},
            {"sum": {"sender": False, "bytes": 160000, "seconds": 20, "omitted": False}},
            {"sum": {"sender": False, "bytes": 80000, "seconds": 40, "omitted": False}},
        ]}
        metrics = results.parse_iperf(document)[1]
        self.assertEqual(metrics["throughput_bits_per_second"], 32000)
        self.assertEqual(metrics["packet_loss_ratio"], .2)
        self.assertEqual(metrics["jitter_seconds"], .0025)
        self.assertEqual(metrics["duration_seconds"], 60)
        self.assertEqual(receiver["bits_per_second"], 0)  # Não alterar o original.

    def test_zero_udp_summary_requires_receiver_byte_evidence(self):
        for intervals in ([], [{"sum": {"sender": True, "bytes": 480000}}],
                          [{"sum": {"sender": False, "bytes": 0}}]):
            document = udp_document()
            summary = document["end"].pop("sum_received")
            document["end"]["sum"] = {**summary, "bits_per_second": 0, "bytes": 0}
            document["intervals"] = intervals
            with self.subTest(intervals=intervals), self.assertRaisesRegex(ValueError, "recetor"):
                results.parse_iperf(document)

    def test_zero_throughput_allowed_when_all_udp_packets_are_lost(self):
        document = udp_document()
        summary = document["end"].pop("sum_received")
        document["end"]["sum"] = {**summary, "bits_per_second": 0, "lost_packets": 1000}
        metrics = results.parse_iperf(document)[1]
        self.assertEqual(metrics["throughput_bits_per_second"], 0)
        self.assertEqual(metrics["packet_loss_ratio"], 1)

    def test_tcp_retransmits_come_from_sender(self):
        document = {"start": {"test_start": {"protocol": "TCP"}}, "end": {
            "sum_received": {"bits_per_second": 1234, "seconds": 60, "sender": False},
            "sum_sent": {"bits_per_second": 2000, "seconds": 60, "retransmits": 7}}}
        metrics = results.parse_iperf(document)[1]
        self.assertEqual(metrics["throughput_bits_per_second"], 1234)
        self.assertEqual(metrics["tcp_retransmits"], 7)
        del document["end"]["sum_sent"]["retransmits"]
        self.assertNotIn("tcp_retransmits", results.parse_iperf(document)[1])

    def test_failed_reverse_and_nonfinite_tests_rejected(self):
        for mutation in ("error", "reverse", "nonfinite", "zero_duration", "bad_loss"):
            document = udp_document()
            if mutation == "error": document["error"] = "connection refused"
            if mutation == "reverse": document["start"]["test_start"]["reverse"] = 1
            if mutation == "nonfinite": document["end"]["sum_received"]["jitter_ms"] = math.nan
            if mutation == "zero_duration": document["end"]["sum_received"]["seconds"] = 0
            if mutation == "bad_loss": document["end"]["sum_received"]["lost_packets"] = 1001
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                results.parse_iperf(document)

    def test_ping_conversion_and_total_loss(self):
        text = "5 packets transmitted, 4 received, 20% packet loss\nrtt min/avg/max/mdev = 1.000/2.000/3.000/0.500 ms"
        protocol, metrics = results.parse_ping(text)
        self.assertEqual(protocol, "ICMP")
        self.assertEqual(metrics["rtt_avg_seconds"], .002)
        self.assertEqual(metrics["icmp_packet_loss_ratio"], .2)
        metrics = results.parse_ping("5 packets transmitted, 0 received, 100% packet loss")[1]
        self.assertEqual(metrics, {"icmp_packet_loss_ratio": 1})

    def test_distinct_flows_and_reimport(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            results.save_record(record("n1-VoIP"), path)
            results.save_record(record("n2-VoIP"), path)
            changed = record("n1-VoIP")
            changed["metrics"]["jitter_seconds"] = .005
            results.save_record(changed, path)
            records, invalid = results.load_records(path)
            self.assertEqual(len(records), 2)
            self.assertEqual(invalid, 0)
            self.assertIn("n2-VoIP", results.to_csv(records))
            self.assertEqual(next(r for r in records if r["flow"] == "n1-VoIP")["metrics"]["jitter_seconds"], .005)

    def test_bad_labels_and_corrupt_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            bad = record("../../outside")
            with self.assertRaises(ValueError): results.save_record(bad, path)
            (path / "broken.json").write_text("unfinished {")
            (path / "wrong-type.json").write_text("[]")
            (path / "partial.tmp").write_text("unfinished {")
            self.assertEqual(results.load_records(path), ([], 2))


class ExporterTests(unittest.TestCase):
    def test_empty_tc_class_output_is_success_without_inventing_class_metrics(self):
        def run(args, **kwargs):
            self.assertTrue(kwargs["check"])
            if args[0] == "ip":
                output = json.dumps([link()])
            elif "class" in args:
                output = ""
            else:
                output = "[]"
            return subprocess.CompletedProcess(args, 0, stdout=output, stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(exporter.subprocess, "run", side_effect=run):
                body, healthy = exporter.collect(config(directory))
        self.assertTrue(healthy)
        self.assertIn('qosi_collector_success{collector="class",interface="eth0",node="monitor"} 1', body)
        self.assertNotIn('object="class"', body)

    def test_empty_output_of_other_collectors_is_still_an_error(self):
        cases = [(["ip", "-j", "-s", "link", "show"], ""),
                 (["tc", "-j", "-s", "qdisc", "show", "dev", "eth0"], ""),
                 (["tc", "-j", "-s", "class", "show", "dev", "eth0"], "unexpected warning")]
        for args, stderr in cases:
            with self.subTest(args=args, stderr=stderr):
                completed = subprocess.CompletedProcess(args, 0, stdout="", stderr=stderr)
                with patch.object(exporter.subprocess, "run", return_value=completed):
                    with self.assertRaises(ValueError):
                        exporter.command_json(args)

    def test_tc_class_failures_and_malformed_output_are_not_ignored(self):
        args = ["tc", "-j", "-s", "class", "show", "dev", "eth0"]
        with patch.object(exporter.subprocess, "run", side_effect=subprocess.CalledProcessError(1, args)):
            with self.assertRaises(subprocess.CalledProcessError):
                exporter.command_json(args)
        for output in ("{broken", "{}", "class htb 1:1 root"):
            with self.subTest(output=output):
                completed = subprocess.CompletedProcess(args, 0, stdout=output, stderr="")
                with patch.object(exporter.subprocess, "run", return_value=completed):
                    with self.assertRaises(ValueError):
                        exporter.command_json(args)

    def test_package_entry_points(self):
        root = Path(__file__).resolve().parents[2]
        for module in ("monitor.exporter", "monitor.probe", "monitor.results"):
            with self.subTest(module=module):
                output = subprocess.run([sys.executable, "-B", "-m", module, "--help"],
                                        cwd=root, capture_output=True, text=True, timeout=5)
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertIn("usage:", output.stdout)

    def test_http_handler_in_memory(self):
        class Connection:
            def __init__(self, path):
                self.request = io.BytesIO(f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
                self.response = bytearray()
            def makefile(self, *_args, **_kwargs): return self.request
            def sendall(self, data): self.response.extend(data)

        with tempfile.TemporaryDirectory() as directory:
            sampler = exporter.Sampler(config(directory))
            sampler.body, sampler.healthy, sampler.updated = b"qosi_example 1\n", True, time.monotonic()
            handler = exporter.make_handler(sampler)
            for path, status in (("/metrics", 200), ("/healthz", 200), ("/unknown", 404)):
                connection = Connection(path)
                handler(connection, ("127.0.0.1", 12345), object())
                self.assertIn(f"HTTP/1.0 {status}".encode(), connection.response)
                if path == "/metrics":
                    self.assertIn(b"version=0.0.4", connection.response)
                    self.assertTrue(connection.response.endswith(sampler.body))
            sampler.healthy = False
            connection = Connection("/healthz")
            handler(connection, ("127.0.0.1", 12345), object())
            self.assertIn(b"503", connection.response)
            sampler.updated = 0
            connection = Connection("/metrics")
            handler(connection, ("127.0.0.1", 12345), object())
            self.assertIn(b"503", connection.response)

    def test_management_interfaces_excluded(self):
        links = [link("lo"), link("ctrl0"), link("eth0"), link("eth1")]
        self.assertEqual([r["ifname"] for r in exporter.selected_links(links, [])], ["eth0", "eth1"])
        with self.assertRaises(ValueError): exporter.selected_links(links, ["eth9"])

    def test_unknown_capacity_omitted_and_directions_preserved(self):
        metrics = exporter.Metrics()
        exporter.add_links(metrics, [link()], "monitor", {})
        body = metrics.render()
        self.assertNotIn("bandwidth", body)
        self.assertIn('direction="rx",interface="eth0",node="monitor"} 100', body)
        self.assertIn('direction="tx",interface="eth0",node="monitor"} 80', body)
        metrics = exporter.Metrics()
        exporter.add_links(metrics, [link()], "monitor", {"eth0": 5000000})
        self.assertIn('qosi_link_bandwidth_bits_per_second{interface="eth0",node="monitor"} 5000000', metrics.render())

    def test_tc_hierarchy_is_not_summed(self):
        metrics = exporter.Metrics()
        exporter.add_tc(metrics, [{"kind": "htb", "handle": "1:", "root": True, "drops": 3,
                                   "overlimits": 10, "backlog": 2400, "qlen": 2},
                                  {"kind": "fq_codel", "handle": "10:", "parent": "1:1", "drops": 3}],
                        "monitor", "eth0", "qdisc")
        body = metrics.render()
        samples = [line for line in body.splitlines() if line.startswith("qosi_tc_drops_total{")]
        self.assertEqual(len(samples), 2)
        self.assertIn('parent="1:1"', body)
        self.assertIn("qosi_tc_backlog_bytes", body)
        self.assertNotIn("qosi_test_packet_loss_ratio", body)

    def test_failed_collectors_do_not_invent_counters(self):
        def failed(_): raise FileNotFoundError("ip is missing")
        with tempfile.TemporaryDirectory() as directory, self.assertLogs("qosi.monitor", level="WARNING"):
            body, healthy = exporter.collect(config(directory), failed)
        self.assertFalse(healthy)
        self.assertIn('qosi_collector_success{collector="interfaces",node="monitor"} 0', body)
        self.assertNotIn("qosi_interface_bytes_total", body)

    def test_complete_snapshot_and_missing_result_removed(self):
        def runner(args):
            return [link(), link("ctrl0")] if args[0] == "ip" else []
        with tempfile.TemporaryDirectory() as directory:
            path = results.save_record(record(), Path(directory))
            body, healthy = exporter.collect(config(directory), runner)
            self.assertTrue(healthy)
            self.assertIn("qosi_test_jitter_seconds", body)
            self.assertNotIn('interface="ctrl0"', body)
            path.unlink()
            body, _ = exporter.collect(config(directory), runner)
            self.assertNotIn("qosi_test_jitter_seconds", body)

    def test_config_rejects_zero_capacity_and_duplicate_interfaces(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "exporter.json"
            for value in ({"bandwidth_bps": {"eth0": 0}}, {"interfaces": ["eth0", "eth0"]}):
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError): exporter.read_config(path)

    def test_prometheus_labels_and_families(self):
        metrics = exporter.Metrics()
        metrics.add("first", 1, {"flow": 'a"b\\c\nd'})
        metrics.add("second", 2)
        metrics.add("first", 3, {"flow": "other"})
        body = metrics.render()
        self.assertIn('flow="a\\"b\\\\c\\nd"', body)
        self.assertEqual(body.count("# TYPE first "), 1)
        self.assertLess(body.index('flow="other"'), body.index("# TYPE second"))

    def test_http_metrics_readiness_and_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            sampler = exporter.Sampler(config(directory))
            sampler.body = b"qosi_example 1\n"
            sampler.healthy, sampler.updated = True, time.monotonic()
            try:
                server = exporter.make_server(("127.0.0.1", 0), sampler)
            except PermissionError:
                self.skipTest("sandbox impede abrir localhost; executar o teste na VM")
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base + "/metrics", timeout=2) as response:
                    self.assertIn("version=0.0.4", response.headers["Content-Type"])
                    self.assertEqual(response.read(), b"qosi_example 1\n")
                with urlopen(base + "/healthz", timeout=2) as response:
                    self.assertEqual(response.status, 200)
                sampler.healthy = False
                with self.assertRaises(HTTPError) as caught:
                    urlopen(base + "/healthz", timeout=2)
                self.assertEqual(caught.exception.code, 503)
                sampler.updated = 0
                with self.assertRaises(HTTPError) as caught:
                    urlopen(base + "/metrics", timeout=2)
                self.assertEqual(caught.exception.code, 503)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
