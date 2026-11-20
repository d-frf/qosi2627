#!/usr/bin/env bash
# Executar na VM: sudo bash iniciar.sh
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "Executa com: sudo bash iniciar.sh"
    exit 1
fi

# Os caminhos continuam corretos mesmo quando o script é chamado de outra pasta.
PASTA=$(cd -- "$(dirname -- "$0")" && pwd)
NOME=qos-policer-n12

# Serializa o arranque e a paragem feitos por estes scripts.
exec 9>/run/lock/qos-policer.lock
flock 9

if docker container inspect "$NOME" >/dev/null 2>&1; then
    echo "Já existe um contentor $NOME. Executa parar.sh antes de reiniciar."
    exit 1
fi

# Procura a rede pelos dois IPs, pois PID e namespace mudam entre sessões.
POLICER_PID=""
while read -r PID_CANDIDATO; do
    ENDERECOS=$(nsenter --target "$PID_CANDIDATO" --net ip -4 addr show 2>/dev/null) || continue
    if grep -Fq 'inet 10.0.14.2/24 ' <<< "$ENDERECOS" &&
       grep -Fq 'inet 10.0.7.1/24 ' <<< "$ENDERECOS"; then
        if [ -n "$POLICER_PID" ]; then
            echo "Foram encontradas duas redes iguais. Fecha a sessão CORE duplicada."
            exit 1
        fi
        POLICER_PID=$PID_CANDIDATO
    fi
done < <(lsns -t net -n -o PID)

if [ -z "$POLICER_PID" ]; then
    echo "Não encontrei o n12. Inicia a topologia no CORE e confirma os IPs."
    exit 1
fi

# O bind mount mantém os resultados na VM depois de o contentor terminar.
mkdir -p "$PASTA/resultados"
docker run -d --name "$NOME" \
    --label projeto=qos-policer \
    --network none --pid host \
    --cap-add SYS_ADMIN --cap-add SYS_PTRACE --cap-add NET_ADMIN \
    --security-opt apparmor=unconfined \
    --mount "type=bind,source=$PASTA/resultados,target=/resultados" \
    qos-policer:2 \
    nsenter --target "$POLICER_PID" --net python3 /app/policer.py

# Só anuncia sucesso quando o Python já ligou a fila e instalou as regras.
for TENTATIVA in {1..10}; do
    if docker logs "$NOME" 2>&1 | grep -Fq 'Policer ativo na NFQUEUE 12.'; then
        echo "Policer iniciado para os seis clientes."
        echo "Consultar: sudo docker logs $NOME"
        echo "Parar: sudo bash $PASTA/parar.sh"
        exit 0
    fi
    if [ "$(docker inspect -f '{{.State.Running}}' "$NOME")" != true ]; then
        break
    fi
    sleep 1
done

docker logs "$NOME"
echo "O arranque falhou ou demorou mais de 10 segundos."
exit 1
