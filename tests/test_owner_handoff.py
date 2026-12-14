import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.owner_handoff import handoff
from scripts.provision_queue import run_once
from scripts.invite_owner import issue
from owner_accounts import authenticate, activate

class OwnerHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.intake=self.root/"intake.db"
        with sqlite3.connect(self.intake) as c:
            c.execute("""CREATE TABLE workspace_requests(
                id INTEGER PRIMARY KEY,email TEXT,organization TEXT,
                status TEXT,verified_at TEXT,provision_slug TEXT NOT NULL DEFAULT '',
                provision_port INTEGER NOT NULL DEFAULT 0)""")
            c.executemany("""INSERT INTO workspace_requests
                (id,email,organization,status,verified_at) VALUES(?,?,?,?,?)""",[
                (1,"approved@example.test","Approved Team","reviewed","2026-12-14 12:00:00"),
                (2,"unverified@example.test","Unverified Team","reviewed",""),
                (3,"declined@example.test","Declined Team","declined","2026-12-14 12:00:00")])
        self.workspaces=self.root/"workspaces"
        run_once(self.intake,self.workspaces,18100,18110,confirmed=True)
        self.selected=self.workspaces/"approved-team-1"
        self.data=self.selected/"workspace-data"
        self.data.mkdir(mode=0o700)
        self.instance=self.data/"mailnado.db"
        with sqlite3.connect(self.instance) as c:
            c.execute("CREATE TABLE contacts(email TEXT)")
        self.output=self.root/"secrets"
        self.output.mkdir(mode=0o700)
        self.token=self.output/"activation-token"
    def call(self,request_id=1,db=None,output=None,confirmed=True):
        return handoff(self.intake,request_id,self.workspaces,
            db or self.instance,output or self.token,confirmed=confirmed)
    def test_verified_provisioned_owner_gets_single_use_secret_file(self):
        result=self.call()
        self.assertEqual(result["email"],"approved@example.test")
        self.assertFalse(result["email_sent"])
        self.assertEqual(os.stat(self.token).st_mode & 0o777,0o600)
        token=self.token.read_text().strip()
        self.assertGreater(len(token),30)
        def db():
            c=sqlite3.connect(self.instance)
            c.row_factory=sqlite3.Row
            return c
        self.assertTrue(activate(db,token,"owner-strong-test-password"))
        self.assertIsNotNone(authenticate(db,"approved@example.test","owner-strong-test-password"))
        with self.assertRaises(FileExistsError):
            self.call()
    def test_unverified_declined_and_unknown_requests_fail_closed(self):
        for rid in (2,3,100):
            with self.subTest(rid=rid):
                with self.assertRaises(PermissionError):
                    self.call(request_id=rid)
        self.assertFalse(self.token.exists())
    def test_requires_confirmation_and_exact_workspace_database(self):
        with self.assertRaises(PermissionError):
            self.call(confirmed=False)
        foreign=self.root/"foreign.db"
        with sqlite3.connect(foreign) as c:
            c.execute("CREATE TABLE test(x)")
        with self.assertRaises(ValueError):
            self.call(db=foreign)
        self.assertFalse(self.token.exists())
    def test_existing_token_symlinks_and_public_directory_refused(self):
        self.token.write_text("existing")
        with self.assertRaises(FileExistsError):
            self.call()
        self.token.unlink()
        self.token.symlink_to(self.intake)
        with self.assertRaises(FileExistsError):
            self.call()
        self.token.unlink()
        self.output.chmod(0o755)
        with self.assertRaises(ValueError):
            self.call()
        self.assertFalse(self.token.exists())
    def test_port_tampering_fails_before_invitation(self):
        with sqlite3.connect(self.intake) as c:
            c.execute("UPDATE workspace_requests SET provision_port=18555 WHERE id=1")
        with self.assertRaises(ValueError):
            self.call()
        self.assertFalse(self.token.exists())
