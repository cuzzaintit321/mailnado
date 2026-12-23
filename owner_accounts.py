"""Single owner email login and one-time activation for an isolated workspace.

No public registration. The operator must initialize an invite offline; an
activated owner then selects their own password. Environment bootstrap login is
disabled once the owner is activated. This is not multi-tenant SaaS identity.
"""
import hashlib
import os
import re
import secrets
from datetime import datetime,timezone,timedelta
from flask import abort, redirect, render_template_string, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from deployment_security import valid_public_base_url

EMAIL=re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN=re.compile(r"^[A-Za-z0-9_-]{30,128}$")

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def initialize(db):
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS workspace_owner(
            id INTEGER PRIMARY KEY CHECK(id=1),
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL DEFAULT '',
            credential_version INTEGER NOT NULL DEFAULT 1,
            active INTEGER NOT NULL DEFAULT 0 CHECK(active IN(0,1)));
            CREATE TABLE IF NOT EXISTS owner_activation(
            token_hash TEXT PRIMARY KEY,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NOT NULL DEFAULT '');
        """)

def owner_active(db):
    with db() as c:
        row=c.execute("SELECT active FROM workspace_owner WHERE id=1").fetchone()
        return bool(row and row["active"])

def begin_invitation(db,email):
    """Trusted operator CLI only: generates a token without sending mail."""
    email=email.strip().lower()
    if len(email)>254 or not EMAIL.fullmatch(email):
        raise ValueError("Invalid owner email")
    token=secrets.token_urlsafe(32)
    expires=(datetime.now(timezone.utc)+timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        existing=c.execute("SELECT active FROM workspace_owner WHERE id=1").fetchone()
        if existing and existing["active"]:
            raise PermissionError("Existing active owner cannot be re-invited")
        c.execute("""INSERT INTO workspace_owner(id,email) VALUES(1,?)
             ON CONFLICT(id) DO UPDATE SET email=excluded.email""",(email,))
        c.execute("DELETE FROM owner_activation")
        c.execute("INSERT INTO owner_activation(token_hash,expires_at) VALUES(?,?)",
                  (digest(token),expires))
    return token

def activate(db,token,password):
    if not TOKEN.fullmatch(token):raise LookupError("Invalid invitation")
    if not 12<=len(password)<=1024:raise ValueError("Password must be 12–1024 characters")
    password_hash=generate_password_hash(password)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        invite=c.execute("""SELECT token_hash FROM owner_activation
            WHERE token_hash=? AND consumed_at='' AND expires_at>CURRENT_TIMESTAMP""",
            (digest(token),)).fetchone()
        row=c.execute("SELECT active FROM workspace_owner WHERE id=1").fetchone()
        if not invite or not row or row["active"]:
            raise LookupError("Invitation expired or already used")
        c.execute("""UPDATE workspace_owner SET active=1,password_hash=?,
            credential_version=credential_version+1 WHERE id=1""",(password_hash,))
        c.execute("UPDATE owner_activation SET consumed_at=CURRENT_TIMESTAMP")
    return True

def authenticate(db,email,password):
    with db() as c:
        row=c.execute("""SELECT id,password_hash,credential_version
            FROM workspace_owner WHERE id=1 AND email=? AND active=1""",
            (email.strip().lower(),)).fetchone()
    if row and check_password_hash(row["password_hash"],password):
        return (row["id"],row["credential_version"])
    return None

def authorize(db,sess):
    uid=sess.get("owner_id")
    if not isinstance(uid,int) or isinstance(uid,bool) or uid!=1:return False
    with db() as c:
        row=c.execute("SELECT active,credential_version FROM workspace_owner WHERE id=1").fetchone()
    return bool(row and row["active"] and sess.get("owner_version")==row["credential_version"])

def change_password(db,old,new):
    if not 12<=len(new)<=1024:raise ValueError("New password must be 12–1024 characters")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT password_hash FROM workspace_owner WHERE id=1 AND active=1").fetchone()
        if not row or not check_password_hash(row["password_hash"],old):
            raise PermissionError("Current password is incorrect")
        c.execute("""UPDATE workspace_owner SET password_hash=?,
            credential_version=credential_version+1 WHERE id=1""",
            (generate_password_hash(new),))
    return True

def register_owner(app,db):
    initialize(db)
    @app.route("/activate-owner/<token>",methods=["GET","POST"])
    def activate_owner(token):
        # Only explicitly configured private HTTPS instances can accept invite
        # links. Offline token issuance alone never exposes a public endpoint.
        if (os.getenv("OWNER_ACTIVATION_ENABLED")!="1" or
            not valid_public_base_url(os.getenv("PUBLIC_BASE_URL","")) or
            not TOKEN.fullmatch(token)):abort(404)
        with db() as c:
            valid=c.execute("""SELECT 1 FROM owner_activation WHERE token_hash=?
                AND consumed_at='' AND expires_at>CURRENT_TIMESTAMP""",
                (digest(token),)).fetchone()
        if not valid or owner_active(db):abort(404)
        if request.method=="POST":
            password=request.form.get("password","")
            if password!=request.form.get("confirm",""):abort(400)
            try:activate(db,token,password)
            except ValueError:abort(400)
            except LookupError:abort(404)
            return redirect("/login",code=303)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Activate MailNado owner account</title><h1>Activate your workspace</h1>
            <p>Set your own password. The invitation can only be used once.</p>
            <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Password <input type="password" name="password" minlength="12"
                autocomplete="new-password" required></label>
            <label>Confirm <input type="password" name="confirm" minlength="12"
                autocomplete="new-password" required></label><button>Activate</button></form></html>""")

    @app.route("/owner-security",methods=["GET","POST"])
    def owner_security():
        # Legacy bootstrap login is not an eligible account for online change.
        if not authorize(db,session):abort(403)
        if request.method=="POST":
            try:change_password(db,request.form.get("current",""),
                                  request.form.get("password",""))
            except ValueError:abort(400)
            except PermissionError:abort(403)
            session.clear()
            return redirect("/login",code=303)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
           <meta name="viewport" content="width=device-width,initial-scale=1">
           <title>Owner security</title><h1>Change owner password</h1>
           <p>This action revokes all owner sessions.</p>
           <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
           <label>Current <input type="password" name="current" required></label>
           <label>New password <input type="password" name="password" minlength="12"
             required autocomplete="new-password"></label>
           <button>Rotate credentials</button></form></html>""")
