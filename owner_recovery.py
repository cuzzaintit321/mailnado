"""Opt-in email password recovery for one activated, isolated workspace owner.

No public signup, account creation, credential disclosure or provider retries.
An emailed bearer token is SHA-256-hashed at rest, expires after 30 minutes,
is single-use, and revokes previous owner sessions when consumed.
"""
import hashlib
import os
import re
import secrets
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit
from flask import abort, redirect, render_template_string, request, session
from werkzeug.security import generate_password_hash

TOKEN = re.compile(r"^[A-Za-z0-9_-]{30,128}$")

def enabled(env=None):
    env = os.environ if env is None else env
    try:
        base = urlsplit(env.get("PUBLIC_BASE_URL", ""))
    except ValueError:
        return False
    return (env.get("OWNER_RECOVERY_ENABLED") == "1"
            and base.scheme == "https" and bool(base.hostname)
            and not base.username and not base.password
            and not base.fragment and not base.query
            and bool(env.get("SES_FROM") and env.get("AWS_REGION")))

def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def initialize(db):
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS owner_recovery_tokens(
            token_hash TEXT PRIMARY KEY,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS owner_recovery_limits(
            bucket TEXT PRIMARY KEY,
            window TEXT NOT NULL,
            attempts INTEGER NOT NULL);
        """)

def _throttle(c, bucket, limit, now):
    window=now.strftime("%Y-%m-%dT%H")
    row=c.execute("SELECT window,attempts FROM owner_recovery_limits WHERE bucket=?",
                  (bucket,)).fetchone()
    if row and row["window"]==window and row["attempts"]>=limit:
        return False
    c.execute("""INSERT INTO owner_recovery_limits(bucket,window,attempts)
        VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET
        window=excluded.window,
        attempts=CASE WHEN owner_recovery_limits.window=excluded.window
        THEN owner_recovery_limits.attempts+1 ELSE 1 END""",(bucket,window))
    return True

def issue(db, email, now=None):
    """Issue only for matching active owner; return None otherwise.

    Must only be called after enabled() check by public route. Unknown emails
    consume the same shared rate-limit budget without disclosing identity.
    """
    now=now or datetime.now(timezone.utc)
    normalized=email.strip().lower()[:255] if isinstance(email,str) else ""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not _throttle(c,"global",20,now):
            return None
        if not _throttle(c,"email:"+hashlib.sha256(normalized.encode()).hexdigest(),3,now):
            return None
        row=c.execute("SELECT email FROM workspace_owner WHERE id=1 AND active=1").fetchone()
        if not row or not secrets.compare_digest(normalized,row["email"].lower()):
            return None
        token=secrets.token_urlsafe(32)
        expiry=(now+timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
        c.execute("DELETE FROM owner_recovery_tokens")
        c.execute("INSERT INTO owner_recovery_tokens(token_hash,expires_at) VALUES(?,?)",
                  (token_hash(token),expiry))
        return token

def reset(db,token,new_password):
    if not TOKEN.fullmatch(token):
        raise LookupError("Invalid reset token")
    if not 12<=len(new_password)<=1024:
        raise ValueError("Password must be 12–1024 characters")
    password_hash=generate_password_hash(new_password)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        found=c.execute("""SELECT token_hash FROM owner_recovery_tokens
            WHERE token_hash=? AND consumed_at=''
            AND expires_at>CURRENT_TIMESTAMP""",(token_hash(token),)).fetchone()
        owner=c.execute("SELECT active FROM workspace_owner WHERE id=1").fetchone()
        if not found or not owner or owner["active"]!=1:
            raise LookupError("Reset token has expired or already been used")
        c.execute("""UPDATE workspace_owner SET password_hash=?,
            credential_version=credential_version+1 WHERE id=1""",(password_hash,))
        c.execute("UPDATE owner_recovery_tokens SET consumed_at=CURRENT_TIMESTAMP")
        c.execute("DELETE FROM owner_recovery_tokens WHERE token_hash<>?",(token_hash(token),))
    return True

def _deliver(email,token):
    from botocore.config import Config
    import boto3
    base=os.environ["PUBLIC_BASE_URL"].rstrip("/")
    msg=EmailMessage()
    msg["From"]=os.environ["SES_FROM"]
    msg["To"]=email
    msg["Subject"]="Reset your MailNado workspace password"
    msg.set_content("You requested a MailNado password reset. This link expires in 30 minutes:\n"+
                    base+"/reset-owner-password/"+token+
                    "\n\nIf you didn't request this, ignore the email. No password has been changed.")
    client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],
        config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
    client.send_email(FromEmailAddress=os.environ["SES_FROM"],
        Destination={"ToAddresses":[email]},Content={"Raw":{"Data":msg.as_bytes()}})

def register_owner_recovery(app,db):
    initialize(db)
    @app.route("/forgot-owner-password",methods=["GET","POST"])
    def forgot_owner_password():
        if not enabled():abort(404)
        sent=False
        if request.method=="POST":
            address=request.form.get("email","")
            token=issue(db,address)
            if token is not None:
                try:_deliver(address.strip().lower(),token)
                except Exception:
                    app.logger.warning("Owner recovery email delivery not verified")
            sent=True
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
           <meta name="referrer" content="no-referrer"><title>Recover owner password</title>
           <h1>Owner password recovery</h1>
           {% if sent %}<p>If an active owner account matches, reset instructions may arrive by email.</p>
           {% else %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
           <label>Owner email <input type="email" name="email" required maxlength="254"></label>
           <button>Request password reset</button></form>{% endif %}</html>""",sent=sent)

    @app.route("/reset-owner-password/<token>",methods=["GET","POST"])
    def reset_owner_password(token):
        if not enabled() or not TOKEN.fullmatch(token):abort(404)
        with db() as c:
            valid=c.execute("""SELECT 1 FROM owner_recovery_tokens WHERE token_hash=?
                AND consumed_at='' AND expires_at>CURRENT_TIMESTAMP""",
                (token_hash(token),)).fetchone()
        if not valid:abort(404)
        if request.method=="POST":
            password=request.form.get("password","")
            if password!=request.form.get("confirm",""):abort(400)
            try:reset(db,token,password)
            except ValueError:abort(400)
            except LookupError:abort(404)
            session.clear()
            return redirect("/login",code=303)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
            <meta name="referrer" content="no-referrer"><title>Reset owner password</title>
            <h1>Choose a new password</h1>
            <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Password <input type="password" name="password" required minlength="12"
                autocomplete="new-password"></label>
            <label>Confirm password <input type="password" name="confirm" required minlength="12"
                autocomplete="new-password"></label>
            <button>Reset password</button></form></html>""")
