from utils.packets.packet_managment import PacketManager

_DOMAIN_IP_PREFIX = [10,0,9]

def check_for_p2p(manager : PacketManager):
    src = manager.get_src_addr().split('.')
    dest = manager.get_dest_addr().split('.')

    return \
        not (_is_in_domain(src) and \
            _is_in_domain(dest))

def _is_in_domain(values: list[int]):

    if int(values[0]) != _DOMAIN_IP_PREFIX[0]:
        return False

    if int(values[1]) != _DOMAIN_IP_PREFIX[1]:
        return False

    if int(values[2]) <= _DOMAIN_IP_PREFIX[2]:
        return True

    return False


def _test_check_for_p2p():
    manager = PacketManager()

    # Both IPs outside the domain
    manager.get_src_addr = lambda: "192.168.1.10"
    manager.get_dest_addr = lambda: "172.16.0.5"

    result = check_for_p2p(manager)
    print("Test 1:", "PASS" if result is True else "FAIL")

    # Source inside domain
    manager.get_src_addr = lambda: "10.0.8.10"
    manager.get_dest_addr = lambda: "172.16.0.5"

    result = check_for_p2p(manager)
    print("Test 2:", "PASS" if result is False else "FAIL")

    # Destination inside domain
    manager.get_src_addr = lambda: "192.168.1.10"
    manager.get_dest_addr = lambda: "10.0.8.10"

    result = check_for_p2p(manager)
    print("Test 3:", "PASS" if result is False else "FAIL")

    # Both inside domain
    manager.get_src_addr = lambda: "10.0.8.10"
    manager.get_dest_addr = lambda: "10.0.8.20"

    result = check_for_p2p(manager)
    print("Test 4:", "PASS" if result is False else "FAIL")


if __name__ == '__main__':
    _test_check_for_p2p()