"""Regras de classificação DiffServ (DSCP) por IP de destino, protocolo e porta."""

from utils.packets.packet_managment import PacketManager

# Valores ToS (6 bits superiores = DSCP << 2):
TAGS = {
    "EF": 0b10111000,    # DSCP 46 (0xb8) — VoIP (tempo real)
    "AF31": 0b01101000,  # DSCP 26 (0x68) — Vídeo (prioridade intermédia)
    "DF": 0b00000000,    # DSCP 0  (0x00) — Dados / Best Effort
}

# Recetores na topologia src/tp3.xml:
IP_LIST = {
    "video": "10.0.11.20",
    "dados": "10.0.12.20",
    "voip": "10.0.13.20",
}

PROTO_ICMP = 0x01
PROTO_TCP = 0x06
PROTO_UDP = 0x11
PROTO_OSPF = 0x59


def decidir_classe(p: PacketManager):
    """Determina a etiqueta DiffServ com base em IP de destino, protocolo e porta."""
    proto = p.get_protocol()
    # Não altera o campo ToS/DSCP de pacotes de diagnóstico (ICMP) ou encaminhamento (OSPF).
    if proto in (PROTO_ICMP, PROTO_OSPF):
        return None

    dest_addr = p.get_dest_addr()
    src_addr = p.get_src_addr()
    dest_port = p.get_dest_port()
    src_port = p.get_src_port()

    # VoIP: UDP 5201 (fluxo de voz) e TCP 5201 (canal de controlo do iperf3).
    if proto in (PROTO_UDP, PROTO_TCP) and (
        (dest_addr == IP_LIST["voip"] and dest_port == 5201)
        or (src_addr == IP_LIST["voip"] and src_port == 5201)
    ):
        return "EF"

    # Vídeo: UDP 5202 (fluxo de vídeo) e TCP 5202 (canal de controlo do iperf3).
    if proto in (PROTO_UDP, PROTO_TCP) and (
        (dest_addr == IP_LIST["video"] and dest_port == 5202)
        or (src_addr == IP_LIST["video"] and src_port == 5202)
    ):
        return "AF31"

    # Dados (TCP 5203) e restante tráfego TCP/UDP ficam como Best Effort (DF).
    return "DF"


def classify(p: PacketManager):
    """Aplica a marca DSCP ao pacote e devolve (classe, alterado)."""
    classe = decidir_classe(p)
    if classe is None:
        return None, False
    alterado = p.set_tos(TAGS[classe])
    return classe, alterado