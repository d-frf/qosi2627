from classifier.packets.packet_managment import PacketManager

# 6 bits
TAGS = {
    "EF":0b10111000, # Real-time traffic
    "AF":0b01101000, # Priority over DF/Best Effort
    "AF31":0b01101000, # Priority over DF/Best Effort
    "DF":0b00000000, # Best Effort
}

IP_LIST = {
    'video':"10.0.9.20",
    'dados':"10.0.10.20",
    'voip':"10.0.11.20",
}

class Classifier():
    def __init__(self):
        pass

    def classify(self,packet):
        pass


class RealTimeTraffic(Classifier):
    def __init__(self):
        pass

    def classify(self,packet : PacketManager):
        packet.set_tos(TAGS['EF'])
        

class PriorityTraffic(Classifier):
    def __init__(self):
        pass

    def classify(self,packet : PacketManager):
        packet.set_tos(TAGS['AF'])
        

class BestEffortTraffic(Classifier):
    def __init__(self):
        pass

    def classify(self,packet : PacketManager):
        packet.set_tos(TAGS['DF'])
        
    

def classify(p : PacketManager):

    src_addr = p.get_src_addr()
    dest_addr = p.get_dest_addr()
    c = None
    
    if dest_addr == IP_LIST['video'] or src_addr == IP_LIST['video']:
        c = PriorityTraffic()
    
    elif dest_addr == IP_LIST['voip'] or src_addr == IP_LIST['voip']:
        c = RealTimeTraffic()
    
    else:
        c = BestEffortTraffic()


    c.classify(p)
