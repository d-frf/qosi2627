#!/usr/bin/env python3
"""Executar no host emissor CORE: ensaio iperf3 de 60 s e ping auxiliar."""

import argparse
import ipaddress
import json
import os
import subprocess
import time
from pathlib import Path

if __package__:
    from .results import LABEL, parse_iperf, parse_ping, save_record
else:
    from results import LABEL, parse_iperf, parse_ping, save_record

PROFILES = {
    "voice": ["-p", "5201", "-u", "-b", "64000", "-l", "160"],
    "video": ["-p", "5202", "-u", "-b", "6M", "-l", "1200"],
    "data": ["-p", "5203"],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=ipaddress.ip_address)
    parser.add_argument("--traffic-class", required=True, choices=PROFILES)
    parser.add_argument("--scenario", default="isolated")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--flow", required=True, help="por exemplo n1-VoIP")
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--directory", type=Path, default=Path(__file__).with_name("results"))
    args = parser.parse_args()
    if args.run < 1 or not 1 <= args.duration <= 3600 or not all(LABEL.fullmatch(s) for s in (args.flow, args.scenario)):
        parser.error("run/duração/identificador inválido")
    args.directory.mkdir(parents=True, exist_ok=True)
    raw = args.directory / "raw"
    raw.mkdir(exist_ok=True)
    prefix = f"{args.scenario}--{args.traffic_class}--{args.run}--{args.flow}"
    command = ["iperf3", "-c", str(args.destination), *PROFILES[args.traffic_class],
               "-t", str(args.duration), "-J", "--get-server-output"]
    print("A executar:", " ".join(command), flush=True)
    try:
        output = subprocess.run(command, capture_output=True, text=True, timeout=args.duration + 30)
        (raw / f"{prefix}-iperf.json").write_text(output.stdout)
        if output.returncode:
            raise ValueError(output.stderr or output.stdout)
        protocol, metrics = parse_iperf(json.loads(output.stdout))
        metadata = {"schema": 1, "scenario": args.scenario, "traffic_class": args.traffic_class,
                    "flow": args.flow, "run": args.run}
        path = save_record({**metadata, "source": "iperf3", "protocol": protocol,
                            "recorded_at": time.time(), "metrics": metrics}, args.directory)
        print("Resultado iperf3:", path)
        ping = subprocess.run(["ping", "-n", "-c", "5", "-W", "2", str(args.destination)],
                              capture_output=True, text=True, timeout=20, env={**os.environ, "LC_ALL": "C"})
        (raw / f"{prefix}-ping.txt").write_text(ping.stdout)
        protocol, metrics = parse_ping(ping.stdout)
        print("Resultado ping:", save_record({**metadata, "source": "ping", "protocol": protocol,
              "recorded_at": time.time(), "metrics": metrics}, args.directory))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Falha no ensaio: {exc}\n")


if __name__ == "__main__":
    main()
