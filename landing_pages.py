"""Operator-managed public landing pages and double-opt-in signup forms.

Public pages and email verification are OFF by default. No contact becomes opted-in
until the owner of the address confirms an expiring email link.
"""
import hashlib
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone, timedelta
from deployment_security import valid_public_base_url
from flask import abort, redirect, render_template_string, request

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
DEFAULTS = ("Start your journey", "Get useful updates by email.", "Subscribe")
STYLE = """<style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;background:radial-gradient(ellipse at 60% 0,#183e51 0,transparent 60%),#091323;color:#f1f8ff;font:16px/1.7 system-ui}
main{width:min(92%,750px);margin:8vh auto 5vh;text-align:center}
h1{font-size:clamp(2rem,7vw,4rem);letter-spacing:-.05em;line-height:1.1;margin:20px 0}
p{color:#b9c9d8}form{background:#13243a;border:1px solid #2b4961;border-radius:22px;padding:28px;max-width:470px;margin:30px auto;text-align:left}
label{display:block;margin:12px 0 5px;font-weight:600}
input{width:100%;padding:13px;border-radius:10px;border:1px solid #3c5a70;background:#0b1a2c;color:white}
button{border:0;background:linear-gradient(120deg,#5de7cc,#50aef1);border-radius:10px;color:#062337;font-weight:800;padding:13px 20px;cursor:pointer;width:100%;margin-top:20px}
small{color:#a3b6c7}.brand{color:#57eaca;font-weight:900;letter-spacing:-.05em}
</style>"""

def public_enabled():
    return os.getenv("PUBLIC_FORMS_ENABLED") == "1"

def confirmation_configured():
    return (public_enabled() and os.getenv("FORM_CONFIRMATION_ENABLED")=="1"
            and bool(os.getenv("SES_FROM") and os.getenv("AWS_REGION"))
            and valid_public_base_url(os.getenv("PUBLIC_BASE_URL","")))

