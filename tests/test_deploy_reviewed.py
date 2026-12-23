from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

from scripts.provision_queue import run_once
from scripts.deploy_reviewed import deploy

class ApprovedDeployTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.intake=self.root/"intake.db"
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY,email TEXT,organization TEXT,status TEXT,
                    verified_at TEXT,provision_slug TEXT NOT NULL DEFAULT '',
                    provision_port INTEGER NOT NULL DEFAULT 0)""")
                c.executemany("""INSERT INTO workspace_requests
                    (id,email,organization,status,verified_at) VALUES(?,?,?,?,?)""",[
                    (1,"owner@example.test","Approved","reviewed","2026-12-14 12:00:00"),
                    (2,"unverified@example.test","Unverified","reviewed","")])
        self.workspaces=self.root/"workspaces"
        run_once(self.intake,self.workspaces,18401,18410,confirmed=True)
        self.private=self.root/"private-output"
        self.private.mkdir(mode=0o700)
        self.token=self.private/"activation"
        self.calls=[]
        self.probes=[]
    def runner(self,command,**kwargs):
        self.calls.append(command)
        if "exec" in command:
            return subprocess.CompletedProcess(command,0,stdout="A"*44+"\n",stderr="")
        return subprocess.CompletedProcess(command,0,stdout="",stderr="")
    def probe(self,url):
        self.probes.append(url)
        return True
    def call(self,rid=1,confirmed=True,probe=None,runner=None):
        return deploy(self.intake,rid,self.workspaces,self.token,confirmed=confirmed,
                      runner=runner or self.runner,
                      probe=self.probe if probe is None else probe,
                      delay=lambda n:None)
    def test_approved_workspace_starts_then_handoffs_own_token(self):
        result=self.call()
        self.assertEqual(result["loopback_port"],18401)
        self.assertFalse(result["public_deployed"])
        self.assertFalse(result["email_sent"])
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[0][-3:],["up","--detach","--build"])
        self.assertIn("exec",self.calls[1])
        self.assertEqual(self.probes,["http://127.0.0.1:18401/healthz"])
        self.assertEqual(self.token.read_text().strip(),"A"*44)
        self.assertEqual(os.stat(self.token).st_mode & 0o777,0o600)
    def test_unverified_and_unconfirmed_must_never_start_docker(self):
        with self.assertRaises(PermissionError):
            self.call(confirmed=False)
        with self.assertRaises(PermissionError):
            self.call(rid=2)
        self.assertEqual(self.calls,[])
        self.assertFalse(self.token.exists())
    def test_failed_start_and_health_do_not_issue_invitation(self):
        def fail_start(command,**kwargs):
            return subprocess.CompletedProcess(command,1,stdout="",stderr="private")
        with self.assertRaises(RuntimeError):
            self.call(runner=fail_start)
        self.assertFalse(self.token.exists())
        self.calls.clear()
        with self.assertRaises(RuntimeError):
            self.call(probe=lambda url:False)
        self.assertEqual(len(self.calls),1)
        self.assertFalse(self.token.exists())
    def test_port_mismatch_refuses_to_start(self):
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET provision_port=18402 WHERE id=1")
        with self.assertRaises(ValueError):
            self.call()
        self.assertEqual(self.calls,[])
