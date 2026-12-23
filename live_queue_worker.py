"""Dedicated operator-enabled MailNado live campaign worker."""
import logging
import os
import signal
import threading
from live_queue import enabled, limit, send_one

def tick(db,client=None,batch=10):
    if not enabled() or limit()==0:raise RuntimeError("Live SES queue disabled")
    if not 1<=batch<=100:raise ValueError("Invalid batch")
    if client is None:
        import boto3
        from botocore.config import Config
        client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],
                            config=Config(connect_timeout=5,read_timeout=10,
                                          retries={"total_max_attempts":1}))
    results=[]
    for _ in range(batch):
        state=send_one(db,client)
        if state is None:break
        results.append(state)
    return results

if __name__=="__main__":
    from app import db
    logging.basicConfig(level=logging.INFO)
    if not enabled() or not limit():raise SystemExit("Live sending explicitly disabled")
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop_event.set())
    while not stop_event.is_set():
        try:tick(db)
        except Exception:logging.exception("Queue worker error; no automatic retry")
        stop_event.wait(20)
