"""Optional local automation *simulation* worker; never sends any email.

Explicitly enable AUTOMATION_SIMULATION_WORKER=1 with an isolated Compose
profile. No network calls, no sending credentials, no automatic live delivery.
"""
import logging
import os
import signal
import threading
from automation import process_due

def tick(db,now=None):
    if os.getenv("AUTOMATION_SIMULATION_WORKER")!="1":
        raise RuntimeError("Automation simulation worker is disabled")
    return process_due(db,now,batch=100)

def main():
    from app import db
    if os.getenv("AUTOMATION_SIMULATION_WORKER")!="1":
        raise SystemExit("Worker disabled. Set AUTOMATION_SIMULATION_WORKER=1 to run simulations.")
    logging.basicConfig(level=logging.INFO)
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop_event.set())
    while not stop_event.is_set():
        try:
            result=tick(db)
            if any(result.values()):
                logging.info("Automation simulation tick: %s", result)
        except Exception:
            logging.exception("Automation simulation worker tick failed")
        stop_event.wait(30)

if __name__=="__main__":
    main()
