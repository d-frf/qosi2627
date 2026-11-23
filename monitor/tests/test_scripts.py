"""Verificar a orquestração sem Docker, privilégios ou uma sessão CORE real."""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        # Um caminho com espaços deve funcionar nos terminais dos colegas.
        self.monitor = self.root / "projeto com espacos" / "monitor"
        self.monitor.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.jsonl"
        source = Path(__file__).resolve().parents[1]
        for name in ("vm.sh", "servidor.sh", "testar.sh", "results.py",
                     "configure_target.py", "exporter.json"):
            shutil.copyfile(source / name, self.monitor / name)
        (self.monitor / "prometheus").mkdir()
        (self.monitor / "prometheus/targets.json").write_text("[]\n")
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "HOME": str(self.root), "CALL_LOG": str(self.log),
                    "NODE_ADDRESS": "10.0.1.20", "CORE_CTRL": "0",
                    "PROMETHEUS_WAIT_SECONDS": "0"}
        for key in ("SUDO_USER", "SUDO_UID", "SUDO_GID"):
            self.env.pop(key, None)
        self.program("uname", 'print("Linux")')
        self.program("ip", '''
if "link" in sys.argv:
    sys.exit(0 if os.environ["CORE_CTRL"] == "1" else 1)
print("1: eth0 inet " + os.environ["NODE_ADDRESS"] + "/24 scope global eth0")
''')
        self.program("sudo", 'os.execvp(sys.argv[1], sys.argv[1:])')
        self.program("chown", "pass")
        self.program("ping", 'sys.exit(int(os.environ.get("PING_FAIL", "0")))', log=True)
        self.program("iperf3", "pass", log=True)
        self.program("docker", "pass", log=True)
        self.program("sleep", "pass")
        self.program("curl", '''
url = sys.argv[-1]
if os.environ.get("CURL_FAIL"):
    sys.exit(22)
if url.endswith("/healthz"):
    print("ok")
elif url.endswith("/metrics"):
    print(os.environ["METRICS"])
else:
    if os.environ.get("API_UNAVAILABLE"):
        sys.exit(7)
    if os.environ.get("API_MALFORMED"):
        print("not-json")
        sys.exit(0)
    if os.environ.get("API_STARTING"):
        with open(os.environ["CALL_LOG"]) as f:
            requests = [json.loads(line) for line in f]
        count = sum(row[0] == "curl" and row[-1].endswith("/api/v1/targets")
                    for row in requests)
        if count == 1:
            sys.exit(7)  # O contentor arrancou, mas a porta ainda não está aberta.
        if count == 2:
            print(json.dumps({"status": "success", "data": {"activeTargets": []}}))
            sys.exit(0)  # A descoberta do alvo ainda não ocorreu.
        if count == 3:
            print(json.dumps({"status": "success", "data": {"activeTargets": [{
                "scrapeUrl": "http://172.31.250.14:9100/metrics", "health": "unknown"
            }]}}))
            sys.exit(0)  # A primeira recolha ainda não ocorreu.
    print(json.dumps({"status": "success", "data": {"activeTargets": [{
        "scrapeUrl": "http://172.31.250.14:9100/metrics", "health": "up"
    }]}}))
''', log=True)
        self.program("probe.py", '''
if os.environ.get("FAIL_CLASS") in sys.argv:
    sys.exit(1)
''', path=self.monitor / "probe.py", log=True)
        # probe.py é chamado através de python3; o interpretador real fica no PATH.

    def program(self, name, body, path=None, log=False):
        path = path or self.bin / name
        header = f"#!{sys.executable}\nimport json, os, sys\n"
        if log:
            header += ("with open(os.environ['CALL_LOG'], 'a') as f:\n"
                       "    f.write(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]) + '\\n')\n")
        path.write_text(header + body.strip() + "\n")
        path.chmod(0o755)

    def run_script(self, script, *args):
        return subprocess.run(["bash", str(self.monitor / script), *args], env=self.env,
                              cwd=self.root, text=True, capture_output=True, timeout=20)

    def calls(self, command):
        rows = [json.loads(row) for row in self.log.read_text().splitlines()] if self.log.exists() else []
        return [row for row in rows if row[0] == command]

    def valid_metrics(self):
        lines = ['qosi_collector_success{collector="interfaces",node="monitor"} 1']
        lines += [f'qosi_collector_success{{collector="{kind}",interface="eth{i}",node="monitor"}} 1'
                  for i in range(4) for kind in ("qdisc", "class")]
        return "\n".join([*lines, "qosi_result_files_invalid 0"])

    def test_rejects_wrong_receiver_before_starting_iperf(self):
        result = self.run_script("servidor.sh", "voip")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("10.0.11.20", result.stderr)
        self.assertEqual(self.calls("iperf3"), [])

    def test_server_binds_only_receiver_data_address(self):
        self.env["NODE_ADDRESS"] = "10.0.11.20"
        result = self.run_script("servidor.sh", "voip")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls("iperf3"), [["iperf3", "-s", "-B", "10.0.11.20", "-p", "5201", "-J"]])

    def test_refuses_existing_raw_before_any_probe(self):
        raw = self.monitor / "results/raw"
        raw.mkdir(parents=True)
        original = raw / "campaign--data--3--n1-Dados-iperf.json"
        original.write_text("evidencia anterior")
        result = self.run_script("testar.sh", "--cenario", "campaign")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Já existe", result.stderr)
        self.assertEqual(original.read_text(), "evidencia anterior")
        self.assertEqual(self.calls("probe.py"), [])
        self.assertEqual(self.calls("ping"), [])

    def test_runs_three_profiles_per_repetition_with_correct_destinations(self):
        result = self.run_script("testar.sh", "--cenario", "campaign", "--inicio", "2",
                                 "--repeticoes", "2", "--duracao", "10")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls("probe.py")
        self.assertEqual(len(calls), 6)
        expected = [("voice", "VoIP", "10.0.11.20"), ("video", "Video", "10.0.9.20"),
                    ("data", "Dados", "10.0.10.20")]
        for i, call in enumerate(calls):
            flags = dict(zip(call[1::2], call[2::2]))
            profile, receiver, destination = expected[i % 3]
            self.assertEqual(flags, {"--destination": destination, "--traffic-class": profile,
                "--flow": f"n1-{receiver}", "--scenario": "campaign", "--run": str(2+i//3), "--duration": "10"})

    def test_probe_failure_stops_before_later_profiles(self):
        self.env["FAIL_CLASS"] = "video"
        result = self.run_script("testar.sh", "--cenario", "campaign")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls("probe.py")), 2)

    def test_rejects_wrong_source_and_invalid_options_without_probes(self):
        for args in (("--emissor", "n2"), ("--repeticoes", "0"), ("--inicio", "08"),
                     ("--duracao", "3601"), ("--cenario", "bad/name")):
            with self.subTest(args=args):
                self.assertNotEqual(self.run_script("testar.sh", *args).returncode, 0)
        self.assertEqual(self.calls("probe.py"), [])

    def test_vm_actions_refuse_core_node(self):
        self.env["CORE_CTRL"] = "1"
        result = self.run_script("vm.sh", "iniciar", "172.31.250.14")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls("docker"), [])
        self.assertEqual((self.monitor / "prometheus/targets.json").read_text(), "[]\n")

    def test_unreachable_exporter_does_not_change_target_or_start_compose(self):
        self.env["CURL_FAIL"] = "1"
        result = self.run_script("vm.sh", "iniciar", "172.31.250.14")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls("docker"), [])
        self.assertEqual((self.monitor / "prometheus/targets.json").read_text(), "[]\n")

    def test_failed_csv_import_preserves_previous_summary(self):
        results = self.monitor / "results"
        results.mkdir()
        (results / "bad.json").write_text("{}")
        csv = results / "resumo.csv"
        csv.write_text("resumo anterior\n")
        result = self.run_script("vm.sh", "exportar")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(csv.read_text(), "resumo anterior\n")
        self.assertEqual(list(results.glob(".resumo-*")), [])

    def test_verification_requires_all_collectors(self):
        lines = ['qosi_collector_success{collector="interfaces",node="monitor"} 1']
        lines += [f'qosi_collector_success{{collector="{kind}",interface="eth{i}",node="monitor"}} 1'
                  for i in range(4) for kind in ("qdisc", "class")]
        self.env["METRICS"] = "\n".join([*lines[:-1], "qosi_result_files_invalid 0"])
        self.assertNotEqual(self.run_script("vm.sh", "verificar", "172.31.250.14").returncode, 0)
        self.env["METRICS"] = "\n".join([*lines, "qosi_result_files_invalid 0"])
        result = self.run_script("vm.sh", "verificar", "172.31.250.14")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("alvo UP", result.stdout)

    def test_archive_preserves_raw_and_summary_and_existing_archives(self):
        raw = self.monitor / "results/raw"
        raw.mkdir(parents=True)
        (raw / "original.json").write_text("original do ensaio")
        previous = self.root / "Downloads/monitor-resultados-anterior.tar.gz"
        previous.parent.mkdir()
        previous.write_bytes(b"arquivo anterior")
        result = self.run_script("vm.sh", "guardar")
        self.assertEqual(result.returncode, 0, result.stderr)
        archives = [p for p in previous.parent.glob("*.tar.gz") if p != previous]
        self.assertEqual(len(archives), 1)
        self.assertEqual(previous.read_bytes(), b"arquivo anterior")
        with tarfile.open(archives[0]) as archive:
            self.assertIn("results/resumo.csv", archive.getnames())
            self.assertEqual(archive.extractfile("results/raw/original.json").read(), b"original do ensaio")

    def test_verification_waits_for_api_discovery_and_first_scrape(self):
        self.env.update(METRICS=self.valid_metrics(), API_STARTING="1", PROMETHEUS_WAIT_SECONDS="5")
        result = self.run_script("vm.sh", "verificar", "172.31.250.14")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Prometheus: alvo UP", result.stdout)
        self.assertEqual(sum(row[-1].endswith("/api/v1/targets") for row in self.calls("curl")), 4)
        self.assertNotIn("Traceback", result.stderr)

    def test_unavailable_api_times_out_without_json_traceback(self):
        self.env.update(METRICS=self.valid_metrics(), API_UNAVAILABLE="1")
        result = self.run_script("vm.sh", "verificar", "172.31.250.14")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("API do Prometheus não responde", result.stderr)
        self.assertIn("logs --tail=50 prometheus", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("alvo UP\n", result.stdout)

    def test_malformed_api_json_has_a_clear_error(self):
        self.env.update(METRICS=self.valid_metrics(), API_MALFORMED="1")
        result = self.run_script("vm.sh", "verificar", "172.31.250.14")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resposta JSON inválida", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
