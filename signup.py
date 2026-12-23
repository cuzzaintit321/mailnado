"""Verified, operator-reviewed workspace application intake.

Intake NEVER creates an account or provisions a Docker workspace. Public requests
are disabled unless explicitly configured with HTTPS and SES; unverified mail
addresses cannot become reviewed/approved operator requests.
"""
import hashlib
import os
import re
import secrets
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from deployment_security import valid_public_base_url
from flask import request, abort, render_template_string, redirect

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{30,128}$")

def configured():
    return (os.getenv("SIGNUP_REQUESTS_ENABLED")=="1"
        and os.getenv("WORKSPACE_REQUEST_CONFIRMATION_ENABLED")=="1"
        and bool(os.getenv("SES_FROM") and os.getenv("AWS_REGION"))
        and valid_public_base_url(os.getenv("PUBLIC_BASE_URL","")))

def hash_token(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def initialize(db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS workspace_requests(
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
            organization TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        cols={row["name"] for row in c.execute("PRAGMA table_info(workspace_requests)")}
        if "verified_at" not in cols:
            c.execute("ALTER TABLE workspace_requests ADD COLUMN verified_at TEXT NOT NULL DEFAULT ''")
        c.executescript("""
            CREATE TABLE IF NOT EXISTS workspace_request_tokens(
                token_hash TEXT PRIMARY KEY, request_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL, consumed_at TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS workspace_request_tokens_request
                ON workspace_request_tokens(request_id);
            CREATE TABLE IF NOT EXISTS workspace_request_limits(
                bucket TEXT PRIMARY KEY, window TEXT NOT NULL, count INTEGER NOT NULL);
        """)

def throttle(c, bucket, limit):
    window=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    row=c.execute("SELECT window,count FROM workspace_request_limits WHERE bucket=?",(bucket,)).fetchone()
    if row and row["window"]==window and row["count"]>=limit:
        return False
    c.execute("""INSERT INTO workspace_request_limits(bucket,window,count)
        VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET
        window=excluded.window,
        count=CASE WHEN workspace_request_limits.window=excluded.window
        THEN workspace_request_limits.count+1 ELSE 1 END""",(bucket,window))
    return True

def prepare(db,email,organization):
    if not configured():
        raise PermissionError("Workspace verification is disabled")
    email=email.strip().lower()
    organization=organization.strip()
    if (len(email)>254 or not EMAIL.fullmatch(email)
        or not 1<=len(organization)<=120
        or "\r" in organization or "\n" in organization):
        raise ValueError("Invalid request")
    token=secrets.token_urlsafe(32)
    expires=(datetime.now(timezone.utc)+timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not throttle(c,"global",50):raise OverflowError("Too many workspace requests")
        if not throttle(c,"email:"+hashlib.sha256(email.encode()).hexdigest(),3):
            raise OverflowError("Too many requests for this address")
        existing=c.execute("SELECT id,status,verified_at FROM workspace_requests WHERE email=?",(email,)).fetchone()
        if existing and (existing["verified_at"] or existing["status"]=="declined"):
            return None   # Never reset reviewed/declined requests through public intake.
        if existing:
            rid=existing["id"]
            c.execute("UPDATE workspace_requests SET organization=? WHERE id=?",(organization,rid))
        else:
            rid=c.execute("INSERT INTO workspace_requests(email,organization) VALUES(?,?)",
                (email,organization)).lastrowid
        c.execute("DELETE FROM workspace_request_tokens WHERE request_id=?",(rid,))
        c.execute("""INSERT INTO workspace_request_tokens(token_hash,request_id,expires_at)
                     VALUES(?,?,?)""",(hash_token(token),rid,expires))
    return token

def deliver(email,token,transport=None):
    if not configured():raise PermissionError("Confirmation disabled")
    link=os.environ["PUBLIC_BASE_URL"].rstrip("/")+"/verify-workspace-request/"+token
    msg=EmailMessage()
    msg["From"]=os.environ["SES_FROM"]
    msg["To"]=email
    msg["Subject"]="Verify your MailNado workspace request"
    msg.set_content("Verify your workspace request within 24 hours:\n"+link+
                    "\n\nIf you did not request this, ignore this email. No account has been created.")
    if transport is not None:
        transport(email,msg)
        return
    import boto3
    from botocore.config import Config
    client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],
        config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
    client.send_email(FromEmailAddress=os.environ["SES_FROM"],
        Destination={"ToAddresses":[email]},Content={"Raw":{"Data":msg.as_bytes()}})

def confirm(db,token):
    if not TOKEN.fullmatch(token):raise LookupError("Invalid token")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("""SELECT r.id,r.verified_at,r.status FROM workspace_request_tokens t
            JOIN workspace_requests r ON r.id=t.request_id
            WHERE t.token_hash=? AND t.consumed_at=''
                AND t.expires_at>CURRENT_TIMESTAMP""",(hash_token(token),)).fetchone()
        if not row or row["verified_at"] or row["status"]!="pending":
            raise LookupError("Invalid or expired request")
        c.execute("UPDATE workspace_requests SET verified_at=CURRENT_TIMESTAMP WHERE id=?",(row["id"],))
        c.execute("UPDATE workspace_request_tokens SET consumed_at=CURRENT_TIMESTAMP WHERE request_id=?",(row["id"],))
    return True

def register_signup(app,db):
    initialize(db)
    @app.route("/signup",methods=["GET","POST"])
    def signup():
        if os.getenv("SIGNUP_REQUESTS_ENABLED")!="1":abort(404)
        submitted=False
        if request.method=="POST":
            if not configured():abort(503,"Workspace email verification is not configured")
            email=request.form.get("email","").strip().lower()
            org=request.form.get("organization","").strip()
            try:
                token=prepare(db,email,org)
            except ValueError:abort(400)
            except OverflowError:abort(429)
            if token:
                try:deliver(email,token)
                except Exception:
                    app.logger.warning("Workspace verification email not confirmed as sent")
            submitted=True
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>Request MailNado access</title>
        <h1>Request a workspace</h1><p>Workspace requests require email verification
        and operator review. This does not create an account.</p>
        {% if submitted %}<p role="status">If eligible, check your email for verification instructions.</p>
        {% else %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <label>Email <input type="email" name="email" required maxlength="254"></label>
        <label>Organization <input name="organization" required maxlength="120"></label>
        <button>Request access</button></form>{% endif %}</html>""",submitted=submitted)

    @app.route("/verify-workspace-request/<token>",methods=["GET","POST"])
    def verify_workspace_request(token):
        if not configured():abort(404)
        if not TOKEN.fullmatch(token):abort(404)
        with db() as c:
            valid=c.execute("""SELECT 1 FROM workspace_request_tokens t
                JOIN workspace_requests r ON r.id=t.request_id
                WHERE t.token_hash=? AND t.consumed_at=''
                AND t.expires_at>CURRENT_TIMESTAMP
                AND r.verified_at='' AND r.status='pending'""",(hash_token(token),)).fetchone()
        if not valid:abort(404)
        if request.method=="POST":
            try:confirm(db,token)
            except LookupError:abort(404)
            return redirect("/workspace-request-verified",code=303)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Verify workspace request</title><h1>Verify your email</h1>
            <p>This confirms that you submitted a MailNado workspace request.
            It does not open an account.</p><form method="post">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <button>Confirm my request</button></form></html>""")

    @app.get("/workspace-request-verified")
    def workspace_request_verified():
        if not configured():abort(404)
        return "<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Email verified · MailNado</title><h1>Email verified</h1><p>Your request can now be reviewed. No account has been created.</p></html>"

    @app.get("/workspace-requests")
    def workspace_requests():
        with db() as c:
            rows=c.execute("""SELECT id,email,organization,status,verified_at,created_at
                FROM workspace_requests ORDER BY id DESC LIMIT 200""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Workspace requests</title><h1>Workspace requests</h1>
            <a href="/">Dashboard</a>
            {% for r in rows %}<p>{{r.organization}} — {{r.email}} —
            {{r.status}} — {{'Verified' if r.verified_at else 'Unverified'}}</p>
            {% if r.verified_at and r.status=='pending' %}
            <form method="post" action="/workspace-requests/{{r.id}}">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <button name="status" value="reviewed">Mark reviewed</button>
            <button name="status" value="declined">Decline</button></form>{% endif %}
            {% endfor %}</html>""",rows=rows)

    @app.post("/workspace-requests/<int:rid>")
    def review_request(rid):
        status=request.form.get("status")
        if status not in ("reviewed","declined"):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            updated=c.execute("""UPDATE workspace_requests SET status=?
                WHERE id=? AND verified_at!='' AND status='pending'""",(status,rid))
            if not updated.rowcount:abort(409,"Only verified pending requests may be reviewed")
        return redirect("/workspace-requests",code=303)
