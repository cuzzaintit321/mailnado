"""Complete verified-intake -> operator approval -> private provisioning test.

Proves the handoff across signup and provisioning modules without Docker, AWS,
billing or public customer deployment. Unverified and rejected applications
must not become workspaces.
"""
import os
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from signup import initialize, prepare, confirm
from scripts.provision_queue import run_once

ENV={
    "SIGNUP_REQUESTS_ENABLED":"1",
    "WORKSPACE_REQUEST_CONFIRMATION_ENABLED":"1",
    "SES_FROM":"no-reply@mail.example.com",
    "AWS_REGION":"us-east-1",
    "PUBLIC_BASE_URL":"https://mail.example.com"
}

class VerifiedOnboardingHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.intake=self.root/"intake.sqlite3"
        class _Conn(sqlite3.Connection):
            def __exit__(self,*exc):
                try:return super().__exit__(*exc)
                finally:self.close()
        def db():
            conn=sqlite3.connect(self.intake,factory=_Conn)
            conn.row_factory=sqlite3.Row
            return conn
        self.db=db
        initialize(db)
        self.workspace_root=self.root/"workspaces"

    def test_confirmed_approved_application_is_provisioned_once(self):
        with patch.dict(os.environ,ENV):
            verified_token=prepare(self.db,"owner-one@example.test","Acme Team")
            self.assertTrue(prepare(self.db,"unverified@example.test","Not Approved"))
            declined_token=prepare(self.db,"declined@example.test","Rejected Team")
            self.assertTrue(confirm(self.db,verified_token))
            self.assertTrue(confirm(self.db,declined_token))
        with self.db() as c:
            c.execute("""UPDATE workspace_requests SET status='reviewed'
                WHERE email='owner-one@example.test' AND verified_at!=''""")
            c.execute("""UPDATE workspace_requests SET status='declined'
                WHERE email='declined@example.test' AND verified_at!=''""")
        result=run_once(self.intake,self.workspace_root,18201,18205,confirmed=True)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["status"],"provisioned")
        self.assertEqual(result[0]["port"],18201)
        workspace=self.workspace_root/"acme-team-1"
        self.assertTrue(workspace.exists())
        self.assertIn("MAILNADO_DEPLOYMENT_MODE=private",(workspace/".env").read_text())
        self.assertIn("SIGNUP_REQUESTS_ENABLED=0",(workspace/".env").read_text())
        self.assertIn("LIVE_QUEUE_ENABLED=0",(workspace/".env").read_text())
        self.assertNotIn("owner-one@example.test",(workspace/".env").read_text())
        self.assertEqual(run_once(self.intake,self.workspace_root,18201,18205,confirmed=True),[])
        self.assertFalse((self.workspace_root/"not-approved-2").exists())
        self.assertFalse((self.workspace_root/"rejected-team-3").exists())
        with self.db() as c:
            statuses={r["email"]:r["status"] for r in c.execute(
                "SELECT email,status FROM workspace_requests")}
        self.assertEqual(statuses["owner-one@example.test"],"provisioned")
        self.assertEqual(statuses["unverified@example.test"],"pending")
        self.assertEqual(statuses["declined@example.test"],"declined")
