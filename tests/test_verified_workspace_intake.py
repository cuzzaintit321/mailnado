import os
import unittest
from unittest.mock import patch
from test_workspace import app,db
from signup import prepare,confirm,hash_token,configured

ENV={"SIGNUP_REQUESTS_ENABLED":"1","WORKSPACE_REQUEST_CONFIRMATION_ENABLED":"1",
     "PUBLIC_BASE_URL":"https://mail.example.test","SES_FROM":"mail@example.test","AWS_REGION":"us-east-1"}

class VerifiedWorkspaceIntakeTests(unittest.TestCase):
    def setUp(self):
        self.email="verify-"+str(id(self))+"@example.test"
        self.client=app.test_client()
    def tearDown(self):
        with db() as c:
            row=c.execute("SELECT id FROM workspace_requests WHERE email=?",(self.email,)).fetchone()
            if row:
                c.execute("DELETE FROM workspace_request_tokens WHERE request_id=?",(row["id"],))
                c.execute("DELETE FROM workspace_requests WHERE id=?",(row["id"],))
    def test_disabled_and_misconfigured(self):
        with patch.dict(os.environ,{"SIGNUP_REQUESTS_ENABLED":"0"}):
            self.assertEqual(self.client.get("/signup").status_code,404)
        with patch.dict(os.environ,{"SIGNUP_REQUESTS_ENABLED":"1","WORKSPACE_REQUEST_CONFIRMATION_ENABLED":"0"}):
            self.client.get("/signup")
            with self.client.session_transaction() as s:csrf=s["csrf"]
            r=self.client.post("/signup",data={"csrf":csrf,"email":self.email,"organization":"Test"})
            self.assertEqual(r.status_code,503)
    def test_request_requires_email_owner_confirmation_before_review(self):
        with patch.dict(os.environ,ENV):
            token=prepare(db,self.email,"Test Organization")
            self.assertEqual(len(token)>30,True)
            with db() as c:
                row=c.execute("SELECT id,verified_at FROM workspace_requests WHERE email=?",(self.email,)).fetchone()
                self.assertEqual(row["verified_at"],"")
                self.assertIsNotNone(c.execute("SELECT 1 FROM workspace_request_tokens WHERE token_hash=?",(hash_token(token),)).fetchone())
                rid=row["id"]
            admin=app.test_client()
            admin.get("/login")
            with admin.session_transaction() as s:csrf=s["csrf"]
            admin.post("/login",data={"csrf":csrf,"password":"test-password"})
            with admin.session_transaction() as s:csrf=s["csrf"]
            self.assertEqual(admin.post(f"/workspace-requests/{rid}",
                data={"csrf":csrf,"status":"reviewed"}).status_code,409)
            path="/verify-workspace-request/"+token
            self.assertEqual(self.client.get(path).status_code,200)
            self.client.get(path)
            with self.client.session_transaction() as s:token_csrf=s["csrf"]
            self.assertEqual(self.client.post(path,data={"csrf":token_csrf}).status_code,303)
            self.assertEqual(self.client.get(path).status_code,404)
            with db() as c:self.assertTrue(c.execute("SELECT verified_at FROM workspace_requests WHERE id=?",(rid,)).fetchone()[0])
            self.assertEqual(admin.post(f"/workspace-requests/{rid}",
                data={"csrf":csrf,"status":"reviewed"}).status_code,303)
    def test_replay_expiry_and_identity(self):
        with patch.dict(os.environ,ENV):
            token=prepare(db,self.email,"Test")
            with db() as c:
                c.execute("UPDATE workspace_request_tokens SET expires_at='2000-01-01 00:00:00' WHERE token_hash=?",(hash_token(token),))
            with self.assertRaises(LookupError):confirm(db,token)
            self.assertEqual(self.client.get("/verify-workspace-request/"+token).status_code,404)
    def test_public_intake_does_not_create_login(self):
        with patch.dict(os.environ,ENV):
            token=prepare(db,self.email,"Test")
            self.assertTrue(confirm(db,token))
            with db() as c:
                self.assertIsNone(c.execute("SELECT id FROM workspace_viewers WHERE email=?",(self.email,)).fetchone())
            self.assertIsNone(prepare(db,self.email,"Overwrite"))
