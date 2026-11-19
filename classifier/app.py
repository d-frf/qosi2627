import os

CLASSIFIER_LOG_FILE = "classifier.txt"

def log(text):
    from utils import log_on
    log_on(text,CLASSIFIER_LOG_FILE)


def classifier():
    pass

def run():
    pass

def server():
    from utils import step_fail,step_ok,step_error
    step_ok("Starting classifier",CLASSIFIER_LOG_FILE)

    # Get hostname
    host_ip = get_host_ip()
    if not host_ip[1]:
        step_fail(host_ip[1])
        raise Exception("Server could not setup")
    step_ok(f"Host IP address: {host_ip[0]}")
    
    # Check if packets are coming towards the port
    packets_check = check_packets_default_is_host_ip(host_ip)
    if not packets_check:
        step_fail("Packet redirection is not done")
        raise Exception("Server could not setup")
    step_ok(f'VNF active')

    # Open port and run state machine
    run()