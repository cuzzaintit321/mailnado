import time
import unittest
from test_workspace import app
class PortabilityTest(unittest.TestCase):
    def test_export(self):
        client=app.test_client()
        self.assertEqual(client.get("/export/workspace.json").status_code,302)
        with client.session_transaction() as s:
            s.update(auth=True,csrf="test",absolute_expiry=time.time()+3600)
        response=client.get("/export/workspace.json")
        self.assertEqual(response.status_code,200)
        data=response.get_json()["data"]
        self.assertIn("contacts",data)
        self.assertIn("suppressions",data)
        self.assertNotIn("unsubscribe_tokens",data)
