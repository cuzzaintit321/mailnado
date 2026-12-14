"""Consume SES notifications from a dedicated, IAM-restricted SQS queue."""
import os,json,time,logging
from provider_events import ingest

def process(db, client, queue, message):
    event=json.loads(message["Body"])
    if event.get("Type")=="Notification":
        event=json.loads(event["Message"])
    if not isinstance(event,dict):
        raise ValueError("Expected event object")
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
    client=boto3.client("sqs",region_name=os.environ["AWS_REGION"],config=Config(read_timeout=30,connect_timeout=5))
    while True:
        try:
            response=client.receive_message(QueueUrl=queue,MaxNumberOfMessages=10,WaitTimeSeconds=20,VisibilityTimeout=120)
            for message in response.get("Messages",[]):
                try:
                    if not process(db,client,queue,message):
                        logging.warning("Unmatched or unsupported event; retained for redrive")
                except Exception:
                    logging.warning("Event processing failed; retained for redrive")
        except Exception:
            logging.warning("Queue polling failed")
            time.sleep(10)

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    main()
