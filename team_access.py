"""Operator-invited read-only team accounts for one isolated workspace.

These users NEVER select tenants, approve live sends, manage API keys, change
billing, or create new users. This is NOT public registration or full RBAC.
"""
import re
import secrets
from flask import abort, redirect, render_template_string, request, session
from werkzeug.security import generate_password_hash, check_password_hash

EMAIL=re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
READ_ENDPOINTS={"home","analytics","engagement","conversions","delivery",
                "campaign_queue","campaign_preflight","personalize_preview"}

def initialize(db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS workspace_viewers(
          id INTEGER PRIMARY KEY,
          email TEXT NOT NULL UNIQUE COLLATE NOCASE,
          password_hash TEXT NOT NULL,
          active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)),
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          credential_version INTEGER NOT NULL DEFAULT 1)""")
        cols={row["name"] for row in c.execute("PRAGMA table_info(workspace_viewers)")}
        if "credential_version" not in cols:
            c.execute("ALTER TABLE workspace_viewers ADD COLUMN credential_version INTEGER NOT NULL DEFAULT 1")

def authenticate(db,email,password):
    email=email.strip().lower()
    if len(email)>254 or not EMAIL.fullmatch(email):
        return None
    with db() as c:
        row=c.execute("""SELECT id,password_hash FROM workspace_viewers
            WHERE email=? AND active=1""",(email,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"],password):
        return None
    return row["id"]

def credential_version(db,user_id):
    with db() as c:
        row=c.execute("SELECT credential_version FROM workspace_viewers WHERE id=? AND active=1",
                      (user_id,)).fetchone()
    return row["credential_version"] if row else None

def authorize(db,session,endpoint,method):
    if not session.get("auth"):
        return False
    uid=session.get("viewer_id")
    if uid is None:
        return True  # Original admin credentials, with full management rights.
    if not isinstance(uid,int) or isinstance(uid,bool):
        return False
    with db() as c:
        viewer=c.execute("SELECT active,credential_version FROM workspace_viewers WHERE id=?",(uid,)).fetchone()
    if not viewer or viewer["active"]!=1 or session.get("viewer_version")!=viewer["credential_version"]:
        return False
    if endpoint=="logout":
        return True
    return method=="GET" and endpoint in READ_ENDPOINTS

def owner_only():
    if not session.get("auth") or session.get("viewer_id") is not None:
        abort(403)

def register_team(app,db):
    initialize(db)

    @app.get("/team")
    def team_page():
        owner_only()
        with db() as c:
            members=c.execute("""SELECT id,email,active,created_at FROM workspace_viewers
                ORDER BY id DESC LIMIT 100""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
          <meta name="viewport" content="width=device-width"><title>Team · MailNado</title>
          <style>body{font:15px/1.6 system-ui;background:#0b1324;color:#f0f6ff;max-width:900px;margin:38px auto;padding:20px}
          section{background:#13253c;border:1px solid #29455e;border-radius:16px;padding:24px;margin:15px 0}
          input,button{padding:11px;border-radius:9px;margin:5px}input{background:#0c1a2d;color:white;border:1px solid #435970}
          button{background:#3d88d5;color:white;border:0}a{color:#91cfff}small{color:#a7bed2}</style>
          <a href="/">← Dashboard</a><h1>Read-only team access</h1>
          <p>Invite a viewer for this private workspace. Viewers may inspect dashboard and selected reports;
          they cannot alter data, send messages, approve queues, access billing, or manage API keys.
          These accounts are created by the operator, not by public self-registration.</p>
          <section><h2>Create viewer</h2><form method="post" action="/team">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <label>Email <input type="email" name="email" required maxlength="254"></label>
          <label>Temporary password <input type="password" name="password" required minlength="12"
                 autocomplete="new-password"></label>
          <button>Create viewer</button></form>
          <small>Share credentials securely outside MailNado. User passwords are never displayed or exported.</small></section>
          <section><h2>Existing viewers</h2>{% for m in members %}
          <p><strong>{{m.email}}</strong> · {{'Active' if m.active else 'Disabled'}} · {{m.created_at}}
          {% if m.active %}<form method="post" action="/team/{{m.id}}/disable">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <button>Disable access</button></form>
          <form method="post" action="/team/{{m.id}}/reset">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <button>Reset password and revoke sessions</button></form>
          {% endif %}</p>
          {% else %}<p>No viewers.</p>{% endfor %}</section></html>""",members=members)

    @app.post("/team")
    def team_create():
        owner_only()
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        if len(email)>254 or not EMAIL.fullmatch(email) or not 12<=len(password)<=1024:
            abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT COUNT(*) FROM workspace_viewers WHERE active=1").fetchone()[0]>=20:
                abort(409,"Maximum 20 active viewers")
            if c.execute("SELECT 1 FROM workspace_viewers WHERE email=?",(email,)).fetchone():
                abort(409,"Account already exists")
            c.execute("INSERT INTO workspace_viewers(email,password_hash) VALUES(?,?)",
                      (email,generate_password_hash(password)))
        return redirect("/team",code=303)

    @app.post("/team/<int:uid>/reset")
    def team_reset_password(uid):
        owner_only()
        # Only the password hash is persisted. Temporary credential shown once.
        temporary=secrets.token_urlsafe(24)
        with db() as c:
            changed=c.execute("""UPDATE workspace_viewers
                SET password_hash=?,credential_version=credential_version+1
                WHERE id=? AND active=1""",(generate_password_hash(temporary),uid))
            if changed.rowcount!=1:abort(404)
        response=app.make_response(render_template_string("""<!doctype html><html lang="en">
            <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Viewer password reset</title>
            <h1>Temporary viewer password</h1><p>This is displayed once.
            Share it securely with the viewer and have them sign in with their email.
            All previously authenticated sessions were revoked.</p>
            <pre>{{temporary}}</pre><a href="/team">Back to team</a>""",
            temporary=temporary))
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/team/<int:uid>/disable")
    def team_disable(uid):
        owner_only()
        with db() as c:
            if c.execute("UPDATE workspace_viewers SET active=0 WHERE id=?",(uid,)).rowcount!=1:
                abort(404)
        return redirect("/team",code=303)
