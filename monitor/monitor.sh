#!/usr/bin/env bash
# Gestão simplificada da monitorização (exportador no router monitor, Prometheus/Grafana na VM e ensaios nos nós CORE).
set -euo pipefail

MONITOR_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
STATE_DIR="$MONITOR_DIR/runtime"
PID_FILE="$STATE_DIR/exporter.pid"
IP_CTRL_PADRAO="172.31.250.14"

ajuda() {
    cat <<'EOF'
Uso: bash monitor/monitor.sh COMANDO [ARGS]

No router monitor (CORE):
  exportador start|stop|status     Inicia, para ou consulta o exportador Python (:9100).

Na VM Ubuntu (fora do CORE):
  stack iniciar [IP_CTRL]          Configura targets.json e inicia Prometheus + Grafana.
  stack parar                      Para Prometheus e Grafana (mantém volumes e resultados).
  stack estado [IP_CTRL]           Verifica /healthz do exportador e contentores Docker.
  exportar                         Atualiza monitor/results/resumo.csv (preserva anterior se falhar).
  resumo                           Mostra tabela comparativa média por cenário e classe.

Nos recetores CORE (VoIP, Video, Dados):
  servidor voip|video|dados        Inicia iperf3 -s -J na porta do recetor indicado.

Nos emissores CORE (n1 a n6):
  testar [OPÇÕES]                  Executa ensaios iperf3 + ping paralelo sob carga.
    --cenario NOME                 Etiqueta do cenário (por omissão: teste-AAAAMMDD-HHMMSS).
    --emissor n1                   Nó emissor n1..n6 (por omissão: n1).
    --classe todas|voip|video|dados  Perfil a executar (por omissão: todas em sequência).
    --inicio 1                     Primeira repetição a executar (por omissão: 1).
    --repeticoes 3                 Número de repetições (por omissão: 3).
    --duracao 60                   Segundos de iperf3 por ensaio (por omissão: 60).
EOF
}

erro() { echo "Erro: $*" >&2; exit 1; }
priv() { if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi; }

exportador_ativo() {
    [ -r "$PID_FILE" ] || return 1
    EXP_PID=$(cat "$PID_FILE")
    [[ "$EXP_PID" =~ ^[0-9]+$ ]] || return 1
    kill -0 "$EXP_PID" 2>/dev/null || return 1
    tr '\0' '\n' < "/proc/$EXP_PID/cmdline" 2>/dev/null | grep -Fxq "$MONITOR_DIR/exporter.py"
}

atualizar_alvo() {
    local ip="$1"
    python3 -c 'import ipaddress, sys; ipaddress.IPv4Address(sys.argv[1])' "$ip" \
        || erro "IPv4 inválido: $ip"
    cat > "$MONITOR_DIR/prometheus/targets.json" <<EOF
[
  {
    "targets": ["${ip}:9100"],
    "labels": {"role": "monitor"}
  }
]
EOF
}

confirmar_ip_local() {
    local ip="$1" nome="$2"
    if ! ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$ip"; then
        erro "Este terminal não tem o IP $ip. Abre o terminal do nó $nome no CORE."
    fi
}

executar_testes() {
    local cenario="teste-$(date +%Y%m%d-%H%M%S)" emissor="n1" classe="todas" inicio=1 repeticoes=3 duracao=60
    while [ $# -gt 0 ]; do
        case "$1" in
            --cenario)    cenario="$2"; shift 2 ;;
            --emissor)    emissor="$2"; shift 2 ;;
            --classe)     classe="$2"; shift 2 ;;
            --inicio)     inicio="$2"; shift 2 ;;
            --repeticoes) repeticoes="$2"; shift 2 ;;
            --duracao)    duracao="$2"; shift 2 ;;
            *) erro "Opção desconhecida em testar: $1" ;;
        esac
    done

    local ultimo=$((inicio + repeticoes - 1))
    local ip_emissor
    case "$emissor" in
        n1) ip_emissor="10.0.1.20" ;; n2) ip_emissor="10.0.0.20" ;;
        n3) ip_emissor="10.0.2.20" ;; n4) ip_emissor="10.0.3.20" ;;
        n5) ip_emissor="10.0.4.20" ;; n6) ip_emissor="10.0.5.20" ;;
        *) erro "Emissor inválido: $emissor (usar n1..n6)." ;;
    esac
    confirmar_ip_local "$ip_emissor" "$emissor"

    local perfis=()
    case "$classe" in
        todas) perfis=("voice VoIP 10.0.11.20" "video Video 10.0.9.20" "data Dados 10.0.10.20") ;;
        voip|voz|voice) perfis=("voice VoIP 10.0.11.20") ;;
        video)          perfis=("video Video 10.0.9.20") ;;
        dados|data)     perfis=("data Dados 10.0.10.20") ;;
        *) erro "Classe inválida: $classe (usar todas, voip, video ou dados)." ;;
    esac

    echo "Cenário: $cenario | Emissor: $emissor | Classe: $classe | Repetições: $inicio..$ultimo | Duração: ${duracao}s"
    for ((rep=inicio; rep<=ultimo; rep++)); do
        echo "--- Repetição $rep/$ultimo ---"
        for item in "${perfis[@]}"; do
            read -r tc_name recetor destino <<< "$item"
            python3 "$MONITOR_DIR/probe.py" \
                --destination "$destino" \
                --traffic-class "$tc_name" \
                --flow "${emissor}-${recetor}" \
                --scenario "$cenario" \
                --run "$rep" \
                --duration "$duracao"
        done
        if [ "$rep" -lt "$ultimo" ]; then
            sleep 3
        fi
    done
    echo "Ensaios concluídos (cenário: $cenario)."
}

