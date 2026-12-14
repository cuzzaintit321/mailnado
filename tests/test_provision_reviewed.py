import pathlib
import sqlite3
import tempfile
import unittest
from scripts.provision_reviewed import provision_reviewed

class ReviewedProvisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
        self.intake=self.root/"intake.db"
        with sqlite3.connect(self.intake) as c:
            c.execute("""CREATE TABLE workspace_requests(
                id INTEGER PRIMARY KEY,email TEXT UNIQUE,organization TEXT,
                status TEXT,verified_at TEXT)""")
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
        with sqlite3.connect(self.intake) as c:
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
        with sqlite3.connect(self.intake) as c:
            c.execute("""INSERT INTO workspace_requests VALUES
                (5,'second@example.test','Second','reviewed','2026-12-14 12:00:00')""")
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
