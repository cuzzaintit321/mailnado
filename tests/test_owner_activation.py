import os
import unittest
from unittest.mock import patch
from test_workspace import app,db
from owner_accounts import begin_invitation,activate,authenticate,owner_active,change_password

class OwnerActivationTests(unittest.TestCase):
    def setUp(self):
        self.email="owner-check@example.test"
        with db() as c:
            c.execute("DELETE FROM owner_activation")
            c.execute("DELETE FROM workspace_owner")
        self.environ={"OWNER_ACTIVATION_ENABLED":"1","PUBLIC_BASE_URL":"https://mail.example.com"}
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM owner_activation")
            c.execute("DELETE FROM workspace_owner")
    def test_token_single_use_and_bootstrap_disabled(self):
        bootstrap=app.test_client()
        bootstrap.get("/login")
        with bootstrap.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(bootstrap.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        token=begin_invitation(db,self.email)
        self.assertFalse(owner_active(db))
        self.assertIsNone(authenticate(db,self.email,"customer-password-123"))
        with patch.dict(os.environ,self.environ):
            client=app.test_client()
            path="/activate-owner/"+token
            self.assertEqual(client.get(path).status_code,200)
            with client.session_transaction() as s:csrf=s["csrf"]
            self.assertEqual(client.post(path,data={"csrf":csrf,"password":"customer-password-123",
                "confirm":"customer-password-123"}).status_code,303)
            self.assertTrue(owner_active(db))
            self.assertEqual(client.get(path).status_code,404)
            with self.assertRaises(LookupError):activate(db,token,"another-valid-password")
            self.assertEqual(bootstrap.get("/").status_code,403)
            fresh=app.test_client()
            fresh.get("/login")
            with fresh.session_transaction() as s:csrf=s["csrf"]
            self.assertEqual(fresh.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,200)
            self.assertEqual(fresh.post("/login",data={"csrf":csrf,"email":self.email,
                "password":"customer-password-123"}).status_code,302)
            self.assertEqual(fresh.get("/owner-security").status_code,200)
    def test_production_disables_bootstrap_auth_and_existing_bootstrap_sessions(self):
        legacy=app.test_client()
        legacy.get("/login")
        with legacy.session_transaction() as sess:
            csrf=sess["csrf"]
        self.assertEqual(legacy.post("/login",data={"csrf":csrf,
            "password":"test-password"}).status_code,302)
        with patch.dict(os.environ,{"MAILNADO_DEPLOYMENT_MODE":"production"}):
            # An already authenticated bootstrap cookie must not grant access.
            self.assertEqual(legacy.get("/").status_code,403)
            fresh=app.test_client()
            fresh.get("/login")
            with fresh.session_transaction() as sess:
                csrf=sess["csrf"]
            # The old environment administrator password cannot authenticate.
            self.assertEqual(fresh.post("/login",data={"csrf":csrf,
                "password":"test-password"}).status_code,200)
            self.assertEqual(fresh.get("/").status_code,302)
            # An activated owner account may still use its own credentials.
            token=begin_invitation(db,self.email)
            activate(db,token,"customer-password-123")
            with fresh.session_transaction() as sess:
                csrf=sess["csrf"]
            self.assertEqual(fresh.post("/login",data={"csrf":csrf,
                "email":self.email,"password":"customer-password-123"}).status_code,302)
            self.assertEqual(fresh.get("/").status_code,200)

    def test_password_rotation_revokes_sessions(self):
        token=begin_invitation(db,self.email)
        activate(db,token,"customer-password-123")
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"email":self.email,
            "password":"customer-password-123"}).status_code,302)
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/owner-security",data={"csrf":csrf,
            "current":"customer-password-123","password":"new-long-owner-password"}).status_code,303)
        self.assertEqual(client.get("/").status_code,302)
        self.assertIsNone(authenticate(db,self.email,"customer-password-123"))
        self.assertIsNotNone(authenticate(db,self.email,"new-long-owner-password"))
    def test_invitation_requires_enablement_and_unexpired_token(self):
        token=begin_invitation(db,self.email)
        self.assertEqual(app.test_client().get("/activate-owner/"+token).status_code,404)
        with db() as c:
            c.execute("UPDATE owner_activation SET expires_at='2000-01-01 00:00:00'")
        with patch.dict(os.environ,self.environ):
            self.assertEqual(app.test_client().get("/activate-owner/"+token).status_code,404)
        with self.assertRaises(LookupError):activate(db,token,"valid-password-12345")
