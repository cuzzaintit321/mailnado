import hashlib
import unittest
from test_workspace import app, db

class IdentityLoginThrottleTests(unittest.TestCase):
    def setUp(self):
        with db() as c:c.execute("DELETE FROM login_limits")
        self.owner_email="owner-attempts@example.test"
        self.other_email="not-owner@example.test"
    def tearDown(self):
        with db() as c:c.execute("DELETE FROM login_limits")
    def client(self):
        c=app.test_client()
        c.get("/login")
        with c.session_transaction() as s:token=s["csrf"]
        return c,token
    def test_one_identity_cannot_lock_out_other_identity(self):
        attacker,csrf=self.client()
        for _ in range(10):
            self.assertEqual(attacker.post("/login",data={
                "csrf":csrf,"email":self.other_email,"password":"wrong"}).status_code,200)
        self.assertEqual(attacker.post("/login",data={
            "csrf":csrf,"email":self.other_email,"password":"wrong"}).status_code,429)
        legitimate,token=self.client()
        # Bootstrap remains independent from arbitrary email failures.
        self.assertEqual(legitimate.post("/login",data={
            "csrf":token,"password":"test-password"}).status_code,302)
    def test_rate_limit_keys_do_not_expose_user_email(self):
        client,csrf=self.client()
        client.post("/login",data={"csrf":csrf,"email":self.other_email,"password":"wrong"})
        digest=hashlib.sha256(self.other_email.encode()).hexdigest()
        with db() as c:
            rows=c.execute("SELECT bucket,failures FROM login_limits").fetchall()
        keys={r["bucket"] for r in rows}
        self.assertEqual(keys,{"login-global","email:"+digest})
        self.assertFalse(any(self.other_email in x for x in keys))
    def test_bootstrap_identity_is_limited_independently(self):
        client,csrf=self.client()
        for _ in range(10):
            self.assertEqual(client.post("/login",data={"csrf":csrf,"password":"wrong"}).status_code,200)
        self.assertEqual(client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,429)
        other,token=self.client()
        self.assertEqual(other.post("/login",data={"csrf":token,"email":self.other_email,
            "password":"wrong"}).status_code,200)
    def test_shared_abuse_ceiling_is_enforced(self):
        with db() as c:
            c.execute("INSERT INTO login_limits(bucket,failures,expires) VALUES('login-global',200,9999999999)")
        client,csrf=self.client()
        self.assertEqual(client.post("/login",data={
            "csrf":csrf,"password":"test-password"}).status_code,429)
