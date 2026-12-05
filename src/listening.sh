#!/usr/bin/bash

if [[ $# -lt 1 ]]; then
	echo "Port needed"
	exit 1
fi

while [ true ]; do
	nc -l -p $1
done
