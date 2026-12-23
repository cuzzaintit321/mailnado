from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from scripts.deliver_owner_invite import send

class InviteDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.intake=self.root/"intake.db"
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY,email TEXT,status TEXT,verified_at TEXT)""")
                c.executemany("INSERT INTO workspace_requests VALUES (?,?,?,?)",[
                    (1,"verified@example.test","provisioned","2026-12-14 12:00:00"),
                    (2,"unverified@example.test","provisioned",""),
                    (3,"rejected@example.test","declined","2026-12-14 12:00:00")])
        self.secure=self.root/"private"
        self.secure.mkdir(mode=0o700)
        self.token=self.secure/"owner.token"
        self.token.write_text("A"*44+"\n")
        os.chmod(self.token,0o600)
        self.provider=Mock()
        self.provider.send_email.return_value={"MessageId":"ses-message-test"}
    def deliver(self,rid=1,confirmed=True,origin="https://mail.example.com",
                sender="owner@example.com",region="us-east-1"):
        return send(self.intake,rid,self.token,origin=origin,sender=sender,
                    region=region,confirmed=confirmed,client=self.provider)
    def test_verified_owner_can_receive_single_plaintext_activation_message(self):
        outcome=self.deliver()
        self.assertTrue(outcome["provider_accepted"])
        self.assertFalse(outcome["email_delivered"])
        self.assertEqual(outcome["message_id"],"ses-message-test")
        args=self.provider.send_email.call_args.kwargs
        self.assertEqual(args["Destination"]["ToAddresses"],["verified@example.test"])
        body=args["Content"]["Simple"]["Body"]["Text"]["Data"]
        self.assertIn("https://mail.example.com/activate-owner/"+"A"*44,body)
        self.assertIn("\n\n",body)
        self.assertTrue(self.token.exists())
    def test_declined_unverified_unknown_never_call_provider(self):
        for rid in (2,3,100):
            with self.subTest(request_id=rid):
                with self.assertRaises(PermissionError):
                    self.deliver(rid=rid)
        self.provider.send_email.assert_not_called()
    def test_no_implicit_delivery(self):
        with self.assertRaises(PermissionError):
            self.deliver(confirmed=False)
        self.provider.send_email.assert_not_called()
    def test_reject_unsafe_origins_senders_and_regions(self):
        for origin in ("http://mail.example.com","https://localhost",
                       "https://mail.example.com/path","https://user@mail.example.com"):
            with self.subTest(origin=origin):
                with self.assertRaises(ValueError):
                    self.deliver(origin=origin)
        for sender in ("bad-email","owner@example.com\nBcc:another@example.com"):
            with self.subTest(sender=sender):
                with self.assertRaises(ValueError):
                    self.deliver(sender=sender)
        for region in ("us-east-1;rm -rf","not-a-region"):
            with self.subTest(region=region):
                with self.assertRaises(ValueError):
                    self.deliver(region=region)
        self.provider.send_email.assert_not_called()
    def test_missing_unprotected_or_symlinked_token_fails_closed(self):
        self.token.chmod(0o644)
        with self.assertRaises(PermissionError):
            self.deliver()
        self.token.chmod(0o600)
        self.token.unlink()
        self.token.symlink_to(self.intake)
        with self.assertRaises(ValueError):
            self.deliver()
        self.provider.send_email.assert_not_called()
    def test_provider_no_acknowledgement_is_not_delivery(self):
        self.provider.send_email.return_value={}
        with self.assertRaises(RuntimeError):
            self.deliver()
