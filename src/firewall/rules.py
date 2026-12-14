"""Regras de controlo de acesso da VNF Firewall (bloqueio P2P interno e portas não autorizadas)."""

from utils.packets.packet_managment import PacketManager

# Domínio interno de clientes/routers de acesso em src/tp3.xml (10.0.0.0/24 a 10.0.9.0/24).
_DOMAIN_IP_PREFIX = [10, 0, 9]

PROTO_ICMP = 0x01
PROTO_TCP = 0x06
PROTO_UDP = 0x11
PROTO_OSPF = 0x59

# Fluxos autorizados para os servidores (inclui TCP de controlo do iperf3 em 5201/5202).
SERVIDORES_AUTORIZADOS = {
    ("10.0.13.20", PROTO_UDP, 5201),  # VoIP dados
    ("10.0.13.20", PROTO_TCP, 5201),  # VoIP controlo iperf3
    ("10.0.11.20", PROTO_UDP, 5202),  # Vídeo dados
    ("10.0.11.20", PROTO_TCP, 5202),  # Vídeo controlo iperf3
    ("10.0.12.20", PROTO_TCP, 5203),  # Dados TCP
}
IPS_SERVIDORES = {"10.0.11.20", "10.0.12.20", "10.0.13.20"}


def _is_in_domain(octets) -> bool:
    return (
        int(octets[0]) == _DOMAIN_IP_PREFIX[0]
        and int(octets[1]) == _DOMAIN_IP_PREFIX[1]
        and int(octets[2]) <= _DOMAIN_IP_PREFIX[2]
    )


def check_for_p2p(manager: PacketManager) -> bool:
    """Devolve True se NÃO for tráfego P2P interno (ambos os extremos no domínio 10.0.0-9.x)."""
    src = manager.get_src_addr().split(".")
    dest = manager.get_dest_addr().split(".")
    return not (_is_in_domain(src) and _is_in_domain(dest))


def verificar_pacote(manager: PacketManager):
    """Avalia um pacote IPv4 e devolve (permitido: bool, motivo: str)."""
    proto = manager.get_protocol()

    # Mantém sempre encaminhamento dinâmico (OSPF) e diagnóstico (ICMP / ping).
    if proto in (PROTO_OSPF,):
        return True, "controlo_diagnostico"

    # 1) Bloqueia comunicação P2P entre hosts internos do domínio.
    if not check_for_p2p(manager):
        return False, "p2p_bloqueado"

    src_ip = manager.get_src_addr()
    dest_ip = manager.get_dest_addr()
    src_port = manager.get_src_port()
    dest_port = manager.get_dest_port()
    
    # 2) Permite tráfego autorizado de clientes -> servidores nas portas definidas.
    if dest_ip in IPS_SERVIDORES:
        if proto in (PROTO_ICMP,):
            return True, "controlo_diagnostico"
        if (dest_ip, proto, dest_port) in SERVIDORES_AUTORIZADOS:
            return True, "fluxo_autorizado"
        return False, "porta_nao_autorizada"

    # 3) Permite respostas de retorno dos servidores -> clientes.
    if src_ip in IPS_SERVIDORES:
        if proto in (PROTO_ICMP,):
            return True, "controlo_diagnostico"
        if (src_ip, proto, src_port) in SERVIDORES_AUTORIZADOS:
            return True, "retorno_autorizado"
        return False, "porta_nao_autorizada"

    return False, "destino_nao_autorizado"


def _test_check_for_p2p():
    manager = PacketManager()

    # Ambos fora do domínio -> permitido (True)
    manager.get_src_addr = lambda: "192.168.1.10"
    manager.get_dest_addr = lambda: "172.16.0.5"
    print("Test 1:", "PASS" if check_for_p2p(manager) is True else "FAIL")

    # Origem interna -> destino externo -> permitido (True)
    manager.get_src_addr = lambda: "10.0.0.20"
    manager.get_dest_addr = lambda: "10.0.13.20"
    print("Test 2:", "PASS" if check_for_p2p(manager) is True else "FAIL")

    # Origem externa -> destino interno (retorno) -> permitido (True)
    manager.get_src_addr = lambda: "10.0.13.20"
    manager.get_dest_addr = lambda: "10.0.0.20"
    print("Test 3:", "PASS" if check_for_p2p(manager) is True else "FAIL")

    # Ambos internos (P2P entre clientes) -> bloqueado (False)
    manager.get_src_addr = lambda: "10.0.0.20"
    manager.get_dest_addr = lambda: "10.0.6.20"
    print("Test 4:", "PASS" if check_for_p2p(manager) is False else "FAIL")


if __name__ == "__main__":
    _test_check_for_p2p()