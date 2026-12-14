import os, sqlite3, csv, io, secrets, re
from flask import Flask, request, redirect, render_template_string, session, abort
from werkzeug.security import check_password_hash
from datetime import timedelta
import time

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
app.permanent_session_lifetime = timedelta(hours=8)
DB = os.getenv("DB_PATH", "mailnado.db")

def db():
    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row
    return connection

with db() as connection:
    connection.executescript("""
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
    session.setdefault("csrf", secrets.token_hex(32))
    if request.endpoint in ("stripe_webhook", "static") or request.path == "/healthz":
        return None
    if request.endpoint not in ("login", "unsubscribe", "signup") and not session.get("auth"):
        return redirect("/login")
    if request.method == "POST" and not secrets.compare_digest(
        request.form.get("csrf", ""), session.get("csrf", "")
    ):
        abort(403)

@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response

with db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS login_limits (bucket TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires INTEGER NOT NULL)")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        now=int(time.time())
        bucket="workspace"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM login_limits WHERE expires<=?",(now,))
            row=c.execute("SELECT failures FROM login_limits WHERE bucket=?",(bucket,)).fetchone()
            if row and row["failures"]>=10:
                abort(429,"Too many sign-in attempts. Try again in 15 minutes.")
            valid=check_password_hash(os.environ["ADMIN_PASSWORD_HASH"], request.form.get("password", ""))
            if valid:
                c.execute("DELETE FROM login_limits WHERE bucket=?",(bucket,))
            else:
                c.execute("INSERT INTO login_limits VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET failures=failures+1",(bucket,now+900))
        if valid:
            session.clear()
            session.update(auth=True, csrf=secrets.token_hex(32))
            session.permanent = True
            return redirect("/")
    return render_template_string(LOGIN)

@app.post("/logout")
def logout():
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
        connection.execute("DELETE FROM contacts WHERE id=?", (contact_id,))
    return redirect("/")

@app.post("/campaigns")
def add_campaign():
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    if not subject or not body or len(subject) > 200 or len(body) > 50000:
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
    if not subject or not body or len(subject) > 200 or len(body) > 50000:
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
        connection.execute("DELETE FROM designs WHERE campaign_id=?", (campaign_id,))
        connection.execute("DELETE FROM campaigns WHERE id=? AND status='draft'", (campaign_id,))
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
from signup import register_signup
register_signup(app, db)
from provider_events import register_events
register_events(app, db)
from analytics import register_analytics
register_analytics(app, db)
from portability import register_portability
register_portability(app, db)
from segments import register_segments
register_segments(app, db)
from billing import register_billing
register_billing(app, db)
from branding import register_branding
register_branding(app)
from settings import read_preferences, register_settings
register_settings(app, db)

STYLE = """
<style>
:root {color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#e6ecff;font:15px/1.6 system-ui,-apple-system,sans-serif}
a{color:#89b5ff}header{background:#111b31;border-bottom:1px solid #25334a;padding:22px max(5%,calc((100% - 1150px)/2))}
header h1{margin:0;font-size:28px;letter-spacing:-1px}header h1 span{color:#49ddc3}header p{margin:0;color:#98abc5}
.quicknav{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 18px}.quicknav a{padding:9px 14px;background:#172842;border:1px solid #30445e;border-radius:9px;color:#c9e5fb;text-decoration:none;font-weight:650}.quicknav a:hover{border-color:#38dac8}
main{max-width:1150px;margin:auto;padding:28px 22px 80px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
section{background:#151e32;border:1px solid #29354d;border-radius:16px;padding:23px;margin:0 0 18px}
h2{font-size:19px;margin:0 0 12px}h3{font-size:16px;margin:0}p.muted,small{color:#99a8c1}
.stat{font-size:36px;font-weight:750;color:#55dec6}input,textarea,button{font:inherit;border-radius:9px;padding:11px 12px}
input,textarea{background:#0e1526;color:#fff;border:1px solid #3c4b66;max-width:100%}
textarea{width:100%;min-height:155px;resize:vertical}button{border:0;background:#4a7efd;color:#fff;cursor:pointer;font-weight:650}
button:hover{background:#6896ff}button.danger{background:#382c3a;color:#ffb3b3}
form{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0}
form.stack{display:block}form.stack input,form.stack textarea{display:block;width:100%;margin:8px 0}
table{border-collapse:collapse;width:100%}td,th{padding:10px 8px;text-align:left;border-bottom:1px solid #2b3851;word-break:break-word}
table form{margin:0}.pill{background:#19382e;color:#7de8be;padding:5px 10px;border-radius:50px;font-size:12px}
.notice{border-left:3px solid #55dec6;padding:12px 16px;background:#10283a;border-radius:4px;margin-bottom:20px}
.campaign{border-top:1px solid #324158;padding:12px 0;white-space:pre-wrap}
@media(max-width:760px){.grid{grid-template-columns:1fr}header{padding:20px}}
</style>
"""

LOGIN = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Login · MailNado</title>""" + STYLE + """</head><body><header><h1>Mail<span>Nado</span></h1><p>Email marketing, without the storm.</p></header><main style="max-width:490px"><section><h2>Administrator sign in</h2><form class="stack" method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><label for="password">Password</label><input id="password" type="password" name="password" autocomplete="current-password" required><button type="submit">Sign in</button></form><p class="muted">Private workspace. Live delivery requires explicit operator configuration.</p></section></main></body></html>"""

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Dashboard · MailNado</title>""" + STYLE + """</head><body>
<header><h1>Mail<span>Nado</span></h1><p>{{prefs.workspace_name}} · Campaigns, contacts and smarter communication.</p></header>
<main><nav class="quicknav"><a href="/">Dashboard</a><a href="/settings">Settings</a><a href="/billing">Billing</a><a href="/audiences">Audiences</a><a href="/analytics">Analytics</a><a href="/delivery">Delivery</a></nav><div class="notice"><strong>Delivery controls:</strong> Simulations never send email. The optional live pilot sends real email only after explicit confirmation. Dates are UTC. Keep this administrator interface private.</div>
<div class="grid"><section><h2>Contacts</h2><div class="stat">{{contact_count}}</div><p class="muted">Saved email addresses · {{eligible}} eligible by recorded consent</p></section><section><h2>Campaigns</h2><div class="stat">{{campaign_count}}</div><p class="muted">Saved campaign drafts · <a href="/audiences">Manage audiences</a> · <a href="/delivery">Delivery simulations</a> · <a href="/delivery/test">SES test</a> · <a href="/live">Live pilot</a></p><p><a href="/segments">Segments</a> · <a href="/analytics">Analytics</a> · <a href="/provider-events">Provider events</a> · <a href="/export">Workspace export</a> · <a href="/workspace-requests">Workspace requests</a></p></section></div>
<div class="grid"><section><h2>Add a contact</h2><p class="muted">Add only addresses you have permission to contact.</p>
<form method="post" action="/contacts"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="email" name="email" required placeholder="Email address"><input name="name" placeholder="Name"><button>Add</button></form>
<h2>Import contacts</h2><p class="muted">CSV columns: email,name · UTF-8 · max 2 MB or 10,000 rows.</p>
<form method="post" action="/contacts/import" enctype="multipart/form-data"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="file" name="csv" accept=".csv,text/csv" required><button>Import CSV</button></form>
</section><section><h2>New campaign</h2><form class="stack" method="post" action="/campaigns">
<input type="hidden" name="csrf" value="{{session.csrf}}"><label for="subject">Subject</label><input id="subject" name="subject" required maxlength="200" placeholder="Your subject line">
<label for="scheduled">Planned UTC time (optional)</label><input id="scheduled" type="datetime-local" name="scheduled">
<label for="body">Message</label><textarea id="body" name="body" maxlength="50000" required placeholder="Write your newsletter..."></textarea><p class="muted">New drafts use your saved subject prefix and signature. <a href="/settings">Edit defaults</a></p>
<button>Save draft</button></form></section></div>
<section><h2>Contacts <small>(latest 500)</small></h2><div style="overflow-x:auto"><table><thead><tr><th>Email</th><th>Name</th><th>Consent</th><th></th></tr></thead><tbody>
{% for c in contacts %}<tr><td>{{c.email}}</td><td>{{c.name}}</td><td>{{c.effective_consent}}<form method="post" action="/contacts/{{c.id}}/consent"><input type="hidden" name="csrf" value="{{session.csrf}}"><select name="status"><option value="unknown">Unknown</option><option value="opted_in">Opted in</option><option value="unsubscribed">Unsubscribe</option></select><input name="note" placeholder="Consent source / evidence"><button>Update</button></form></td><td><form method="post" action="/contacts/{{c.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger" aria-label="Delete {{c.email}}">Delete</button></form><form method="post" action="/contacts/{{c.id}}/unsubscribe-link"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Unsubscribe link</button></form></td></tr>{% else %}<tr><td colspan="4">No contacts yet.</td></tr>{% endfor %}
</tbody></table></div></section>
<section><h2>Saved campaigns</h2>{% for c in campaigns %}<div class="campaign"><h3>{{c.subject}}</h3><a href="/campaigns/{{c.id}}/preview">Preview and audience</a> · <a href="/campaigns/{{c.id}}/design">Email designer</a><span class="pill">{{c.status}}</span> <small>{% if c.scheduled %}Planned: {{c.scheduled}}{% else %}Unscheduled{% endif %}</small><p>{{c.body}}</p><details><summary>Edit draft</summary><form class="stack" method="post" action="/campaigns/{{c.id}}/edit"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="subject" value="{{c.subject}}" required><input type="datetime-local" name="scheduled" value="{{c.scheduled}}"><textarea name="body" required>{{c.body}}</textarea><button>Save changes</button></form></details><form method="post" action="/campaigns/{{c.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Delete draft</button></form></div>{% else %}<p class="muted">No campaigns yet. Create your first draft above.</p>{% endfor %}</section>
<section><h2>Template library</h2><form class="stack" method="post" action="/templates"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="name" placeholder="Template name" required><input name="subject" placeholder="Subject" required><textarea name="body" placeholder="Reusable message" required></textarea><button>Save template</button></form>{% for t in templates %}<div class="campaign"><h3>{{t.name}}</h3><p>{{t.subject}}</p><form method="post" action="/templates/{{t.id}}/use"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Create draft</button></form><form method="post" action="/templates/{{t.id}}/delete"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Delete template</button></form></div>{% endfor %}</section><form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}"><button class="danger">Sign out</button></form>
</main></body></html>"""
