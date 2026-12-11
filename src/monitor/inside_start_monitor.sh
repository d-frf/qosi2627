#!/usr/bin/bash

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'


write_fail () {
    local text="$1"

    echo -e "[${RED}FAIL${NC}] - $text"
}

write_success () {
    local text="$1"

    echo -e "[${GREEN}OK${NC}] - $text"
}

write_info () {
    local text="$1"

    echo -e "[${YELLOW}INFO${NC}] - $text"
}

set -e


if ! ./monitor.sh exportador start > /dev/null 2>&1; then
    write_fail "Could not export the monitor component"
    exit 1
fi

write_success "Prometheus running"