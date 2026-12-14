import os,tempfile,unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash
tmp=tempfile.TemporaryDirectory()
os.environ.update(SECRET_KEY="billing-test",ADMIN_PASSWORD_HASH=generate_password_hash("local-test"),
                  DB_PATH=tmp.name+"/billing.db")
from app import app,db

class BillingTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s: token=s["csrf"]
        self.assertEqual(self.client.post("/login",data={"csrf":token,"password":"local-test"}).status_code,302)
        with self.client.session_transaction() as s: self.csrf=s["csrf"]
    def test_not_configured(self):
        with patch.dict(os.environ,{"MAILNADO_PRICE_STARTER":"","STRIPE_WEBHOOK_SECRET":""}):
            self.assertEqual(self.client.post("/billing/checkout",data={"csrf":self.csrf,"plan":"starter"}).status_code,503)
            self.assertEqual(self.client.post("/stripe/webhook",data=b"{}").status_code,503)
    def test_csrf_and_plan(self):
        self.assertEqual(self.client.post("/billing/checkout",data={"plan":"starter"}).status_code,403)
        self.assertEqual(self.client.post("/billing/checkout",data={"csrf":self.csrf,"plan":"bogus"}).status_code,400)
    def test_bad_signature(self):
        with patch.dict(os.environ,{"STRIPE_SECRET_KEY":"sk_test_dummy","STRIPE_WEBHOOK_SECRET":"whsec_dummy"}):
            self.assertEqual(self.client.post("/stripe/webhook",data=b"{}",
                             headers={"Stripe-Signature":"invalid"}).status_code,400)
