"""Social content planner for manual cross-channel publishing.

Never posts to external platforms without separately authorized OAuth integrations.
"""
import csv
import io
from datetime import datetime
from flask import abort,redirect,render_template_string,request,Response

PLATFORMS=("facebook","instagram","linkedin","pinterest","x")
STATUSES=("draft","ready","archived")
def validate(platform,text,scheduled):
    if platform not in PLATFORMS:raise ValueError("Invalid platform")
    if not 1<=len(text.strip())<=2200 or "\x00" in text:raise ValueError("Invalid post text")
    if scheduled:
        try:datetime.strptime(scheduled,"%Y-%m-%dT%H:%M")
        except ValueError as exc:raise ValueError("Schedule must use UTC YYYY-MM-DDTHH:MM") from exc
    return platform,text.strip(),scheduled

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS social_posts(
            id INTEGER PRIMARY KEY,
            platform TEXT NOT NULL,
            text TEXT NOT NULL,
            scheduled_utc TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)

def register_social(app,db):
    initialize(db)
    @app.route("/social",methods=["GET","POST"])
    def social():
        if request.method=="POST":
            platform=request.form.get("platform","")
            content=request.form.get("text","")
            scheduled=request.form.get("scheduled","").strip()
            try:platform,content,scheduled=validate(platform,content,scheduled)
            except ValueError as exc:abort(400,str(exc))
            with db() as c:
                c.execute("INSERT INTO social_posts(platform,text,scheduled_utc) VALUES(?,?,?)",
                          (platform,content,scheduled))
            return redirect("/social",code=303)
        with db() as c:
            posts=c.execute("SELECT * FROM social_posts ORDER BY id DESC LIMIT 200").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>Social planner · MailNado</title>
        <style>body{background:#0b1424;color:#f2f6ff;font:15px/1.65 system-ui;max-width:1020px;margin:32px auto;padding:20px}
        a{color:#9acaee}section{background:#14243a;border:1px solid #30485e;border-radius:16px;padding:24px;margin:18px 0}
        input,textarea,button,select{padding:11px;border-radius:9px;margin:6px}
        textarea{width:94%;min-height:130px;background:#0b192a;color:white;border:1px solid #34506d}
        input,select{background:#0b192a;color:white;border:1px solid #34506d}
        button{background:#3984d6;color:white;border:0;font-weight:700}
        small{color:#a6bed0}</style><a href="/">← Dashboard</a>
        <h1>Social content planner</h1><p>Prepare platform-specific drafts,
        schedule reminders in UTC, and export a posting calendar.
        Posts are <strong>never automatically published</strong> without future provider
        OAuth authorization and publishing integrations.</p>
        <section><h2>Plan a social post</h2><form method="post">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <label>Platform <select name="platform">
        {% for platform in platforms %}<option value="{{platform}}">{{platform|title}}</option>{% endfor %}
        </select></label>
        <label>Planned UTC time <input type="datetime-local" name="scheduled"></label>
        <label>Post content<textarea name="text" maxlength="2200" required
        placeholder="Write your post, hashtags and call to action..."></textarea></label>
        <button>Save draft</button></form></section>
        <section><h2>Saved content</h2><p><a href="/social/export.csv">Export calendar CSV</a></p>
        {% for p in posts %}<article style="border-top:1px solid #345069;padding:15px 0">
        <strong>{{p.platform|title}}</strong> · {{p.state}} ·
        <small>{{p.scheduled_utc or 'Unscheduled'}}</small>
        <p style="white-space:pre-wrap">{{p.text}}</p>
        <form method="post" action="/social/{{p.id}}/state">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <select name="state">{% for s in states %}
        <option value="{{s}}" {% if s==p.state %}selected{% endif %}>{{s|title}}</option>{% endfor %}</select>
        <button>Update status</button></form></article>{% else %}
        <p>No social posts yet.</p>{% endfor %}</section></html>""",
        platforms=PLATFORMS,posts=posts,states=STATUSES)

    @app.post("/social/<int:pid>/state")
    def social_state(pid):
        state=request.form.get("state","")
        if state not in STATUSES:abort(400)
        with db() as c:
            if c.execute("UPDATE social_posts SET state=? WHERE id=?",(state,pid)).rowcount!=1:
                abort(404)
        return redirect("/social",code=303)

    @app.get("/social/export.csv")
    def social_export():
        with db() as c:
            posts=c.execute("""SELECT id,platform,text,scheduled_utc,state
                FROM social_posts ORDER BY scheduled_utc,id""").fetchall()
        out=io.StringIO()
        writer=csv.writer(out)
        writer.writerow(["id","platform","text","scheduled_utc","state"])
        for row in posts:
            values=list(row)
            if isinstance(values[2],str) and (values[2].lstrip().startswith(("=","+","-","@")) or values[2].lstrip(" ").startswith(("\t","\r","\n"))):
                values[2]="'"+values[2]
            writer.writerow(values)
        return Response(out.getvalue(),mimetype="text/csv",headers={
            "Content-Disposition":"attachment; filename=mailnado-social-calendar.csv"})
