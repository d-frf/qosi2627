#!/usr/bin/env python3
"""Exportador Prometheus para executar no namespace do router monitor (Linux)."""

import argparse
import json
import logging
import math
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from .results import load_records
else:
    from results import load_records

LOG = logging.getLogger("qosi.monitor")
IFACE = re.compile(r"^[A-Za-z0-9_.:-]{1,15}$")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("métrica não numérica")
    if not math.isfinite(value) or value < 0:
        raise ValueError("métrica negativa ou não finita")
    return value


class Metrics:
    def __init__(self):
        self.families = {}
        self.series = set()

    def add(self, name, value, labels=None, kind="gauge"):
        value = number(value)
        labels = labels or {}
        key = (name, tuple(sorted(labels.items())))
        if key in self.series:
            raise ValueError(f"série repetida: {key}")
        self.series.add(key)
        if name not in self.families:
            self.families[name] = (kind, [])
        def escape(text):
            return str(text).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        suffix = "{" + ",".join(f'{k}="{escape(v)}"' for k, v in sorted(labels.items())) + "}" if labels else ""
        self.families[name][1].append(f"{name}{suffix} {value}")

    def render(self):
        lines = []
        for name, (kind, samples) in self.families.items():
            lines.extend([f"# HELP {name} QoSI measurement; see monitor/README.md for units and interpretation.",
                          f"# TYPE {name} {kind}", *samples])
        return "\n".join(lines) + "\n"


def command_json(args):
    result = subprocess.run(args, check=True, capture_output=True, text=True, timeout=2)
    # tc 5.15 pode terminar sem saída, em vez de [], quando não há classes.
    # Aceitar apenas esta consulta bem-sucedida, sem mensagens em stderr.
    if (args[:6] == ["tc", "-j", "-s", "class", "show", "dev"]
            and not result.stdout.strip() and not result.stderr.strip()):
        return []
    value = json.loads(result.stdout)
    if not isinstance(value, list):
        raise ValueError(f"resposta inesperada de {args[0]}")
    return value


def read_config(path):
    config = json.loads(path.read_text())
    if not isinstance(config, dict):
        raise ValueError("esperado um objeto de configuração JSON")
    node = config.get("node", "monitor")
    interfaces = config.get("interfaces", [])
    capacities = config.get("bandwidth_bps", {})
    if not isinstance(node, str) or not node or not isinstance(interfaces, list) or not isinstance(capacities, dict):
        raise ValueError("configuração inválida")
    if any(not isinstance(i, str) or not IFACE.fullmatch(i) for i in interfaces + list(capacities)):
        raise ValueError("nome de interface inválido")
    if len(interfaces) != len(set(interfaces)):
        raise ValueError("interfaces repetidas")
    for value in capacities.values():
        if number(value) == 0:
            raise ValueError("omitir capacidades desconhecidas; indicar apenas valores positivos em bit/s")
    interval = number(config.get("interval_seconds", 5))
    if interval < 1:
        raise ValueError("interval_seconds deve ser pelo menos 1")
    result_path = Path(config.get("results_dir", "results"))
    if not result_path.is_absolute():
        result_path = path.resolve().parent / result_path
    return {**config, "node": node, "interfaces": interfaces, "bandwidth_bps": capacities,
            "interval_seconds": interval, "results_dir": result_path}


def selected_links(links, configured):
    """Excluir lo/ctrl0 e outras interfaces de gestão quando a seleção é automática."""
    indexed = {item["ifname"]: item for item in links}
    names = configured or sorted(name for name in indexed if re.fullmatch(r"eth\d+", name))
    if not names:
        raise ValueError("sem interfaces eth*: configurar interfaces explicitamente")
    missing = set(names) - indexed.keys()
    if missing:
        raise ValueError(f"interfaces inexistentes: {sorted(missing)}")
    return [indexed[name] for name in names]


def add_links(metrics, links, node, capacities):
    for link in links:
        interface = link["ifname"]
        labels = {"node": node, "interface": interface}
        stats = link.get("stats64", link.get("stats"))
        if not isinstance(stats, dict):
            raise ValueError(f"sem contadores para {interface}")
        for direction in ("rx", "tx"):
            for field in ("bytes", "packets", "dropped", "errors"):
                metrics.add(f"qosi_interface_{field}_total", stats[direction][field],
                            {**labels, "direction": direction}, "counter")
        if interface in capacities:
            metrics.add("qosi_link_bandwidth_bits_per_second", capacities[interface], labels)


