#!/usr/bin/env bash
# Executar num emissor CORE. Não inicia políticas nem altera encaminhamento.
set -euo pipefail
MONITOR_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ajuda() {
    cat <<'EOF'
Uso no emissor CORE: bash monitor/testar.sh [OPÇÕES]
  --cenario NOME     Etiqueta da campanha (por omissão: isolated-data-hora).
  --emissor n1      Nó emissor n1 a n6 (por omissão: n1).
  --repeticoes 3    Número de repetições (por omissão: 3).
  --inicio 1        Primeira repetição (por omissão: 1).
  --duracao 60      Segundos de iperf3 por ensaio (por omissão: 60).

Executa voz, vídeo e dados em sequência, com ping auxiliar após cada ensaio.
Inicia antes servidor.sh em VoIP, Video e Dados. O script recusa substituir
ficheiros existentes. O cenário é uma etiqueta; não ativa/desativa VNFs.
EOF
}
erro() { echo "Erro: $*" >&2; exit 1; }
cenario="isolated-$(date +%Y%m%d-%H%M%S)"
emissor=n1
repeticoes=3
inicio=1
duracao=60
while [ "$#" -gt 0 ]; do
    case "$1" in
        -h|--help) ajuda; exit 0 ;;
        --cenario|--emissor|--repeticoes|--inicio|--duracao)
            [ "$#" -ge 2 ] || erro "Falta o valor de $1."
            case "$1" in
                --cenario) cenario=$2 ;;
                --emissor) emissor=$2 ;;
                --repeticoes) repeticoes=$2 ;;
                --inicio) inicio=$2 ;;
                --duracao) duracao=$2 ;;
            esac
            shift 2 ;;
        *) erro "Opção desconhecida: $1. Usa --help." ;;
    esac
done
[[ "$cenario" =~ ^[A-Za-z0-9_.-]{1,40}$ ]] || erro "Cenário inválido (1 a 40 letras, números, _, . ou -)."
for numero in "$inicio" "$repeticoes" "$duracao"; do
    [[ "$numero" =~ ^[1-9][0-9]{0,5}$ ]] || erro "Usa inteiros positivos, sem zeros iniciais."
done
[ "$duracao" -le 3600 ] || erro "A duração máxima é 3600 segundos."
case "$emissor" in
    n1) endereco=10.0.1.20 ;; n2) endereco=10.0.0.20 ;;
    n3) endereco=10.0.2.20 ;; n4) endereco=10.0.3.20 ;;
    n5) endereco=10.0.4.20 ;; n6) endereco=10.0.5.20 ;;
    *) erro "O emissor deve ser n1, n2, n3, n4, n5 ou n6." ;;
esac
[ "$(uname -s)" = Linux ] || erro "Executa no terminal do emissor CORE no Ubuntu."
for comando in python3 iperf3 ping ip; do
    command -v "$comando" >/dev/null || erro "Falta o comando $comando."
done
if ! ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 | grep -Fxq "$endereco"; then
    erro "Este nó não tem $endereco. Abre o terminal de $emissor."
fi

ultimo=$((inicio + repeticoes - 1))
# Verificar todos os nomes antes do primeiro ensaio, incluindo saídas parciais.
for ((rep=inicio; rep<=ultimo; rep++)); do
    for perfil in 'voice VoIP' 'video Video' 'data Dados'; do
        read -r classe recetor <<< "$perfil"
        prefixo="$cenario--$classe--$rep--$emissor-$recetor"
        for ficheiro in "$MONITOR_DIR/results/$prefixo--iperf3.json" \
            "$MONITOR_DIR/results/$prefixo--ping.json" \
            "$MONITOR_DIR/results/raw/$prefixo-iperf.json" \
            "$MONITOR_DIR/results/raw/$prefixo-ping.txt"; do
            [ ! -e "$ficheiro" ] || erro "Já existe $ficheiro. Usa outro --cenario ou --inicio."
        done
    done
done
for destino in 10.0.11.20 10.0.9.20 10.0.10.20; do
    ping -n -c 1 -W 2 "$destino" >/dev/null \
        || erro "Sem resposta de $destino. Confirma rotas e políticas antes de testar."
done
echo "Cenário: $cenario | Emissor: $emissor | Repetições: $inicio a $ultimo"
echo "Duração por ensaio: $duracao s. São $((repeticoes * 3)) ensaios sequenciais."
echo "O script não altera as políticas. Regista quais VNFs estão ativas."
mkdir -p "$MONITOR_DIR/results"
for ((rep=inicio; rep<=ultimo; rep++)); do
    for perfil in 'voice VoIP 10.0.11.20' 'video Video 10.0.9.20' 'data Dados 10.0.10.20'; do
        read -r classe recetor destino <<< "$perfil"
        python3 "$MONITOR_DIR/probe.py" --destination "$destino" \
            --traffic-class "$classe" --flow "$emissor-$recetor" \
            --scenario "$cenario" --run "$rep" --duration "$duracao"
    done
done
echo "Ensaios concluídos. Seleciona o cenário $cenario no Grafana."
echo "No Ubuntu normal: bash \"$MONITOR_DIR/vm.sh\" guardar"
