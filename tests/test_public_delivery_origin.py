"""Fail-closed origin checks for email sending and public confirmations."""
import os
import unittest
from unittest.mock import patch

from live_queue import enabled as live_queue_enabled
from landing_pages import confirmation_configured
from test_workspace import app

VALID={
    "PUBLIC_BASE_URL":"https://mail.example.com",
    "SES_FROM":"sender@example.com",
    "AWS_REGION":"us-east-1",
    "SENDER_POSTAL_ADDRESS":"123 Example Street, Test City",
    "LIVE_QUEUE_ENABLED":"1",
    "LIVE_PILOT_ENABLED":"1",
    "PUBLIC_FORMS_ENABLED":"1",
    "FORM_CONFIRMATION_ENABLED":"1"
}

class PublicDeliveryOriginTests(unittest.TestCase):
    def test_allowed_public_https_origin(self):
        with patch.dict(os.environ,VALID):
            self.assertTrue(live_queue_enabled())
            self.assertTrue(confirmation_configured())

    def test_unsafe_origins_disable_sends_and_optin_confirmations(self):
        for bad in (
            "http://mail.example.com",
            "https://localhost",
            "https://127.0.0.1",
            "https://mail.internal",
            "https://user:pass@mail.example.com",
            "https://mail.example.com:8443",
            "https://mail.example.com/path",
            "https://mail.example.com?redirect=evil",
            "https://mail.example.com#fragment"
        ):
            with self.subTest(base_url=bad):
                with patch.dict(os.environ,dict(VALID,PUBLIC_BASE_URL=bad)):
                    self.assertFalse(live_queue_enabled())
                    self.assertFalse(confirmation_configured())

    def test_live_pilot_hidden_when_origin_invalid(self):
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as sess:
            csrf=sess["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with patch.dict(os.environ,dict(VALID,PUBLIC_BASE_URL="https://localhost")):
            response=client.get("/live")
            self.assertEqual(response.status_code,200)
            self.assertIn(b"Disabled",response.data)
            self.assertNotIn(b"Send one real email",response.data)
        with patch.dict(os.environ,VALID):
            response=client.get("/live")
            self.assertEqual(response.status_code,200)
            self.assertIn(b"Enabled",response.data)
