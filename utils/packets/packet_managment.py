import socket
from utils.utils import byte_and

def translate_ip(t: bytes):
    import traceback
    try:
        return socket.inet_ntoa(t)
    except Exception as e:
        print(traceback.format_exc())
        print("Exception while translating IP:", str(t), "Error:", e)

def debug_ethernet_type():
    if manager.eth_type in ETHERNET_TYPES:
        return ETHERNET_TYPES[manager.eth_type]
    return None

ETHERNET_TYPES = {
    0x0800:"IPv4",
    0x0806:"IPv6",
    0x86DD:"ARP",
}

IP_PROTOCOL_CODES = {
    0x06:"TCP",
    0x11:"UDP",
    0x01: "ICMP",
    0x59: "OSPF"
}

def compute_ip_checksum(header_bytes):
    """
    RFC 1071
    """
    if len(header_bytes) % 2 != 0:
        header_bytes += b'\x00'

    s = 0
    for i in range(0,len(header_bytes),2):
        word = (header_bytes[i] << 8) + header_bytes[i+1]
        s += word

    while (s >> 16):
        s = (s & 0xFFFF) + (s >> 16)

    return ~s & 0xFFFF

class PacketManager:
    ETH_HEADER_LEN = 0
    IPV4_MIN_HEADER_LEN = 20
    ETHERTYPE_IPV4 = 0x0800

    def __init__(self, packet: bytes = None):
        if packet:
            self.packet : bytearray = bytearray(packet)
            self._parse_packet()
        else:
            self.packet = None

    def _parse_packet(self):
        min_len = self.IPV4_MIN_HEADER_LEN
        if len(self.packet) < min_len:
            raise ValueError(f'Packet is too short ({len(self.packet)} bytes). Minimum required is {min_len} bytes.')

        # # 1. Parse Ethernet Header
        # self.eth_dest = self.packet[0:5]
        # self.eth_src = self.packet[6:11]
        # self.eth_type = (self.packet[12] << 8) | self.packet[13]

        # # Verify if it's an IPv4 packet
        # if self.eth_type != self.ETHERTYPE_IPV4:
        #     if self.eth_type in ETHERNET_TYPES:
        #         raise ValueError(f'Not an IPv4 packet (EtherType: {ETHERNET_TYPES[self.eth_type]})')
        #     raise ValueError(f'Not an IPv4 packet (EtherType: 0x{self.eth_type:04x})')

        # 2. Parse IPv4 Header (Offset by Ethernet header length)
        ip_offset = self.ETH_HEADER_LEN

        version_ihl = self.packet[ip_offset]
        # self.version = version_ihl >> 4
        self.ihl = (version_ihl & 0x0F) #* 4  # Header length in bytes

        self.tos = self.packet[ip_offset + 1] & 0xFF
        self.length = ((self.packet[ip_offset + 2] << 8) | self.packet[ip_offset + 3])
        self.ttl = self.packet[ip_offset + 8] & 0xFF
        self.protocol = self.packet[ip_offset + 9] & 0xFF

        # if self.protocol == 0x59:
        #     raise ValueError("OSPF protocol packet")

        # Correct 4-byte slices for IPv4 addresses relative to ip_offset
        self.src_addr = self.packet[ip_offset + 12 : ip_offset + 16]
        self.dest_addr = self.packet[ip_offset + 16 : ip_offset + 20]

    
    def get_tos(self):
        return bytes_and(self.tos)

    def set_tos(self,tos):

        if self.tos == tos:
            return
            
        self.tos = tos
        self.packet[self.ETH_HEADER_LEN + 1] = self.tos
        self.update_ip_checksum()
    
    def get_ttl(self):
        return byte_and(self.ttl)

    def get_protocol(self):
        return bytes_and(self.protocol)

    def get_length(self):
        return bytes_and(self.length)
    
    def get_src_addr(self):
        return translate_ip(self.src_addr)
    
    def get_dest_addr(self):
        return translate_ip(self.dest_addr)

    def get_packet(self):
        return self.packet

    def update_ip_checksum(self):

        self.packet[self.ETH_HEADER_LEN + 10] = 0x00
        self.packet[self.ETH_HEADER_LEN + 11] = 0x00

        # ihl = number of 32-bit words
        ihl = (self.packet[self.ETH_HEADER_LEN] & 0b00001111) * 4
        ip_header = self.packet[self.ETH_HEADER_LEN:self.ETH_HEADER_LEN + ihl]

        new_checksum = compute_ip_checksum(ip_header)

        self.packet[self.ETH_HEADER_LEN + 10] = (new_checksum >> 8) & 0xFF
        self.packet[self.ETH_HEADER_LEN + 11] = new_checksum & 0xFF


    def debug_packet(self):
        proto_name = IP_PROTOCOL_CODES.get(self.protocol,f"OTHER ({self.protocol})")

        debug_msg = (
            f"[PACKET DEBUG]"
            f"PROTO: {proto_name} | "
            f"SRC: {self.get_src_addr()} --> "
            f"DEST: {self.get_dest_addr()} | "
            f"TTL: {self.ttl} | "
            f"TOS: 0x{self.tos:02x} | "
            f"LENGTH: {self.length}"
        )

        # print(debug_msg)
        return debug_msg