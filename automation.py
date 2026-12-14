"""Consent-aware, dry-run multi-step automation journeys.

All actions are stored simulations. This module NEVER sends email.
Journeys are triggered by explicit operator enrollment of eligible contacts.
"""
from datetime import datetime, timedelta, timezone
import sqlite3
from flask import abort, redirect, render_template_string, request

def timestamp(now=None):
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S")

def due_after(now,minutes):
    return (datetime.strptime(now,"%Y-%m-%dT%H:%M:%S")+
            timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S")

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS automation_journeys(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 0 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS automation_steps(
            id INTEGER PRIMARY KEY,
            journey_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('wait','simulate')),
            wait_minutes INTEGER NOT NULL DEFAULT 0,
            campaign_id INTEGER,
            UNIQUE(journey_id,position)
        );
        CREATE TABLE IF NOT EXISTS automation_enrollments(
            id INTEGER PRIMARY KEY,
            journey_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            next_position INTEGER NOT NULL DEFAULT 1,
            due_at TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'queued',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(journey_id,email)
        );
        CREATE INDEX IF NOT EXISTS automation_enrollment_due
            ON automation_enrollments(state,due_at);
        CREATE TABLE IF NOT EXISTS automation_simulations(
            enrollment_id INTEGER NOT NULL,
            step_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            campaign_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(enrollment_id,step_id)
        );
        """)
        cols={r["name"] for r in c.execute("PRAGMA table_info(automation_journeys)")}
        if "trigger_kind" not in cols:
            c.execute("ALTER TABLE automation_journeys ADD COLUMN trigger_kind TEXT NOT NULL DEFAULT 'manual'")

def enroll_confirmed_signup(c,email,now=None):
    """Enqueue active confirmed-signup journeys inside the confirmation transaction.

    No sending, repeated confirmation does not create duplicate enrollment.
    """
    now=timestamp(now)
    if not eligible(c,email):return 0
    journeys=c.execute("""SELECT j.id FROM automation_journeys j
        WHERE j.active=1 AND j.trigger_kind='confirmed_signup'
        AND EXISTS(SELECT 1 FROM automation_steps s WHERE s.journey_id=j.id)""").fetchall()
    total=0
    for j in journeys:
        total+=c.execute("""INSERT OR IGNORE INTO automation_enrollments
            (journey_id,email,due_at) VALUES(?,?,?)""",(j["id"],email,now)).rowcount
    return total

def eligible(c,email):
    return bool(c.execute("""SELECT 1 FROM contacts
        WHERE email=? AND consent='opted_in'
        AND email NOT IN (SELECT email FROM suppressions)""",(email,)).fetchone())

def enroll(db,jid,email,now=None):
    email=email.strip().lower()
    now=timestamp(now)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM automation_journeys WHERE id=? AND active=1",(jid,)).fetchone():
            raise LookupError("Journey is not active")
        if not eligible(c,email):
            raise PermissionError("Recipient is not eligible")
        if not c.execute("SELECT 1 FROM automation_steps WHERE journey_id=?",(jid,)).fetchone():
            raise ValueError("Journey needs a step")
        return c.execute("""INSERT OR IGNORE INTO automation_enrollments(journey_id,email,due_at)
            VALUES(?,?,?)""",(jid,email,now)).rowcount

def process_due(db,now=None,batch=100):
    """Advance due enrollments transactionally, storing only simulated actions."""
    now=timestamp(now)
    if not 1<=batch<=500:raise ValueError("Invalid batch size")
    outcome={"simulated":0,"suppressed":0,"waited":0,"completed":0,"paused":0}
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        jobs=c.execute("""SELECT e.*,j.active FROM automation_enrollments e
            JOIN automation_journeys j ON j.id=e.journey_id
            WHERE e.state='queued' AND e.due_at<=? ORDER BY e.due_at,e.id LIMIT ?""",
            (now,batch)).fetchall()
        for job in jobs:
            if not job["active"]:
                outcome["paused"]+=1
                continue
            if not eligible(c,job["email"]):
                c.execute("UPDATE automation_enrollments SET state='suppressed' WHERE id=?",(job["id"],))
                outcome["suppressed"]+=1
                continue
            step=c.execute("""SELECT * FROM automation_steps
                WHERE journey_id=? AND position=?""",
                (job["journey_id"],job["next_position"])).fetchone()
            if not step:
                c.execute("UPDATE automation_enrollments SET state='completed' WHERE id=?",(job["id"],))
                outcome["completed"]+=1
                continue
            next_pos=job["next_position"]+1
            if step["kind"]=="wait":
                next_due=due_after(now,step["wait_minutes"])
                outcome["waited"]+=1
            else:
                draft=c.execute("SELECT subject FROM campaigns WHERE id=?",(step["campaign_id"],)).fetchone()
                if not draft:
                    c.execute("UPDATE automation_enrollments SET state='paused' WHERE id=?",(job["id"],))
                    outcome["paused"]+=1
                    continue
                c.execute("""INSERT OR IGNORE INTO automation_simulations
                   (enrollment_id,step_id,email,campaign_id,subject)
                   VALUES(?,?,?,?,?)""",(job["id"],step["id"],job["email"],
                                          step["campaign_id"],draft["subject"]))
                next_due=now
                outcome["simulated"]+=1
            has_more=c.execute("SELECT 1 FROM automation_steps WHERE journey_id=? AND position=?",
                              (job["journey_id"],next_pos)).fetchone()
            state="queued" if has_more else "completed"
            c.execute("""UPDATE automation_enrollments
                SET next_position=?,due_at=?,state=? WHERE id=?""",
                (next_pos,next_due,state,job["id"]))
            if state=="completed":outcome["completed"]+=1
    return outcome

def register_automation(app,db):
    initialize(db)

    @app.get("/automations")
    def automations():
        with db() as c:
            journeys=c.execute("""SELECT j.*,COUNT(DISTINCT s.id) steps
                FROM automation_journeys j LEFT JOIN automation_steps s ON s.journey_id=j.id
                GROUP BY j.id ORDER BY j.id DESC LIMIT 100""").fetchall()
            counts=c.execute("""SELECT journey_id,state,COUNT(*) total
                FROM automation_enrollments GROUP BY journey_id,state""").fetchall()
            campaigns=c.execute("SELECT id,subject FROM campaigns WHERE status='draft' ORDER BY id DESC LIMIT 100").fetchall()
            contacts=c.execute("""SELECT email FROM contacts WHERE consent='opted_in'
                AND email NOT IN (SELECT email FROM suppressions)
                ORDER BY id DESC LIMIT 200""").fetchall()
            steps=c.execute("SELECT * FROM automation_steps ORDER BY journey_id,position").fetchall()
            simulations=c.execute("SELECT COUNT(*) FROM automation_simulations").fetchone()[0]
        return render_template_string("""<!doctype html><html lang="en"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1"><title>Automations · MailNado</title>
            <style>:root{color-scheme:dark}body{background:#081322;color:#eef8ff;font:15px/1.6 system-ui;margin:0}
            main{max-width:1120px;margin:30px auto;padding:20px}
            a{color:#95ccff}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
            section{background:#14253b;border:1px solid #294660;padding:22px;border-radius:17px;margin:0 0 18px}
            input,select,button{padding:11px;border-radius:9px;margin:5px 3px;background:#0c1a2b;color:white;border:1px solid #3a546b}
            button{background:#398cce;border:0;font-weight:700;cursor:pointer}
            .tag{color:#62ecd2}.step{border-left:2px solid #4dc9c7;margin:10px;padding:8px 14px}
            p,small{color:#abc2d4}@media(max-width:760px){.grid{grid-template-columns:1fr}}</style></head><body>
            <main><a href="/">← Dashboard</a><h1>Automation journeys</h1>
            <p>Design sequential steps, enroll opted-in contacts and simulate each
            action. No outbound email is sent by this feature.</p>
            <div class="grid"><section><h2>New journey</h2><form method="post" action="/automations">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <input name="name" required maxlength="120" placeholder="Welcome sequence">
            <label>Enroll trigger <select name="trigger_kind">
            <option value="manual">Manual only</option>
            <option value="confirmed_signup">Confirmed signup (dry run)</option>
            </select></label>
            <button>Create journey</button></form></section>
            <section><h2>Process simulation</h2>
            <p>{{simulations}} email actions simulated. This manual action advances
            at most 100 due enrollments; it does not enable live sending.</p>
            <form method="post" action="/automations/process">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <button>Process due steps</button></form></section></div>
            {% for j in journeys %}<section><h2>{{j.name}}</h2>
            <p><strong class="tag">{{'Active simulation' if j.active else 'Paused'}}</strong>
            · {{j.steps}} steps · Trigger: {{j.trigger_kind}} · Journey {{j.id}}</p>
            {% for s in steps if s.journey_id==j.id %}
            <div class="step">{{s.position}}. {% if s.kind=='wait' %}Wait {{s.wait_minutes}} minutes{% else %}
            Simulate campaign {{s.campaign_id}}{% endif %}</div>{% endfor %}
            <form method="post" action="/automations/{{j.id}}/step">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <select name="kind"><option value="wait">Wait</option><option value="simulate">Simulate campaign</option></select>
            <input name="wait_minutes" type="number" min="1" max="43200" value="60" aria-label="Wait minutes">
            <select name="campaign"><option value="">Choose campaign</option>
            {% for c in campaigns %}<option value="{{c.id}}">{{c.subject}}</option>{% endfor %}</select>
            <button>Add next step</button></form>
            <form method="post" action="/automations/{{j.id}}/toggle">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <button>{{'Pause' if j.active else 'Activate simulation'}}</button></form>
            <form method="post" action="/automations/{{j.id}}/enroll">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <select name="email" required>
            {% for c in contacts %}<option value="{{c.email}}">{{c.email}}</option>{% endfor %}
            </select><button>Enroll eligible contact</button></form>
            {% for count in counts if count.journey_id==j.id %}
            <small>{{count.state}}: {{count.total}} · </small>{% endfor %}
            </section>{% else %}<p>No automation journeys yet.</p>{% endfor %}
            </main></body></html>""",journeys=journeys,counts=counts,campaigns=campaigns,
            contacts=contacts,steps=steps,simulations=simulations)

    @app.post("/automations")
    def create_automation():
        name=request.form.get("name","").strip()
        if not 1<=len(name)<=120:abort(400)
        trigger_kind=request.form.get("trigger_kind","manual")
        if trigger_kind not in ("manual","confirmed_signup"):abort(400)
        with db() as c:
            c.execute("INSERT INTO automation_journeys(name,trigger_kind) VALUES(?,?)",
                      (name,trigger_kind))
        return redirect("/automations",code=303)

    @app.post("/automations/<int:jid>/step")
    def add_automation_step(jid):
        kind=request.form.get("kind","")
        minutes=request.form.get("wait_minutes",type=int)
        campaign=request.form.get("campaign",type=int)
        if kind not in ("wait","simulate"):abort(400)
        if kind=="wait" and (minutes is None or not 1<=minutes<=43200):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            journey=c.execute("SELECT active FROM automation_journeys WHERE id=?",(jid,)).fetchone()
            if not journey:abort(404)
            if journey["active"] or c.execute("SELECT 1 FROM automation_enrollments WHERE journey_id=?",(jid,)).fetchone():
                abort(409,"Pause editing journeys with enrollment history")
            if kind=="simulate" and not c.execute("SELECT 1 FROM campaigns WHERE id=? AND status='draft'",(campaign,)).fetchone():
                abort(400,"Choose an existing draft")
            position=c.execute("SELECT COALESCE(MAX(position),0)+1 FROM automation_steps WHERE journey_id=?",(jid,)).fetchone()[0]
            if position>15:abort(400,"Maximum 15 steps")
            c.execute("INSERT INTO automation_steps(journey_id,position,kind,wait_minutes,campaign_id) VALUES(?,?,?,?,?)",
                      (jid,position,kind,minutes if kind=="wait" else 0,campaign if kind=="simulate" else None))
        return redirect("/automations",code=303)

    @app.post("/automations/<int:jid>/toggle")
    def toggle_automation(jid):
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            journey=c.execute("SELECT active FROM automation_journeys WHERE id=?",(jid,)).fetchone()
            if not journey:abort(404)
            if not journey["active"] and not c.execute("SELECT 1 FROM automation_steps WHERE journey_id=?",(jid,)).fetchone():
                abort(409,"Add at least one step")
            c.execute("UPDATE automation_journeys SET active=? WHERE id=?",(0 if journey["active"] else 1,jid))
        return redirect("/automations",code=303)

    @app.post("/automations/<int:jid>/enroll")
    def enroll_automation(jid):
        email=request.form.get("email","")
        try:enroll(db,jid,email)
        except LookupError:abort(404)
        except PermissionError:abort(409,"Contact has no eligible recorded consent")
        except ValueError:abort(409)
        return redirect("/automations",code=303)

    @app.post("/automations/process")
    def process_automations():
        process_due(db)
        return redirect("/automations",code=303)
