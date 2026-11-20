#!/usr/bin/env bash
# Executar dentro do terminal do router monitor.
set -eu
MONITOR_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STATE_DIR="$MONITOR_DIR/runtime"
PID_FILE="$STATE_DIR/exporter.pid"
mkdir -p "$STATE_DIR"

running() {
    test -r "$PID_FILE" || return 1
    MONITOR_PID=$(cat "$PID_FILE")
    case "$MONITOR_PID" in ''|*[!0-9]*) return 1 ;; esac
    kill -0 "$MONITOR_PID" 2>/dev/null || return 1
    # Evitar usar um PID antigo que já foi atribuído a outro processo.
    tr '\0' '\n' < "/proc/$MONITOR_PID/cmdline" | grep -Fxq "$MONITOR_DIR/exporter.py"
}

case "${1:-}" in
    start)
        if running; then echo "Monitor já está a executar (PID $MONITOR_PID)"; exit 0; fi
        nohup python3 "$MONITOR_DIR/exporter.py" --config "$MONITOR_DIR/exporter.json" \
            > "$STATE_DIR/exporter.log" 2>&1 < /dev/null &
        echo "$!" > "$PID_FILE"
        sleep 1
        if ! running; then cat "$STATE_DIR/exporter.log"; exit 1; fi
        echo "Monitor iniciado (PID $MONITOR_PID)"
        ;;
    stop)
        if running; then kill "$MONITOR_PID"; fi
        if test -f "$PID_FILE"; then unlink "$PID_FILE"; fi
        echo "Monitor parado"
        ;;
    status)
        if running; then echo "Monitor ativo (PID $MONITOR_PID)"; else echo "Monitor inativo"; exit 1; fi
        ;;
    *) echo "Uso: bash service.sh start|stop|status" >&2; exit 2 ;;
esac
