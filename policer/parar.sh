#!/usr/bin/env bash
# Executar na VM: sudo bash parar.sh
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "Executa com: sudo bash parar.sh"
    exit 1
fi

NOME=qos-policer-n12
exec 9>/run/lock/qos-policer.lock
flock 9

if ! docker container inspect "$NOME" >/dev/null 2>&1; then
    echo "O contentor $NOME já está parado e removido."
    exit 0
fi

# Evita parar um contentor de outro projeto que tenha recebido o mesmo nome.
if [ "$(docker inspect -f '{{index .Config.Labels "projeto"}}' "$NOME")" != qos-policer ]; then
    echo "Este contentor não foi criado por iniciar.sh. Consulta os seus logs."
    exit 1
fi

# SIGTERM faz o Python retirar as regras, desligar a fila e guardar os totais.
docker stop --timeout 30 "$NOME"
docker logs "$NOME"

# Mantém o contentor para diagnóstico se o encerramento tiver falhado.
if [ "$(docker inspect -f '{{.State.ExitCode}}' "$NOME")" != 0 ]; then
    echo "O encerramento teve um erro. O contentor foi mantido para diagnóstico."
    exit 1
fi

docker rm "$NOME"
