import secrets
from flask import request, session, redirect, abort, render_template_string

def register_audience(app, db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS audiences(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS audience_members(audience_id INTEGER, contact_id INTEGER, PRIMARY KEY(audience_id,contact_id));
        CREATE TABLE IF NOT EXISTS unsubscribe_tokens(token TEXT PRIMARY KEY, email TEXT NOT NULL);
        """)
    def page(title, body, **kwargs):
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{{title}} · MailNado</title><style>body{background:#0b1020;color:#e6ecff;font:16px system-ui;max-width:900px;margin:40px auto;padding:20px}a{color:#89b5ff}section{background:#151e32;padding:20px;margin:15px 0;border-radius:12px}input,select,button{padding:10px;margin:5px}pre{white-space:pre-wrap}</style><h1>{{title}}</h1>"""+body+"</html>",title=title,**kwargs)
    @app.get("/audiences")
    def audiences():
        with db() as c:
            groups=c.execute("SELECT * FROM audiences ORDER BY name").fetchall()
            contacts=c.execute("SELECT * FROM contacts ORDER BY email LIMIT 500").fetchall()
            members=c.execute("SELECT audience_id,contact_id FROM audience_members").fetchall()
        return page("Audiences", """<a href="/">Dashboard</a><section><form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="name" required maxlength="120" placeholder="Audience name"><button>Create</button></form></section>{% for g in groups %}<section><h2>{{g.name}}</h2><form method="post" action="/audiences/{{g.id}}/members"><input type="hidden" name="csrf" value="{{session.csrf}}">{% for c in contacts %}<label><input type="checkbox" name="members" value="{{c.id}}" {% if (g.id,c.id) in selected %}checked{% endif %}>{{c.email}}</label><br>{% endfor %}<button>Save membership</button></form></section>{% endfor %}""",groups=groups,contacts=contacts,selected={(m[0],m[1]) for m in members})
    @app.post("/audiences")
    def create_audience():
        name=request.form.get("name","").strip()[:120]
        if not name: abort(400)
        with db() as c:
            c.execute("INSERT OR IGNORE INTO audiences(name) VALUES(?)",(name,))
        return redirect("/audiences")
    @app.post("/audiences/<int:group>/members")
    def membership(group):
        ids=request.form.getlist("members",type=int)
        with db() as c:
            if not c.execute("SELECT 1 FROM audiences WHERE id=?",(group,)).fetchone(): abort(404)
            c.execute("DELETE FROM audience_members WHERE audience_id=? AND contact_id IN (SELECT id FROM contacts ORDER BY email LIMIT 500)",(group,))
            c.executemany("INSERT OR IGNORE INTO audience_members SELECT ?,id FROM contacts WHERE id=?",[(group,i) for i in ids])
        return redirect("/audiences")
    @app.get("/campaigns/<int:campaign>/preview")
    def preview(campaign):
        group=request.args.get("audience",type=int)
        with db() as c:
            draft=c.execute("SELECT * FROM campaigns WHERE id=?",(campaign,)).fetchone()
            if not draft: abort(404)
            groups=c.execute("SELECT * FROM audiences ORDER BY name").fetchall()
            count=c.execute("SELECT COUNT(*) FROM contacts WHERE consent='opted_in' AND email NOT IN (SELECT email FROM suppressions) AND (? IS NULL OR id IN (SELECT contact_id FROM audience_members WHERE audience_id=?))",(group,group)).fetchone()[0]
        return page("Campaign preview","""<a href="/">Dashboard</a><section><form><select name="audience"><option value="">All eligible contacts</option>{% for g in groups %}<option value="{{g.id}}" {% if group==g.id %}selected{% endif %}>{{g.name}}</option>{% endfor %}</select><button>Preview audience</button></form><p>{{count}} eligible recipients · simulation only</p><form method="post" action="/campaigns/{{draft.id}}/simulate"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="hidden" name="audience" value="{{group if group is not none else ''}}"><button>Queue dry run</button></form></section><section><h2>{{draft.subject}}</h2><pre>{{draft.body}}</pre><p>Unsubscribe · sender details required before delivery</p></section>""",draft=draft,groups=groups,group=group,count=count)
    @app.post("/contacts/<int:contact>/unsubscribe-link")
    def unsubscribe_link(contact):
        with db() as c:
            row=c.execute("SELECT email FROM contacts WHERE id=?",(contact,)).fetchone()
            if not row: abort(404)
            token=secrets.token_urlsafe(32)
            c.execute("INSERT INTO unsubscribe_tokens VALUES(?,?)",(token,row["email"]))
        return page("Unsubscribe link","""<a href="/">Dashboard</a><p>Relative link for testing: <a href="/unsubscribe/{{token}}">/unsubscribe/{{token}}</a></p>""",token=token)
    @app.post("/unsubscribe-one-click/<token>")
    def unsubscribe_one_click(token):
        # RFC 8058: mailbox providers send a POST with this exact form payload.
        # This endpoint intentionally uses the unguessable unsubscribe token as
        # authorization, not the administrator session CSRF mechanism.
        import re
        if not 30<=len(token)<=128 or not re.fullmatch(r"[A-Za-z0-9_-]+",token):
            abort(404)
        if request.content_type not in ("application/x-www-form-urlencoded",):
            abort(415)
        if request.get_data(cache=True,as_text=True)!="List-Unsubscribe=One-Click":
            abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT email FROM unsubscribe_tokens WHERE token=?",(token,)).fetchone()
            if not row:abort(404)
            c.execute("INSERT OR IGNORE INTO suppressions(email) VALUES(?)",(row["email"],))
            c.execute("UPDATE contacts SET consent='unsubscribed' WHERE email=?",(row["email"],))
        return "",200

    @app.route("/unsubscribe/<token>",methods=["GET","POST"])
    def unsubscribe(token):
        with db() as c:
            row=c.execute("SELECT email FROM unsubscribe_tokens WHERE token=?",(token,)).fetchone()
            if not row: abort(404)
            if request.method=="POST":
                c.execute("INSERT OR IGNORE INTO suppressions(email) VALUES(?)",(row["email"],))
                c.execute("UPDATE contacts SET consent='unsubscribed' WHERE email=?",(row["email"],))
                return page("Unsubscribed","<p>You have been unsubscribed.</p>")
        return page("Unsubscribe","""<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Confirm unsubscribe</button></form>""")
