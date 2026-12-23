from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest

from scripts.provision_queue import run_once
from scripts.handoff_running import running_handoff

class RunningHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.intake=self.root/"intake.db"
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY,email TEXT,organization TEXT,status TEXT,
                    verified_at TEXT,provision_slug TEXT NOT NULL DEFAULT '',
                    provision_port INTEGER NOT NULL DEFAULT 0)""")
                c.executemany("""INSERT INTO workspace_requests
                    (id,email,organization,status,verified_at) VALUES(?,?,?,?,?)""",[
                    (1,"good@example.test","Good Team","reviewed","2026-12-14 12:00:00"),
                    (2,"unverified@example.test","Bad Team","reviewed",""),
                    (3,"rejected@example.test","Rejected","declined","2026-12-14 12:00:00")])
        self.workspaces=self.root/"workspaces"
        run_once(self.intake,self.workspaces,18001,18010,confirmed=True)
        self.safe=self.root/"private-tokens"
        self.safe.mkdir(mode=0o700)
        self.output=self.safe/"token"
        self.calls=[]
    def runner(self, command, **kwargs):
        self.calls.append((command,kwargs))
        return subprocess.CompletedProcess(command,0,
            stdout="A"*45+"\n",stderr="")
    def call(self,rid=1,confirmed=True,runner=None):
        return running_handoff(self.intake,rid,self.workspaces,self.output,
            confirmed=confirmed,runner=runner or self.runner)
    def test_tenant_bound_invitation_keeps_token_off_stdout(self):
        outcome=self.call()
        self.assertEqual(outcome["request_id"],1)
        self.assertFalse(outcome["email_sent"])
        self.assertEqual(self.output.read_text().strip(),"A"*45)
        self.assertEqual(os.stat(self.output).st_mode & 0o777,0o600)
        args,kwargs=self.calls[0]
        self.assertEqual(args[0:2],["docker","compose"])
        self.assertIn("exec",args)
        self.assertIn("-T",args)
        self.assertIn("good@example.test",args)
        self.assertNotIn("A"*45," ".join(args))
        self.assertEqual(kwargs["timeout"],25)
        self.assertTrue(kwargs["capture_output"])
        self.assertFalse(kwargs["check"])
        with self.assertRaises(FileExistsError):
            self.call()
        self.assertEqual(len(self.calls),1)
    def test_unverified_declined_unknown_never_reach_docker(self):
        for rid in (2,3,999):
            with self.subTest(rid=rid):
                with self.assertRaises(PermissionError):
                    self.call(rid=rid)
        self.assertEqual(self.calls,[])
        self.assertFalse(self.output.exists())
    def test_no_operator_confirmation_fails_before_execution(self):
        with self.assertRaises(PermissionError):
            self.call(confirmed=False)
        self.assertEqual(self.calls,[])
    def test_failed_docker_exit_does_not_leave_token(self):
        def failing(command,**kw):
            return subprocess.CompletedProcess(command,1,stdout="BADTOKEN",stderr="secret")
        with self.assertRaises(RuntimeError):
            self.call(runner=failing)
        self.assertFalse(self.output.exists())
    def test_unexpected_output_refused(self):
        def malformed(command,**kw):
            return subprocess.CompletedProcess(command,0,stdout="token\nserver logs",stderr="")
        with self.assertRaises(RuntimeError):
            self.call(runner=malformed)
        self.assertFalse(self.output.exists())
    def test_port_tampering_and_symlinked_workspace_refused(self):
        with closing(sqlite3.connect(self.intake)) as c:
            with c:
                c.execute("UPDATE workspace_requests SET provision_port=18004 WHERE id=1")
        with self.assertRaises(ValueError):
            self.call()
        self.assertEqual(self.calls,[])
    def test_public_token_parent_refused(self):
        self.safe.chmod(0o755)
        with self.assertRaises(ValueError):
            self.call()
        self.assertFalse(self.output.exists())
    def test_timeout_does_not_leak_output_or_leave_file(self):
        def timeout(command,**kw):
            raise subprocess.TimeoutExpired(command,25,output="SECRET")
        with self.assertRaises(RuntimeError):
            self.call(runner=timeout)
        self.assertFalse(self.output.exists())
