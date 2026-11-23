#!/usr/bin/bash

# Ensure script is run with root privileges
if [[ $EUID -ne 0 ]]; then
   echo "[-] This script must be run as root." 
   exit 1
fi

echo "[*] Disabling NFQUEUE for TCP traffic..."
iptables -t mangle -D PREROUTING -p tcp -j NFQUEUE --queue-num 0

echo "[+] Packet queuing disabled."