def make_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS signup_pages(
           id INTEGER PRIMARY KEY,slug TEXT NOT NULL UNIQUE,title TEXT NOT NULL,
           description TEXT NOT NULL,button_text TEXT NOT NULL,
           active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0,1)),
           created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS signup_pending(
           id INTEGER PRIMARY KEY,page_id INTEGER NOT NULL,email TEXT NOT NULL,
           name TEXT NOT NULL,token_hash TEXT NOT NULL UNIQUE,
           expires_at TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
           confirmed_at TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS signup_pending_email ON signup_pending(email,created_at);
        CREATE TABLE IF NOT EXISTS signup_rate(
           key TEXT PRIMARY KEY,window TEXT NOT NULL,total INTEGER NOT NULL);
        """)

def _validate_page(slug,title,description,button_text):
    if (not SLUG.fullmatch(slug) or not 1<=len(title)<=100 or
        not 1<=len(description)<=1200 or not 1<=len(button_text)<=40):
        raise ValueError("Invalid landing page fields")
    return slug,title,description,button_text

def _throttle(c, key, limit):
    now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    row=c.execute("SELECT window,total FROM signup_rate WHERE key=?",(key,)).fetchone()
    if row and row["window"]==now and row["total"]>=limit:
        return False
    c.execute("""INSERT INTO signup_rate(key,window,total) VALUES(?,?,1)
                ON CONFLICT(key) DO UPDATE SET window=excluded.window,
                total=CASE WHEN signup_rate.window=excluded.window
                       THEN signup_rate.total+1 ELSE 1 END""",(key,now))
    return True

def _request_confirmation(db,page,email,name):
    """Store a hashed, expiring token. Email delivery is opt-in, off by default."""
    if not confirmation_configured():
        raise PermissionError("Email confirmation service is disabled")
    token=secrets.token_urlsafe(32)
    digest=make_hash(token)
    expires=(datetime.now(timezone.utc)+timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM suppressions WHERE email=?",(email,)).fetchone():
            raise ValueError("Address cannot be subscribed")
        # Existing explicit opt-in is never downgraded or modified by a public form.
        if c.execute("SELECT 1 FROM contacts WHERE email=? AND consent='opted_in'",(email,)).fetchone():
            return False
        if not _throttle(c,"global",50):
            raise OverflowError("Signup rate limit exceeded")
        if not _throttle(c,"email:"+hashlib.sha256(email.encode()).hexdigest(),3):
            raise OverflowError("Signup rate limit exceeded")
        c.execute("""INSERT INTO signup_pending(page_id,email,name,token_hash,expires_at)
                     VALUES(?,?,?,?,?)""",(page["id"],email,name,digest,expires))
    base=os.environ["PUBLIC_BASE_URL"].rstrip("/")
    link=base+"/confirm-subscription/"+token
    # No SDK automatic retries: a network timeout has an uncertain result.
    try:
        import boto3
        from botocore.config import Config
        client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],
             config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
        from email.message import EmailMessage
        msg=EmailMessage()
        msg["From"]=os.environ["SES_FROM"]
        msg["To"]=email
        msg["Subject"]="Confirm your subscription"
        msg.set_content("You requested updates from "+page["title"]+
                        ". Confirm your address within 24 hours:\n"+link+
                        "\n\nIf you did not request this, ignore this email.")
        client.send_email(FromEmailAddress=os.environ["SES_FROM"],
              Destination={"ToAddresses":[email]},Content={"Raw":{"Data":msg.as_bytes()}})
    except Exception:
        # Retain pending request; never turn it into consent without confirmation.
        from flask import current_app
        current_app.logger.warning("Signup confirmation message not verified as sent")
    return True

def confirm(db,token):
    if not 30<=len(token)<=128 or not re.fullmatch(r"[A-Za-z0-9_-]+",token):
        raise LookupError("Invalid token")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("""SELECT * FROM signup_pending WHERE token_hash=?
                          AND confirmed_at='' AND expires_at>CURRENT_TIMESTAMP""",
                      (make_hash(token),)).fetchone()
        if not row: raise LookupError("Expired or invalid token")
        # Do not re-opt-in an already unsubscribed/suppressed address.
        if c.execute("SELECT 1 FROM suppressions WHERE email=?",(row["email"],)).fetchone():
            raise ValueError("Address suppressed")
        existing=c.execute("SELECT consent FROM contacts WHERE email=?",(row["email"],)).fetchone()
        if existing and existing["consent"]=="unsubscribed":
            raise ValueError("Previously unsubscribed")
        if existing:
            c.execute("""UPDATE contacts SET consent='opted_in',
                consent_note=? WHERE email=? AND consent!='unsubscribed'""",
                ("Confirmed signup form "+str(row["page_id"]),row["email"]))
        else:
            c.execute("""INSERT INTO contacts(email,name,consent,consent_note)
                         VALUES(?,?,'opted_in',?)""",
                      (row["email"],row["name"],"Confirmed signup form "+str(row["page_id"])))
        c.execute("UPDATE signup_pending SET confirmed_at=CURRENT_TIMESTAMP WHERE id=?",(row["id"],))
        # Trigger only persistent simulated actions, in the same transaction as consent.
        from automation import enroll_confirmed_signup
        enroll_confirmed_signup(c,row["email"])
    return True

def register_landing_pages(app,db):
    initialize(db)

    @app.route("/landing/<slug>",methods=["GET","POST"])
    def landing_page(slug):
        if not public_enabled():abort(404)
        with db() as c:
            page=c.execute("SELECT * FROM signup_pages WHERE slug=? AND active=1",(slug,)).fetchone()
        if not page:abort(404)
        submitted=False
        if request.method=="POST":
            # Guard's global CSRF protection applies. Honeypot catches simple bots.
            if request.form.get("website",""):
                return redirect(request.path+"?requested=1",code=303)
            email=request.form.get("email","").strip().lower()
            name=request.form.get("name","").strip()
            if len(email)>254 or not EMAIL.fullmatch(email) or len(name)>160:
                abort(400)
            if not confirmation_configured():abort(503,"Email confirmation not configured")
            try:_request_confirmation(db,page,email,name)
            except OverflowError:abort(429)
            except ValueError:pass  # Avoid revealing suppressed subscriber status.
            return redirect(request.path+"?requested=1",code=303)
        submitted=request.args.get("requested")=="1"
        return render_template_string("""<!doctype html><html lang="en"><head>
        <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <meta name="robots" content="noindex,nofollow"><title>{{page.title}}</title>"""+STYLE+"""
        </head><body><main><div class="brand">MailNado</div>
        <h1>{{page.title}}</h1><p>{{page.description}}</p>
        {% if submitted %}<p role="status">If confirmation email can be sent, check your inbox.
        You must confirm your subscription before receiving campaigns.</p>{% else %}
        <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <input type="text" name="website" tabindex="-1" autocomplete="off"
        style="position:absolute;left:-99999px" aria-hidden="true">
        <label for="name">Name (optional)</label>
        <input id="name" name="name" maxlength="160" autocomplete="name">
        <label for="email">Email address</label>
        <input id="email" name="email" type="email" required maxlength="254" autocomplete="email">
        <button type="submit">{{page.button_text}}</button>
        <small>You'll receive a confirmation message. No marketing email is sent
        until you confirm.</small></form>{% endif %}
        </main></body></html>""",page=page,submitted=submitted)

    @app.route("/confirm-subscription/<token>",methods=["GET","POST"])
    def confirm_subscription(token):
        if not public_enabled():abort(404)
        if request.method=="POST":
            try:confirm(db,token)
            except LookupError:abort(404)
            except ValueError:abort(409)
            return redirect("/subscription-confirmed",code=303)
        if not 30<=len(token)<=128 or not re.fullmatch(r"[A-Za-z0-9_-]+",token):
            abort(404)
        with db() as c:
            found=c.execute("""SELECT 1 FROM signup_pending WHERE token_hash=?
                 AND confirmed_at='' AND expires_at>CURRENT_TIMESTAMP""",
                 (make_hash(token),)).fetchone()
        if not found:abort(404)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
          <meta name="viewport" content="width=device-width,initial-scale=1">
          <meta name="robots" content="noindex,nofollow"><title>Confirm subscription</title>"""+STYLE+"""
          <main><h1>Confirm your subscription</h1>
          <p>Confirm that you want to receive marketing emails.</p>
          <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
          <button>Yes, subscribe me</button></form></main></html>""")

    @app.get("/subscription-confirmed")
    def subscription_confirmed():
        if not public_enabled():abort(404)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
          <meta name="viewport" content="width=device-width,initial-scale=1">
          <meta name="robots" content="noindex,nofollow"><title>Subscribed</title>"""+STYLE+"""
          <main><h1>Subscription confirmed</h1><p>Thank you for subscribing.</p></main></html>""")

    @app.route("/landing-pages",methods=["GET","POST"])
    def landing_admin():
        if request.method=="POST":
            slug=request.form.get("slug","").strip().lower()
            title=request.form.get("title","").strip()
            desc=request.form.get("description","").strip()
            button=request.form.get("button_text","").strip()
            try:_validate_page(slug,title,desc,button)
            except ValueError:abort(400)
            try:
                with db() as c:
                    c.execute("INSERT INTO signup_pages(slug,title,description,button_text) VALUES(?,?,?,?)",
                              (slug,title,desc,button))
            except sqlite3.IntegrityError:abort(409)
            return redirect("/landing-pages",code=303)
        with db() as c:
            pages=c.execute("""SELECT p.*,COUNT(s.id) as requests FROM signup_pages p
                LEFT JOIN signup_pending s ON s.page_id=p.id
                GROUP BY p.id ORDER BY p.id DESC LIMIT 100""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Landing pages · MailNado</title><style>
        body{background:#0b1020;color:#eff5ff;font:15px/1.6 system-ui;max-width:1000px;margin:30px auto;padding:20px}
        section{background:#142138;border:1px solid #34445f;border-radius:16px;padding:22px;margin:18px 0}
        a{color:#8cc7ff}input,textarea,button{padding:11px;border-radius:8px;margin:6px;max-width:100%}
        input,textarea{background:#0e192b;color:#fff;border:1px solid #39516d}
        textarea{display:block;width:90%}button{background:#4b87ee;color:white;border:0}
        </style><h1>Landing pages and signup forms</h1><a href="/">Dashboard</a>
        <p>Public forms are {{'enabled' if live else 'disabled'}}.
        Confirmation email is {{'configured' if confirm else 'disabled'}}.
        Pages are created inactive and require explicit publication.</p>
        <section><h2>Create a page</h2><form method="post">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <input name="slug" placeholder="page-slug" required maxlength="64">
        <input name="title" placeholder="Headline" required maxlength="100">
        <textarea name="description" placeholder="Short description" required maxlength="1200"></textarea>
        <input name="button_text" placeholder="Button text" required maxlength="40">
        <button>Create draft</button></form></section>
        <section><h2>Saved pages</h2>{% for p in pages %}
        <div><strong>{{p.title}}</strong> · /landing/{{p.slug}} ·
        {{'Published' if p.active else 'Draft'}} · {{p.requests}} requests
        {% if not p.active %}<form method="post" action="/landing-pages/{{p.id}}/publish">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <button {% if not confirm %}disabled{% endif %}>Publish</button></form>
        {% else %}<form method="post" action="/landing-pages/{{p.id}}/unpublish">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <button>Unpublish</button></form>{% endif %}</div>{% endfor %}</section></html>""",
        pages=pages,live=public_enabled(),confirm=confirmation_configured())

    @app.post("/landing-pages/<int:pid>/<action>")
    def landing_publish(pid,action):
        if action not in ("publish","unpublish"):abort(404)
        if action=="publish" and not confirmation_configured():abort(403)
        with db() as c:
            changed=c.execute("UPDATE signup_pages SET active=? WHERE id=?",
                              (1 if action=="publish" else 0,pid))
            if changed.rowcount==0:abort(404)
        return redirect("/landing-pages",code=303)
