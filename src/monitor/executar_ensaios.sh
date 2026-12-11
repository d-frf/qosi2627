#!/usr/bin/bash

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

if [[ $# -ne 1 ]]; then
    echo -e "[${RED}FAIL${NC}] - Usage: ./executar_ensaios.sh <NODE>"
    exit 1
fi

./monitor.sh testar --cenario baseline-iso --emissor $1 --repeticoes 3 --duracao 60

