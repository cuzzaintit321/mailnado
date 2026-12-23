import time
import unittest
from test_workspace import app, db

class AnalyticsTest(unittest.TestCase):
    def test_access_and_export(self):
        client=app.test_client()
        self.assertEqual(client.get("/analytics").status_code,302)
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test",absolute_expiry=time.time()+3600)
        self.assertEqual(client.get("/analytics").status_code,200)
        self.assertIn(b"campaign_id,subject,attempts",client.get("/analytics.csv").data)

    def test_csv_formula_neutralization(self):
        client=app.test_client()
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test",absolute_expiry=time.time()+3600)
        with db() as c:
            cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('=SUM(1,1)','Body')").lastrowid
            c.execute("INSERT INTO live_attempts(campaign_id,email,status) VALUES(?,'csv@example.com','accepted')",(cid,))
        try:
            response=client.get("/analytics.csv")
            self.assertEqual(response.status_code,200)
            self.assertIn(b"'=SUM(1,1)",response.data)
        finally:
            with db() as c:
                c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(cid,))
                c.execute("DELETE FROM campaigns WHERE id=?",(cid,))
