"""VNF de Classificação DiffServ (DSCP) via NFQUEUE para os routers c1, c2 e c3."""

import argparse
import signal
import traceback

from classifier.tags import classify
from utils.packets.packet_managment import PacketManager
from utils.utils import log_on, step_info, step_ok

CLASSIFIER_LOG_FILE = "classifier.log"
CLASSIFIER_EXCEPTIONS_FILE = "exceptions_classifier.log"

CONTADORES = {"EF": 0, "AF31": 0, "DF": 0, "ignored": 0, "errors": 0}
DEBUG_MODE = False


def modify_packet(nfpacket):
    payload = nfpacket.get_payload()
    try:
        manager = PacketManager(payload)
        classe, alterado = classify(manager)

        if classe is None:
            CONTADORES["ignored"] += 1
        else:
            CONTADORES[classe] += 1

        if alterado:
            nfpacket.set_payload(bytes(manager.get_packet()))

        if DEBUG_MODE:
            print(manager.debug_packet(), flush=True)

        nfpacket.accept()
    except ValueError:
        CONTADORES["ignored"] += 1
        nfpacket.accept()
    except Exception:
        CONTADORES["errors"] += 1
        log_on(traceback.format_exc(), CLASSIFIER_EXCEPTIONS_FILE)
        nfpacket.accept()


def _parar(_sinal, _frame):
    raise KeyboardInterrupt


def run_nfqueue(queue_num=0, debug=False):
    global DEBUG_MODE
    DEBUG_MODE = debug

    from netfilterqueue import NetfilterQueue

    nfqueue = NetfilterQueue()
    nfqueue.bind(queue_num, modify_packet)
    signal.signal(signal.SIGTERM, _parar)
    step_ok(f"Classificador ativo na NFQUEUE {queue_num} (EF=46, AF31=26, DF=0).", CLASSIFIER_LOG_FILE)

    try:
        nfqueue.run()
    except KeyboardInterrupt:
        step_info(f"Classificador encerrado. Resumo: {CONTADORES}", CLASSIFIER_LOG_FILE)
    finally:
        nfqueue.unbind()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-num", type=int, default=0)
    parser.add_argument("--debug", action="store_true", help="imprime pacotes no terminal (não usar sob carga)")
    args = parser.parse_args()
    run_nfqueue(queue_num=args.queue_num, debug=args.debug)


if __name__ == "__main__":
    main()