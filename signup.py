"""Public workspace application intake; provisioning requires operator approval."""
import os,re
from flask import request,abort,render_template_string,session,redirect
def register_signup(app,db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS workspace_requests(
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
            organization TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    @app.route("/signup",methods=["GET","POST"])
    def signup():
        if os.getenv("SIGNUP_REQUESTS_ENABLED")!="1": abort(404)
        submitted=False
        if request.method=="POST":
            email=request.form.get("email","").strip().lower()
            org=request.form.get("organization","").strip()
            if len(email)>254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or not 1<=len(org)<=120: abort(400)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if c.execute("SELECT COUNT(*) FROM workspace_requests WHERE date(created_at)=date('now')").fetchone()[0]>=50: abort(429)
                c.execute("INSERT OR IGNORE INTO workspace_requests(email,organization) VALUES(?,?)",(email,org))
            submitted=True
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><title>Request MailNado access</title><h1>Request a workspace</h1><p>Requests are reviewed by an operator. This does not create an account.</p>{% if submitted %}<p>Request received.</p>{% else %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><label>Email <input type="email" name="email" required maxlength="254"></label><label>Organization <input name="organization" required maxlength="120"></label><button>Request access</button></form>{% endif %}</html>""",submitted=submitted)
    @app.get("/workspace-requests")
    def workspace_requests():
        with db() as c:
            rows=c.execute("SELECT * FROM workspace_requests ORDER BY id DESC LIMIT 200").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><title>Workspace requests</title><h1>Workspace requests</h1><a href="/">Dashboard</a>{% for r in rows %}<p>{{r.organization}} — {{r.email}} — {{r.status}}</p><form method="post" action="/workspace-requests/{{r.id}}"><input type="hidden" name="csrf" value="{{session.csrf}}"><button name="status" value="reviewed">Mark reviewed</button><button name="status" value="declined">Decline</button></form>{% endfor %}</html>""",rows=rows)
    @app.post("/workspace-requests/<int:rid>")
    def review_request(rid):
        status=request.form.get("status")
        if status not in ("reviewed","declined"): abort(400)
        with db() as c:
            c.execute("UPDATE workspace_requests SET status=? WHERE id=?",(status,rid))
        return redirect("/workspace-requests")
