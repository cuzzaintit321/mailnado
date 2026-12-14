import json, unittest
from unittest.mock import Mock
from test_workspace import db
from event_worker import process
class EventWorkerTest(unittest.TestCase):
    def test_unknown_not_acknowledged(self):
        client=Mock()
        message={"Body":json.dumps({"eventType":"Delivery","mail":{"messageId":"unknown-worker-test"}}),"ReceiptHandle":"test"}
        self.assertFalse(process(db,client,"queue",message))
        client.delete_message.assert_not_called()
    def test_matched_acknowledged(self):
        with db() as c:
            c.execute("INSERT INTO live_attempts(campaign_id,email,status,provider_id) VALUES(99998,'worker-test@example.com','accepted','worker-test-id')")
        client=Mock()
        event={"eventType":"Delivery","mail":{"messageId":"worker-test-id"},"delivery":{"recipients":["worker-test@example.com"]}}
        self.assertTrue(process(db,client,"queue",{"Body":json.dumps(event),"ReceiptHandle":"test"}))
        client.delete_message.assert_called_once_with(QueueUrl="queue",ReceiptHandle="test")
