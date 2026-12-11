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

write_info "Disabling NFQUEUE for TCP traffic..."

iptables -t mangle -D PREROUTING -p tcp -j NFQUEUE --queue-num 0 2>/dev/null

write_success "Packet queuing disabled."
