import csv
import hashlib
import io
import os
import re
import secrets
import sqlite3
import time
from datetime import timedelta

from flask import Flask, abort, redirect, render_template_string, request, session
from werkzeug.security import check_password_hash

from deployment_security import configure as configure_security

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
app.permanent_session_lifetime = timedelta(hours=8)
configure_security(app, os.environ)
DB = os.getenv("DB_PATH", "mailnado.db")


class _ManagedConnection(sqlite3.Connection):
    """Ensure context-managed SQLite connections always close on exit."""

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()


def db():
    connection = sqlite3.connect(DB, timeout=15.0, factory=_ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection

with db() as connection:
    connection.executescript("""
    CREATE TABLE IF NOT EXISTS revoked_logins (
        fingerprint TEXT PRIMARY KEY, expires INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS revoked_logins_expiry ON revoked_logins(expires);
    CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS campaigns (
        id INTEGER PRIMARY KEY, subject TEXT NOT NULL, body TEXT NOT NULL,
        scheduled TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft'
    );
    """)

with db() as connection:
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(contacts)")}
    if "consent" not in columns:
        connection.execute("ALTER TABLE contacts ADD COLUMN consent TEXT NOT NULL DEFAULT 'unknown'")
    if "consent_note" not in columns:
        connection.execute("ALTER TABLE contacts ADD COLUMN consent_note TEXT NOT NULL DEFAULT ''")
    connection.executescript("""
    CREATE TABLE IF NOT EXISTS templates (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS suppressions (
        email TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)
    connection.execute("UPDATE contacts SET consent='unsubscribed' WHERE email IN (SELECT email FROM suppressions)")

@app.get("/healthz")
def healthz():
    try:
        with db() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok"}
    except sqlite3.Error:
        return {"status": "error"}, 503

@app.before_request
def guard():
    # Evaluate Flask/Werkzeug trusted-host validation on EVERY request, even
    # public and health endpoints. Untrusted Host must never bypass auth routing.
    if app.config.get("TRUSTED_HOSTS"):
        _ = request.host
    if session.get("auth"):
        fingerprint = hashlib.sha256(session.get("csrf", "").encode()).hexdigest()
        with db() as connection:
            revoked = connection.execute(
                "SELECT 1 FROM revoked_logins WHERE fingerprint=?", (fingerprint,)
            ).fetchone()
        expiry = session.get("absolute_expiry")
        if (
            revoked
            or not isinstance(expiry, (int, float))
            or isinstance(expiry, bool)
            or expiry <= time.time()
        ):
            session.clear()
    session.setdefault("csrf", secrets.token_hex(32))
    if request.endpoint in ("stripe_webhook", "static") or request.path == "/healthz" or request.path.startswith("/api/v1/"):
        return None
    if request.path.startswith("/unsubscribe-one-click/"):
        return None  # RFC 8058 bearer token; unmatched methods receive HTTP 405
    if request.endpoint not in ("login", "unsubscribe", "unsubscribe_one_click", "signup", "verify_workspace_request", "workspace_request_verified", "activate_owner", "forgot_owner_password", "reset_owner_password", "landing_page", "confirm_subscription", "subscription_confirmed"):
        if not session.get("auth"):
            return redirect("/login")
        from team_access import authorize
        from owner_accounts import authorize as authorize_owner,owner_active
        if session.get("owner_id") is not None:
            if not authorize_owner(db,session):abort(403)
        elif session.get("viewer_id") is None and (owner_active(db) or os.getenv("MAILNADO_DEPLOYMENT_MODE")=="production"):
            # Bootstrap sessions never authorize production; activation revokes them elsewhere.
            abort(403)
        if not authorize(db,session,request.endpoint,request.method):
            abort(403)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not secrets.compare_digest(
        request.form.get("csrf", "").encode(), session.get("csrf", "").encode()
    ):
        abort(403)

@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'none'; object-src 'none'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "base-uri 'self'; frame-ancestors 'none'",
    )
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()",
    )
    if os.getenv("MAILNADO_DEPLOYMENT_MODE")=="production":
        response.headers["Strict-Transport-Security"]="max-age=31536000; includeSubDomains"
    return response


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Unhandled application error on %s", request.path)
    if request.path.startswith("/api/v1/"):
        return {"error": "Internal Server Error", "message": "An unexpected error occurred."}, 500
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Server Error · MailNado</title>"
        "<h1>Internal Server Error</h1>"
        "<p>An unexpected error occurred. Please try again later.</p></html>",
        500,
    )

with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS login_limits (bucket TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires INTEGER NOT NULL)")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        now=int(time.time())
        # A per-identity budget stops one mistyped/viewer account from locking
        # out every other owner and viewer. A much larger shared ceiling bounds
        # credential stuffing across many invented identities.
        from hashlib import sha256
        email=request.form.get("email","").strip().lower()
        identity=("email:"+sha256(email.encode("utf-8")).hexdigest()) if email else "bootstrap"
        shared="login-global"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM login_limits WHERE expires<=?",(now,))
            personal=c.execute("SELECT failures FROM login_limits WHERE bucket=?",(identity,)).fetchone()
            total=c.execute("SELECT failures FROM login_limits WHERE bucket=?",(shared,)).fetchone()
            if (personal and personal["failures"]>=10) or (total and total["failures"]>=200):
                abort(429,"Too many sign-in attempts. Try again in 15 minutes.")
            from admin_mfa import verify
            from team_access import authenticate as authenticate_viewer
            from owner_accounts import authenticate as authenticate_owner,owner_active
            password=request.form.get("password","")
            owner=(authenticate_owner(db,email,password) if email else None)
            viewer_id=(authenticate_viewer(db,email,password) if email and not owner else None)
            valid=(bool(owner or viewer_id) if email else
                   os.getenv("MAILNADO_DEPLOYMENT_MODE")!="production" and
                   not owner_active(db) and check_password_hash(os.environ["ADMIN_PASSWORD_HASH"],password))
            valid=valid and verify(request.form.get("totp", ""))
            if valid:
                c.execute("DELETE FROM login_limits WHERE bucket=?",(identity,))
                # A successful login does not reset the shared abuse budget.
            else:
                for bucket in (identity,shared):
                    c.execute("""INSERT INTO login_limits(bucket,failures,expires)
                        VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET
                        failures=login_limits.failures+1""",(bucket,now+900))
        if valid:
            session.clear()
            session.update(auth=True, csrf=secrets.token_hex(32))
            if owner:
                session["owner_id"],session["owner_version"]=owner
            elif viewer_id is not None:
                from team_access import credential_version
                session["viewer_id"]=viewer_id
                session["viewer_version"]=credential_version(db,viewer_id)
            session["absolute_expiry"] = int(time.time() + app.permanent_session_lifetime.total_seconds())
            session.permanent = True
            return redirect("/")
    return render_template_string(LOGIN,mfa_required=bool(os.getenv("ADMIN_TOTP_SECRET","").strip()))

@app.post("/logout")
def logout():
    fingerprint = hashlib.sha256(session.get("csrf", "").encode()).hexdigest()
    now = int(time.time())
    with db() as connection:
        connection.execute("DELETE FROM revoked_logins WHERE expires <= ?", (now,))
        connection.execute("INSERT OR REPLACE INTO revoked_logins VALUES (?, ?)",
                           (fingerprint, now + int(app.permanent_session_lifetime.total_seconds()) + 1))
    session.clear()
    return redirect("/login")

@app.route("/")
def home():
    with db() as connection:
        contacts = connection.execute("SELECT contacts.*, CASE WHEN email IN (SELECT email FROM suppressions) THEN 'unsubscribed' ELSE consent END AS effective_consent FROM contacts ORDER BY id DESC LIMIT 500").fetchall()
        campaigns = connection.execute("SELECT * FROM campaigns ORDER BY id DESC LIMIT 100").fetchall()
        total = connection.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
        total_campaigns = connection.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
        templates = connection.execute("SELECT * FROM templates ORDER BY id DESC").fetchall()
        eligible = connection.execute("SELECT COUNT(*) FROM contacts WHERE consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)").fetchone()[0]
    return render_template_string(PAGE, contacts=contacts, campaigns=campaigns,
                                  contact_count=total, campaign_count=total_campaigns, templates=templates, eligible=eligible,
                                  prefs=read_preferences(db))

@app.post("/contacts")
def add_contact():
    email = request.form.get("email", "").strip().lower()
    name = request.form.get("name", "").strip()[:200]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
        abort(400, "Valid email required")
    with db() as connection:
        connection.execute("INSERT OR IGNORE INTO contacts(email, name) VALUES(?,?)", (email, name))
    return redirect("/")

@app.post("/contacts/import")
def import_contacts():
    upload = request.files.get("csv")
    if upload is None:
        abort(400, "CSV required")
    try:
        contents = upload.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(contents))
        if not reader.fieldnames or "email" not in reader.fieldnames:
            abort(400, "CSV requires an email header")
        with db() as connection:
            for number, row in enumerate(reader):
                if number >= 10000:
                    abort(400, "Maximum 10,000 rows per import")
                email = (row.get("email") or "").strip().lower()
                name = (row.get("name") or "").strip()[:200]
                if len(email) <= 254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    connection.execute("INSERT OR IGNORE INTO contacts(email, name) VALUES(?,?)", (email, name))
    except UnicodeDecodeError:
        abort(400, "CSV must be UTF-8")
    return redirect("/")

@app.post("/contacts/<int:contact_id>/delete")
def delete_contact(contact_id):
    with db() as connection:
        connection.execute("DELETE FROM audience_members WHERE contact_id=?", (contact_id,))
        from contact_profiles import clear_profile
        clear_profile(connection,contact_id)
        connection.execute("DELETE FROM contacts WHERE id=?", (contact_id,))
    return redirect("/")

@app.post("/campaigns")
def add_campaign():
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    if not subject or not body or len(subject) > 200 or len(body) > 50000 or any(c in subject for c in "\r\n\x00"):
        abort(400, "Subject and body required; size limits apply")
    scheduled = request.form.get("scheduled", "")[:30]
    prefs = read_preferences(db)
    if prefs["subject_prefix"] and not subject.startswith(prefs["subject_prefix"]):
        subject = prefs["subject_prefix"] + subject
    if len(subject) > 200:
        abort(400, "Subject exceeds 200 characters after prefix")
    if prefs["draft_signature"]:
        body = body + "\n\n" + prefs["draft_signature"]
    if len(body) > 50000:
        abort(400, "Message exceeds size limit after signature")
    with db() as connection:
        connection.execute(
            "INSERT INTO campaigns(subject, body, scheduled) VALUES(?,?,?)",
            (subject, body, scheduled)
        )
    return redirect("/")

@app.post("/contacts/<int:contact_id>/consent")
def consent(contact_id):
    status = request.form.get("status")
    note = request.form.get("note", "").strip()[:500]
    if status not in ("unknown", "opted_in", "unsubscribed") or (status == "opted_in" and not note):
        abort(400, "Document consent source before opting in")
    with db() as connection:
        contact = connection.execute("SELECT email FROM contacts WHERE id=?", (contact_id,)).fetchone()
        if not contact:
            abort(404)
        if status == "unsubscribed":
            connection.execute("INSERT OR IGNORE INTO suppressions(email) VALUES(?)", (contact["email"],))
        elif connection.execute("SELECT 1 FROM suppressions WHERE email=?", (contact["email"],)).fetchone():
            abort(409, "Address is suppressed; cannot change consent")
        connection.execute("UPDATE contacts SET consent=?, consent_note=? WHERE id=?", (status, note, contact_id))
    return redirect("/")

def campaign_fields():
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    if not subject or not body or len(subject) > 200 or len(body) > 50000 or any(c in subject for c in "\r\n\x00"):
        abort(400, "Invalid subject or body")
    return subject, body

@app.post("/templates")
def add_template():
    subject, body = campaign_fields()
    name = request.form.get("name", "").strip()[:120]
    if not name:
        abort(400)
    with db() as connection:
        connection.execute("INSERT INTO templates(name,subject,body) VALUES(?,?,?)", (name,subject,body))
    return redirect("/")

@app.post("/templates/<int:template_id>/use")
def use_template(template_id):
    with db() as connection:
        row = connection.execute("SELECT subject,body FROM templates WHERE id=?", (template_id,)).fetchone()
        if not row:
            abort(404)
        connection.execute("INSERT INTO campaigns(subject,body) VALUES(?,?)", (row["subject"],row["body"]))
    return redirect("/")

@app.post("/templates/<int:template_id>/delete")
def delete_template(template_id):
    with db() as connection:
        connection.execute("DELETE FROM templates WHERE id=?", (template_id,))
    return redirect("/")

@app.post("/campaigns/<int:campaign_id>/edit")
def edit_campaign(campaign_id):
    subject, body = campaign_fields()
    with db() as connection:
        connection.execute("UPDATE campaigns SET subject=?,body=?,scheduled=? WHERE id=? AND status='draft'", (subject,body,request.form.get("scheduled","")[:30],campaign_id))
    return redirect("/")

@app.post("/campaigns/<int:campaign_id>/delete")
def delete_campaign(campaign_id):
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        deleted = connection.execute(
            "DELETE FROM campaigns WHERE id=? AND status='draft'", (campaign_id,)
        ).rowcount
        if deleted:
            connection.execute("DELETE FROM designs WHERE campaign_id=?", (campaign_id,))
            connection.execute("DELETE FROM email_blocks WHERE campaign_id=?", (campaign_id,))
            connection.execute("DELETE FROM email_block_themes WHERE campaign_id=?", (campaign_id,))
            connection.execute("DELETE FROM subject_experiments WHERE campaign_id=?", (campaign_id,))
    return redirect("/")

from audience import register_audience
register_audience(app, db)
from delivery import register_delivery
register_delivery(app, db)
from ses_test import register_ses
register_ses(app, db)
from designer import register_designer
register_designer(app, db)
from live import register_live
register_live(app, db)
from live_queue import register_live_queue
register_live_queue(app, db)
from experiments import register_experiments
register_experiments(app, db)
from personalization import register_personalization
register_personalization(app, db)
from preflight import register_preflight
register_preflight(app, db)
from signup import register_signup
register_signup(app, db)
from landing_pages import register_landing_pages
register_landing_pages(app, db)
from provider_events import register_events
register_events(app, db)
from analytics import register_analytics
register_analytics(app, db)
from engagement import register_engagement
register_engagement(app, db)
from conversions import register_conversions
register_conversions(app, db)
from portability import register_portability
register_portability(app, db)
from contact_profiles import register_profiles
register_profiles(app, db)
from segments import register_segments
register_segments(app, db)
from billing import register_billing
register_billing(app, db)
from billing_reconcile import register_billing_reconciliation
register_billing_reconciliation(app, db)
from branding import register_branding
register_branding(app)
from automation import register_automation
register_automation(app, db)
from block_editor import register_block_editor
register_block_editor(app, db)
from api_integrations import register_api
register_api(app, db)
from ai_writer import register_ai_writer
register_ai_writer(app, db)
from social_planner import register_social
register_social(app, db)
from settings import read_preferences, register_settings
register_settings(app, db)
from audit_log import register_audit
register_audit(app, db)
from team_access import register_team
register_team(app, db)
from owner_accounts import register_owner
register_owner(app, db)
from owner_recovery import register_owner_recovery
register_owner_recovery(app, db)

STYLE = """
<style>
:root{color-scheme:dark;--page:#080f1d;--panel:#121e30;--panel2:#162337;--line:#263a52;--muted:#91a6bf;--bright:#eef5ff;--accent:#47ead0;--blue:#568afa}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:radial-gradient(ellipse 65% 33% at 70% 0%,rgba(25,81,119,.22),transparent 70%),var(--page);color:var(--bright);font:15px/1.55 system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
a{color:#8fc1ff}a:hover{color:#b8d9ff}button,input,textarea,select{font:inherit}button{cursor:pointer}
header{background:rgba(14,24,41,.92);border-bottom:1px solid #26354a;padding:17px max(5%,calc((100% - 1250px)/2))}
header h1{margin:0;font-size:28px;letter-spacing:-.05em}header h1 span{color:var(--accent)}header p{margin:2px 0;color:#96aac2;font-size:13px}
main{max-width:1250px;margin:auto;padding:28px 24px 90px}
.quicknav{display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin:0 0 24px;border:1px solid #273951;background:rgba(18,29,48,.83);padding:7px;border-radius:15px}
.quicknav a{color:#afc3da;padding:9px 14px;text-decoration:none;font-size:13px;font-weight:650;border-radius:10px;transition:background .15s,color .15s}
.quicknav a:hover,.quicknav a.active{color:#f3ffff;background:#244058}.quicknav a.active{box-shadow:inset 0 0 0 1px #32677b}
.hero{display:flex;justify-content:space-between;align-items:center;gap:25px;margin:6px 0 27px;padding:20px 4px}
.eyebrow{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#70d7cc;font-weight:800}
.hero h2{font-size:clamp(27px,3vw,42px);letter-spacing:-.047em;line-height:1.15;font-weight:760;margin:8px 0}
.hero p{color:var(--muted);margin:0;max-width:620px;font-size:14px}
.hero-actions{display:flex;flex-wrap:wrap;gap:10px}
.action{display:inline-flex;align-items:center;justify-content:center;border:1px solid #36506a;border-radius:11px;padding:11px 16px;text-decoration:none;font-weight:700;color:#e8f3ff;white-space:nowrap;background:#182c42;gap:8px}
.action.primary{color:#061f2d;background:linear-gradient(112deg,#68f1d1,#4cb8e8);border-color:transparent;box-shadow:0 8px 30px rgba(42,211,193,.17)}
.action:hover{filter:brightness(1.1);color:#fff}.action.primary:hover{color:#041d29}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:0 0 20px}
.metric{position:relative;min-height:152px;background:linear-gradient(155deg,#19293f 0%,#111e30 88%);border:1px solid var(--line);padding:20px;border-radius:17px;overflow:hidden}
.metric:before{content:"";position:absolute;width:110px;height:110px;right:-48px;top:-57px;border-radius:50%;background:radial-gradient(circle,rgba(57,237,202,.11),transparent 70%)}
.metric-label{color:#a2b6ca;font-size:13px;font-weight:650}.metric-value{font-size:clamp(29px,3vw,39px);line-height:1.2;font-weight:790;letter-spacing:-.06em;margin:13px 0 9px;font-variant-numeric:tabular-nums}
.metric-detail{font-size:12px;color:#8ca2bc}.accent{color:#62edce}.blue{color:#8bb9ff}
.layout{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(310px,1fr);gap:18px;align-items:start}
.panel,section{background:linear-gradient(155deg,#152236 0%,#111b2d 100%);border:1px solid var(--line);border-radius:18px;padding:24px;margin:0 0 18px;box-shadow:0 10px 35px rgba(0,0,0,.12)}
.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}
h2{font-size:19px;letter-spacing:-.027em;margin:0 0 12px}h3{font-size:15px;margin:0}p.muted,small{color:var(--muted)}
.stat{font-size:36px;font-weight:800;color:var(--accent)}
form{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}form.stack{display:block}
label{font-size:13px;color:#b9cbe0;font-weight:600}
input,textarea,select{background:#0c1729;border:1px solid #344961;color:#ecf6ff;border-radius:10px;padding:11px 13px;max-width:100%;outline:none}
input:focus,textarea:focus,select:focus{border-color:#4ed6ce;box-shadow:0 0 0 3px rgba(71,234,208,.12)}
input::placeholder,textarea::placeholder{color:#758ca9}
textarea{width:100%;min-height:150px;resize:vertical}form.stack input,form.stack textarea,form.stack select{display:block;width:100%;margin:8px 0 15px}
button{border:0;background:linear-gradient(115deg,#4b85fc,#5772dc);color:#fff;padding:10px 16px;border-radius:10px;font-weight:700;transition:filter .15s}
button:hover{filter:brightness(1.16)}button.danger{background:#392b3a;color:#ffbcbc}
input[type=file]{width:100%;font-size:12px}
.card-sub{color:#93a9c2;font-size:13px;margin:-8px 0 20px}
.notice{display:flex;gap:12px;align-items:flex-start;padding:14px 17px;background:#102c36;border:1px solid #215365;border-radius:12px;margin:0 0 20px;color:#b9d8df;font-size:13px}
.notice strong{color:#89f0d8}.notice-mark{color:#55e5ce;font-size:17px}
.tool-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:14px 0}
.tool-link{display:block;color:#d4e6fb;text-decoration:none;background:#101d30;border:1px solid #2a415a;padding:13px 14px;border-radius:12px;font-weight:650;font-size:13px}
.tool-link:hover{border-color:#57b8bf;background:#183047}
.tool-link span{display:block;font-size:11px;color:#8ca4bb;font-weight:400;margin-top:3px}
table{border-collapse:collapse;width:100%}td,th{padding:14px 10px;text-align:left;border-bottom:1px solid #273b51;word-break:break-word}th{font-size:12px;color:#89a2bc;font-weight:700}
table form{margin:6px 0}table input,table select{max-width:230px}
.pill{display:inline-flex;background:#193d35;color:#79eac4;padding:5px 11px;border:1px solid #2e6254;border-radius:50px;font-size:11px;font-weight:700}
.campaign{border-top:1px solid #30435a;padding:18px 0;white-space:pre-wrap}
hr{border:0;border-top:1px solid var(--line);margin:22px 0}
details summary{cursor:pointer;color:#9cc4ff}
@media(max-width:1020px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.layout{grid-template-columns:1fr}.hero{flex-wrap:wrap}}
@media(max-width:620px){main{padding:18px 14px 70px}.metrics{gap:9px}.metric{padding:15px;min-height:130px}.metric-value{font-size:29px}.panel,section{padding:18px}.tool-grid{grid-template-columns:1fr}.quicknav{gap:2px}.quicknav a{padding:8px 10px}.hero{padding:12px 0 4px}.hero-actions{width:100%}.hero-actions .action{flex:1}}
</style>
"""

LOGIN = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Login · MailNado</title>""" + STYLE + """</head><body><header><h1>Mail<span>Nado</span></h1><p>Email marketing, without the storm.</p></header><main style="max-width:490px"><section><h2>Administrator sign in</h2><form class="stack" method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><label for="email">Account email (leave blank only before owner activation)</label>
<input id="email" name="email" type="email" maxlength="254" autocomplete="username">
<label for="password">Password</label><input id="password" type="password" name="password" autocomplete="current-password" required>
{% if mfa_required %}<label for="totp">Authenticator code</label>
<input id="totp" name="totp" inputmode="numeric" pattern="[0-9]{6}" maxlength="6"
autocomplete="one-time-code" required>{% endif %}
<button type="submit">Sign in</button></form><p class="muted">Private workspace. Live delivery requires explicit operator configuration.</p></section></main></body></html>"""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Dashboard · MailNado</title>""" + STYLE + """</head><body>
<header><h1>Mail<span>Nado</span></h1><p>{{prefs.workspace_name}} · Your email marketing command center</p></header>
<main>
<nav class="quicknav" aria-label="Main navigation"><a class="active" aria-current="page" href="/">Overview</a><a href="/audiences">Audience</a><a href="/segments">Segments</a><a href="/experiments">A/B tests</a><a href="/automations">Automations</a><a href="/landing-pages">Landing pages</a><a href="/delivery">Campaign delivery</a><a href="/analytics">Analytics</a><a href="/engagement">Engagement</a><a href="/conversions">Conversions</a><a href="/billing">Billing</a><a href="/settings">Settings</a><a href="/integrations">Integrations</a><a href="/ai-writer">AI writer</a><a href="/social">Social</a><a href="/audit">Audit</a><a href="/team">Team</a></nav>
<div class="hero"><div><div class="eyebrow">Workspace overview</div><h2>Your next big campaign starts here.</h2><p>Manage your audience, craft campaigns, and keep every message accountable — all in one place.</p></div><div class="hero-actions"><a class="action" href="/settings">⚙ Workspace settings</a><a class="action primary" href="#new-campaign">＋ Create campaign</a></div></div>
<div class="metrics" aria-label="Workspace statistics">
<div class="metric"><div class="metric-label">Total contacts</div><div class="metric-value">{{contact_count}}</div><div class="metric-detail">Saved audience addresses</div></div>
<div class="metric"><div class="metric-label">Eligible subscribers</div><div class="metric-value accent">{{eligible}}</div><div class="metric-detail">Consent recorded and not suppressed</div></div>
<div class="metric"><div class="metric-label">Campaigns</div><div class="metric-value">{{campaign_count}}</div><div class="metric-detail">Saved campaign records</div></div>
<div class="metric"><div class="metric-label">Reusable templates</div><div class="metric-value blue">{{templates|length}}</div><div class="metric-detail">Ready to turn into a draft</div></div>
</div>
<div class="notice"><span class="notice-mark" aria-hidden="true">◇</span><div><strong>Private evaluation mode.</strong> Simulations never send email. Live delivery requires explicit operator configuration and individual confirmation. Planned times use UTC.</div></div>
<div class="layout"><div>
<section id="new-campaign" class="panel"><div class="panel-heading"><div><div class="eyebrow">Composer</div><h2>Create a campaign</h2></div><span class="pill">Draft only</span></div><p class="card-sub">Design your message now, choose an audience and preview it before sending.</p>
<form class="stack" method="post" action="/campaigns"><input type="hidden" name="csrf" value="{{session.csrf}}">
<label for="subject">Email subject</label><input id="subject" name="subject" required maxlength="200" placeholder="Give your campaign a compelling subject">
<label for="scheduled">Planned UTC date (optional)</label><input id="scheduled" type="datetime-local" name="scheduled">
<label for="body">Your message</label><textarea id="body" name="body" maxlength="50000" required placeholder="Start writing a message your subscribers will love..."></textarea><p class="muted">Your saved subject prefix and signature will be applied. <a href="/settings">Edit defaults</a></p>
<button type="submit">Save campaign draft →</button></form></section>
<section class="panel"><div class="panel-heading"><div><div class="eyebrow">Audience manager</div><h2>Add subscribers</h2></div><a href="/audiences">Manage audiences ↗</a></div><p class="card-sub">Only add people who gave permission to receive your emails.</p>
<form method="post" action="/contacts"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="email" name="email" required placeholder="subscriber@example.com" aria-label="Email address"><input name="name" placeholder="Name" aria-label="Subscriber name"><button>Add contact</button></form>
<hr><h3>Import your audience</h3><p class="muted">Upload a UTF-8 CSV with email,name columns. Maximum 2 MB or 10,000 rows.</p>
<form method="post" action="/contacts/import" enctype="multipart/form-data"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="file" name="csv" accept=".csv,text/csv" required aria-label="Contacts CSV"><button>Import CSV</button></form></section></div>
<aside><section class="panel"><div class="eyebrow">Quick access</div><h2>Explore your workspace</h2><p class="card-sub">Everything you need, one click away.</p>
<div class="tool-grid"><a class="tool-link" href="/audiences">◎ Audiences<span>Organize contact groups</span></a><a class="tool-link" href="/segments">◈ Segments<span>Build dynamic lists</span></a><a class="tool-link" href="/experiments">⚖ A/B Tests<span>Compare subject variants</span></a><a class="tool-link" href="/landing-pages">▣ Landing pages<span>Publish opt-in signup forms</span></a><a class="tool-link" href="/automations">◇ Automations<span>Build safe dry-run journeys</span></a><a class="tool-link" href="/analytics">▥ Analytics<span>Review delivery results</span></a><a class="tool-link" href="/engagement">◎ Engagement<span>Review imported opens and clicks</span></a><a class="tool-link" href="/conversions">◉ Conversions<span>Import attributed campaign outcomes</span></a><a class="tool-link" href="/campaign-queue">↗ Campaign queue<span>Schedule opted-in campaigns</span></a><a class="tool-link" href="/billing">▣ Billing<span>Review subscription status</span></a><a class="tool-link" href="/settings">⚙ Settings<span>Customize your workspace</span></a></div></section>
<section class="panel"><div class="eyebrow">Tools & infrastructure</div><h2>Advanced tools</h2><div class="tool-grid"><a class="tool-link" href="/provider-events">Provider events<span>Delivery reconciliation</span></a><a class="tool-link" href="/export">Data export<span>Download a workspace snapshot</span></a><a class="tool-link" href="/delivery/test">SES test<span>Test-only sending</span></a><a class="tool-link" href="/live">Live pilot<span>Operator-controlled sending</span></a><a class="tool-link" href="/workspace-requests">Access requests<span>Review onboarding</span></a><a class="tool-link" href="/integrations">◈ Integrations<span>Manage scoped API tokens</span></a><a class="tool-link" href="/ai-writer">✦ AI writing<span>Draft email copy on request</span></a><a class="tool-link" href="/social">◷ Social planner<span>Plan cross-channel content</span></a><a class="tool-link" href="/audit">▦ Audit log<span>Review recent admin changes</span></a></div></section></aside></div>
<section class="panel"><div class="panel-heading"><div><div class="eyebrow">Directory</div><h2>Contacts <small>(latest 500)</small></h2></div><a href="/audiences">Manage audience ↗</a></div><div style="overflow-x:auto"><table><thead><tr><th>Email</th><th>Name</th><th>Consent</th><th></th></tr></thead><tbody>
{% for c in contacts %}<tr><td><a href="/contacts/{{c.id}}/profile">{{c.email}}</a></td><td>{{c.name}}</td><td>{{c.effective_consent}}<form method="post" action="/contacts/{{c.id}}/consent"><input type="hidden" name="csrf" value="{{session.csrf}}"><select name="status"><option value="unknown">Unknown</option><option value="opted_in">Opted in</option><option value="unsubscribed">Unsubscribe</option></select><input name="note" placeholder="Consent source / evidence"><button>Update</button></form></td><td><form method="post" action="/contacts/{{c.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger" aria-label="Delete {{c.email}}">Delete</button></form><form method="post" action="/contacts/{{c.id}}/unsubscribe-link"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Unsubscribe link</button></form></td></tr>{% else %}<tr><td colspan="4">No contacts yet.</td></tr>{% endfor %}
</tbody></table></div></section>
<section class="panel"><div class="panel-heading"><div><div class="eyebrow">Campaign library</div><h2>Saved campaigns</h2></div><a href="#new-campaign">New draft ＋</a></div>{% for c in campaigns %}<div class="campaign"><h3>{{c.subject}}</h3><a href="/campaigns/{{c.id}}/preview">Preview and audience</a> · <a href="/campaigns/{{c.id}}/design">Email designer</a> · <a href="/campaigns/{{c.id}}/blocks">Block editor</a> · <a href="/campaigns/{{c.id}}/personalize">Personalize preview</a> · <a href="/campaigns/{{c.id}}/preflight">Preflight check</a><span class="pill">{{c.status}}</span> <small>{% if c.scheduled %}Planned: {{c.scheduled}}{% else %}Unscheduled{% endif %}</small><p>{{c.body}}</p><details><summary>Edit draft</summary><form class="stack" method="post" action="/campaigns/{{c.id}}/edit"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="subject" value="{{c.subject}}" required><input type="datetime-local" name="scheduled" value="{{c.scheduled}}"><textarea name="body" required>{{c.body}}</textarea><button>Save changes</button></form></details><form method="post" action="/campaigns/{{c.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Delete draft</button></form></div>{% else %}<p class="muted">No campaigns yet. Create your first draft above.</p>{% endfor %}</section>
<section class="panel"><div class="eyebrow">Reusable content</div><h2>Template library</h2><form class="stack" method="post" action="/templates"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="name" placeholder="Template name" required><input name="subject" placeholder="Subject" required><textarea name="body" placeholder="Reusable message" required></textarea><button>Save template</button></form>{% for t in templates %}<div class="campaign"><h3>{{t.name}}</h3><p>{{t.subject}}</p><form method="post" action="/templates/{{t.id}}/use"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Create draft</button></form><form method="post" action="/templates/{{t.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Delete template</button></form></div>{% endfor %}</section><form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Sign out</button></form>
</main></body></html>"""
