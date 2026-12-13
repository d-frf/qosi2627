"""VNF de Controlo de Acesso (Firewall) via NFQUEUE para o router firewall."""

import argparse
import signal
import traceback

from firewall.rules import verificar_pacote
from utils.packets.packet_managment import PacketManager
from utils.utils import log_on, step_info, step_ok

FIREWALL_LOG_FILE = "firewall.log"
FIREWALL_EXCEPTIONS_FILE = "exceptions_firewall.log"

CONTADORES = {
    "aceites": 0,
    "p2p_bloqueado": 0,
    "porta_nao_autorizada": 0,
    "destino_nao_autorizado": 0,
    "erros": 0,
}
DEBUG_MODE = False


def verify_packet(nfpacket):
    packet = nfpacket.get_payload()
    try:
        manager = PacketManager(packet)
        permitido, motivo = verificar_pacote(manager)

        if permitido:
            CONTADORES["aceites"] += 1
            if DEBUG_MODE:
                print(f"[ALLOW:{motivo}] {manager.debug_packet()}", flush=True)
            nfpacket.accept()
        else:
            CONTADORES[motivo] = CONTADORES.get(motivo, 0) + 1
            if DEBUG_MODE:
                print(f"[DROP:{motivo}] {manager.debug_packet()}", flush=True)
            nfpacket.drop()
    except ValueError:
        nfpacket.accept()
    except Exception:
        CONTADORES["erros"] += 1
        log_on(traceback.format_exc(), FIREWALL_EXCEPTIONS_FILE)
        nfpacket.accept()


def _parar(_sinal, _frame):
    raise KeyboardInterrupt


def run_nfqueue(queue_num=0, debug=False):
    global DEBUG_MODE
    DEBUG_MODE = debug

    from netfilterqueue import NetfilterQueue

    nfqueue = NetfilterQueue()
    nfqueue.bind(queue_num, verify_packet)
    signal.signal(signal.SIGTERM, _parar)
    step_ok(f"Firewall ativa na NFQUEUE {queue_num} (P2P interno e portas não autorizadas bloqueados).", FIREWALL_LOG_FILE)

    try:
        nfqueue.run()
    except KeyboardInterrupt:
        step_info(f"Firewall encerrada. Resumo: {CONTADORES}", FIREWALL_LOG_FILE)
    finally:
        nfqueue.unbind()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-num", type=int, default=0)
    parser.add_argument("--debug", action="store_true", help="imprime decisões por pacote (não usar sob carga)")
    args = parser.parse_args()
    run_nfqueue(queue_num=args.queue_num, debug=args.debug)


if __name__ == "__main__":
    main()