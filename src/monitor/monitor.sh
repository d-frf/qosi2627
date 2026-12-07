#!/usr/bin/env bash
# Script único de gestão da monitorização (exportador, Prometheus/Grafana, servidores e ensaios).
set -euo pipefail

DIR=$(cd -- "$(dirname -- "$0")" && pwd)
PID_FILE="$DIR/runtime/exporter.pid"
IP_CTRL_PADRAO="172.31.250.14"

priv() { [ "$(id -u)" -eq 0 ] && "$@" || sudo "$@"; }

ajuda() {
    cat <<'EOF'
Uso: bash src/monitor/monitor.sh COMANDO [ARGS]

No router monitor (CORE):
  exportador start|stop|status       Inicia, para ou consulta o exportador Python (:9100).

Na VM Ubuntu (fora do CORE):
  stack iniciar|parar|estado [IP]    Gere Prometheus + Grafana (IP por omissão: 172.31.250.14).
  exportar                           Atualiza src/monitor/results/resumo.csv.
  resumo                             Imprime tabela comparativa média no terminal.

Nos recetores CORE (VoIP, Video, Dados):
  servidor voip|video|dados          Inicia iperf3 -s -J na porta do recetor.

Nos emissores CORE (n1 a n6):
  testar [--cenario NOME] [--emissor n1] [--classe todas|voip|video|dados]
         [--inicio 1] [--repeticoes 3] [--duracao 60]
EOF
}

case "${1:-ajuda}" in
    exportador)
        mkdir -p "$DIR/runtime"
        case "${2:-}" in
            start)
                if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
                    echo "Exportador já ativo (PID $(cat "$PID_FILE"))."
                    exit 0
                fi
                nohup python3 "$DIR/exporter.py" --config "$DIR/exporter.json" \
                    > "$DIR/runtime/exporter.log" 2>&1 < /dev/null &
                echo "$!" > "$PID_FILE"
                sleep 1
                kill -0 "$(cat "$PID_FILE")" 2>/dev/null || { cat "$DIR/runtime/exporter.log" >&2; exit 1; }
                echo "Exportador iniciado (PID $(cat "$PID_FILE"))."
                ;;
            stop)
                [ -f "$PID_FILE" ] && kill "$(cat "$PID_FILE")" 2>/dev/null || true
                rm -f "$PID_FILE"
                echo "Exportador parado."
                ;;
            status)
                if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
                    echo "Exportador ativo (PID $(cat "$PID_FILE"))."
                else
                    echo "Exportador inativo."; exit 1
                fi
                ;;
            *) echo "Uso: bash src/monitor/monitor.sh exportador start|stop|status" >&2; exit 2 ;;
        esac
        ;;

    stack)
        ip="${3:-$IP_CTRL_PADRAO}"
        case "${2:-}" in
            iniciar)
                printf '[\n  {\n    "targets": ["%s:9100"],\n    "labels": {"role": "monitor"}\n  }\n]\n' \
                    "$ip" > "$DIR/prometheus/targets.json"
                priv docker compose -f "$DIR/compose.yaml" up -d
                echo "Prometheus: http://127.0.0.1:9090/targets (alvo ${ip}:9100)"
                echo "Grafana:    http://127.0.0.1:3000 (admin / qosi-fase2)"
                ;;
            parar)
                priv docker compose -f "$DIR/compose.yaml" down
                ;;
            estado)
                echo -n "Exportador (${ip}:9100/healthz): "
                curl --noproxy '*' -fsS --max-time 3 "http://${ip}:9100/healthz" || echo "indisponível"
                priv docker compose -f "$DIR/compose.yaml" ps
                ;;
            *) echo "Uso: bash src/monitor/monitor.sh stack iniciar|parar|estado [IP]" >&2; exit 2 ;;
        esac
        ;;

    exportar)
        mkdir -p "$DIR/results"
        tmp="$DIR/results/.resumo.tmp"
        if priv python3 "$DIR/results.py" csv > "$tmp"; then
            mv -f "$tmp" "$DIR/results/resumo.csv"
            echo "CSV atualizado: $DIR/results/resumo.csv"
        else
            rm -f "$tmp"
            echo "Erro ao exportar CSV." >&2; exit 1
        fi
        ;;

    resumo)
        priv python3 "$DIR/results.py" resumo
        ;;

    servidor)
        case "${2:-}" in
            voip|voz)   ip="10.0.13.20"; porta=5201 ;;
            video)      ip="10.0.11.20"; porta=5202 ;;
            dados|data) ip="10.0.12.20"; porta=5203 ;;
            *) echo "Uso: bash src/monitor/monitor.sh servidor voip|video|dados" >&2; exit 2 ;;
        esac
        echo "Servidor iperf3 ($2) em ${ip}:${porta} (Ctrl+C para parar)..."
        exec iperf3 -s -B "$ip" -p "$porta" -J
        ;;

    testar)
        shift
        cenario="teste-$(date +%Y%m%d-%H%M%S)" emissor="n1" classe="todas" inicio=1 repeticoes=3 duracao=60
        while [ $# -gt 0 ]; do
            case "$1" in
                --cenario)    cenario="$2"; shift 2 ;;
                --emissor)    emissor="$2"; shift 2 ;;
                --classe)     classe="$2"; shift 2 ;;
                --inicio)     inicio="$2"; shift 2 ;;
                --repeticoes) repeticoes="$2"; shift 2 ;;
                --duracao)    duracao="$2"; shift 2 ;;
                *) echo "Opção desconhecida: $1" >&2; exit 2 ;;
            esac
        done
        case "$classe" in
            todas)          perfis=("voice VoIP 10.0.13.20" "video Video 10.0.11.20" "data Dados 10.0.12.20") ;;
            voip|voz|voice) perfis=("voice VoIP 10.0.13.20") ;;
            video)          perfis=("video Video 10.0.11.20") ;;
            dados|data)     perfis=("data Dados 10.0.12.20") ;;
            *) echo "Classe inválida: $classe" >&2; exit 2 ;;
        esac
        ultimo=$((inicio + repeticoes - 1))
        echo "Cenário: $cenario | Emissor: $emissor | Classe: $classe | Repetições: $inicio..$ultimo | Duração: ${duracao}s"
        for ((rep=inicio; rep<=ultimo; rep++)); do
            echo "--- Repetição $rep/$ultimo ---"
            for item in "${perfis[@]}"; do
                read -r tc_name recetor destino <<< "$item"
                python3 "$DIR/probe.py" --destination "$destino" --traffic-class "$tc_name" \
                    --flow "${emissor}-${recetor}" --scenario "$cenario" --run "$rep" --duration "$duracao"
            done
            [ "$rep" -lt "$ultimo" ] && sleep 3
        done
        echo "Ensaios concluídos (cenário: $cenario)."
        ;;

    -h|--help|ajuda) ajuda ;;
    *) ajuda >&2; exit 2 ;;
esac
