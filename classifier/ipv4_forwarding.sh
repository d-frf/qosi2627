#!/usr/bin/bash

sysctl -w net.ipv4.ip_foward=1

iptables -I FORWARD -j NFQUEUE --queue-num 0

