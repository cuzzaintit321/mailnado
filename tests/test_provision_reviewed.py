from contextlib import closing
import pathlib
import sqlite3
import tempfile
import unittest
from scripts.provision_reviewed import provision_reviewed, recover_interrupted_claim

class ReviewedProvisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
        self.intake=self.root/"intake.db"
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY,email TEXT UNIQUE,organization TEXT,
                    status TEXT,verified_at TEXT,
                    provision_slug TEXT NOT NULL DEFAULT '',provision_port INTEGER NOT NULL DEFAULT 0)""")
                c.executemany("""INSERT INTO workspace_requests
                    (id,email,organization,status,verified_at) VALUES(?,?,?,?,?)""",[
                    (1,"unverified@example.test","Not verified","reviewed",""),
                    (2,"pending@example.test","Not reviewed","pending","2026-12-14 12:00:00"),
                    (3,"approved@example.test","Approved","reviewed","2026-12-14 12:00:00"),
                    (4,"declined@example.test","Declined","declined","2026-12-14 12:00:00")
                ])
        self.out=self.root/"workspaces"
    def tearDown(self):
        self.temp.cleanup()
    def state(self,id):
        with closing(sqlite3.connect(self.intake)) as c:
            return c.execute("SELECT status FROM workspace_requests WHERE id=?",(id,)).fetchone()[0]
    def test_verified_reviewed_request_creates_isolated_disabled_config(self):
        path=provision_reviewed(self.intake,3,"approved-team",18097,"secure-temporary-admin-123",self.out)
        self.assertEqual(path,self.out/"approved-team")
        self.assertEqual(self.state(3),"provisioned")
        env=(path/".env").read_text()
        self.assertIn("LIVE_QUEUE_ENABLED=0",env)
        self.assertIn("SIGNUP_REQUESTS_ENABLED=0",env)
        self.assertNotIn("approved@example.test",env)
        with self.assertRaises(PermissionError):
            provision_reviewed(self.intake,3,"another-team",18098,"secure-temporary-admin-123",self.out)
        self.assertFalse((self.out/"another-team").exists())
    def test_rejects_unverified_pending_and_declined(self):
        for i in (1,2,4):
            with self.subTest(id=i):
                with self.assertRaises(PermissionError):
                    provision_reviewed(self.intake,i,"team-"+str(i),18090+i,
                                       "secure-temporary-admin-123",self.out)
                self.assertFalse((self.out/("team-"+str(i))).exists())
    def test_port_collision_does_not_consume_reviewed_request(self):
        provision_reviewed(self.intake,3,"approved-team",18097,"secure-temporary-admin-123",self.out)
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""INSERT INTO workspace_requests VALUES
                    (5,'second@example.test','Second','reviewed','2026-12-14 12:00:00','','0')""")
        with self.assertRaises(ValueError):
            provision_reviewed(self.intake,5,"second-team",18097,"secure-temporary-admin-123",self.out)
        self.assertEqual(self.state(5),"reviewed")
    def test_existing_target_never_consumes_approval(self):
        self.out.mkdir()
        (self.out/"approved-team").mkdir()
        with self.assertRaises(FileExistsError):
            provision_reviewed(self.intake,3,"approved-team",18097,
                               "secure-temporary-admin-123",self.out)
        self.assertEqual(self.state(3),"reviewed")

    def test_recover_interrupted_claim_only_without_directory(self):
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET status='provisioning',provision_slug='approved-team',provision_port=18097 WHERE id=3")
        self.assertTrue(recover_interrupted_claim(self.intake,3,"approved-team",self.out))
        self.assertEqual(self.state(3),"reviewed")
        with self.assertRaises(PermissionError):
            recover_interrupted_claim(self.intake,3,"approved-team",self.out)

    def test_recovery_refuses_directory_or_symlink(self):
        self.out.mkdir()
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET status='provisioning' WHERE id=3")
        (self.out/"approved-team").mkdir()
        with self.assertRaises(FileExistsError):
            recover_interrupted_claim(self.intake,3,"approved-team",self.out)
        self.assertEqual(self.state(3),"provisioning")
        (self.out/"approved-team").rmdir()
        (self.out/"approved-team").symlink_to(self.intake)
        with self.assertRaises(FileExistsError):
            recover_interrupted_claim(self.intake,3,"approved-team",self.out)
        self.assertEqual(self.state(3),"provisioning")

    def test_recovery_rejects_wrong_request_and_unverified(self):
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET status='provisioning',provision_slug='unverified-team',provision_port=18091 WHERE id=1")
        with self.assertRaises(PermissionError):
            recover_interrupted_claim(self.intake,1,"unverified-team",self.out)
        with self.assertRaises(PermissionError):
            recover_interrupted_claim(self.intake,2,"pending-team",self.out)
        with self.assertRaises(ValueError):
            recover_interrupted_claim(self.intake,3,"../escape",self.out)
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET status='provisioning',provision_slug='approved-team',provision_port=18097 WHERE id=3")
        with self.assertRaises(PermissionError):
            recover_interrupted_claim(self.intake,3,"different-team",self.out)
        self.assertEqual(self.state(3),"provisioning")

    def test_provisioning_rejects_symlinked_intake_db(self):
        linked=self.root/"linked-intake.db"
        linked.symlink_to(self.intake)
        with self.assertRaises(ValueError):
            provision_reviewed(linked,3,"approved-team",18097,
                "secure-temporary-admin-123",self.out)
        self.assertEqual(self.state(3),"reviewed")
