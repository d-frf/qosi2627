#!/usr/bin/bash

docker compose up -d

sudo docker compose run --rm --no-deps --entrypoint /bin/promtool prometheus check config /etc/prometheus/prometheus.yml

