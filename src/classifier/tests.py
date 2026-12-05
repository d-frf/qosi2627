from classifier.app import get_host_ip,check_packets_default_is_host_ip

def test_get_host_ip():
    try:
        ip = get_host_ip()
        return ip[1]
    except:
        return False
    

def test_check_packets_default_is_host_ip(ip:str):
    return check_packets_default_is_host_ip(ip)


