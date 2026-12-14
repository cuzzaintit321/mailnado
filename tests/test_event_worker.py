import json
import unittest
from unittest.mock import Mock
from test_workspace import db
from event_worker import process

TOPIC="arn:aws:sns:us-east-1:123456789012:mailnado-events"

def sns_message(event):
    return {"Body":json.dumps({"Type":"Notification","TopicArn":TOPIC,
        "Message":json.dumps(event)}),"ReceiptHandle":"test"}

def accepted_verifier(notification, expected_topic):
    if notification["TopicArn"]!=expected_topic:
        raise ValueError("Wrong topic")
    return True

class EventWorkerTest(unittest.TestCase):
    def test_unsigned_raw_event_never_ingested_or_acknowledged(self):
        client=Mock()
        message={"Body":json.dumps({"eventType":"Complaint",
            "mail":{"messageId":"spoofed"}}),"ReceiptHandle":"test"}
        with self.assertRaises(ValueError):
            process(db,client,"queue",message,TOPIC,accepted_verifier)
        client.delete_message.assert_not_called()

    def test_unknown_signed_event_not_acknowledged(self):
        client=Mock()
        event={"eventType":"Delivery","mail":{"messageId":"unknown-worker-test"}}
        self.assertFalse(process(db,client,"queue",sns_message(event),TOPIC,accepted_verifier))
        client.delete_message.assert_not_called()

    def test_matched_verified_notification_acknowledged(self):
        with db() as c:
            c.execute("""INSERT INTO live_attempts(campaign_id,email,status,provider_id)
                VALUES(99998,'worker-test@example.com','accepted','worker-test-id')
                ON CONFLICT(campaign_id,email) DO UPDATE SET status='accepted',
                    provider_id='worker-test-id'""")
        client=Mock()
        event={"eventType":"Delivery","mail":{"messageId":"worker-test-id"},
               "delivery":{"recipients":["worker-test@example.com"]}}
        self.assertTrue(process(db,client,"queue",sns_message(event),TOPIC,accepted_verifier))
        client.delete_message.assert_called_once_with(QueueUrl="queue",ReceiptHandle="test")

    def test_failed_signature_never_ingested_or_acknowledged(self):
        client=Mock()
        event={"eventType":"Complaint","mail":{"messageId":"worker-test-id"},
               "complaint":{"complainedRecipients":[{"emailAddress":"worker-test@example.com"}]}}
        def rejected(notification,topic):
            raise ValueError("Invalid signature")
        with self.assertRaises(ValueError):
            process(db,client,"queue",sns_message(event),TOPIC,rejected)
        client.delete_message.assert_not_called()
