#!/usr/bin/env python3
"""Leitura, exportação CSV e resumo comparativo de resultados reais de iperf3 e ping."""

import argparse
from collections import defaultdict
import csv
import io
import json
import math
import os
import re
from statistics import mean
import tempfile
import time
from pathlib import Path

LABEL = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
CLASSES = ("voice", "video", "data", "diagnostic")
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


def nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("valor métrico inválido (negativo ou não numérico)")
    return value


def _recuperar_udp_iperf39(document, summary):
    """Compatibilidade com iperf3 3.9: recupera throughput UDP a partir dos intervalos do recetor."""
    if nonnegative(summary["bits_per_second"]) != 0:
        return summary
    if nonnegative(summary["packets"]) <= nonnegative(summary["lost_packets"]):
        return summary

    received_bytes = 0
    for interval in document.get("intervals", []):
        sample = interval.get("sum", {})
        if sample.get("omitted") is True:
            continue
        if sample.get("sender") is not False:
            raise ValueError("sem intervalos do recetor para recuperar throughput UDP")
        received_bytes += nonnegative(sample["bytes"])

    duration = nonnegative(summary["seconds"])
    if received_bytes == 0 or duration == 0:
        raise ValueError("resumo UDP inconsistente no JSON do recetor")
    return {**summary, "bytes": received_bytes, "bits_per_second": received_bytes * 8 / duration}


def _resumo_recetor(document, protocol):
    end = document.get("end", {})
    summary = end.get("sum_received")
    if summary and summary.get("sender") is not True:
        return summary

    summary = end.get("sum")
    if protocol == "UDP" and summary and summary.get("sender") is False:
        return _recuperar_udp_iperf39(document, summary)

    server = document.get("server_output_json")
    if isinstance(server, dict):
        return _resumo_recetor(server, protocol)

    raise ValueError("sem resumo do recetor (usar servidor com -J e cliente com --get-server-output)")


def parse_iperf(document):
    if not isinstance(document, dict):
        raise ValueError("esperado objeto JSON do iperf3")
    if document.get("error"):
        raise ValueError(f"erro iperf3: {document['error']}")

    start = document.get("start", {}).get("test_start", {})
    protocol = start.get("protocol")
    if protocol not in ("TCP", "UDP"):
        raise ValueError("protocolo iperf3 inválido")
    if start.get("reverse") or start.get("bidir") or start.get("bidirectional"):
        raise ValueError("usar ensaios normais (sem -R ou --bidir)")

    receiver = _resumo_recetor(document, protocol)
    duration = nonnegative(receiver["seconds"])
    if duration == 0:
        raise ValueError("duração do ensaio igual a zero")

    metrics = {
        "throughput_bits_per_second": nonnegative(receiver["bits_per_second"]),
        "duration_seconds": duration,
    }
    if protocol == "UDP":
        packets = nonnegative(receiver["packets"])
        lost = nonnegative(receiver["lost_packets"])
        if packets == 0 or lost > packets:
            raise ValueError("contagem de pacotes UDP inválida")
        metrics.update(
            jitter_seconds=nonnegative(receiver["jitter_ms"]) / 1000.0,
            packet_loss_ratio=lost / packets,
            lost_packets=lost,
            packets=packets,
        )
    else:
        sender = document.get("end", {}).get("sum_sent", {})
        if "retransmits" in sender:
            metrics["tcp_retransmits"] = nonnegative(sender["retransmits"])
    return protocol, metrics


def parse_ping(text):
    loss = re.search(r"([0-9.]+)% packet loss", text)
    rtt = re.search(
        r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = "
        r"([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+) ms",
        text,
    )
    if not loss:
        raise ValueError("sem resumo de ping (executar com LC_ALL=C)")

    ratio = float(loss[1]) / 100.0
    if not 0.0 <= ratio <= 1.0:
        raise ValueError("percentagem de perda ICMP inválida")

    metrics = {"icmp_packet_loss_ratio": ratio}
    if rtt:
        for nome, valor in zip(("min", "avg", "max", "mdev"), rtt.groups()):
            metrics[f"rtt_{nome}_seconds"] = nonnegative(float(valor)) / 1000.0
    elif ratio < 1.0:
        raise ValueError("sem valores RTT no resumo de ping")
    return "ICMP", metrics


