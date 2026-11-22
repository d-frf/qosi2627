import os
import socket
from classifier.packets.packet_capture import PacketCapture
from classifier.packets.packet_managment import PacketManager,translate_ip
from utils.utils import *
import traceback

CLASSIFIER_LOG_FILE = "classifier.log"
CLASSIFIER_EXCEPTIONS_FILE = "exceptions_classifier.log"

def debug_interfaces(p:dict):
    for a in p:
        print(f'{a} => {p[a]}')

def grab_net_interfaces(condition : callable = None):
    import socket
    interfaces = socket.if_nameindex()
    return list(filter(lambda x: x != 'lo', [p[1] for p in interfaces]))
    # return list(filter(lambda x: x == 'eth2', [p[1] for p in interfaces]))


def classify_packets(p):
    from classifier.tags import classify

    manager = None
    
    try:
        manager = PacketManager(p)
    except ValueError as e:
        step_info(e,CLASSIFIER_LOG_FILE)
        return

    try:
        classify(manager)
        step_ok(f'Packet processed')
        manager.debug_packet()
    except Exception as e:
        log_on(traceback.format_exc(),CLASSIFIER_EXCEPTIONS_FILE)
        step_fail(f'Failed to classify packet for {manager.get_dest_addr()}',CLASSIFIER_LOG_FILE)
    

def run(interfaces):
    
    try:
        capture = PacketCapture(
            interfaces=interfaces,
            callback=classify_packets
            )
        ips = capture.ips
        debug_interfaces(ips)
    
    except Exception as e:
        log_on(e,CLASSIFIER_EXCEPTIONS_FILE)
        raise Exception("Shutting down due to failure on packet capture setup")

    step_ok("Host IP addresses found",CLASSIFIER_LOG_FILE)

    
    step_ok('Capturing packets...',CLASSIFIER_LOG_FILE)
    
    capture.run()

def server():
    step_info("\n\nStarting classifier",CLASSIFIER_LOG_FILE)

    interfaces = grab_net_interfaces()
    step_ok('Interfaces loaded',CLASSIFIER_LOG_FILE)

    try:
        run(interfaces)
    except Exception as e:
        step_fail(e)
        log_on(traceback.format_exc(),CLASSIFIER_EXCEPTIONS_FILE)

if __name__ == '__main__':
    server()