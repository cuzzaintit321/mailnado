"""Saved dynamic segments with explicit materialization into existing audiences."""
from flask import request, abort, redirect, render_template_string
def matching(c, domain, name):
    return c.execute("""SELECT id,email FROM contacts WHERE consent='opted_in'
        AND email NOT IN (SELECT email FROM suppressions)
        AND (?='' OR lower(substr(email,instr(email,'@')+1))=?)
        AND (?='' OR instr(lower(contacts.name),?)>0) ORDER BY id""",(domain,domain,name,name)).fetchall()
def register_segments(app,db):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS segments(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,domain TEXT NOT NULL,name_contains TEXT NOT NULL)")
    @app.route("/segments",methods=["GET","POST"])
    def segments():
        if request.method=="POST":
            label=request.form.get("label","").strip()
            domain=request.form.get("domain","").strip().lower()
            name=request.form.get("name_contains","").strip().lower()
            if not 1<=len(label)<=120 or len(domain)>253 or len(name)>120 or not (domain or name): abort(400)
            with db() as c:
                c.execute("INSERT INTO segments(name,domain,name_contains) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET domain=excluded.domain,name_contains=excluded.name_contains",(label,domain,name))
            return redirect("/segments")
        with db() as c:
            rows=[(r,len(matching(c,r["domain"],r["name_contains"]))) for r in c.execute("SELECT * FROM segments ORDER BY name").fetchall()]
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><title>Dynamic segments</title><h1>Dynamic segments</h1><a href="/">Dashboard</a><form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="label" placeholder="Segment name" required><input name="domain" placeholder="Exact email domain"><input name="name_contains" placeholder="Name contains"><button>Save rule</button></form>{% for r,n in rows %}<h2>{{r.name}}</h2><p>{{n}} currently eligible contacts</p><form method="post" action="/segments/{{r.id}}/snapshot"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Create audience snapshot</button></form>{% endfor %}</html>""",rows=rows)
    @app.post("/segments/<int:sid>/snapshot")
    def segment_snapshot(sid):
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            r=c.execute("SELECT * FROM segments WHERE id=?",(sid,)).fetchone()
            if not r: abort(404)
            import secrets
            aid=c.execute("INSERT INTO audiences(name) VALUES(?)",(r["name"]+" snapshot "+secrets.token_hex(5),)).lastrowid
            c.executemany("INSERT INTO audience_members(audience_id,contact_id) VALUES(?,?)",[(aid,x["id"]) for x in matching(c,r["domain"],r["name_contains"])])
        return redirect("/audiences")
