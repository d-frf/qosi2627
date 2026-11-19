import socket
import select


class PacketCapture:
    def __init__(self, interfaces, callback):
        self.callback = callback
        self.sockets = {}

        for interface in interfaces:
            sock = socket.socket(
                socket.AF_PACKET,
                socket.SOCK_RAW,
                socket.ntohs(0x0003)
            )

            sock.bind((interface, 0))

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
                    interface
                )