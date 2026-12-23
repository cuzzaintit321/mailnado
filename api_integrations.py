"""Scoped operator-generated REST integration tokens.

No API can assign consent or send campaigns. Secrets are hashed and displayed
only at creation. Uses server-side revocation and a rolling per-token quota.
"""
import hashlib
import re
import secrets
import time
from functools import wraps
from flask import abort, g, jsonify, redirect, render_template_string, request, make_response
from werkzeug.exceptions import HTTPException

SCOPES=("contacts:read","contacts:suppress","contacts:tag","campaigns:read")
TOKEN=re.compile(r"^mn_[A-Za-z0-9_-]{40,100}$")
EMAIL=re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS api_keys(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            scopes TEXT NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS api_usage(
            api_key_id INTEGER NOT NULL,
            window INTEGER NOT NULL,
            requests INTEGER NOT NULL,
            PRIMARY KEY(api_key_id,window));
        """)

def authenticate(db, required_scope):
    auth=request.headers.get("Authorization","")
    if not auth.startswith("Bearer "):abort(401)
    raw=auth[7:]
    if not TOKEN.fullmatch(raw):abort(401)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        key=c.execute("SELECT * FROM api_keys WHERE token_hash=? AND revoked=0",
                      (digest(raw),)).fetchone()
        if not key:abort(401)
        if required_scope not in key["scopes"].split(","):abort(403)
        window=int(time.time()//60)
        c.execute("""INSERT INTO api_usage(api_key_id,window,requests)
          VALUES(?,?,1) ON CONFLICT(api_key_id,window)
          DO UPDATE SET requests=requests+1""",(key["id"],window))
        count=c.execute("SELECT requests FROM api_usage WHERE api_key_id=? AND window=?",
                        (key["id"],window)).fetchone()[0]
        if count>60:abort(429)
        # Cap retained quota records for this token.
        c.execute("DELETE FROM api_usage WHERE api_key_id=? AND window<?",(key["id"],window-3))
        return key["id"]

def protected(db, scope):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            g.mailnado_api_key=authenticate(db,scope)
            return fn(*args,**kwargs)
        return wrapped
    return decorate

def register_api(app,db):
    initialize(db)
    @app.errorhandler(HTTPException)
    def api_error(error):
        if request.path.startswith("/api/v1/"):
            return jsonify({"error":error.name,"message":error.description}),error.code
        return error

    @app.get("/integrations")
    def api_settings():
        with db() as c:
            keys=c.execute("SELECT id,name,scopes,created_at,revoked FROM api_keys ORDER BY id DESC LIMIT 100").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>API integrations · MailNado</title>
        <style>body{background:#0c1424;color:#e8f3ff;font:15px/1.6 system-ui;max-width:960px;margin:36px auto;padding:20px}
        section{background:#15243a;border:1px solid #2a425b;padding:24px;margin:16px 0;border-radius:14px}
        a{color:#91cfff}input,button{padding:10px;margin:6px}
        button{background:#397ed3;color:white;border:0;border-radius:8px}code{color:#81e3d5}
        </style><a href="/">← Dashboard</a><h1>API integrations</h1>
        <p>Generate scoped, revocable API tokens for operator-managed workflows.
        Tokens are shown once. They cannot create opt-in consent or trigger live email.</p>
        <section><h2>Create API key</h2><form method="post" action="/integrations/keys">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <label>Name <input name="name" maxlength="80" required placeholder="CRM sync"></label>
        {% for scope in scopes %}<label><input type="checkbox" name="scopes" value="{{scope}}">{{scope}}</label>{% endfor %}
        <button>Create key</button></form></section>
        <section><h2>Current keys</h2>{% for k in keys %}
        <p><strong>{{k.name}}</strong> · {{k.scopes}} · {{k.created_at}} ·
        {{'Revoked' if k.revoked else 'Active'}}
        {% if not k.revoked %}<form method="post" action="/integrations/keys/{{k.id}}/revoke">
        <input type="hidden" name="csrf" value="{{session.csrf}}"><button>Revoke</button></form>{% endif %}
        </p>{% else %}<p>No API keys yet.</p>{% endfor %}</section>
        <p>Documented endpoints: <code>GET /api/v1/contacts</code>,
        <code>GET /api/v1/campaigns</code>, and
        <code>POST /api/v1/suppressions</code>, <code>POST /api/v1/contacts/&lt;id&gt;/tags</code>,
        and <code>DELETE /api/v1/contacts/&lt;id&gt;/tags/&lt;tag&gt;</code>.
        Authenticate with an <code>Authorization: Bearer</code> header over HTTPS.
        Strict 60 requests/minute/key limit. Never place tokens in URLs.</p>""",keys=keys,scopes=SCOPES)

    @app.post("/integrations/keys")
    def create_api_key():
        name=request.form.get("name","").strip()
        scopes=request.form.getlist("scopes")
        if not 1<=len(name)<=80 or not scopes or len(scopes)!=len(set(scopes)) or not set(scopes)<=set(SCOPES):
            abort(400)
        token="mn_"+secrets.token_urlsafe(36)
        with db() as c:
            c.execute("INSERT INTO api_keys(name,token_hash,scopes) VALUES(?,?,?)",
                      (name,digest(token),",".join(sorted(scopes))))
        response=make_response(render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
         <meta name="viewport" content="width=device-width,initial-scale=1">
         <title>API key created</title><h1>API key created</h1>
         <p>Copy this key now; it cannot be retrieved again. Do not share or log it.</p>
         <pre>{{token}}</pre><a href="/integrations">Back to integrations</a>""",token=token))
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/integrations/keys/<int:key_id>/revoke")
    def revoke_api_key(key_id):
        with db() as c:
            if c.execute("UPDATE api_keys SET revoked=1 WHERE id=?",(key_id,)).rowcount!=1:
                abort(404)
        return redirect("/integrations",code=303)

    @app.get("/api/v1/contacts")
    @protected(db,"contacts:read")
    def api_contacts():
        offset=request.args.get("offset",0,type=int)
        if offset is None or offset<0 or offset>1000000:abort(400)
        with db() as c:
            rows=c.execute("""SELECT id,email,name,consent,consent_note FROM contacts
                 ORDER BY id LIMIT 100 OFFSET ?""",(offset,)).fetchall()
        return jsonify({"data":[dict(r) for r in rows],"offset":offset,"limit":100})

    @app.get("/api/v1/campaigns")
    @protected(db,"campaigns:read")
    def api_campaigns():
        offset=request.args.get("offset",0,type=int)
        if offset is None or offset<0 or offset>1000000:abort(400)
        with db() as c:
            rows=c.execute("""SELECT id,subject,scheduled,status FROM campaigns
                 ORDER BY id LIMIT 100 OFFSET ?""",(offset,)).fetchall()
        return jsonify({"data":[dict(r) for r in rows],"offset":offset,"limit":100})

    @app.post("/api/v1/suppressions")
    @protected(db,"contacts:suppress")
    def api_suppress():
        if not request.is_json:abort(415)
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!={"email"}:abort(400)
        email=data.get("email")
        if not isinstance(email,str):abort(400)
        email=email.strip().lower()
        if len(email)>254 or not EMAIL.fullmatch(email):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT OR IGNORE INTO suppressions(email) VALUES(?)",(email,))
            c.execute("UPDATE contacts SET consent='unsubscribed' WHERE email=?",(email,))
        return jsonify({"status":"suppressed"})

    @app.post("/api/v1/contacts/<int:contact_id>/tags")
    @protected(db,"contacts:tag")
    def api_add_tag(contact_id):
        if not request.is_json:abort(415)
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!={"tag"}:abort(400)
        tag=data["tag"]
        if not isinstance(tag,str):abort(400)
        tag=tag.strip().lower()
        from contact_profiles import TAG
        if not TAG.fullmatch(tag):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM contacts WHERE id=?",(contact_id,)).fetchone():
                abort(404)
            # Max 30 tags per contact; duplicates are idempotent.
            if not c.execute("SELECT 1 FROM contact_tags WHERE contact_id=? AND tag=?",
                             (contact_id,tag)).fetchone():
                if c.execute("SELECT COUNT(*) FROM contact_tags WHERE contact_id=?",
                             (contact_id,)).fetchone()[0]>=30:abort(409)
                c.execute("INSERT INTO contact_tags(contact_id,tag) VALUES(?,?)",
                          (contact_id,tag))
        return jsonify({"status":"tagged","tag":tag})

    @app.delete("/api/v1/contacts/<int:contact_id>/tags/<tag>")
    @protected(db,"contacts:tag")
    def api_remove_tag(contact_id,tag):
        from contact_profiles import TAG
        tag=tag.strip().lower()
        if not TAG.fullmatch(tag):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM contacts WHERE id=?",(contact_id,)).fetchone():
                abort(404)
            c.execute("DELETE FROM contact_tags WHERE contact_id=? AND tag=?",
                      (contact_id,tag))
        return jsonify({"status":"untagged","tag":tag})
