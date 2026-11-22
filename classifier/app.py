from netfilterqueue import NetfilterQueue
import traceback
from classifier.tags import classify
from classifier.packets.packet_managment import PacketManager
from utils.utils import step_ok, step_info, step_fail, log_on

CLASSIFIER_LOG_FILE = "classifier.log"
CLASSIFIER_EXCEPTIONS_FILE = "exceptions_classifier.log"

def modify_packet(nfpacket):
    print("--- RAW PACKET HIT CALLBACK ---") # Add this
    payload = nfpacket.get_payload()
    print(f"Payload length: {len(payload)}") # Add this

    # Get the raw packet payload as bytes
    payload = nfpacket.get_payload()
    
    try:
        manager = PacketManager(payload)
        
        # debug_msg = f"[NFQUEUE] Intercepted packet from {manager.get_src_addr()} to {manager.get_dest_addr()}"
        # print(debug_msg)
        
        # Apply your classification rules (which calls set_tos)
        classify(manager)
        
        # IMPORTANT: If your PacketManager modifies fields in-place on self.packet,
        # you need to make sure the modified bytes are updated back into nfpacket.
        # (See note below on updating headers and recalculating checksums).
        
        step_ok(manager.debug_packet(),CLASSIFIER_LOG_FILE)
        nfpacket.accept()  # Release the packet back to the kernel to resume routing
        
    except ValueError as e:
        # Non-IPv4 or ignored packets pass through untouched
        step_info(f"Packet from not processed")
        step_info(traceback.format_exc())
        step_info(f'{payload}')
        nfpacket.accept()
    except Exception as e:
        log_on(traceback.format_exc(), CLASSIFIER_EXCEPTIONS_FILE)
        # If something fails, still accept the packet so traffic doesn't stall completely
        nfpacket.accept()

def run_nfqueue():
    nfqueue = NetfilterQueue()
    nfqueue.bind(0, modify_packet)
    
    step_ok("Bound to NFQUEUE 0. Waiting for packets...", CLASSIFIER_LOG_FILE)
    
    try:
        nfqueue.run()
    except KeyboardInterrupt:
        print("\n[INFO] Unbinding and shutting down NFQUEUE...")
        nfqueue.unbind()

if __name__ == '__main__':
    run_nfqueue()