def add_tc(metrics, items, node, interface, object_type):
    """Ler apenas: não instala nem substitui qdiscs/classes do grupo."""
    for item in items:
        labels = {"node": node, "interface": interface, "object": object_type,
                  "handle": str(item.get("handle", "none")), "kind": str(item.get("kind", "unknown")),
                  "parent": str(item.get("parent", "root" if item.get("root") else "none"))}
        for field in ("bytes", "packets", "drops", "overlimits", "requeues"):
            if field in item:
                metrics.add(f"qosi_tc_{field}_total", item[field], labels, "counter")
        # iproute2 expõe backlog (bytes) e qlen (pacotes) no JSON estatístico.
        for field, unit in (("backlog", "bytes"), ("qlen", "packets")):
            if field in item:
                metrics.add(f"qosi_tc_backlog_{unit}", item[field], labels)


def collect(config, runner=command_json):
    metrics = Metrics()
    node = config["node"]
    interface_ok = False
    links = []
    try:
        links = selected_links(runner(["ip", "-j", "-s", "link", "show"]), config["interfaces"])
        add_links(metrics, links, node, config["bandwidth_bps"])
        interface_ok = True
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        LOG.warning("interfaces: %s", exc)
    metrics.add("qosi_collector_success", int(interface_ok), {"node": node, "collector": "interfaces"})
    for link in links:
        interface = link["ifname"]
        for object_type in ("qdisc", "class"):
            success = False
            try:
                items = runner(["tc", "-j", "-s", object_type, "show", "dev", interface])
                add_tc(metrics, items, node, interface, object_type)
                success = True
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                LOG.warning("tc %s %s: %s", object_type, interface, exc)
            metrics.add("qosi_collector_success", int(success),
                        {"node": node, "collector": object_type, "interface": interface})
    records, errors = load_records(config["results_dir"])
    metrics.add("qosi_result_files_invalid", errors, {"node": node})
    for record in records:
        labels = {"node": node, **{key: str(record[key]) for key in ("traffic_class", "scenario", "run", "flow", "source", "protocol")}}
        for key, value in record["metrics"].items():
            metrics.add(f"qosi_test_{key}", value, labels)
        metrics.add("qosi_test_recorded_timestamp_seconds", record["recorded_at"], labels)
    metrics.add("qosi_snapshot_timestamp_seconds", time.time(), {"node": node})
    return metrics.render(), interface_ok


class Sampler:
    def __init__(self, config):
        self.config = config
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.body = ""
        self.healthy = False
        self.updated = 0

    def sample(self):
        try:
            body, healthy = collect(self.config)
        except Exception:
            LOG.exception("falha na recolha")
            # Não voltar a servir valores antigos como se fossem uma amostra nova.
            body, healthy = 'qosi_collector_success{collector="interfaces"} 0\n', False
        with self.lock:
            self.body, self.healthy, self.updated = body.encode(), healthy, time.monotonic()

    def run(self):
        while not self.stop.wait(self.config["interval_seconds"]):
            self.sample()


def make_handler(sampler):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with sampler.lock:
                fresh = time.monotonic() - sampler.updated < sampler.config["interval_seconds"] * 4 + 2
                body, healthy = sampler.body, sampler.healthy and fresh
            if self.path == "/metrics":
                status = 200 if fresh else 503
                content_type = "text/plain; version=0.0.4; charset=utf-8"
            elif self.path == "/healthz":
                status, body, content_type = (200 if healthy else 503), (b"ok\n" if healthy else b"unhealthy\n"), "text/plain"
            else:
                status, body, content_type = 404, b"not found\n", "text/plain"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            LOG.debug(fmt, *args)
    return Handler


def make_server(address, sampler):
    return ThreadingHTTPServer(address, make_handler(sampler))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("exporter.json"))
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--once", action="store_true", help="mostrar uma amostra, sem abrir HTTP")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = read_config(args.config)
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    if args.once:
        body, healthy = collect(config)
        print(body, end="")
        return 0 if healthy else 1
    sampler = Sampler(config)
    sampler.sample()
    server = make_server((args.listen, args.port), sampler)
    worker = threading.Thread(target=sampler.run, daemon=True)
    worker.start()
    LOG.info("nó=%s HTTP=%s:%s", config["node"], args.listen, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sampler.stop.set()
        server.server_close()
        worker.join(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
