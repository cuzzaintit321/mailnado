import os
import unittest
from unittest.mock import patch
from test_workspace import app
from admin_mfa import generate,verify

SEED="JBSWY3DPEHPK3PXP"
class AdminMfaTests(unittest.TestCase):
    def test_totp_rfc_style(self):
        with patch.dict(os.environ,{"ADMIN_TOTP_SECRET":SEED}):
            value=generate(SEED,at=60)
            self.assertEqual(len(value),6)
            self.assertTrue(verify(value,now=60))
            self.assertTrue(verify(value,now=90))
            self.assertFalse(verify("abcdef",now=60))
            self.assertFalse(verify("123",now=60))
    def test_login_requires_factor_when_enabled(self):
        client=app.test_client()
        with patch.dict(os.environ,{"ADMIN_TOTP_SECRET":SEED}):
            client.get("/login")
            with client.session_transaction() as s:csrf=s["csrf"]
            bad=client.post("/login",data={"csrf":csrf,"password":"test-password"})
            self.assertEqual(bad.status_code,200)
            self.assertEqual(client.get("/").status_code,302)
            with client.session_transaction() as s:csrf=s["csrf"]
            good=client.post("/login",data={"csrf":csrf,"password":"test-password",
                                            "totp":generate(SEED)})
            self.assertEqual(good.status_code,302)
            self.assertEqual(client.get("/").status_code,200)
    def test_disabled_unchanged(self):
        with patch.dict(os.environ,{"ADMIN_TOTP_SECRET":""}):
            self.assertTrue(verify(""))
