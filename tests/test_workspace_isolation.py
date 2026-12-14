"""Process-isolated workspace test: separate secrets, DBs, sessions, and API keys.

Does not assert production deployment segmentation; tests app-level behavior
across independent Flask processes and SQLite workspace files.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from werkzeug.security import generate_password_hash

SCRIPT=r'''
import json,os,re
from http.cookies import SimpleCookie
from app import app,db
client=app.test_client()
if os.environ["ISOLATION_MODE"]=="create":
    client.get("/login")
    with client.session_transaction() as s:csrf=s["csrf"]
    r=client.post("/login",data={"csrf":csrf,"password":"workspace-test-password"})
    assert r.status_code==302,r.status_code
    with client.session_transaction() as s:csrf=s["csrf"]
    r=client.post("/contacts",data={"csrf":csrf,"email":"private-tenant-a@example.test"})
    assert r.status_code==302,r.status_code
    cookie=client.get("/").headers.get("Set-Cookie","")
    # Flask may not refresh unchanged signed sessions on a GET; query the
    # test client cookie jar directly for a signed session.
    session_cookie=client.get_cookie("session")
    assert session_cookie is not None
    token_response=client.post("/integrations/keys",
        data={"csrf":csrf,"name":"Isolation probe","scopes":["contacts:read"]})
    assert token_response.status_code==200,token_response.status_code
    token_match=re.search(rb"mn_[A-Za-z0-9_-]{40,100}",token_response.data)
    assert token_match is not None
    print(json.dumps({"cookie":session_cookie.value,
        "api_token":token_match.group(0).decode("ascii"),"status":r.status_code}))
else:
    client.set_cookie("session",os.environ["ISOLATION_COOKIE"],domain="localhost")
    denied=client.get("/")
    with db() as c:
        count=c.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    rejected_api=client.get("/api/v1/contacts",
        headers={"Authorization":"Bearer "+os.environ["ISOLATION_API_TOKEN"]})
    print(json.dumps({"api_status":rejected_api.status_code,"status":denied.status_code,
        "redirect":denied.headers.get("Location",""),
        "contacts":count}))
'''

class WorkspaceIsolationTests(unittest.TestCase):
    def test_independent_workspace_cookie_and_contact_boundary(self):
        with tempfile.TemporaryDirectory() as root:
            root=pathlib.Path(root)
            env=dict(os.environ)
            env["ADMIN_PASSWORD_HASH"]=generate_password_hash("workspace-test-password")
            env["MAILNADO_DEPLOYMENT_MODE"]="private"
            env["ADMIN_TOTP_SECRET"]=""
            env["COOKIE_SECURE"]="0"
            env["DB_PATH"]=str(root/"tenant-a.sqlite3")
            env["SECRET_KEY"]="tenant-a-unique-secret-"+"a"*40
            env["ISOLATION_MODE"]="create"
            a=subprocess.run([sys.executable,"-c",SCRIPT],
                cwd=pathlib.Path(__file__).resolve().parents[1],
                env=env,capture_output=True,text=True,check=True,timeout=30)
            issued=json.loads(a.stdout.strip())
            self.assertEqual(issued["status"],302)
            env["DB_PATH"]=str(root/"tenant-b.sqlite3")
            env["SECRET_KEY"]="tenant-b-unique-secret-"+"b"*40
            env["ISOLATION_MODE"]="check"
            env["ISOLATION_COOKIE"]=issued["cookie"]
            env["ISOLATION_API_TOKEN"]=issued["api_token"]
            b=subprocess.run([sys.executable,"-c",SCRIPT],
                cwd=pathlib.Path(__file__).resolve().parents[1],
                env=env,capture_output=True,text=True,check=True,timeout=30)
            result=json.loads(b.stdout.strip())
            self.assertEqual(result["status"],302)
            self.assertEqual(result["redirect"],"/login")
            self.assertEqual(result["contacts"],0)
            self.assertEqual(result["api_status"],401)
            self.assertTrue((root/"tenant-a.sqlite3").exists())
            self.assertTrue((root/"tenant-b.sqlite3").exists())
