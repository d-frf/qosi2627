#!/usr/bin/env bash
# Executar no terminal normal do Ubuntu, fora dos nós CORE.
set -euo pipefail
MONITOR_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

ajuda() {
    cat <<'EOF'
Uso: bash monitor/vm.sh COMANDO

No terminal normal do Ubuntu onde corre o CORE:
  preparar             Instalar dependências e verificar os testes/contentores.
  iniciar IP_CTRL      Configurar o alvo e iniciar Prometheus e Grafana.
  verificar IP_CTRL    Verificar exportador/coletores e aguardar pelo alvo UP.
  exportar             Atualizar results/resumo.csv, preservando-o se houver erro.
  guardar              Exportar CSV e arquivar results em Downloads.
  parar                Parar os contentores, mantendo os volumes e os resultados.

Exemplo: bash monitor/vm.sh iniciar 172.31.250.14
Abre primeiro a sessão CORE e inicia service.sh no router monitor.
Os servidores e os testes de tráfego correm nos nós CORE, não neste terminal.
verificar aguarda até 30 s pelo Prometheus e pela primeira recolha.
Para ajustar: PROMETHEUS_WAIT_SECONDS=60 bash monitor/vm.sh verificar IP_CTRL
EOF
}

erro() { echo "Erro: $*" >&2; exit 1; }
necessario() { command -v "$1" >/dev/null || erro "Falta o comando $1."; }
privilegiado() {
    if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi
}
compose() { privilegiado docker compose -f "$MONITOR_DIR/compose.yaml" "$@"; }
endereco() {
    [ "$#" -eq 1 ] || erro "Indica o IPv4 de ctrl0 do monitor, sem /24."
    python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$1" \
        || erro "IPv4 inválido: $1"
}
exportar() {
    mkdir -p "$MONITOR_DIR/results"
    local temporario
    temporario=$(mktemp "$MONITOR_DIR/results/.resumo-XXXXXX")
    if privilegiado python3 "$MONITOR_DIR/results.py" csv > "$temporario"; then
        mv -f -- "$temporario" "$MONITOR_DIR/results/resumo.csv"
        echo "CSV: $MONITOR_DIR/results/resumo.csv"
    else
        unlink "$temporario"
        erro "Não foi possível exportar. O resumo.csv anterior foi preservado."
    fi
}
verificar_prometheus() {
    local espera=${PROMETHEUS_WAIT_SECONDS:-30}
    [[ "$espera" =~ ^(0|[1-9][0-9]{0,2})$ ]] && [ "$espera" -le 300 ] \
        || erro "PROMETHEUS_WAIT_SECONDS deve ser um inteiro entre 0 e 300."
    local prazo=$((SECONDS + espera)) resposta mensagem
    echo "A aguardar pelo Prometheus e pelo alvo UP (até $espera s)..."
    while true; do
        # Não enviar uma resposta vazia ao leitor JSON se a ligação falhar.
        if resposta=$(curl --noproxy '*' -fsS --max-time 2 \
            http://127.0.0.1:9090/api/v1/targets 2>/dev/null); then
            if mensagem=$(printf '%s' "$resposta" | python3 -c '
import json, sys
from urllib.parse import urlsplit
try:
    data = json.load(sys.stdin)
    targets = data.get("data", {}).get("activeTargets", [])
    matching = [t for t in targets
                if urlsplit(t.get("scrapeUrl", "")).netloc == sys.argv[1] + ":9100"]
    if data.get("status") != "success":
        print("A API do Prometheus ainda não devolveu uma resposta de sucesso.")
    elif not matching:
        print("O alvo ainda não aparece no Prometheus; confirma o IP configurado.")
    elif any(t.get("health") != "up" for t in matching):
        print("O alvo ainda não está UP: " + str([
            t.get("lastError") or t.get("health") for t in matching]))
    else:
        print("Prometheus: alvo UP")
        sys.exit(0)
except (ValueError, TypeError, AttributeError):
    print("A API do Prometheus devolveu uma resposta JSON inválida.")
sys.exit(1)
' "$1"); then
                echo "$mensagem"
                return 0
            fi
        else
            mensagem="A API do Prometheus não responde em 127.0.0.1:9090."
        fi
        if [ "$SECONDS" -ge "$prazo" ]; then
            echo "Consulta os logs no Ubuntu: sudo docker compose -f \"$MONITOR_DIR/compose.yaml\" logs --tail=50 prometheus" >&2
            erro "$mensagem A verificação terminou sem confirmar o alvo UP."
        fi
        sleep 1
    done
}

acao=${1:-ajuda}
if [ "$#" -gt 0 ]; then shift; fi
case "$acao" in
    ajuda|-h|--help) ajuda; exit 0 ;;
    preparar|exportar|guardar|parar) [ "$#" -eq 0 ] || erro "Argumentos a mais." ;;
    iniciar|verificar) [ "$#" -eq 1 ] || erro "Uso: vm.sh $acao IP_CTRL" ;;
    *) ajuda >&2; erro "Comando desconhecido: $acao" ;;
