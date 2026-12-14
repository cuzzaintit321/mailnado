import os
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from test_workspace import app,db
from owner_accounts import activate,authenticate,begin_invitation
from owner_recovery import enabled,issue,reset,token_hash

ENV={"OWNER_RECOVERY_ENABLED":"1","PUBLIC_BASE_URL":"https://mail.example.test",
     "SES_FROM":"sender@example.test","AWS_REGION":"us-east-1"}

class OwnerRecoveryTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            c.execute("DELETE FROM owner_recovery_tokens")
            c.execute("DELETE FROM owner_recovery_limits")
            c.execute("DELETE FROM owner_activation")
            c.execute("DELETE FROM workspace_owner")
        self.email="recover-owner@example.test"
        activate(db,begin_invitation(db,self.email),"old-customer-password")
        self.now=datetime.now(timezone.utc).replace(microsecond=0)
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM owner_recovery_tokens")
            c.execute("DELETE FROM owner_recovery_limits")
            c.execute("DELETE FROM owner_activation")
            c.execute("DELETE FROM workspace_owner")
    def test_one_time_reset_and_session_revocation(self):
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"email":self.email,
            "password":"old-customer-password"}).status_code,302)
        with patch.dict(os.environ,ENV):
            token=issue(db,self.email,self.now)
            with db() as c:
                self.assertIsNotNone(c.execute("SELECT 1 FROM owner_recovery_tokens WHERE token_hash=?",
                                              (token_hash(token),)).fetchone())
            self.assertEqual(app.test_client().get("/reset-owner-password/"+token).status_code,200)
            self.assertTrue(reset(db,token,"replacement-password-123"))
            self.assertEqual(client.get("/").status_code,403)
            self.assertIsNone(authenticate(db,self.email,"old-customer-password"))
            self.assertIsNotNone(authenticate(db,self.email,"replacement-password-123"))
            with self.assertRaises(LookupError):reset(db,token,"yet-another-password-123")
            self.assertEqual(app.test_client().get("/reset-owner-password/"+token).status_code,404)
    def test_expiry_and_rate_limit(self):
        with patch.dict(os.environ,ENV):
            token=issue(db,self.email,self.now)
            with db() as c:
                c.execute("UPDATE owner_recovery_tokens SET expires_at='2000-01-01 00:00:00'")
            with self.assertRaises(LookupError):reset(db,token,"replacement-password-123")
            self.assertIsNotNone(issue(db,self.email,self.now))
            self.assertIsNotNone(issue(db,self.email,self.now))
            self.assertIsNone(issue(db,self.email,self.now))
    def test_email_enumeration_resistance(self):
        with patch.dict(os.environ,ENV):
            unknown=app.test_client()
            unknown.get("/forgot-owner-password")
            with unknown.session_transaction() as s:csrf=s["csrf"]
            with patch("owner_recovery._deliver") as send:
                response=unknown.post("/forgot-owner-password",data={"csrf":csrf,
                    "email":"not-owner@example.test"})
                self.assertEqual(response.status_code,200)
                self.assertIn(b"If an active owner account matches",response.data)
                send.assert_not_called()
            with db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM owner_recovery_tokens").fetchone()[0],0)
    def test_public_routes_are_opt_in_and_csrf_protected(self):
        client=app.test_client()
        self.assertEqual(client.get("/forgot-owner-password").status_code,404)
        with patch.dict(os.environ,ENV):
            self.assertEqual(client.get("/forgot-owner-password").status_code,200)
            self.assertEqual(client.post("/forgot-owner-password",data={"email":self.email}).status_code,403)
            with client.session_transaction() as s:csrf=s["csrf"]
            with patch("owner_recovery._deliver") as deliver:
                r=client.post("/forgot-owner-password",data={"csrf":csrf,"email":self.email})
                self.assertEqual(r.status_code,200)
                deliver.assert_called_once()
    def test_bad_config_disables_all_public_recovery(self):
        for bad in ({"OWNER_RECOVERY_ENABLED":"0"},
                    {"PUBLIC_BASE_URL":"http://mail.example.test"},
                    {"SES_FROM":""}):
            with patch.dict(os.environ,{**ENV,**bad}):
                self.assertFalse(enabled())
