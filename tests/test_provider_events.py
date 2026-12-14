import unittest
from test_workspace import db
from provider_events import ingest
class ProviderEventTest(unittest.TestCase):
    def test_permanent_bounce(self):
        with db() as c:
            c.execute("INSERT INTO live_attempts(campaign_id,email,status,provider_id) VALUES(99999,'bounce-test@example.com','accepted','test-provider-id')")
            event={"eventType":"Bounce","mail":{"messageId":"test-provider-id"},"bounce":{"bounceType":"Permanent","bouncedRecipients":[{"emailAddress":"bounce-test@example.com"}]}}
            self.assertTrue(ingest(c,event))
            self.assertTrue(ingest(c,event))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM provider_events WHERE provider_id='test-provider-id'").fetchone()[0],1)
            self.assertIsNotNone(c.execute("SELECT email FROM suppressions WHERE email='bounce-test@example.com'").fetchone())