esac
[ "$(uname -s)" = Linux ] || erro "Executa este script no Ubuntu, não no Mac."
necessario ip
if ip link show dev ctrl0 >/dev/null 2>&1; then
    erro "Este terminal parece ser de um nó CORE. Usa o terminal normal do Ubuntu."
fi
necessario python3

case "$acao" in
    preparar)
        necessario docker
        compose version
        privilegiado apt update
        privilegiado apt install -y python3 iproute2 iperf3 iputils-ping curl
        mkdir -p "$MONITOR_DIR/results"
        python3 -B -m unittest discover -s "$MONITOR_DIR/tests" -v
        compose config --quiet
        compose pull
        compose run --rm --no-deps --entrypoint /bin/promtool prometheus \
            check config /etc/prometheus/prometheus.yml
        echo "Preparação concluída. Abre o tp3.xml no CORE e configura a rede de controlo."
        ;;
    iniciar)
        endereco "$@"
        necessario curl
        curl --noproxy '*' -fsS --max-time 5 "http://$1:9100/healthz"
        python3 "$MONITOR_DIR/configure_target.py" "$1"
        compose up -d
        compose ps
        echo "Prometheus: http://127.0.0.1:9090/targets"
        echo "Grafana: http://127.0.0.1:3000 (admin / qosi-fase2, se ainda não alteraste)"
        echo "Para aguardar pela recolha e verificar: bash \"$MONITOR_DIR/vm.sh\" verificar $1"
        ;;
    verificar)
        endereco "$@"
        necessario curl
        curl --noproxy '*' -fsS --max-time 5 "http://$1:9100/healthz"
        curl --noproxy '*' -fsS --max-time 5 "http://$1:9100/metrics" | python3 -c '
import json, math, re, sys
text = sys.stdin.read()
with open(sys.argv[1]) as f:
    interfaces = json.load(f)["interfaces"]
samples = {}
invalid = None
for line in text.splitlines():
    if line.startswith("qosi_collector_success{"):
        print(line)
        labels = dict(re.findall(r"(\w+)=\"([^\"]*)\"", line))
        key = (labels.get("collector"), labels.get("interface"))
        samples[key] = float(line.rsplit(None, 1)[1])
    if re.match(r"^qosi_result_files_invalid(?:\{|\s)", line):
        invalid = float(line.rsplit(None, 1)[1])
expected = {("interfaces", None)} | {
    (kind, iface) for iface in interfaces for kind in ("class", "qdisc")
}
if not expected.issubset(samples) or any(v != 1 for v in samples.values()):
    sys.exit("Há coletores em falta ou com erro; consulta runtime/exporter.log.")
if invalid is None or not math.isfinite(invalid) or invalid != 0:
    sys.exit("Há resultados inválidos ou falta o indicador de validação.")
print("Coletores válidos; resultados inválidos: 0")
' "$MONITOR_DIR/exporter.json"
        verificar_prometheus "$1"
        ;;
    exportar) exportar ;;
    guardar)
        exportar
        # Não usar HOME de root quando o script foi chamado com sudo.
        destino=${HOME}/Downloads
        if [ -n "${SUDO_USER:-}" ]; then
            destino=$(getent passwd "$SUDO_USER" | cut -d: -f6)/Downloads
        fi
        mkdir -p "$destino"
        arquivo=$(python3 - "$destino" <<'PY'
import datetime, os, sys, tempfile
prefix = "monitor-resultados-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-"
fd, path = tempfile.mkstemp(prefix=prefix, suffix=".tar.gz", dir=sys.argv[1])
os.close(fd)
print(path)
PY
)
        if ! privilegiado tar -czf "$arquivo" -C "$MONITOR_DIR" results; then
            unlink "$arquivo"
            erro "Não foi possível guardar o arquivo completo. Os resultados foram mantidos."
        fi
        if [ -n "${SUDO_UID:-}" ]; then
            chown "$SUDO_UID:${SUDO_GID}" "$arquivo"
        else
            privilegiado chown "$(id -u):$(id -g)" "$arquivo"
        fi
        echo "Arquivo: $arquivo"
        echo "Inclui JSON originais, normalizados e CSV. Guarda também as capturas do Grafana."
        ;;
    parar) compose down ;;
esac
