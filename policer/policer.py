"""Policiamento UDP/IPv4 dos seis clientes, no sentido eth0 -> eth1."""

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import signal
import socket
import subprocess

from netfilterqueue import NetfilterQueue
from token_bucket import TokenBucket


# Cada IP representa um cliente com contrato independente de 6 Mbit/s.
IPS_CLIENTES = (
    "10.0.1.20",  # n1
    "10.0.0.20",  # n2
    "10.0.2.20",  # n7
    "10.0.3.20",  # n8
    "10.0.4.20",  # n9
    "10.0.5.20",  # n10
)
TAXA_MBPS = 6
BURST_BYTES = 75_000
NUMERO_FILA = 12
CADEIA = "QOS_POLICER"

clientes = {}
estatisticas = {}
for ip in IPS_CLIENTES:
    clientes[ip] = TokenBucket(TAXA_MBPS, BURST_BYTES)
    estatisticas[ip] = {
        "pacotes_aceites": 0,
        "pacotes_descartados": 0,
        "bytes_aceites": 0,
        "bytes_descartados": 0,
    }

# Estes contadores ajudam a identificar tráfego fora das políticas esperadas.
outros = {"invalidos": 0, "sem_politica": 0}


def processar(pacote):
    dados = pacote.get_payload()

    if len(dados) < 20 or dados[0] >> 4 != 4:
        outros["invalidos"] += 1
        pacote.drop()
        return

    tamanho_cabecalho = (dados[0] & 15) * 4
    tamanho_pacote = int.from_bytes(dados[2:4], "big")
    if not 20 <= tamanho_cabecalho <= tamanho_pacote <= len(dados):
        outros["invalidos"] += 1
        pacote.drop()
        return

    # Lê o IP de origem sem alterar o pacote ou a marca DSCP.
    origem = socket.inet_ntoa(dados[12:16])
    balde = clientes.get(origem)
    if balde is None:
        outros["sem_politica"] += 1
        pacote.accept()
        return

    contadores = estatisticas[origem]
    if balde.permitir(tamanho_pacote):
        contadores["pacotes_aceites"] += 1
        contadores["bytes_aceites"] += tamanho_pacote
        pacote.accept()
    else:
        contadores["pacotes_descartados"] += 1
        contadores["bytes_descartados"] += tamanho_pacote
        pacote.drop()


def iptables(*argumentos, verificar=True):
    """Executa argumentos separados, sem construir comandos de shell."""
    return subprocess.run(
        ["iptables", "-w", "5", "-t", "mangle", *argumentos],
        check=verificar,
        capture_output=True,
        text=True,
        timeout=10,
    )


def remover_regras():
    # Remove apenas a nossa ligação e a nossa cadeia, preservando outras regras.
    salto = ["FORWARD", "-i", "eth0", "-o", "eth1", "-j", CADEIA]
    while iptables("-C", *salto, verificar=False).returncode == 0:
        iptables("-D", *salto)

    if iptables("-S", CADEIA, verificar=False).returncode == 0:
        iptables("-F", CADEIA)
        iptables("-X", CADEIA)


def configurar_regras():
    remover_regras()

    # Retira as regras manuais exatas usadas nos testes anteriores.
    # Caso contrário, o mesmo pacote poderia consultar o balde duas vezes.
    for ip in IPS_CLIENTES:
        regra_antiga = [
            "FORWARD", "-i", "eth0", "-o", "eth1", "-s", ip,
            "-p", "udp", "-j", "NFQUEUE", "--queue-num", str(NUMERO_FILA),
        ]
        while iptables("-C", *regra_antiga, verificar=False).returncode == 0:
            iptables("-D", *regra_antiga)

    iptables("-N", CADEIA)
    for ip in IPS_CLIENTES:
        iptables(
            "-A", CADEIA, "-s", ip, "-p", "udp", "-j", "NFQUEUE",
            "--queue-num", str(NUMERO_FILA),
        )

    # Só desvia tráfego depois de a fila e todas as políticas estarem prontas.
    iptables("-I", "FORWARD", "1", "-i", "eth0", "-o", "eth1", "-j", CADEIA)


def guardar_resultados(pasta, inicio):
    fim = datetime.now(timezone.utc)
    nome = "policer_" + inicio.strftime("%Y%m%d_%H%M%S_%f")
    caminho = pasta / (nome + ".csv")

    # Uma linha por cliente, com os totais de toda a execução.
    campos = ["ip", "taxa_mbps", "burst_bytes", *estatisticas[IPS_CLIENTES[0]]]
    with caminho.open("x", newline="", encoding="utf-8") as ficheiro:
        tabela = csv.DictWriter(ficheiro, fieldnames=campos)
        tabela.writeheader()
        for ip, contadores in estatisticas.items():
            tabela.writerow({
                "ip": ip, "taxa_mbps": TAXA_MBPS,
                "burst_bytes": BURST_BYTES, **contadores,
            })
            print(f"{ip}: {contadores}", flush=True)

    # O JSON guarda o período e os parâmetros para interpretar o CSV.
    metadados = {
        "inicio_utc": inicio.isoformat(),
        "fim_utc": fim.isoformat(),
        "sentido": "eth0 -> eth1",
        "protocolo": "UDP/IPv4",
        "unidade_bytes": "pacote IP, incluindo cabecalho",
        "fila": NUMERO_FILA,
        "outros_pacotes": outros,
        "clientes": estatisticas,
        "taxa_mbps_por_cliente": TAXA_MBPS,
        "burst_bytes_por_cliente": BURST_BYTES,
    }
    pasta.joinpath(nome + ".json").write_text(
        json.dumps(metadados, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Resultados guardados em {caminho}", flush=True)


def parar(sinal, contexto):
    # docker stop envia SIGTERM. Usa a mesma limpeza que Ctrl+C.
    raise KeyboardInterrupt


def main():
    # Confirma que estamos na rede do n12 antes de instalar regras.
    resposta = subprocess.run(
        ["ip", "-j", "-4", "addr", "show"],
        check=True, capture_output=True, text=True, timeout=5,
    )
    enderecos = {}
    for interface in json.loads(resposta.stdout):
        enderecos[interface["ifname"]] = {
            endereco["local"] for endereco in interface["addr_info"]
        }
    if (
        "10.0.14.2" not in enderecos.get("eth0", set())
        or "10.0.7.1" not in enderecos.get("eth1", set())
    ):
        raise RuntimeError("Interfaces diferentes das esperadas no n12.")

    pasta = Path("/resultados")
    pasta.mkdir(parents=True, exist_ok=True)
    inicio = datetime.now(timezone.utc)
    fila = NetfilterQueue()

    # Uma segunda execução falha aqui antes de mexer nas regras existentes.
    fila.bind(NUMERO_FILA, processar)
    signal.signal(signal.SIGTERM, parar)
    try:
        configurar_regras()
        print("Policer ativo na NFQUEUE 12.", flush=True)
        for ip in IPS_CLIENTES:
            print(f"Cliente {ip}: {TAXA_MBPS} Mbit/s", flush=True)
        fila.run()
    except KeyboardInterrupt:
        print("\nA terminar o policer...", flush=True)
    finally:
        try:
            # Primeiro deixa de desviar pacotes. Só depois desliga a fila.
            remover_regras()
        finally:
            fila.unbind()
            guardar_resultados(pasta, inicio)


if __name__ == "__main__":
    main()
