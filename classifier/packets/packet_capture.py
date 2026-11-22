import socket
import select
import fcntl

def packed_c_struct(interface):
    ifr_name = f"{interface}".ljust(16,'\0').encode()

    ifreq = (
        ifr_name + 
        bytes(16)
    )
    return ifreq


def get_ip(interface,sock):

    ip_sock = socket.socket(socket.AF_INET,socket.SOCK_STREAM)

    try:
        ip = socket.inet_ntoa(
            fcntl.ioctl(
                ip_sock.fileno(),
                0x8915,
                packed_c_struct(interface)
            )[20:24]
        )
    except OSError:
        ip = None
    finally:
        ip_sock.close()

    
    return ip


class PacketCapture:
    def __init__(self, interfaces, callback):
        self.callback = callback
        self.sockets = {}
        self.ips = {}


        for interface in interfaces:
            sock = socket.socket(
                socket.AF_PACKET,
                socket.SOCK_RAW,
                socket.ntohs(0x0003)
            )

            sock.bind((interface, 0))

            self.ips[interface] = get_ip(interface,sock)

            self.sockets[sock] = interface
        
    def run(self):
        while True:
            readable, _, _ = select.select(
                self.sockets.keys(),
                [],
                []
            )

            for sock in readable:
                packet, _ = sock.recvfrom(65535)

                interface = self.sockets[sock]

                self.callback(
                    packet,
                    # interface
                )
    
    def run_once(self):
        readable, _, _ = select.select(
            self.sockets.keys(),
            [],
            []
        )

        for sock in readable:
            packet, _ = sock.recvfrom(65535)

            interface = self.sockets[sock]

            self.callback(
                packet,
                # interface
            )