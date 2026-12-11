#!/usr/bin/bash

if ! ./monitor.sh stack iniciar 172.31.250.14; then
    ./monitor.sh stack parar 172.31.250.14
    exit 1
fi
