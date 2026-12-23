import os
import unittest
from unittest.mock import patch
from test_workspace import db
from live_queue import prepare,approve,send_one
from provider_events import ingest

ENV={"LIVE_QUEUE_ENABLED":"1","SES_FROM":"verified@example.com","AWS_REGION":"us-east-1",
     "PUBLIC_BASE_URL":"https://example.com","SENDER_POSTAL_ADDRESS":"Test postal",
     "LIVE_QUEUE_DAILY_LIMIT":"100"}

class FakeSES:
    def send_email(self,**kwargs):return {"MessageId":"ses-queued-event-123"}

class QueueEventsTests(unittest.TestCase):
    def test_delivery_event_and_complaint_suppress(self):
        with db() as c:
            campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES('Events','Body')").lastrowid
            email="events-"+str(campaign)+"@example.test"
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(email,))
        q=prepare(db,campaign)
        try:
            with patch.dict(os.environ,ENV):
                approve(db,q)
                self.assertEqual(send_one(db,FakeSES()),"accepted")
                delivered={"eventType":"Delivery","mail":{"messageId":"ses-queued-event-123"},
                           "delivery":{"recipients":[email]}}
                complaint={"eventType":"Complaint","mail":{"messageId":"ses-queued-event-123"},
                           "complaint":{"complainedRecipients":[{"emailAddress":email}]}}
                with db() as c:
                    c.execute("BEGIN IMMEDIATE")
                    self.assertTrue(ingest(c,delivered))
                    self.assertEqual(c.execute("SELECT state FROM campaign_jobs WHERE queue_id=?",(q,)).fetchone()[0],"delivered")
                with db() as c:
                    c.execute("BEGIN IMMEDIATE")
                    self.assertTrue(ingest(c,complaint))
                    self.assertEqual(c.execute("SELECT state FROM campaign_jobs WHERE queue_id=?",(q,)).fetchone()[0],"complained")
                    self.assertIsNotNone(c.execute("SELECT 1 FROM suppressions WHERE email=?",(email,)).fetchone())
        finally:
            with db() as c:
                c.execute("DELETE FROM provider_events WHERE provider_id='ses-queued-event-123'")
                c.execute("DELETE FROM campaign_jobs WHERE queue_id=?",(q,))
                c.execute("DELETE FROM campaign_queues WHERE id=?",(q,))
                c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(campaign,))
                c.execute("DELETE FROM unsubscribe_tokens WHERE email=?",(email,))
                c.execute("DELETE FROM suppressions WHERE email=?",(email,))
                c.execute("DELETE FROM contacts WHERE email=?",(email,))
                c.execute("DELETE FROM campaigns WHERE id=?",(campaign,))
