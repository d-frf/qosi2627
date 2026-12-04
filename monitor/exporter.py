#!/usr/bin/env python3
"""Exportador Prometheus para o router monitor (interfaces de dados e resultados de ensaios)."""

import argparse
import json
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

if __package__:
    from .results import load_records
else:
    from results import load_records


class Metrics:
    """Constrói texto simples no formato de exposição do Prometheus."""

    def __init__(self):
        self.families = {}

    def add(self, name, value, labels=None, kind="gauge"):
        if name not in self.families:
            self.families[name] = (kind, [])
        if labels:
            pares = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
            linha = f"{name}{{{pares}}} {value}"
        else:
            linha = f"{name} {value}"
        self.families[name][1].append(linha)

    def render(self):
        linhas = []
        for name, (kind, amostras) in self.families.items():
            linhas.append(f"# TYPE {name} {kind}")
            linhas.extend(amostras)
        return "\n".join(linhas) + "\n"


def read_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    results_dir = Path(cfg.get("results_dir", "results"))
    if not results_dir.is_absolute():
        results_dir = Path(path).resolve().parent / results_dir
    return {
        "node": cfg.get("node", "monitor"),
        "interfaces": cfg.get("interfaces", []),
        "bandwidth_bps": cfg.get("bandwidth_bps", {}),
        "results_dir": results_dir,
    }


def ler_interfaces():
    out = subprocess.check_output(["ip", "-j", "-s", "link", "show"], text=True, timeout=2)
    return json.loads(out)


def collect(config, listar_links=ler_interfaces):
    """Recolhe contadores das interfaces de dados e resultados guardados em results/."""
    metrics = Metrics()
    node = config["node"]
    permitidas = set(config["interfaces"])

    for link in listar_links():
        iface = link["ifname"]
        # Se não houver lista explícita, usa apenas eth* (exclui lo e ctrl0).
        if permitidas and iface not in permitidas:
            continue
        if not permitidas and not iface.startswith("eth"):
            continue

        stats = link.get("stats64") or link.get("stats") or {}
        labels = {"node": node, "interface": iface}
        for sentido in ("rx", "tx"):
            if sentido not in stats:
                continue
            for campo in ("bytes", "packets", "dropped", "errors"):
                metrics.add(
                    f"qosi_interface_{campo}_total",
                    stats[sentido][campo],
                    {**labels, "direction": sentido},
                    kind="counter",
                )
        if iface in config["bandwidth_bps"]:
            metrics.add("qosi_link_bandwidth_bits_per_second", config["bandwidth_bps"][iface], labels)

    for registo in load_records(config["results_dir"]):
        labels = {
            "node": node,
            "traffic_class": registo["traffic_class"],
            "scenario": registo["scenario"],
            "run": str(registo["run"]),
            "flow": registo["flow"],
            "source": registo["source"],
            "protocol": registo["protocol"],
        }
        for chave, valor in registo["metrics"].items():
            metrics.add(f"qosi_test_{chave}", valor, labels)
        metrics.add("qosi_test_recorded_timestamp_seconds", registo["recorded_at"], labels)

    metrics.add("qosi_snapshot_timestamp_seconds", time.time(), {"node": node})
    return metrics.render()


def make_handler(config, listar_links=ler_interfaces):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/metrics":
                body = collect(config, listar_links).encode("utf-8")
                self._responder(200, "text/plain; version=0.0.4; charset=utf-8", body)
            elif self.path == "/healthz":
                self._responder(200, "text/plain", b"ok\n")
            else:
                self._responder(404, "text/plain", b"not found\n")

        def _responder(self, codigo, content_type, body):
            self.send_response(codigo)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass  # Evita poluir o log a cada scrape de 5 s

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("exporter.json"))
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--once", action="store_true", help="mostra uma amostra e termina")
    args = parser.parse_args()

    config = read_config(args.config)
    if args.once:
        print(collect(config), end="")
        return 0

    server = HTTPServer((args.listen, args.port), make_handler(config))
    print(f"Exportador ativo em {args.listen}:{args.port} (nó={config['node']})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
