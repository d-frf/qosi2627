#!/usr/bin/env python3
"""Executa um ensaio iperf3 com medição de RTT (ping) em paralelo sob carga."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

if __package__:
    from .results import parse_iperf, parse_ping, save_record
else:
    from results import parse_iperf, parse_ping, save_record

# Perfis de tráfego definidos na Proposta da Fase 1 (Tabela 2).
PROFILES = {
    "voice": ["-p", "5201", "-u", "-b", "64000", "-l", "160"],
    "video": ["-p", "5202", "-u", "-b", "6M", "-l", "1200"],
    "data": ["-p", "5203"],
}

# Byte ToS (DSCP << 2) usado no ping paralelo para atravessar a mesma fila QoS da classe.
PING_TOS = {
    "voice": "0xb8",  # DSCP 46 (EF)
    "video": "0x68",  # DSCP 26 (AF31)
    "data": "0x00",   # DSCP 0  (DF)
}


def comando_ping(destination, traffic_class, duration, usar_tos=True):
    """Constrói o comando ping que decorre durante o ensaio iperf3."""
    count = max(1, duration - 2) if duration >= 4 else duration
    cmd = ["ping", "-n", "-i", "1", "-c", str(count), "-W", "2"]
    if usar_tos:
        cmd.extend(["-Q", PING_TOS[traffic_class]])
    cmd.append(str(destination))
    return cmd


def comando_iperf(destination, traffic_class, duration, bitrate=None):
    """Constrói o comando iperf3 (permite variar débito UDP em experiências de carga)."""
    perfil = list(PROFILES[traffic_class])
    if bitrate and "-b" in perfil:
        perfil[perfil.index("-b") + 1] = bitrate
    return ["iperf3", "-c", str(destination), *perfil, "-t", str(duration), "-J", "--get-server-output"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--traffic-class", required=True, choices=PROFILES)
    parser.add_argument("--scenario", default="isolated")
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--flow", required=True, help="ex.: n1-VoIP")
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--bitrate", default=None, help="sobrescreve débito UDP (ex.: 8M em ensaios de carga)")
    parser.add_argument("--directory", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--sem-tos-ping", action="store_true", help="não marca ToS/DSCP no ping")
    args = parser.parse_args()

    raw_dir = args.directory / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"{args.scenario}--{args.traffic_class}--{args.run}--{args.flow}"

    iperf_cmd = comando_iperf(args.destination, args.traffic_class, args.duration, bitrate=args.bitrate)
    ping_cmd = comando_ping(args.destination, args.traffic_class, args.duration, usar_tos=not args.sem_tos_ping)
    env_c = {**os.environ, "LC_ALL": "C"}

    print("A executar:", " ".join(iperf_cmd), flush=True)
    ping_proc = subprocess.Popen(ping_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env_c)
    try:
        iperf = subprocess.run(iperf_cmd, capture_output=True, text=True, timeout=args.duration + 30)
        (raw_dir / f"{prefix}-iperf.json").write_text(iperf.stdout, encoding="utf-8")
        if iperf.returncode != 0:
            ping_proc.terminate()
            ping_proc.wait(timeout=5)
            raise ValueError(iperf.stderr.strip() or iperf.stdout.strip() or "iperf3 falhou")

        ping_stdout, _ = ping_proc.communicate(timeout=15)
        (raw_dir / f"{prefix}-ping.txt").write_text(ping_stdout, encoding="utf-8")

        meta = {
            "schema": 1,
            "scenario": args.scenario,
            "traffic_class": args.traffic_class,
            "flow": args.flow,
            "run": args.run,
        }
        proto, metrics = parse_iperf(json.loads(iperf.stdout))
        path_iperf = save_record(
            {**meta, "source": "iperf3", "protocol": proto, "recorded_at": time.time(), "metrics": metrics},
            args.directory,
        )
        print("Guardado iperf3:", path_iperf.name, flush=True)

        proto_p, metrics_p = parse_ping(ping_stdout)
        path_ping = save_record(
            {**meta, "source": "ping", "protocol": proto_p, "recorded_at": time.time(), "metrics": metrics_p},
            args.directory,
        )
        print("Guardado ping (sob carga):", path_ping.name, flush=True)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        if ping_proc.poll() is None:
            ping_proc.terminate()
        parser.exit(1, f"Falha no ensaio: {exc}\n")


if __name__ == "__main__":
    main()
