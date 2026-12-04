#!/usr/bin/env python3
"""Leitura de resultados iperf3/ping, exportação CSV e tabela resumo comparativa."""

import argparse
from collections import defaultdict
import csv
import io
import json
import re
from statistics import mean
from pathlib import Path

METRICS = (
    "duration_seconds",
    "icmp_packet_loss_ratio",
    "jitter_seconds",
    "lost_packets",
    "packet_loss_ratio",
    "packets",
    "rtt_avg_seconds",
    "rtt_max_seconds",
    "rtt_mdev_seconds",
    "rtt_min_seconds",
    "tcp_retransmits",
    "throughput_bits_per_second",
)


def _recuperar_udp_iperf39(doc, summary):
    """Compatibilidade com iperf3 3.9: recupera throughput UDP pelos intervalos do recetor."""
    if summary["bits_per_second"] != 0 or summary["packets"] <= summary["lost_packets"]:
        return summary
    bytes_recebidos = sum(
        iv["sum"]["bytes"]
        for iv in doc.get("intervals", [])
        if iv.get("sum", {}).get("sender") is False and not iv["sum"].get("omitted")
    )
    duracao = summary["seconds"]
    if bytes_recebidos <= 0 or duracao <= 0:
        raise ValueError("resumo UDP inconsistente no JSON do recetor")
    return {**summary, "bytes": bytes_recebidos, "bits_per_second": bytes_recebidos * 8 / duracao}


def _resumo_recetor(doc, protocol):
    end = doc.get("end", {})
    if end.get("sum_received") and end["sum_received"].get("sender") is not True:
        return end["sum_received"]
    if protocol == "UDP" and end.get("sum", {}).get("sender") is False:
        return _recuperar_udp_iperf39(doc, end["sum"])
    if isinstance(doc.get("server_output_json"), dict):
        return _resumo_recetor(doc["server_output_json"], protocol)
    raise ValueError("sem resumo do recetor no JSON do iperf3")


def parse_iperf(doc):
    """Extrai métricas principais de um JSON do iperf3 (UDP ou TCP)."""
    if doc.get("error"):
        raise ValueError(f"erro iperf3: {doc['error']}")

    protocol = doc["start"]["test_start"]["protocol"]
    receiver = _resumo_recetor(doc, protocol)
    if receiver["seconds"] <= 0:
        raise ValueError("duração do ensaio inválida")

    metrics = {
        "throughput_bits_per_second": float(receiver["bits_per_second"]),
        "duration_seconds": float(receiver["seconds"]),
    }
    if protocol == "UDP":
        packets = int(receiver["packets"])
        lost = int(receiver["lost_packets"])
        if packets <= 0 or lost > packets:
            raise ValueError("contagem UDP inválida")
        metrics.update(
            jitter_seconds=float(receiver["jitter_ms"]) / 1000.0,
            packet_loss_ratio=lost / packets,
            lost_packets=lost,
            packets=packets,
        )
    else:
        sender = doc.get("end", {}).get("sum_sent", {})
        if "retransmits" in sender:
            metrics["tcp_retransmits"] = int(sender["retransmits"])
    return protocol, metrics


def parse_ping(text):
    """Extrai perda ICMP e RTT (em segundos) da saída do ping (LC_ALL=C)."""
    loss = re.search(r"([0-9.]+)% packet loss", text)
    if not loss:
        raise ValueError("sem resumo de ping")
    ratio = float(loss[1]) / 100.0
    metrics = {"icmp_packet_loss_ratio": ratio}

    rtt = re.search(
        r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = "
        r"([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+) ms",
        text,
    )
    if rtt:
        for nome, valor in zip(("min", "avg", "max", "mdev"), rtt.groups()):
            metrics[f"rtt_{nome}_seconds"] = float(valor) / 1000.0
    elif ratio < 1.0:
        raise ValueError("sem valores RTT no resumo de ping")
    return "ICMP", metrics


def save_record(record, directory):
    """Guarda um registo JSON na pasta results/."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    nome = "--".join(str(record[k]) for k in ("scenario", "traffic_class", "run", "flow", "source"))
    target = directory / f"{nome}.json"
    tmp = directory / f".{nome}.tmp"
    tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target


def load_records(directory):
    """Carrega todos os registos JSON válidos da pasta results/."""
    directory = Path(directory)
    if not directory.exists():
        return []
    records = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "metrics" in data:
                records.append(data)
        except (OSError, ValueError):
            continue
    return records


def to_csv(records):
    output = io.StringIO()
    fields = ["scenario", "traffic_class", "run", "flow", "source", "protocol", "recorded_at", *METRICS]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for reg in records:
        row = {k: reg[k] for k in fields if k in reg}
        row.update(reg["metrics"])
        writer.writerow(row)
    return output.getvalue()


def format_summary(records):
    """Formata uma tabela comparativa média por (cenário, classe)."""
    grupos = defaultdict(lambda: defaultdict(list))
    for reg in records:
        chave = (reg["scenario"], reg["traffic_class"])
        for campo in ("throughput_bits_per_second", "jitter_seconds", "packet_loss_ratio",
                      "rtt_avg_seconds", "tcp_retransmits"):
            if campo in reg["metrics"]:
                grupos[chave][campo].append(reg["metrics"][campo])

    def _fmt(vals, escala=1.0, casas=2):
        return f"{mean(vals) * escala:.{casas}f}" if vals else "-"

    cabecalho = (
        f"{'Cenário':<24} {'Classe':<8} {'Throughput (Mbps)':>17} "
        f"{'Jitter (ms)':>12} {'Perda UDP (%)':>14} {'RTT méd. (ms)':>14} {'Retransm. TCP':>14}"
    )
    linhas = [cabecalho, "-" * len(cabecalho)]
    for (cenario, classe), d in sorted(grupos.items()):
        linhas.append(
            f"{cenario:<24} {classe:<8} "
            f"{_fmt(d['throughput_bits_per_second'], 1e-6, 3):>17} "
            f"{_fmt(d['jitter_seconds'], 1e3, 3):>12} "
            f"{_fmt(d['packet_loss_ratio'], 100.0, 2):>14} "
            f"{_fmt(d['rtt_avg_seconds'], 1e3, 2):>14} "
            f"{_fmt(d['tcp_retransmits'], 1.0, 1):>14}"
        )
    return "\n".join(linhas) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("csv", "resumo"))
    parser.add_argument("--directory", type=Path, default=Path(__file__).with_name("results"))
    args = parser.parse_args()

    records = load_records(args.directory)
    print(to_csv(records) if args.action == "csv" else format_summary(records), end="")


if __name__ == "__main__":
    main()
