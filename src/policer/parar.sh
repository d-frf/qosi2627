#!/usr/bin/env bash
# Executar na VM: sudo bash src/policer/parar.sh
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "Executa com: sudo bash src/policer/parar.sh" >&2
    exit 1
fi

NOME=qos-policer-n12
exec 9>/run/lock/qos-policer.lock
flock 9

if ! docker container inspect "$NOME" >/dev/null 2>&1; then
    echo "O contentor $NOME já está parado."
    exit 0
fi

if [ "$(docker inspect -f '{{index .Config.Labels "projeto"}}' "$NOME")" != qos-policer ]; then
    echo "Este contentor não foi criado por src/policer/iniciar.sh." >&2
    exit 1
fi

docker stop --timeout 30 "$NOME" >/dev/null
docker logs "$NOME"

if [ "$(docker inspect -f '{{.State.ExitCode}}' "$NOME")" != 0 ]; then
    echo "O encerramento terminou com erro. Contentor mantido para diagnóstico." >&2
    exit 1
fi

docker rm "$NOME" >/dev/null
echo "Policer parado e regras removidas."
