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


# Ensure script is run with root privileges
if [[ $EUID -ne 0 ]]; then
   write_fail "This script must be run as root." 
   exit 1
fi

for protocol in tcp udp icmp; do

    write_info "Disabling NFQUEUE for ${protocol^^} traffic..."

    while true; do

        rule=$(iptables -t mangle -S PREROUTING | grep -E -- "-p ${protocol} -j NFQUEUE" | head -n 1)

        [[ -z "$rule" ]] && break

        read -r -a args <<< "${rule/-A PREROUTING/-D PREROUTING}"

        iptables -t mangle "${args[@]}"

    done

done

# write_info "Disabling NFQUEUE for TCP traffic..."
# iptables -t mangle -D PREROUTING -p tcp -j NFQUEUE --queue-num 0 2>/dev/null || true

# write_info "Disabling NFQUEUE for UDP traffic..."
# iptables -t mangle -D PREROUTING -p udp -j NFQUEUE --queue-num 0 2>/dev/null || true

write_success "Packet queuing disabled."
