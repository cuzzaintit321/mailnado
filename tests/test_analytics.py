import unittest
from test_workspace import app
class AnalyticsTest(unittest.TestCase):
    def test_access_and_export(self):
        client=app.test_client()
        self.assertEqual(client.get("/analytics").status_code,302)
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test")
        self.assertEqual(client.get("/analytics").status_code,200)
        self.assertIn(b"campaign_id,subject,attempts",client.get("/analytics.csv").data)
