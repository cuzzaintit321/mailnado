from contextlib import closing
import os
import pathlib
import sqlite3
import tempfile
import unittest

from scripts.provision_queue import run_once, slug_for, used_ports, watch

class ProvisionQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        self.intake=self.root/"intake.db"
        self.parent=self.root/"private-workspaces"
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY, email TEXT, organization TEXT,
                    status TEXT, verified_at TEXT,
                    provision_slug TEXT NOT NULL DEFAULT '',
                    provision_port INTEGER NOT NULL DEFAULT 0)""")
                c.executemany("""INSERT INTO workspace_requests
                    (id,email,organization,status,verified_at) VALUES(?,?,?,?,?)""",[
                    (1,"alpha@example.test","Example Team","reviewed","2026-12-14 12:00:00"),
                    (2,"beta@example.test","Example Team","reviewed","2026-12-14 12:00:00"),
                    (3,"unverified@example.test","Not Verified","reviewed",""),
                    (4,"pending@example.test","Unapproved","pending","2026-12-14 12:00:00"),
                    (5,"declined@example.test","Rejected","declined","2026-12-14 12:00:00")])
    def statuses(self):
        with closing(sqlite3.connect(self.intake)) as c:
            return dict(c.execute("SELECT id,status FROM workspace_requests"))
    def test_no_mutation_without_explicit_operator_confirmation(self):
        with self.assertRaises(PermissionError):
            run_once(self.intake,self.parent,18100,18102)
        self.assertFalse(self.parent.exists())
        self.assertEqual(self.statuses()[1],"reviewed")
    def test_two_reviewed_requests_generate_distinct_private_configs(self):
        results=run_once(self.intake,self.parent,18100,18102,confirmed=True)
        self.assertEqual(len(results),2)
        self.assertEqual([r["status"] for r in results],["provisioned","provisioned"])
        self.assertEqual([r["port"] for r in results],[18100,18101])
        self.assertEqual(self.statuses()[1],"provisioned")
        self.assertEqual(self.statuses()[2],"provisioned")
        self.assertEqual(self.statuses()[3],"reviewed")
        self.assertEqual(self.statuses()[4],"pending")
        self.assertEqual(self.statuses()[5],"declined")
        env1=(self.parent/"example-team-1"/".env").read_text()
        env2=(self.parent/"example-team-2"/".env").read_text()
        self.assertIn("LIVE_QUEUE_ENABLED=0",env1)
        self.assertIn("SIGNUP_REQUESTS_ENABLED=0",env2)
        self.assertNotEqual(env1,env2)
        self.assertNotIn("alpha@example.test",env1)
        self.assertNotIn("beta@example.test",env2)
        self.assertEqual(os.stat(self.parent/"example-team-1"/".env").st_mode&0o777,0o600)
        self.assertEqual(used_ports(self.parent),{18100,18101})
        self.assertEqual(run_once(self.intake,self.parent,18100,18102,confirmed=True),[])
    def test_port_exhaustion_preserves_review(self):
        results=run_once(self.intake,self.parent,18100,18100,confirmed=True)
        self.assertEqual(results[0]["status"],"provisioned")
        self.assertEqual(results[1]["status"],"requires_operator_review")
        self.assertEqual(self.statuses()[2],"reviewed")
        self.assertFalse((self.parent/"example-team-2").exists())
    def test_rejects_symlink_parent_and_intake(self):
        self.parent.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError):
            run_once(self.intake,self.parent,18100,18110,confirmed=True)
        linked=self.root/"linked.db"
        linked.symlink_to(self.intake)
        with self.assertRaises(ValueError):
            run_once(linked,self.root,18100,18110,confirmed=True)
    def test_existing_workspace_symlink_fails_before_any_provision(self):
        self.parent.mkdir(mode=0o700)
        (self.parent/"evil").symlink_to(self.root)
        with self.assertRaises(ValueError):
            run_once(self.intake,self.parent,18100,18110,confirmed=True)
        self.assertEqual(self.statuses()[1],"reviewed")
    def test_slug_is_identifier_bounded_and_deterministic(self):
        self.assertEqual(slug_for("Example Team",9),"example-team-9")
        self.assertEqual(slug_for("!@# Anything",2),"anything-2")
        self.assertEqual(slug_for("12345",3),"workspace-3")
        self.assertLessEqual(len(slug_for("Long "*80,12345)),40)
    def test_explicit_watch_processes_reviewed_requests_once_per_pass(self):
        events=[]
        pauses=[]
        cycles=watch(self.intake,self.parent,18100,18105,confirmed=True,
                     cycles=3,interval_seconds=30,on_result=events.append,
                     sleep=pauses.append)
        self.assertEqual(cycles,3)
        self.assertEqual(pauses,[30,30])
        self.assertEqual(len(events),2)
        self.assertTrue(all(e["status"]=="provisioned" for e in events))
        self.assertEqual(self.statuses()[1],"provisioned")
        self.assertEqual(self.statuses()[2],"provisioned")

    def test_watch_refuses_implicit_mutation_and_invalid_period(self):
        with self.assertRaises(PermissionError):
            watch(self.intake,self.parent,18100,18110,cycles=1)
        for seconds in (0,29,3601):
            with self.subTest(seconds=seconds):
                with self.assertRaises(ValueError):
                    watch(self.intake,self.parent,18100,18110,
                          confirmed=True,interval_seconds=seconds,cycles=1)
        with self.assertRaises(ValueError):
            watch(self.intake,self.parent,18100,18110,confirmed=True,cycles=0)
        self.assertFalse(self.parent.exists())

    def test_batch_limit_is_bounded(self):
        with self.assertRaises(ValueError):
            run_once(self.intake,self.parent,18100,18110,
                     confirmed=True,max_requests=26)
        self.assertEqual(self.statuses()[1],"reviewed")

    def test_bad_range_does_not_mutate_applications(self):
        for start,end in ((80,100),(18100,18099),(18100,20000)):
            with self.subTest(start=start,end=end):
                with self.assertRaises(ValueError):
                    run_once(self.intake,self.parent,start,end,confirmed=True)
        self.assertEqual(self.statuses()[1],"reviewed")
