"""Consume SES notifications from a dedicated, IAM-restricted SQS queue."""
import json
import logging
import os
import signal
import threading
from provider_events import ingest

def process(db, client, queue, message, expected_topic=None, verifier=None):
    from sns_verification import verify
    notification=json.loads(message["Body"])
    if not isinstance(notification,dict) or notification.get("Type")!="Notification":
        raise ValueError("Only signed AWS SNS notifications are accepted")
    topic=expected_topic if expected_topic is not None else os.getenv("SES_EVENT_SNS_TOPIC_ARN","")
    (verify if verifier is None else verifier)(notification, topic)
    event=json.loads(notification["Message"])
    if not isinstance(event,dict):
        raise ValueError("Expected SES event object")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not ingest(c,event):
            return False
    client.delete_message(QueueUrl=queue,ReceiptHandle=message["ReceiptHandle"])
    return True

def main():
    from app import db
    import boto3
    from botocore.config import Config
    queue=os.environ["SES_EVENT_QUEUE_URL"]
    expected_topic=os.environ["SES_EVENT_SNS_TOPIC_ARN"]
    from sqs_preflight import check_queue
    if expected_topic.split(":")[3]!=os.environ["AWS_REGION"]:
        raise SystemExit("SNS topic region must match AWS_REGION")
    client=boto3.client("sqs",region_name=os.environ["AWS_REGION"],
        config=Config(read_timeout=30,connect_timeout=5,retries={"total_max_attempts":1}))
    # Fail closed before polling if bucket, publisher policy, or DLQ protection
    # is not configured. No queue data is ingested or deleted on failure.
    check_queue(client,queue,expected_topic)
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop_event.set())
    while not stop_event.is_set():
        try:
            response=client.receive_message(QueueUrl=queue,MaxNumberOfMessages=10,WaitTimeSeconds=20,VisibilityTimeout=120)
            for message in response.get("Messages",[]):
                if stop_event.is_set():
                    break
                try:
                    if not process(db,client,queue,message,expected_topic):
                        logging.warning("Unmatched or unsupported event; retained for redrive")
                except Exception:
                    logging.warning("Event processing failed; retained for redrive")
        except Exception:
            logging.warning("Queue polling failed")
            stop_event.wait(10)

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    main()
