#!/usr/bin/env python3
"""Definir o endereço ctrl0 do monitor; o Prometheus relê o ficheiro automaticamente."""

import argparse
import ipaddress
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", type=ipaddress.IPv4Address, help="IPv4 mostrado por ip -4 addr show ctrl0")
    args = parser.parse_args()
    target = Path(__file__).with_name("prometheus") / "targets.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps([{"targets": [f"{args.address}:9100"], "labels": {"role": "monitor"}}], indent=2) + "\n")
    temporary.replace(target)
    print(f"Prometheus -> {args.address}:9100")


if __name__ == "__main__":
    main()
