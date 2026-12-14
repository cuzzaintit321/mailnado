import unittest
from unittest.mock import patch
from test_workspace import app
class SignupTest(unittest.TestCase):
    def test_intake(self):
        client=app.test_client()
        with patch.dict("os.environ",{"SIGNUP_REQUESTS_ENABLED":"0"}):
            self.assertEqual(client.get("/signup").status_code,404)
        with patch.dict("os.environ",{"SIGNUP_REQUESTS_ENABLED":"1","WORKSPACE_REQUEST_CONFIRMATION_ENABLED":"0"}):
            self.assertEqual(client.get("/signup").status_code,200)
            with client.session_transaction() as s:
                token=s["csrf"]
            self.assertEqual(client.post("/signup",data={"csrf":token,"email":"example@example.com","organization":"Example"}).status_code,503)
            self.assertEqual(client.get("/workspace-requests").status_code,302)
