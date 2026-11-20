#!/usr/bin/env python3
"""Importar resultados reais de iperf3/ping para JSON e exportá-los em CSV."""

import argparse
import csv
import io
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path

LABEL = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
METRICS = {"throughput_bits_per_second", "jitter_seconds", "packet_loss_ratio", "lost_packets",
           "packets", "tcp_retransmits", "duration_seconds", "rtt_min_seconds", "rtt_avg_seconds",
           "rtt_max_seconds", "rtt_mdev_seconds", "icmp_packet_loss_ratio"}


def nonnegative(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("valor não numérico, negativo ou não finito")
    return value


def legacy_udp_receiver_summary(document, summary):
    """Recuperar o débito omitido no resumo UDP do recetor de iperf3 3.9.

    Nessa versão, end.sum usa bytes enviados, mesmo no servidor recetor.
    Os intervalos do recetor conservam os bytes efetivamente recebidos.
    """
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
            raise ValueError("sem intervalos de bytes do recetor; não usar valores do emissor")
        received_bytes += nonnegative(sample["bytes"])
    duration = nonnegative(summary["seconds"])
    if received_bytes == 0 or duration == 0:
        raise ValueError("resumo UDP inconsistente: faltam bytes/intervalos do recetor")
    return {**summary, "bytes": received_bytes, "bits_per_second": received_bytes * 8 / duration}


def receiver_summary(document, protocol):
    end = document.get("end", {})
    summary = end.get("sum_received")
    if summary and summary.get("sender") is not True:
        return summary
    # Em versões antigas, importar preferencialmente o JSON produzido pelo servidor recetor.
    summary = end.get("sum")
    if protocol == "UDP" and summary and summary.get("sender") is False:
        return legacy_udp_receiver_summary(document, summary)
    server = document.get("server_output_json")
    if isinstance(server, dict):
        return receiver_summary(server, protocol)
    raise ValueError("sem resumo do recetor; usar JSON do servidor (-s -1 -J) ou --get-server-output")


def parse_iperf(document):
    if not isinstance(document, dict):
        raise ValueError("esperado um objeto JSON iperf3")
    if document.get("error"):
        raise ValueError(f"iperf3 falhou: {document['error']}")
    start = document.get("start", {}).get("test_start", {})
    protocol = start.get("protocol")
    if protocol not in ("TCP", "UDP"):
        raise ValueError("esperado um teste TCP ou UDP")
    if start.get("reverse") or start.get("bidir") or start.get("bidirectional") or "sum_bidir_reverse" in document.get("end", {}):
        raise ValueError("importar ensaios normais, sem -R ou --bidir")
    receiver = receiver_summary(document, protocol)
    metrics = {"throughput_bits_per_second": nonnegative(receiver["bits_per_second"]),
               "duration_seconds": nonnegative(receiver["seconds"])}
    if metrics["duration_seconds"] == 0:
        raise ValueError("ensaio sem duração")
    if protocol == "UDP":
        packets = nonnegative(receiver["packets"])
        lost = nonnegative(receiver["lost_packets"])
        if packets == 0 or lost > packets:
            raise ValueError("contagem UDP inválida ou sem pacotes")
        metrics.update(jitter_seconds=nonnegative(receiver["jitter_ms"]) / 1000,
                       packet_loss_ratio=lost / packets, lost_packets=lost, packets=packets)
    else:
        sender = document.get("end", {}).get("sum_sent", {})
        # Ausência de retransmits no recetor não equivale a zero retransmissões.
        if "retransmits" in sender:
            metrics["tcp_retransmits"] = nonnegative(sender["retransmits"])
    return protocol, metrics


def parse_ping(text):
    loss = re.search(r"([0-9.]+)% packet loss", text)
    rtt = re.search(r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = ([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+) ms", text)
    if not loss:
        raise ValueError("sem resumo ping; executar com LC_ALL=C")
    ratio = float(loss[1]) / 100
    if not 0 <= ratio <= 1:
        raise ValueError("percentagem de perda inválida")
    metrics = {"icmp_packet_loss_ratio": ratio}
    if rtt:
        for key, value in zip(("min", "avg", "max", "mdev"), rtt.groups()):
            metrics[f"rtt_{key}_seconds"] = nonnegative(float(value)) / 1000
    elif ratio < 1:
        raise ValueError("sem resumo RTT")
    return "ICMP", metrics


def validate_record(record):
    if not isinstance(record, dict):
        raise ValueError("esperado um objeto de resultado")
    if record.get("schema") != 1 or record.get("source") not in ("iperf3", "ping"):
        raise ValueError("formato de resultado desconhecido")
    for key in ("traffic_class", "scenario", "flow"):
        if not isinstance(record.get(key), str) or not LABEL.fullmatch(record[key]):
            raise ValueError(f"etiqueta inválida: {key}")
    if record["traffic_class"] not in ("voice", "video", "data", "diagnostic"):
        raise ValueError("classe de tráfego inválida")
    if type(record.get("run")) is not int or record["run"] < 1:
        raise ValueError("run deve ser um inteiro positivo")
    if record.get("protocol") not in ("TCP", "UDP", "ICMP"):
        raise ValueError("protocolo inválido")
    nonnegative(record["recorded_at"])
    metrics = record["metrics"]
    if not isinstance(metrics, dict) or not metrics or set(metrics) - METRICS:
        raise ValueError("métricas desconhecidas ou ausentes")
    for key, value in metrics.items():
        nonnegative(value)
        if key.endswith("_ratio") and value > 1:
            raise ValueError("rácio acima de 1")
    return record


def save_record(record, directory):
    validate_record(record)
    directory.mkdir(parents=True, exist_ok=True)
    name = "--".join(str(record[k]) for k in ("scenario", "traffic_class", "run", "flow", "source")) + ".json"
    target = directory / name
    # O mesmo ensaio é atualizado, evitando duplicar séries Prometheus.
    with tempfile.NamedTemporaryFile("w", dir=directory, suffix=".tmp", delete=False) as output:
        temporary = Path(output.name)
        json.dump(record, output, indent=2, allow_nan=False)
        output.write("\n")
    os.replace(temporary, target)
    return target


def load_records(directory):
    records, invalid, seen = [], 0, set()
    for path in sorted(directory.glob("*.json")):
        try:
            record = validate_record(json.loads(path.read_text()))
            identity = tuple(record[k] for k in ("scenario", "traffic_class", "run", "flow", "source"))
            if identity in seen:
                raise ValueError("resultado duplicado")
            seen.add(identity)
            records.append(record)
        except (OSError, ValueError, KeyError, TypeError):
            invalid += 1
    return records, invalid


def to_csv(records):
    output = io.StringIO()
    fields = ["scenario", "traffic_class", "run", "flow", "source", "protocol", "recorded_at", *sorted(METRICS)]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for record in records:
        writer.writerow({key: record[key] for key in fields if key in record} | record["metrics"])
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("iperf", "ping", "csv"))
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--directory", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--traffic-class", choices=("voice", "video", "data", "diagnostic"))
    parser.add_argument("--scenario", default="isolated")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--flow", default="flow1", help="identificador do par origem-destino")
    args = parser.parse_args()
    try:
        if args.action == "csv":
            records, invalid = load_records(args.directory)
            if invalid:
                raise ValueError(f"{invalid} ficheiro(s) de resultados inválido(s)")
            print(to_csv(records), end="")
            return
        if args.file is None or args.traffic_class is None:
            parser.error("indicar o ficheiro e --traffic-class")
        text = args.file.read_text()
        protocol, metrics = parse_iperf(json.loads(text)) if args.action == "iperf" else parse_ping(text)
        record = {"schema": 1, "source": "iperf3" if args.action == "iperf" else "ping",
                  "traffic_class": args.traffic_class, "scenario": args.scenario, "run": args.run, "flow": args.flow,
                  "protocol": protocol, "recorded_at": time.time(), "metrics": metrics}
        print(save_record(record, args.directory))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