def validate_record(record):
    if not isinstance(record, dict) or record.get("schema") != 1:
        raise ValueError("formato de registo desconhecido")
    if record.get("source") not in ("iperf3", "ping"):
        raise ValueError("origem de registo inválida")
    for campo in ("traffic_class", "scenario", "flow"):
        if not isinstance(record.get(campo), str) or not LABEL.fullmatch(record[campo]):
            raise ValueError(f"etiqueta inválida: {campo}")
    if record["traffic_class"] not in CLASSES:
        raise ValueError("classe de tráfego inválida")
    if type(record.get("run")) is not int or record["run"] < 1:
        raise ValueError("run deve ser um inteiro positivo")
    if record.get("protocol") not in ("TCP", "UDP", "ICMP"):
        raise ValueError("protocolo inválido")
    nonnegative(record["recorded_at"])

    metrics = record.get("metrics")
    if not isinstance(metrics, dict) or not metrics or set(metrics) - set(METRICS):
        raise ValueError("métricas ausentes ou desconhecidas")
    for key, value in metrics.items():
        nonnegative(value)
        if key.endswith("_ratio") and value > 1.0:
            raise ValueError(f"rácio acima de 1: {key}")
    return record


def save_record(record, directory):
    validate_record(record)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    name = "--".join(str(record[k]) for k in ("scenario", "traffic_class", "run", "flow", "source")) + ".json"
    target = directory / name
    with tempfile.NamedTemporaryFile("w", dir=directory, suffix=".tmp", delete=False, encoding="utf-8") as tmp:
        tmp_path = Path(tmp.name)
        json.dump(record, tmp, indent=2, allow_nan=False)
        tmp.write("\n")
    os.replace(tmp_path, target)
    return target


def load_records(directory):
    records, invalid = [], 0
    directory = Path(directory)
    if not directory.exists():
        return records, invalid
    for path in sorted(directory.glob("*.json")):
        try:
            records.append(validate_record(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, KeyError, TypeError):
            invalid += 1
    return records, invalid


def to_csv(records):
    output = io.StringIO()
    fields = ["scenario", "traffic_class", "run", "flow", "source", "protocol", "recorded_at", *METRICS]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for record in records:
        row = {key: record[key] for key in fields if key in record}
        row.update(record["metrics"])
        writer.writerow(row)
    return output.getvalue()


def format_summary(records):
    """Formata uma tabela comparativa média por (cenário, classe) para consulta rápida."""
    grupos = defaultdict(lambda: defaultdict(list))
    for record in records:
        chave = (record["scenario"], record["traffic_class"])
        for campo in (
            "throughput_bits_per_second",
            "jitter_seconds",
            "packet_loss_ratio",
            "rtt_avg_seconds",
            "tcp_retransmits",
        ):
            if campo in record["metrics"]:
                grupos[chave][campo].append(record["metrics"][campo])

    def _fmt(valores, escala=1.0, casas=2):
        return f"{mean(valores) * escala:.{casas}f}" if valores else "-"

    cabecalho = (
        f"{'Cenário':<24} {'Classe':<8} {'Throughput (Mbps)':>17} "
        f"{'Jitter (ms)':>12} {'Perda UDP (%)':>14} {'RTT méd. (ms)':>14} {'Retransm. TCP':>14}"
    )
    linhas = [cabecalho, "-" * len(cabecalho)]
    for (cenario, classe), dados in sorted(grupos.items()):
        linhas.append(
            f"{cenario:<24} {classe:<8} "
            f"{_fmt(dados['throughput_bits_per_second'], 1e-6, 3):>17} "
            f"{_fmt(dados['jitter_seconds'], 1e3, 3):>12} "
            f"{_fmt(dados['packet_loss_ratio'], 100.0, 2):>14} "
            f"{_fmt(dados['rtt_avg_seconds'], 1e3, 2):>14} "
            f"{_fmt(dados['tcp_retransmits'], 1.0, 1):>14}"
        )
    return "\n".join(linhas) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("iperf", "ping", "csv", "resumo"))
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--directory", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--traffic-class", choices=CLASSES)
    parser.add_argument("--scenario", default="isolated")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--flow", default="flow1")
    args = parser.parse_args()

    try:
        if args.action in ("csv", "resumo"):
            records, invalid = load_records(args.directory)
            if invalid:
                raise ValueError(f"{invalid} ficheiro(s) de resultado inválido(s)")
            print(to_csv(records) if args.action == "csv" else format_summary(records), end="")
            return
        if args.file is None or args.traffic_class is None:
            parser.error("indicar o ficheiro e --traffic-class")
        text = args.file.read_text(encoding="utf-8")
        protocol, metrics = parse_iperf(json.loads(text)) if args.action == "iperf" else parse_ping(text)
        record = {
            "schema": 1,
            "source": "iperf3" if args.action == "iperf" else "ping",
            "traffic_class": args.traffic_class,
            "scenario": args.scenario,
            "run": args.run,
            "flow": args.flow,
            "protocol": protocol,
            "recorded_at": time.time(),
            "metrics": metrics,
        }
        print(save_record(record, args.directory))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
