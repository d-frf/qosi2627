"""VNF de Policiamento (Token Bucket por DSCP, UDP+TCP) e Agendamento (tc HTB) no router policer."""

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import signal
import subprocess

if __package__:
    from .token_bucket import TokenBucket
else:
    from token_bucket import TokenBucket

NUMERO_FILA = 12
CADEIA = "QOS_POLICER"
INTERFACE_ENTRADA = "eth0"
INTERFACE_SAIDA = "eth1"

# IPs do router policer (ID 12) em src/tp3.xml.
IP_ENTRADA = "10.0.9.2"
IP_SAIDA = "10.0.10.1"

# Capacidade da ligação gargalo (policer:eth1 -> monitor:eth0) e políticas por classe DSCP.
# Para os ensaios de otimização (Fase 3), ajustar estes valores e reconstruir a imagem Docker.
LINK_MBPS = 10.0
POLITICAS = {
    "voip":  {"dscp": 46, "taxa_mbps": 1.0, "burst_bytes": 15_000, "fila_mbps": 1.0, "prio": 0, "limite_fila": 20},
    "video": {"dscp": 26, "taxa_mbps": 6.5, "burst_bytes": 75_000, "fila_mbps": 6.5, "prio": 1, "limite_fila": 50},
    "dados": {"dscp": 0,  "taxa_mbps": 3.0, "burst_bytes": 50_000, "fila_mbps": 2.5, "prio": 2, "limite_fila": 50},
}
DSCP_PARA_CLASSE = {pol["dscp"]: nome for nome, pol in POLITICAS.items()}


def classe_por_dscp(dscp):
    return DSCP_PARA_CLASSE.get(dscp, "dados")


class EstadoPolicer:
    """Mantém um Token Bucket e contadores independentes para cada classe DSCP."""

    def __init__(self, politicas=POLITICAS, relogio=None):
        self.politicas = politicas
        self.baldes = {}
        self.estatisticas = {}
        for classe, pol in politicas.items():
            kwargs = {"relogio": relogio} if relogio is not None else {}
            self.baldes[classe] = TokenBucket(pol["taxa_mbps"], pol["burst_bytes"], **kwargs)
            self.estatisticas[classe] = {
                "pacotes_aceites": 0,
                "pacotes_descartados": 0,
                "bytes_aceites": 0,
                "bytes_descartados": 0,
            }
        self.outros = {"invalidos": 0}

    def processar(self, pacote):
        dados = pacote.get_payload()
        if len(dados) < 20 or (dados[0] >> 4) != 4:
            self.outros["invalidos"] += 1
            pacote.drop()
            return

        tamanho_cabecalho = (dados[0] & 0x0F) * 4
        tamanho_pacote = int.from_bytes(dados[2:4], "big")
        if not 20 <= tamanho_cabecalho <= tamanho_pacote <= len(dados):
            self.outros["invalidos"] += 1
            pacote.drop()
            return

        # Lê os 6 bits DSCP (ignora os 2 bits ECN) sem modificar o pacote.
        classe = classe_por_dscp(dados[1] >> 2)
        contadores = self.estatisticas[classe]

        if self.baldes[classe].permitir(tamanho_pacote):
            contadores["pacotes_aceites"] += 1
            contadores["bytes_aceites"] += tamanho_pacote
            pacote.accept()
        else:
            contadores["pacotes_descartados"] += 1
            contadores["bytes_descartados"] += tamanho_pacote
            pacote.drop()


def _kbit(mbps):
    return f"{max(1, int(round(mbps * 1000)))}kbit"


def comandos_agendamento(link_mbps=LINK_MBPS, politicas=POLITICAS, interface=INTERFACE_SAIDA):
    """Comandos tc para hierarquia HTB + prioridade por DSCP na saída eth1."""
    link = _kbit(link_mbps)
    voip, video, dados = politicas["voip"], politicas["video"], politicas["dados"]
    return [
        ["tc", "qdisc", "replace", "dev", interface, "root", "handle", "1:", "htb", "default", "30"],
        ["tc", "class", "add", "dev", interface, "parent", "1:", "classid", "1:1",
         "htb", "rate", link, "ceil", link],
        # 1:10 VoIP (EF, prio 0)
        ["tc", "class", "add", "dev", interface, "parent", "1:1", "classid", "1:10",
         "htb", "rate", _kbit(voip["fila_mbps"]), "ceil", link, "prio", str(voip["prio"])],
        ["tc", "qdisc", "add", "dev", interface, "parent", "1:10", "handle", "10:",
         "pfifo", "limit", str(voip["limite_fila"])],
        # 1:20 Vídeo (AF31, prio 1)
        ["tc", "class", "add", "dev", interface, "parent", "1:1", "classid", "1:20",
         "htb", "rate", _kbit(video["fila_mbps"]), "ceil", link, "prio", str(video["prio"])],
        ["tc", "qdisc", "add", "dev", interface, "parent", "1:20", "handle", "20:",
         "pfifo", "limit", str(video["limite_fila"])],
        # 1:30 Dados / Best Effort (DF, prio 2, default)
        ["tc", "class", "add", "dev", interface, "parent", "1:1", "classid", "1:30",
         "htb", "rate", _kbit(dados["fila_mbps"]), "ceil", link, "prio", str(dados["prio"])],
        ["tc", "qdisc", "add", "dev", interface, "parent", "1:30", "handle", "30:",
         "pfifo", "limit", str(dados["limite_fila"])],
        # Filtros por DSCP (máscara 0xfc preserva ECN)
        ["tc", "filter", "add", "dev", interface, "protocol", "ip", "parent", "1:0", "prio", "1",
         "u32", "match", "ip", "dsfield", f"0x{voip['dscp'] << 2:02x}", "0xfc", "flowid", "1:10"],
        ["tc", "filter", "add", "dev", interface, "protocol", "ip", "parent", "1:0", "prio", "2",
         "u32", "match", "ip", "dsfield", f"0x{video['dscp'] << 2:02x}", "0xfc", "flowid", "1:20"],
    ]


