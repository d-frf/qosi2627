import socket

ETHERNET_TYPES = {
    0x0800: "IPv4",
    0x0806: "ARP",
    0x86DD: "IPv6",
}

IP_PROTOCOL_CODES = {
    0x01: "ICMP",
    0x06: "TCP",
    0x11: "UDP",
    0x59: "OSPF",
}


def translate_ip(raw_ip: bytes) -> str:
    return socket.inet_ntoa(raw_ip)


def compute_ip_checksum(header_bytes: bytes) -> int:
    """Calcula checksum IPv4 segundo RFC 1071."""
    if len(header_bytes) % 2 != 0:
        header_bytes = bytes(header_bytes) + b"\x00"

    total = 0
    for i in range(0, len(header_bytes), 2):
        total += (header_bytes[i] << 8) + header_bytes[i + 1]

    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)

    return (~total) & 0xFFFF


class PacketManager:
    ETH_HEADER_LEN = 0
    IPV4_MIN_HEADER_LEN = 20

    def __init__(self, packet: bytes = None):
        self.src_port = None
        self.dest_port = None
        if packet is not None:
            self.packet = bytearray(packet)
            self._parse_packet()
        else:
            self.packet = None

    def _parse_packet(self):
        if len(self.packet) < self.IPV4_MIN_HEADER_LEN:
            raise ValueError(
                f"Pacote demasiado curto ({len(self.packet)} bytes; mínimo {self.IPV4_MIN_HEADER_LEN})."
            )

        ip_offset = self.ETH_HEADER_LEN

        version_ihl = self.packet[ip_offset]
        
        self.version = version_ihl >> 4
        
        if self.version != 4:
            raise ValueError(f"Pacote não é IPv4 (versão {self.version}).")

        # Num of B 32b or 4B words in the header
        self.ihl = (version_ihl & 0x0F) * 4
        
        if self.ihl < self.IPV4_MIN_HEADER_LEN or len(self.packet) < ip_offset + self.ihl:
            raise ValueError(f"Cabeçalho IPv4 inválido (IHL={self.ihl}, len={len(self.packet)}).")

        self.tos = self.packet[ip_offset + 1]
        
        self.length = (self.packet[ip_offset + 2] << 8) | self.packet[ip_offset + 3]
        
        self.ttl = self.packet[ip_offset + 8]
        
        self.protocol = self.packet[ip_offset + 9]
        
        self.src_addr = bytes(self.packet[ip_offset + 12 : ip_offset + 16])
        
        self.dest_addr = bytes(self.packet[ip_offset + 16 : ip_offset + 20])

        # Lê portas TCP/UDP quando o pacote inclui os 4 primeiros bytes do cabeçalho de transporte.
        l4_offset = ip_offset + self.ihl
        if self.protocol in (0x06, 0x11) and len(self.packet) >= l4_offset + 4:
            self.src_port = (self.packet[l4_offset] << 8) | self.packet[l4_offset + 1]
            self.dest_port = (self.packet[l4_offset + 2] << 8) | self.packet[l4_offset + 3]

    def get_tos(self) -> int:
        return self.tos

    def get_dscp(self) -> int:
        return self.tos >> 2

    def set_tos(self, tos: int) -> bool:
        """Atualiza os 6 bits DSCP preservando os 2 bits inferiores de ECN."""
        new_tos = (tos & 0xFC) | (self.tos & 0x03)
        if self.tos == new_tos:
            return False

        self.tos = new_tos
        self.packet[self.ETH_HEADER_LEN + 1] = self.tos
        self.update_ip_checksum()
        return True

    def get_ttl(self) -> int:
        return self.ttl

    def get_protocol(self) -> int:
        return self.protocol

    def get_length(self) -> int:
        return self.length

    def get_src_addr(self) -> str:
        return translate_ip(self.src_addr)

    def get_dest_addr(self) -> str:
        return translate_ip(self.dest_addr)

    def get_src_port(self):
        return self.src_port

    def get_dest_port(self):
        return self.dest_port

    def get_packet(self) -> bytearray:
        return self.packet

    def update_ip_checksum(self):
        ip_offset = self.ETH_HEADER_LEN
        self.packet[ip_offset + 10] = 0x00
        self.packet[ip_offset + 11] = 0x00

        ihl = (self.packet[ip_offset] & 0x0F) * 4
        new_checksum = compute_ip_checksum(self.packet[ip_offset : ip_offset + ihl])
        self.packet[ip_offset + 10] = (new_checksum >> 8) & 0xFF
        self.packet[ip_offset + 11] = new_checksum & 0xFF

    def debug_packet(self) -> str:
        proto = IP_PROTOCOL_CODES.get(self.protocol, f"OTHER({self.protocol})")
        portas = f" ({self.src_port}->{self.dest_port})" if self.dest_port is not None else ""
        return (
            f"[PACKET] {proto}{portas} | {self.get_src_addr()} -> {self.get_dest_addr()} | "
            f"TTL={self.ttl} | TOS=0x{self.tos:02x} (DSCP={self.get_dscp()}) | LEN={self.length}"
        )