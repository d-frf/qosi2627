#!/usr/bin/env python3
"""Exportador Prometheus para o router monitor (estatísticas de interfaces, tc e ensaios)."""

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


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("métrica inválida")
    return value


class Metrics:
    """Constrói texto no formato de exposição do Prometheus."""

    def __init__(self):
        self.families = {}

    def add(self, name, value, labels=None, kind="gauge"):
        value = _number(value)
        labels = labels or {}
        if name not in self.families:
            self.families[name] = (kind, [])
        if labels:
            parts = []
            for key, val in sorted(labels.items()):
                escaped = str(val).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
                parts.append(f'{key}="{escaped}"')
            suffix = "{" + ",".join(parts) + "}"
        else:
            suffix = ""
        self.families[name][1].append(f"{name}{suffix} {value}")

    def render(self):
        lines = []
        for name, (kind, samples) in self.families.items():
            lines.append(f"# TYPE {name} {kind}")
            lines.extend(samples)
        return "\n".join(lines) + "\n"


def command_json(args):
    result = subprocess.run(args, check=True, capture_output=True, text=True, timeout=2)
    # Compatibilidade com iproute2 5.15: tc class sem classes termina com saída vazia.
    if (
        args[:6] == ["tc", "-j", "-s", "class", "show", "dev"]
        and not result.stdout.strip()
        and not result.stderr.strip()
    ):
        return []
    data = json.loads(result.stdout)
    if not isinstance(data, list):
        raise ValueError(f"resposta JSON inesperada de {args[0]}")
    return data


def read_config(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("configuração JSON inválida")
    node = raw.get("node", "monitor")
    interfaces = raw.get("interfaces", [])
    capacities = raw.get("bandwidth_bps", {})
    interval = _number(raw.get("interval_seconds", 5))
    if interval < 1:
        raise ValueError("interval_seconds deve ser >= 1")
    for val in capacities.values():
        if _number(val) == 0:
            raise ValueError("capacidades em bandwidth_bps devem ser positivas")
    results_dir = Path(raw.get("results_dir", "results"))
    if not results_dir.is_absolute():
        results_dir = Path(path).resolve().parent / results_dir
    return {
        "node": node,
        "interfaces": interfaces,
        "bandwidth_bps": capacities,
        "interval_seconds": interval,
        "results_dir": results_dir,
    }


def selected_links(links, configured):
    indexed = {item["ifname"]: item for item in links}
    names = configured or sorted(name for name in indexed if re.fullmatch(r"eth\d+", name))
    missing = set(names) - indexed.keys()
    if not names or missing:
        raise ValueError(f"interfaces indisponíveis: {sorted(missing)}")
    return [indexed[name] for name in names]


def add_links(metrics, links, node, capacities):
    for link in links:
        iface = link["ifname"]
        labels = {"node": node, "interface": iface}
        stats = link.get("stats64") or link.get("stats")
        if not isinstance(stats, dict):
            raise ValueError(f"sem estatísticas para {iface}")
        for direction in ("rx", "tx"):
            for field in ("bytes", "packets", "dropped", "errors"):
                metrics.add(
                    f"qosi_interface_{field}_total",
                    stats[direction][field],
                    {**labels, "direction": direction},
                    kind="counter",
                )
        if iface in capacities:
            metrics.add("qosi_link_bandwidth_bits_per_second", capacities[iface], labels)


def add_tc(metrics, items, node, iface, object_type):
    for item in items:
        labels = {
            "node": node,
            "interface": iface,
            "object": object_type,
            "handle": str(item.get("handle", "none")),
            "kind": str(item.get("kind", "unknown")),
            "parent": str(item.get("parent", "root" if item.get("root") else "none")),
        }
        for field in ("bytes", "packets", "drops", "overlimits"):
            if field in item:
                metrics.add(f"qosi_tc_{field}_total", item[field], labels, kind="counter")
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
        iface = link["ifname"]
        for obj in ("qdisc", "class"):
            ok = False
            try:
                add_tc(metrics, runner(["tc", "-j", "-s", obj, "show", "dev", iface]), node, iface, obj)
                ok = True
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                LOG.warning("tc %s %s: %s", obj, iface, exc)
            metrics.add("qosi_collector_success", int(ok), {"node": node, "collector": obj, "interface": iface})

    records, invalid = load_records(config["results_dir"])
    metrics.add("qosi_result_files_invalid", invalid, {"node": node})
    for record in records:
        labels = {
            "node": node,
            **{k: str(record[k]) for k in ("traffic_class", "scenario", "run", "flow", "source", "protocol")},
        }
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
        self.body = b""
        self.healthy = False
        self.updated = None  # None indica que ainda não há amostra válida

    def is_fresh(self, now=None):
        if self.updated is None:
            return False
        now = time.monotonic() if now is None else now
        return (now - self.updated) < (self.config["interval_seconds"] * 4 + 2)

    def sample(self):
        try:
            body, healthy = collect(self.config)
            updated = time.monotonic()
        except Exception:
            LOG.exception("falha na recolha")
            body, healthy, updated = 'qosi_collector_success{collector="interfaces"} 0\n', False, None
        with self.lock:
            self.body = body.encode("utf-8")
            self.healthy = healthy
            self.updated = updated

    def run(self):
        while not self.stop.wait(self.config["interval_seconds"]):
            self.sample()


def make_handler(sampler):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with sampler.lock:
                fresh = sampler.is_fresh()
                body = sampler.body
                healthy = sampler.healthy and fresh

            if self.path == "/metrics":
                status = 200 if fresh else 503
                content_type = "text/plain; version=0.0.4; charset=utf-8"
            elif self.path == "/healthz":
                status = 200 if healthy else 503
                body = b"ok\n" if healthy else b"unhealthy\n"
                content_type = "text/plain"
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("exporter.json"))
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--once", action="store_true", help="imprime uma amostra e termina")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = read_config(args.config)

    if args.once:
        body, ok = collect(config)
        print(body, end="")
        return 0 if ok else 1

    sampler = Sampler(config)
    sampler.sample()
    server = ThreadingHTTPServer((args.listen, args.port), make_handler(sampler))
    worker = threading.Thread(target=sampler.run, daemon=True)
    worker.start()
    LOG.info("Exportador ativo em %s:%s (nó=%s)", args.listen, args.port, config["node"])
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
