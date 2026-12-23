"""Opt-in durable SES queue. Unknown results are never retried automatically."""
import os
import sqlite3
import secrets
import json
from datetime import datetime,timezone
from deployment_security import valid_public_base_url
from email.message import EmailMessage
from flask import abort,redirect,request,render_template_string

def enabled():
    return (os.getenv("LIVE_QUEUE_ENABLED")=="1"
            and valid_public_base_url(os.getenv("PUBLIC_BASE_URL",""))
            and all(os.getenv(k) for k in ("SES_FROM","AWS_REGION","SENDER_POSTAL_ADDRESS")))

def limit():
    try: n=int(os.getenv("LIVE_QUEUE_DAILY_LIMIT","100"))
    except ValueError:return 0
    return n if 1<=n<=1000 else 0

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS campaign_queues(
            id INTEGER PRIMARY KEY,campaign_id INTEGER UNIQUE NOT NULL,
            subject TEXT NOT NULL,body TEXT NOT NULL,scheduled TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending');
        CREATE TABLE IF NOT EXISTS campaign_jobs(
            id INTEGER PRIMARY KEY,queue_id INTEGER NOT NULL,email TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'queued',provider_id TEXT NOT NULL DEFAULT '',
            UNIQUE(queue_id,email));
        CREATE INDEX IF NOT EXISTS campaign_jobs_pick ON campaign_jobs(queue_id,state,id);
        """)
        queue_columns={r["name"] for r in c.execute("PRAGMA table_info(campaign_queues)")}
        if "html_blocks_json" not in queue_columns:
            c.execute("ALTER TABLE campaign_queues ADD COLUMN html_blocks_json TEXT NOT NULL DEFAULT ''")
        if "html_theme" not in queue_columns:
            c.execute("ALTER TABLE campaign_queues ADD COLUMN html_theme TEXT NOT NULL DEFAULT 'ocean'")
        columns={r["name"] for r in c.execute("PRAGMA table_info(campaign_jobs)")}
        if "variant" not in columns:
            c.execute("ALTER TABLE campaign_jobs ADD COLUMN variant TEXT NOT NULL DEFAULT ''")
        if "subject_override" not in columns:
            c.execute("ALTER TABLE campaign_jobs ADD COLUMN subject_override TEXT NOT NULL DEFAULT ''")

def prepare(db,campaign,group=None,now=None):
    now=now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        draft=c.execute("SELECT * FROM campaigns WHERE id=? AND status='draft'",(campaign,)).fetchone()
        if draft is None:raise LookupError("Draft not found")
        if group is not None and not c.execute("SELECT 1 FROM audiences WHERE id=?",(group,)).fetchone():
            raise LookupError("Audience not found")
        scheduled=draft["scheduled"] or now
        try:datetime.strptime(scheduled,"%Y-%m-%dT%H:%M")
        except ValueError as exc:raise ValueError("Bad scheduled UTC date") from exc
        # Snapshot email blocks at preparation. Later draft edits cannot change sends.
        from block_editor import render_blocks
        blocks=[dict(kind=b["kind"],text=b["text"],url=b["url"])
                for b in c.execute("""SELECT kind,text,url FROM email_blocks
                    WHERE campaign_id=? ORDER BY position,id""",(campaign,))]
        if len(blocks)>40:
            raise ValueError("Too many email blocks")
        theme_row=c.execute("SELECT theme FROM email_block_themes WHERE campaign_id=?",
                            (campaign,)).fetchone()
        theme=theme_row["theme"] if theme_row else "ocean"
        if blocks:
            render_blocks(blocks,draft["subject"],theme)
        queue=c.execute("""INSERT INTO campaign_queues(
            campaign_id,subject,body,scheduled,html_blocks_json,html_theme)
            VALUES(?,?,?,?,?,?)""",
            (campaign,draft["subject"],draft["body"],scheduled,
             json.dumps(blocks) if blocks else "",theme)).lastrowid
        c.execute("""INSERT INTO campaign_jobs(queue_id,email) SELECT ?,email FROM contacts
                   WHERE consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)
                   AND (? IS NULL OR id IN (SELECT contact_id FROM audience_members WHERE audience_id=?))""",
                  (queue,group,group))
        experiment=c.execute("SELECT subject_b FROM subject_experiments WHERE campaign_id=?",
                             (campaign,)).fetchone()
        if experiment:
            from experiments import variant_for
            jobs=c.execute("SELECT id,email FROM campaign_jobs WHERE queue_id=?",(queue,)).fetchall()
            c.executemany("UPDATE campaign_jobs SET variant=?,subject_override=? WHERE id=?",
                ((v, experiment["subject_b"] if v=="B" else draft["subject"], j["id"])
                 for j in jobs for v in [variant_for(campaign,j["email"])]))
        return queue

def approve(db,qid):
    if not enabled() or not limit():raise PermissionError("Live queue disabled")
    from plan_entitlements import allowance
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if allowance(c)==0:raise PermissionError("Subscription unavailable or plan limit missing")
        if c.execute("UPDATE campaign_queues SET state='approved' WHERE id=? AND state='pending'",(qid,)).rowcount!=1:
            raise ValueError("Not pending")

def cancel(db,qid):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("UPDATE campaign_queues SET state='cancelled' WHERE id=? AND state IN ('pending','approved')",(qid,)).rowcount!=1:
            raise ValueError("Not cancellable")
        c.execute("UPDATE campaign_jobs SET state='cancelled' WHERE queue_id=? AND state='queued'",(qid,))

def eligible(c,email):
    return bool(c.execute("""SELECT 1 FROM contacts WHERE email=? AND consent='opted_in'
                 AND email NOT IN (SELECT email FROM suppressions)""",(email,)).fetchone())

def claim(db,now=None):
    if not enabled() or not limit():return None
    now=now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT COUNT(*) FROM live_attempts WHERE date(created_at)=date('now')").fetchone()[0]>=limit():
            return None
        from plan_entitlements import can_claim
        if not can_claim(c):
            return None  # No paid entitlement or monthly quota exhausted
        row=c.execute("""SELECT j.id,j.email,j.queue_id,q.campaign_id,
                      COALESCE(NULLIF(j.subject_override,''),q.subject) AS subject,
                      q.body,q.html_blocks_json,q.html_theme
                      FROM campaign_jobs j JOIN campaign_queues q ON j.queue_id=q.id
                      WHERE j.state='queued' AND q.state='approved' AND q.scheduled<=?
                      ORDER BY q.scheduled,j.id LIMIT 1""",(now,)).fetchone()
        if row is None:return None
        job=dict(row)
        if not eligible(c,job["email"]):
            c.execute("UPDATE campaign_jobs SET state='suppressed' WHERE id=?",(job["id"],))
            return {"state":"suppressed"}
        if c.execute("SELECT 1 FROM live_attempts WHERE campaign_id=? AND email=?",
                     (job["campaign_id"],job["email"])).fetchone():
            c.execute("UPDATE campaign_jobs SET state='duplicate' WHERE id=?",(job["id"],))
            return {"state":"duplicate"}
        c.execute("INSERT INTO live_attempts(campaign_id,email,status) VALUES(?,?,'attempting')",
                  (job["campaign_id"],job["email"]))
        c.execute("UPDATE campaign_jobs SET state='attempting' WHERE id=?",(job["id"],))
        return {"state":"attempting",**job}

def send_one(db,client,now=None):
    job=claim(db,now)
    if job is None:return None
    if job["state"]!="attempting":return job["state"]
    state="unknown"
    provider=""
    if enabled():
        with db() as c:
            if not eligible(c,job["email"]):state="suppressed"
        if state!="suppressed":
            token=secrets.token_urlsafe(32)
            link=os.environ["PUBLIC_BASE_URL"].rstrip("/")+"/unsubscribe/"+token
            try:
                msg=EmailMessage()
                msg["From"]=os.environ["SES_FROM"]
                msg["To"]=job["email"]
                from personalization import context_for, render
                with db() as c:
                    context=context_for(c,job["email"])
                msg["Subject"]=render(job["subject"],context,header=True)
                msg["List-Unsubscribe"]="<"+os.environ["PUBLIC_BASE_URL"].rstrip("/")+"/unsubscribe-one-click/"+token+">"
                msg["List-Unsubscribe-Post"]="List-Unsubscribe=One-Click"
                msg.set_content(render(job["body"],context)+"\n\n"+os.environ["SENDER_POSTAL_ADDRESS"]+"\nUnsubscribe: "+link)
                if job["html_blocks_json"]:
                    from block_editor import render_blocks
                    blocks=json.loads(job["html_blocks_json"])
                    if not isinstance(blocks,list) or not 1<=len(blocks)<=40:
                        raise ValueError("Invalid immutable HTML snapshot")
                    personalized=[
                        {"kind":b["kind"],"text":render(b["text"],context),"url":b["url"]}
                        for b in blocks]
                    html=render_blocks(personalized,str(msg["Subject"]),job["html_theme"],
                        footer={"address":os.environ["SENDER_POSTAL_ADDRESS"],
                                "unsubscribe":link})
                    if len(html)>150000:
                        raise ValueError("HTML alternative exceeds size limit")
                    msg.add_alternative(html,subtype="html")
                with db() as c:
                    c.execute("INSERT INTO unsubscribe_tokens(token,email) VALUES(?,?)",(token,job["email"]))
                result=client.send_email(FromEmailAddress=os.environ["SES_FROM"],
                           Destination={"ToAddresses":[job["email"]]},
                           Content={"Raw":{"Data":msg.as_bytes()}})
                provider=result["MessageId"]
                if not isinstance(provider,str) or not provider:raise ValueError("Missing message ID")
                state="accepted"
            except Exception:state="unknown"
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE campaign_jobs SET state=?,provider_id=? WHERE id=? AND state='attempting'",
                  (state,provider,job["id"]))
        c.execute("UPDATE live_attempts SET status=?,provider_id=? WHERE campaign_id=? AND email=?",
                  (state,provider,job["campaign_id"],job["email"]))
        if not c.execute("SELECT 1 FROM campaign_jobs WHERE queue_id=? AND state='queued'",
                         (job["queue_id"],)).fetchone():
            c.execute("UPDATE campaign_queues SET state='finished' WHERE id=? AND state='approved'",
                      (job["queue_id"],))
    return state

def reconcile_stale_claims(db, now=None, minimum_age_seconds=900):
    """Safely classify stale 'attempting' claims as unknown.

    A worker might crash *after* provider acceptance but before persisting a
    MessageId. Unknown must never be re-queued, resent, or called 'failed'.
    This reconciliation is explicit and only updates claims older than 15min.
    """
    from datetime import timedelta
    if minimum_age_seconds < 900:
        raise ValueError("Minimum age must be at least 15 minutes")
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(seconds=minimum_age_seconds)).strftime("%Y-%m-%d %H:%M:%S")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute("""SELECT j.id,j.queue_id,q.campaign_id,j.email
            FROM campaign_jobs j JOIN campaign_queues q ON q.id=j.queue_id
            JOIN live_attempts a ON a.campaign_id=q.campaign_id AND a.email=j.email
            WHERE j.state='attempting' AND a.status='attempting'
            AND a.created_at<=? ORDER BY j.id""",(cutoff,)).fetchall()
        for item in rows:
            c.execute("""UPDATE campaign_jobs SET state='unknown' WHERE id=?
                AND state='attempting'""",(item["id"],))
            c.execute("""UPDATE live_attempts SET status='unknown'
                WHERE campaign_id=? AND email=? AND status='attempting'""",
                (item["campaign_id"],item["email"]))
            if not c.execute("""SELECT 1 FROM campaign_jobs
                WHERE queue_id=? AND state='queued'""",(item["queue_id"],)).fetchone():
                c.execute("""UPDATE campaign_queues SET state='finished'
                    WHERE id=? AND state='approved'""",(item["queue_id"],))
        return len(rows)


def register_live_queue(app,db):
    initialize(db)
    @app.get("/campaign-queue")
    def campaign_queue():
        with db() as c:
            campaigns=c.execute("""SELECT id,subject FROM campaigns WHERE status='draft'
                  AND id NOT IN (SELECT campaign_id FROM campaign_queues) ORDER BY id DESC LIMIT 100""").fetchall()
            groups=c.execute("SELECT id,name FROM audiences ORDER BY name").fetchall()
            queues=c.execute("""SELECT q.*,COUNT(j.id) recipients,
                  SUM(j.state='queued') queued,SUM(j.state='accepted') accepted,
                  SUM(j.state='unknown') unknown,
                  SUM(j.state='delivered') delivered,
                  SUM(j.state='bounced' OR j.state='complained') failed FROM campaign_queues q
                  LEFT JOIN campaign_jobs j ON j.queue_id=q.id GROUP BY q.id ORDER BY q.id DESC LIMIT 100""").fetchall()
        with db() as c:
            stale=c.execute("""SELECT COUNT(*) FROM campaign_jobs j
                JOIN campaign_queues q ON q.id=j.queue_id
                JOIN live_attempts a ON a.campaign_id=q.campaign_id AND a.email=j.email
                WHERE j.state='attempting' AND a.status='attempting'
                AND a.created_at <= datetime('now','-15 minutes')""").fetchone()[0]
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Campaign queue · MailNado</title><style>
        body{font:15px/1.6 system-ui;background:#0b1020;color:#eaf1ff;max-width:1000px;margin:32px auto;padding:20px}
        section{background:#152238;border:1px solid #30445d;border-radius:14px;padding:22px;margin:18px 0}
        a{color:#8bc4ff}input,button,select{padding:10px;margin:5px}button{background:#397ff0;color:white;border:0;border-radius:7px}
        table{width:100%;border-collapse:collapse}td,th{border-bottom:1px solid #34425a;padding:10px;text-align:left}
        </style><h1>Scheduled campaign queue</h1><p><a href="/">Dashboard</a> · <a href="/live">Single-recipient pilot</a></p>
        <section><strong>Live sending: {{'Configured' if active else 'Disabled'}}</strong>.
        A dedicated worker, explicit approval, verified SES sender and publicly reachable HTTPS unsubscribe route
        are required before any emails send. Schedule times are UTC. No automatic retry of uncertain outcomes.
        <p>Application daily limit: {{cap}} attempts. Actual SES quota must be verified independently.</p></section>
        <section><h2>Uncertain worker outcomes</h2><p>{{stale}} stale claims older than 15 minutes still have an uncertain provider result. Never retry them automatically.</p>
        {% if stale %}<form method="post" action="/campaign-queue/reconcile-stale">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <label><input type="checkbox" name="confirm" value="yes" required>
        Mark stale claims unknown (no email sent)</label><button>Reconcile uncertainty</button></form>{% endif %}
        </section>
        <section><h2>Prepare eligible recipients</h2>
        <form method="post" action="/campaign-queue/prepare"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <select name="campaign" required>{% for d in campaigns %}<option value="{{d.id}}">{{d.subject}}</option>{% endfor %}</select>
        <select name="audience"><option value="">All consented contacts</option>{% for g in groups %}
        <option value="{{g.id}}">{{g.name}}</option>{% endfor %}</select>
        <button>Prepare queue (no emails sent)</button></form></section>
        <section><h2>Queue status</h2><div style="overflow-x:auto"><table>
        <tr><th>Campaign</th><th>UTC schedule</th><th>State</th><th>Recipients</th><th>Accepted</th><th>Delivered</th><th>Bounced/complained</th><th>Uncertain</th><th>Remaining</th><th>Action</th></tr>
        {% for q in queues %}<tr><td>{{q.subject}}</td><td>{{q.scheduled}}</td><td>{{q.state}}</td>
        <td>{{q.recipients}}</td><td>{{q.accepted or 0}}</td><td>{{q.delivered or 0}}</td><td>{{q.failed or 0}}</td><td>{{q.unknown or 0}}</td><td>{{q.queued or 0}}</td>
        <td>{% if q.state=='pending' and active %}
        <form method="post" action="/campaign-queue/{{q.id}}/approve">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <label><input type="checkbox" name="confirm" value="yes" required>Authorize real email</label>
        <button>Approve</button></form>{% endif %}
        {% if q.state in ('pending','approved') %}<form method="post" action="/campaign-queue/{{q.id}}/cancel">
        <input type="hidden" name="csrf" value="{{session.csrf}}"><button>Cancel unsent</button></form>{% endif %}
        </td></tr>{% endfor %}</table></div></section></html>""",campaigns=campaigns,groups=groups,
        queues=queues,active=enabled() and bool(limit()),cap=limit(),stale=stale)
    @app.post("/campaign-queue/reconcile-stale")
    def campaign_queue_reconcile_stale():
        if request.form.get("confirm")!="yes":abort(403)
        reconcile_stale_claims(db)
        return redirect("/campaign-queue",code=303)

    @app.post("/campaign-queue/prepare")
    def campaign_queue_prepare():
        campaign=request.form.get("campaign",type=int)
        if campaign is None:abort(400)
        try:prepare(db,campaign,request.form.get("audience",type=int))
        except LookupError:abort(404)
        except (ValueError,sqlite3.IntegrityError):abort(409)
        return redirect("/campaign-queue",code=303)
    @app.post("/campaign-queue/<int:qid>/approve")
    def campaign_queue_approve(qid):
        if request.form.get("confirm")!="yes":abort(403)
        try:approve(db,qid)
        except PermissionError:abort(403)
        except ValueError:abort(409)
        return redirect("/campaign-queue",code=303)
    @app.post("/campaign-queue/<int:qid>/cancel")
    def campaign_queue_cancel(qid):
        try:cancel(db,qid)
        except ValueError:abort(409)
        return redirect("/campaign-queue",code=303)
