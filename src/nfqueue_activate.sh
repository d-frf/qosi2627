#!/usr/bin/bash

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'


write_fail () {
    local text="$1"

    echo -e "[${RED}-${NC}] $text"
}

write_success () {
    local text="$1"

    echo -e "[${GREEN}+${NC}] $text"
}

write_info () {
    local text="$1"

    echo -e "[${YELLOW}*${NC}] $text"
}

set -e

# Ensure script is run with root privileges
if [[ $EUID -ne 0 ]]; then
   write_fail "This script must be run as root." 
   exit 1
fi

qnum=0


if [[ $# -gt 0 && "$1" =~ ^[0-9]+$ ]]; then
    qnum="$1"
    shift
fi

if [[ $# -gt 0 ]]; then
    protocols=("$@")
else
    protocols=("tcp" "udp")
fi 

for proto in "${protocols[@]}"; do

    write_info "Enabling NFQUEUE for ${proto^^} traffic..."
    iptables -t mangle -A PREROUTING -p "$proto" -j NFQUEUE --queue-num $qnum

done

# write_info "Enabling NFQUEUE for TCP traffic..."
# iptables -t mangle -A PREROUTING -p tcp -j NFQUEUE --queue-num $qnum

# write_info "Enabling NFQUEUE for UDP traffic..."
# iptables -t mangle -A PREROUTING -p udp -j NFQUEUE --queue-num $qnum

# write_info "Enabling NFQUEUE for ICMP traffic..."
# iptables -t mangle -A PREROUTING -p icmp -j NFQUEUE --queue-num $qnum

write_success "Packet queuing enabled on queue 0."
