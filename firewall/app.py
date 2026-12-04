from netfilterqueue import NetfilterQueue
from utils.packets.packet_managment import PacketManager
from utils.utils import step_debug,step_error,step_fail,step_info,step_ok

FIREWALL_LOG_FILE = "firewall.log"
FIREWALL_EXCEPTIONS_FILE = "exceptions_firewall.log"

def rules(manager : PacketManager):
    from firewall.rules import check_for_p2p

    return \
        check_for_p2p(manager)

def verify_packet(nfpacket):

    packet = nfpacket.get_payload()


    try:

        manager = PacketManager(packet)

        if rules(manager): 

            step_ok('LEGIT TRAFFIC',FIREWALL_LOG_FILE)

            nfpacket.accept()
            return
        
        step_ok("P2P DETECTED",FIREWALL_LOG_FILE)
        nfpacket.drop()
        

    except ValueError as e:
        # Non-IPv4 or ignored packets pass through untouched
        step_info(f"Packet from not processed")
        step_info(traceback.format_exc())
        step_info(f'{payload}')
        nfpacket.accept()
    except Exception as e:
        log_on(traceback.format_exc(), FIREWALL_EXCEPTIONS_FILE)
        # If something fails, still accept the packet so traffic doesn't stall completely
        nfpacket.accept()




def run_nfqueue():
    nfqueue = NetfilterQueue()
    nfqueue.bind(0, verify_packet)
    
    step_ok("Bound to NFQUEUE 0. Waiting for packets...", FIREWALL_LOG_FILE)
    
    try:
        nfqueue.run()
    except KeyboardInterrupt:
        step_info("\n[INFO] Unbinding and shutting down NFQUEUE...",FIREWALL_LOG_FILE)
        nfqueue.unbind()

if __name__ == '__main__':
    run_nfqueue()