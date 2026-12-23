import atexit
import os
import tempfile
import unittest
from werkzeug.security import generate_password_hash
tmp = tempfile.TemporaryDirectory()
atexit.register(tmp.cleanup)
os.environ.update(SECRET_KEY="test-only", ADMIN_PASSWORD_HASH=generate_password_hash("test-password"), DB_PATH=tmp.name+"/test.db")
from app import app, db

class WorkspaceTest(unittest.TestCase):
    def test_workspace(self):
        client = app.test_client()
        client.get("/login")
        with client.session_transaction() as s:
            token = s["csrf"]
        self.assertEqual(client.post("/login", data={"csrf":token,"password":"test-password"}).status_code,302)
        with client.session_transaction() as s:
            token = s["csrf"]
        def post(path, **data):
            return client.post(path,data=dict(csrf=token,**data))
        self.assertEqual(post("/contacts",email="test@example.com").status_code,302)
        with db() as c:
            contact = c.execute("SELECT id FROM contacts WHERE email='test@example.com'").fetchone()[0]
        self.assertEqual(post(f"/contacts/{contact}/consent",status="opted_in").status_code,400)
        self.assertEqual(post(f"/contacts/{contact}/consent",status="opted_in",note="Test signup").status_code,302)
        self.assertEqual(post(f"/contacts/{contact}/consent",status="unsubscribed").status_code,302)
        self.assertEqual(post(f"/contacts/{contact}/consent",status="opted_in",note="Test").status_code,409)
        self.assertEqual(post("/templates",name="Welcome",subject="Hello",body="Welcome!").status_code,302)
        with db() as c:
            template = c.execute("SELECT id FROM templates").fetchone()[0]
        self.assertEqual(post(f"/templates/{template}/use").status_code,302)
        with db() as c:
            campaign = c.execute("SELECT id FROM campaigns").fetchone()[0]
        self.assertEqual(post(f"/campaigns/{campaign}/edit",subject="Updated",body="New body").status_code,302)
        self.assertIn(b"Updated",client.get("/").data)
        self.assertEqual(client.post("/templates",data={}).status_code,403)
        self.assertEqual(post("/campaigns",subject="Line1\r\nBcc:evil@example.com",body="Body").status_code,400)
        self.assertEqual(post(f"/campaigns/{campaign}/edit",subject="Line1\nLine2",body="Body").status_code,400)
        self.assertEqual(post(f"/campaigns/{campaign}/delete").status_code,302)

if __name__ == "__main__":
    unittest.main()
