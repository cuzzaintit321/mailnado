import os
import unittest
from unittest.mock import patch
from test_workspace import app, db
from landing_pages import make_hash, confirm, _request_confirmation

class LandingPageTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        with db() as c:
            self.pid=c.execute("INSERT INTO signup_pages(slug,title,description,button_text,active) VALUES(?,?,?,?,0)",
                 ("test-landing-"+str(id(self)),"Test Landing","About test","Join")).lastrowid
        self.slug="test-landing-"+str(id(self))
        self.email="landing-"+str(self.pid)+"@example.test"
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM signup_pending WHERE page_id=?",(self.pid,))
            c.execute("DELETE FROM signup_pages WHERE id=?",(self.pid,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
    def test_private_by_default(self):
        self.assertEqual(self.client.get("/landing/"+self.slug).status_code,404)
        self.assertEqual(self.client.get("/landing-pages").status_code,302)
        self.assertEqual(self.client.get("/subscription-confirmed").status_code,404)
    def test_confirmation_only_after_email_owner_token(self):
        with db() as c:
            c.execute("""INSERT INTO signup_pending(page_id,email,name,token_hash,expires_at)
                VALUES(?,?,?,?,datetime('now','+1 day'))""",
                (self.pid,self.email,"Subscriber",make_hash("correct-test-token-123456789012345")))
        with self.assertRaises(LookupError):
            confirm(db,"wrong-test-token-123456789012345")
        with db() as c:
            self.assertIsNone(c.execute("SELECT id FROM contacts WHERE email=?",(self.email,)).fetchone())
        self.assertTrue(confirm(db,"correct-test-token-123456789012345"))
        with db() as c:
            row=c.execute("SELECT consent,consent_note FROM contacts WHERE email=?",(self.email,)).fetchone()
            self.assertEqual(row["consent"],"opted_in")
            self.assertIn("Confirmed signup form",row["consent_note"])
        with self.assertRaises(LookupError):
            confirm(db,"correct-test-token-123456789012345")
    def test_suppressed_never_reopted(self):
        with db() as c:
            c.execute("INSERT INTO suppressions(email) VALUES(?)",(self.email,))
            c.execute("""INSERT INTO signup_pending(page_id,email,name,token_hash,expires_at)
                VALUES(?,?,?,?,datetime('now','+1 day'))""",
                (self.pid,self.email,"Subscriber",make_hash("suppressed-token-123456789012345")))
        with self.assertRaises(ValueError):confirm(db,"suppressed-token-123456789012345")
    def test_cannot_publish_without_delivery_setup(self):
        self.client.get("/login")
        with self.client.session_transaction() as s:csrf=s["csrf"]
        self.client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with self.client.session_transaction() as s:csrf=s["csrf"]
        r=self.client.post(f"/landing-pages/{self.pid}/publish",data={"csrf":csrf})
        self.assertEqual(r.status_code,403)
    def test_public_post_requires_csrf(self):
        with patch.dict(os.environ,{"PUBLIC_FORMS_ENABLED":"1"}):
            with db() as c:c.execute("UPDATE signup_pages SET active=1 WHERE id=?",(self.pid,))
            r=self.client.get("/landing/"+self.slug)
            self.assertEqual(r.status_code,200)
            self.assertIn(b"Test Landing",r.data)
            self.assertEqual(self.client.post("/landing/"+self.slug,data={"email":self.email}).status_code,403)
    def test_form_does_not_opt_in_when_confirmation_disabled(self):
        with patch.dict(os.environ,{"PUBLIC_FORMS_ENABLED":"1","FORM_CONFIRMATION_ENABLED":"0"}):
            with db() as c:c.execute("UPDATE signup_pages SET active=1 WHERE id=?",(self.pid,))
            self.client.get("/landing/"+self.slug)
            with self.client.session_transaction() as s:csrf=s["csrf"]
            r=self.client.post("/landing/"+self.slug,data={"csrf":csrf,"email":self.email})
            self.assertEqual(r.status_code,503)
            with db() as c:self.assertIsNone(c.execute("SELECT id FROM contacts WHERE email=?",(self.email,)).fetchone())
