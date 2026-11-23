#!/usr/bin/env bash
# Executar no terminal CORE do recetor correspondente; parar com Ctrl+C.
set -euo pipefail
ajuda() {
    echo "Uso no recetor CORE: bash monitor/servidor.sh voip|video|dados"
    echo "Deixa este terminal aberto. Para terminar o servidor, usa Ctrl+C."
}
erro() { echo "Erro: $*" >&2; exit 1; }
if [ "$#" -eq 0 ] || [ "${1:-}" = --help ] || [ "${1:-}" = -h ]; then
    ajuda; exit 0
fi
[ "$#" -eq 1 ] || erro "Indica apenas o recetor: voip, video ou dados."
case "$1" in
    voip|voz) endereco=10.0.11.20; porta=5201 ;;
    video) endereco=10.0.9.20; porta=5202 ;;
    dados|data) endereco=10.0.10.20; porta=5203 ;;
    *) ajuda >&2; erro "Recetor desconhecido: $1" ;;
esac
[ "$(uname -s)" = Linux ] || erro "Executa no recetor CORE do Ubuntu."
command -v iperf3 >/dev/null || erro "Instala iperf3 no Ubuntu."
if ! ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$endereco"; then
    erro "Este nó não tem $endereco. Abre o terminal do recetor $1."
fi
echo "Servidor $1 em $endereco:$porta. Mantém o terminal aberto; Ctrl+C para parar."
exec iperf3 -s -B "$endereco" -p "$porta" -J
