#!/usr/bin/env python3
"""CI-only Docker integration smoke for approved customer owner onboarding.

Creates one disposable private workspace from an approved intake record, boots
its real Compose container, issues an invitation into its named-volume DB,
activates the owner, and checks email/password login. No AWS or Stripe calls.
"""
from contextlib import closing
import http.client
import http.cookiejar
import json
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.provision_queue import run_once
from scripts.handoff_running import running_handoff

REPO=Path(__file__).resolve().parents[1]
ROOT=REPO/"private-workspaces"
SLUG="ci-owner-handoff-1"
PORT=18391

def run(*args, **kwargs):
    result=subprocess.run(args,check=True,text=True,capture_output=True,timeout=180,**kwargs)
    return result.stdout

def main():
    if (ROOT/SLUG).exists() or (ROOT/SLUG).is_symlink():
        raise RuntimeError("Refusing to reuse an existing workspace")
    with tempfile.TemporaryDirectory(prefix="mailnado-onboarding-smoke-") as temp:
        home=Path(temp)
        intake=home/"intake.db"
        with closing(sqlite3.connect(intake)) as c:
            with c:
                c.execute("""CREATE TABLE workspace_requests(
                    id INTEGER PRIMARY KEY,email TEXT,organization TEXT,
                    status TEXT,verified_at TEXT,
                    provision_slug TEXT NOT NULL DEFAULT '',
                    provision_port INTEGER NOT NULL DEFAULT 0)""")
                c.execute("""INSERT INTO workspace_requests
                    (id,email,organization,status,verified_at)
                    VALUES (1,'ci-owner@example.test','CI Owner Handoff','reviewed',
                            '2026-12-14 12:00:00')""")
        results=run_once(intake,ROOT,PORT,PORT,confirmed=True)
        if len(results)!=1 or results[0]["status"]!="provisioned":
            raise RuntimeError("Approved intake was not provisioned")
        workspace=ROOT/SLUG
        compose=["docker","compose","-f",str(workspace/"compose.yaml"),
                 "--project-directory",str(workspace)]
        try:
            run(*compose,"up","-d","--build")
            # Smoke HTTP health with no dependency on the host network.
            base=f"http://127.0.0.1:{PORT}"
            for attempt in range(40):
                try:
                    conn=http.client.HTTPConnection("127.0.0.1",PORT,timeout=2)
                    try:
                        conn.request("GET","/healthz")
                        if conn.getresponse().status==200:
                            break
                    finally:
                        conn.close()
                except Exception:
                    if attempt==39:raise
                    time.sleep(1)
            token_path=home/"owner-token"
            handoff=running_handoff(intake,1,ROOT,token_path,confirmed=True)
            if handoff["workspace"]!=SLUG or handoff["email_sent"]:
                raise AssertionError("Unexpected owner handoff result")
            token=token_path.read_text(encoding="ascii").strip()
            if len(token)<30:
                raise AssertionError("Missing activation token")
            test_password=secrets.token_urlsafe(24)
            # Pipe token and generated credential through standard input, not argv, GitHub logs or shell.
            script=("import json,sqlite3,sys\n"
                    "from owner_accounts import activate\n"
                    "class _Conn(sqlite3.Connection):\n"
                    "    def __exit__(self,*exc):\n"
                    "        try:return super().__exit__(*exc)\n"
                    "        finally:self.close()\n"
                    "def db():\n"
                    "    c=sqlite3.connect('/data/mailnado.db',factory=_Conn)\n"
                    "    c.row_factory=sqlite3.Row\n"
                    "    return c\n"
                    "payload=json.loads(sys.stdin.read())\n"
                    "if not activate(db,payload['token'],payload['password']):\n"
                    "    raise AssertionError('Owner activation returned False')\n"
                    "print('Owner activation passed')\n")
            result=subprocess.run(compose+["exec","-T","mailnado","python","-c",script],
                input=json.dumps({"token":token,"password":test_password}),
                text=True,capture_output=True,timeout=30,check=False)
            if result.returncode!=0 or "Owner activation passed" not in result.stdout:
                raise AssertionError("In-container owner activation failed")
            token_path.unlink()
            jar=http.cookiejar.CookieJar()
            client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            with client.open(base+"/login",timeout=5) as response:
                html=response.read().decode("utf-8")
            match=re.search(r'name="csrf" value="([^"]+)"',html)
            if match is None:
                raise AssertionError("Login CSRF form missing")
            fields=urllib.parse.urlencode({"csrf":match.group(1),
                "email":"ci-owner@example.test",
                "password":test_password}).encode()
            with client.open(base+"/login",data=fields,timeout=5) as response:
                if response.status!=200 or response.url.rstrip("/")!=base:
                    raise AssertionError("Activated owner login failed")
            print("Verified intake -> isolated Docker volume -> one-time invitation -> owner activation -> login passed")
        finally:
            subprocess.run(compose+["down","--volumes","--remove-orphans"],
                text=True,capture_output=True,timeout=90,check=False)
            if workspace.exists() and not workspace.is_symlink():
                shutil.rmtree(workspace)

if __name__=="__main__":
    main()