def iptables(*argumentos, verificar=True):
    return subprocess.run(
        ["iptables", "-w", "5", "-t", "mangle", *argumentos],
        check=verificar, capture_output=True, text=True, timeout=10,
    )


def remover_regras():
    salto = ["FORWARD", "-i", INTERFACE_ENTRADA, "-o", INTERFACE_SAIDA, "-j", CADEIA]
    while iptables("-C", *salto, verificar=False).returncode == 0:
        iptables("-D", *salto)
    if iptables("-S", CADEIA, verificar=False).returncode == 0:
        iptables("-F", CADEIA)
        iptables("-X", CADEIA)


def configurar_regras():
    remover_regras()
    iptables("-N", CADEIA)
    for proto in ("udp", "tcp"):
        iptables(
            "-A", CADEIA, "-p", proto, "-j", "NFQUEUE",
            "--queue-num", str(NUMERO_FILA), "--queue-bypass",
        )
    iptables("-I", "FORWARD", "1", "-i", INTERFACE_ENTRADA, "-o", INTERFACE_SAIDA, "-j", CADEIA)


def configurar_agendamento():
    for cmd in comandos_agendamento():
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=5)


def remover_agendamento():
    subprocess.run(
        ["tc", "qdisc", "del", "dev", INTERFACE_SAIDA, "root"],
        check=False, capture_output=True, text=True, timeout=5,
    )


def confirmar_interfaces():
    resposta = subprocess.run(
        ["ip", "-j", "-4", "addr", "show"],
        check=True, capture_output=True, text=True, timeout=5,
    )
    enderecos = {
        iface["ifname"]: {a["local"] for a in iface.get("addr_info", [])}
        for iface in json.loads(resposta.stdout)
    }
    if IP_ENTRADA not in enderecos.get(INTERFACE_ENTRADA, set()) or IP_SAIDA not in enderecos.get(INTERFACE_SAIDA, set()):
        raise RuntimeError(f"Interfaces diferentes das esperadas no policer ({INTERFACE_ENTRADA}={IP_ENTRADA}, {INTERFACE_SAIDA}={IP_SAIDA}).")


def guardar_resultados(pasta, inicio, estado):
    fim = datetime.now(timezone.utc)
    nome = "policer_" + inicio.strftime("%Y%m%d_%H%M%S_%f")
    caminho_csv = pasta / f"{nome}.csv"

    campos = [
        "classe", "dscp", "taxa_mbps", "burst_bytes", "fila_mbps",
        "pacotes_aceites", "pacotes_descartados", "bytes_aceites", "bytes_descartados",
    ]
    with caminho_csv.open("x", newline="", encoding="utf-8") as ficheiro:
        tabela = csv.DictWriter(ficheiro, fieldnames=campos, extrasaction="ignore")
        tabela.writeheader()
        for classe, pol in estado.politicas.items():
            contadores = estado.estatisticas[classe]
            tabela.writerow({"classe": classe, **pol, **contadores})
            print(f"{classe} (DSCP {pol['dscp']}): {contadores}", flush=True)

    metadados = {
        "inicio_utc": inicio.isoformat(),
        "fim_utc": fim.isoformat(),
        "sentido": f"{INTERFACE_ENTRADA} -> {INTERFACE_SAIDA}",
        "protocolos": ["UDP/IPv4", "TCP/IPv4"],
        "fila_nfqueue": NUMERO_FILA,
        "link_mbps": LINK_MBPS,
        "politicas": estado.politicas,
        "classes": estado.estatisticas,
        "outros_pacotes": estado.outros,
    }
    pasta.joinpath(f"{nome}.json").write_text(
        json.dumps(metadados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Resultados guardados em {caminho_csv}", flush=True)


def pasta_resultados(base_docker=Path("/resultados")):
    """Usa /resultados no contentor Docker ou src/policer/resultados/ em execução direta."""
    if base_docker.is_dir():
        return base_docker
    return Path(__file__).resolve().parent / "resultados"


def parar(_sinal, _contexto):
    raise KeyboardInterrupt


def main():
    from netfilterqueue import NetfilterQueue

    confirmar_interfaces()
    estado = EstadoPolicer()
    pasta = pasta_resultados()
    pasta.mkdir(parents=True, exist_ok=True)
    inicio = datetime.now(timezone.utc)
    fila = NetfilterQueue()

    fila.bind(NUMERO_FILA, estado.processar)
    signal.signal(signal.SIGTERM, parar)
    try:
        configurar_agendamento()
        configurar_regras()
        print(f"Policer ativo na NFQUEUE {NUMERO_FILA} + agendamento HTB ({LINK_MBPS} Mbit/s).", flush=True)
        for classe, pol in POLITICAS.items():
            print(f"  {classe:5s} (DSCP {pol['dscp']:2d}): policer={pol['taxa_mbps']} Mbit/s (burst {pol['burst_bytes']} B), fila={pol['fila_mbps']} Mbit/s", flush=True)
        fila.run()
    except KeyboardInterrupt:
        print("\nA terminar o policer...", flush=True)
    finally:
        try:
            remover_regras()
            remover_agendamento()
        finally:
            fila.unbind()
            guardar_resultados(pasta, inicio, estado)


if __name__ == "__main__":
    main()
