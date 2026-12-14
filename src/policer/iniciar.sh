#!/usr/bin/env bash
# Executar na VM: sudo bash src/policer/iniciar.sh
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "Executa com: sudo bash src/policer/iniciar.sh" >&2
    exit 1
fi

PASTA=$(cd -- "$(dirname -- "$0")" && pwd)
NOME=qos-policer-n12
IMAGEM=qos-policer:3

exec 9>/run/lock/qos-policer.lock
flock 9

if docker container inspect "$NOME" >/dev/null 2>&1; then
    echo "Já existe um contentor $NOME. Executa src/policer/parar.sh primeiro." >&2
    exit 1
fi

if ! docker image inspect "$IMAGEM" >/dev/null 2>&1; then
    echo "Imagem $IMAGEM não encontrada. Constrói primeiro com: sudo docker build -t $IMAGEM $PASTA" >&2
    exit 1
fi

# Descobre o namespace do router policer pelos IPs fixos (eth0=10.0.9.2, eth1=10.0.10.1).
POLICER_PID=""
while read -r PID_CANDIDATO; do
    ENDERECOS=$(nsenter --target "$PID_CANDIDATO" --net ip -4 addr show 2>/dev/null) || continue
    if grep -Fq 'inet 10.0.9.2/24 ' <<< "$ENDERECOS" &&
       grep -Fq 'inet 10.0.10.1/24 ' <<< "$ENDERECOS"; then
        if [ -n "$POLICER_PID" ]; then
            echo "Foram encontradas duas sessões CORE duplicadas. Fecha uma delas." >&2
            exit 1
        fi
        POLICER_PID=$PID_CANDIDATO
    fi
done < <(lsns -t net -n -o PID)

if [ -z "$POLICER_PID" ]; then
    echo "Não encontrei o router policer (10.0.9.2 / 10.0.10.1). Inicia a sessão no CORE." >&2
    exit 1
fi

mkdir -p "$PASTA/resultados"
docker run -d --name "$NOME" \
    --label projeto=qos-policer \
    --network none --pid host \
    --cap-add SYS_ADMIN --cap-add SYS_PTRACE --cap-add NET_ADMIN \
    --security-opt apparmor=unconfined \
    --mount "type=bind,source=$PASTA/resultados,target=/resultados" \
    "$IMAGEM" \
    nsenter --target "$POLICER_PID" --net python3 /app/policer.py >/dev/null

for _ in {1..10}; do
    if docker logs "$NOME" 2>&1 | grep -Fq 'Policer ativo na NFQUEUE 12'; then
        docker logs "$NOME"
        exit 0
    fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$NOME")" != true ]; then
        break
    fi
    sleep 1
done

docker logs "$NOME"
echo "O arranque falhou ou demorou mais de 10 segundos." >&2
exit 1
