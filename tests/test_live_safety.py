import time
import unittest
from unittest.mock import patch
from test_workspace import app, db

class LiveSafetyTest(unittest.TestCase):
    def test_disabled_and_unauthenticated(self):
        client=app.test_client()
        self.assertEqual(client.get("/live").status_code,302)
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test",absolute_expiry=time.time()+3600)
        with patch.dict("os.environ",{"LIVE_PILOT_ENABLED":"0"}):
            self.assertEqual(client.post("/live",data={"csrf":"test","confirm":"yes"}).status_code,403)
        self.assertEqual(client.post("/live",data={"confirm":"yes"}).status_code,403)

    def test_ineligible(self):
        client=app.test_client()
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test",absolute_expiry=time.time()+3600)
        with db() as c:
            campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES('Safety test','Body')").lastrowid
        with patch.dict("os.environ",{"LIVE_PILOT_ENABLED":"1","SES_FROM":"sender@example.com","AWS_REGION":"us-east-1","PUBLIC_BASE_URL":"https://example.com","SENDER_POSTAL_ADDRESS":"Test address"}):
            self.assertEqual(client.post("/live",data={"csrf":"test","confirm":"yes","campaign":campaign,"email":"not-consented@example.com"}).status_code,409)
        with db() as c:
            c.execute("DELETE FROM campaigns WHERE id=?",(campaign,))