case "${1:-ajuda}" in
    exportador)
        mkdir -p "$STATE_DIR"
        case "${2:-}" in
            start)
                if exportador_ativo; then
                    echo "Exportador já está ativo (PID $EXP_PID)."
                    exit 0
                fi
                nohup python3 "$MONITOR_DIR/exporter.py" --config "$MONITOR_DIR/exporter.json" \
                    > "$STATE_DIR/exporter.log" 2>&1 < /dev/null &
                echo "$!" > "$PID_FILE"
                sleep 1
                if ! exportador_ativo; then
                    cat "$STATE_DIR/exporter.log" >&2
                    erro "O exportador terminou inesperadamente."
                fi
                echo "Exportador iniciado (PID $EXP_PID)."
                ;;
            stop)
                if exportador_ativo; then kill "$EXP_PID"; fi
                rm -f "$PID_FILE"
                echo "Exportador parado."
                ;;
            status)
                if exportador_ativo; then
                    echo "Exportador ativo (PID $EXP_PID)."
                else
                    echo "Exportador inativo."
                    exit 1
                fi
                ;;
            *) erro "Uso: bash monitor/monitor.sh exportador start|stop|status" ;;
        esac
        ;;

    stack)
        case "${2:-}" in
            iniciar)
                ip_ctrl="${3:-$IP_CTRL_PADRAO}"
                atualizar_alvo "$ip_ctrl"
                priv docker compose -f "$MONITOR_DIR/compose.yaml" up -d
                echo "Prometheus: http://127.0.0.1:9090/targets (alvo ${ip_ctrl}:9100)"
                echo "Grafana:    http://127.0.0.1:3000 (admin / qosi-fase2)"
                ;;
            parar)
                priv docker compose -f "$MONITOR_DIR/compose.yaml" down
                ;;
            estado)
                ip_ctrl="${3:-$IP_CTRL_PADRAO}"
                echo -n "Exportador (${ip_ctrl}:9100/healthz): "
                curl --noproxy '*' -fsS --max-time 3 "http://${ip_ctrl}:9100/healthz" || echo "indisponível"
                priv docker compose -f "$MONITOR_DIR/compose.yaml" ps
                ;;
            *) erro "Uso: bash monitor/monitor.sh stack iniciar|parar|estado [IP_CTRL]" ;;
        esac
        ;;

    exportar)
        mkdir -p "$MONITOR_DIR/results"
        tmp=$(mktemp "$MONITOR_DIR/results/.resumo-XXXXXX")
        if priv python3 "$MONITOR_DIR/results.py" csv > "$tmp"; then
            mv -f -- "$tmp" "$MONITOR_DIR/results/resumo.csv"
            echo "CSV atualizado: $MONITOR_DIR/results/resumo.csv"
        else
            rm -f -- "$tmp"
            erro "Falha ao exportar CSV. O resumo.csv anterior foi preservado."
        fi
        ;;

    resumo)
        priv python3 "$MONITOR_DIR/results.py" resumo
        ;;

    servidor)
        case "${2:-}" in
            voip|voz)   ip="10.0.11.20"; porta=5201; nome="VoIP" ;;
            video)      ip="10.0.9.20";  porta=5202; nome="Video" ;;
            dados|data) ip="10.0.10.20"; porta=5203; nome="Dados" ;;
            *) erro "Uso: bash monitor/monitor.sh servidor voip|video|dados" ;;
        esac
        confirmar_ip_local "$ip" "$nome"
        echo "Servidor iperf3 ($nome) em ${ip}:${porta} (Ctrl+C para parar)..."
        exec iperf3 -s -B "$ip" -p "$porta" -J
        ;;

    testar)
        shift
        executar_testes "$@"
        ;;

    -h|--help|ajuda) ajuda ;;
    *) ajuda >&2; exit 2 ;;
esac
