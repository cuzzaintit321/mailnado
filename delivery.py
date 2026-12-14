"""Persistent dry-run campaign processing. Never transmits email."""
from flask import request, redirect, abort, render_template_string, session

def register_delivery(app, db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS simulation_runs(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            subject TEXT NOT NULL, body TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS simulation_jobs(
            id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL,
            email TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
            UNIQUE(run_id,email)
        );
        """)
    @app.post("/campaigns/<int:campaign>/simulate")
    def simulate(campaign):
        group=request.form.get("audience",type=int)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            draft=c.execute("SELECT * FROM campaigns WHERE id=? AND status='draft'",(campaign,)).fetchone()
            if not draft: abort(404)
            if group is not None and not c.execute("SELECT 1 FROM audiences WHERE id=?",(group,)).fetchone(): abort(404)
            run=c.execute("INSERT INTO simulation_runs(campaign_id,subject,body) VALUES(?,?,?)",(campaign,draft["subject"],draft["body"])).lastrowid
            c.execute("""INSERT INTO simulation_jobs(run_id,email)
                SELECT ?,email FROM contacts WHERE consent='opted_in'
                AND email NOT IN (SELECT email FROM suppressions)
                AND (? IS NULL OR id IN (SELECT contact_id FROM audience_members WHERE audience_id=?))""",(run,group,group))
        return redirect("/delivery")
    @app.post("/delivery/process")
    def process_simulations():
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("""UPDATE simulation_jobs SET status=CASE WHEN
                EXISTS(SELECT 1 FROM contacts WHERE contacts.email=simulation_jobs.email AND consent='opted_in')
                AND NOT EXISTS(SELECT 1 FROM suppressions WHERE suppressions.email=simulation_jobs.email)
                THEN 'simulated' ELSE 'suppressed' END
                WHERE id IN (SELECT id FROM simulation_jobs WHERE status='queued' ORDER BY id LIMIT 500)""")
        return redirect("/delivery")
    @app.get("/delivery")
    def delivery():
        with db() as c:
            runs=c.execute("""SELECT r.id,r.subject,r.created_at,
                COUNT(j.id) AS total,
                SUM(CASE WHEN j.status='queued' THEN 1 ELSE 0 END) AS queued,
                SUM(CASE WHEN j.status='simulated' THEN 1 ELSE 0 END) AS simulated,
                SUM(CASE WHEN j.status='suppressed' THEN 1 ELSE 0 END) AS suppressed
                FROM simulation_runs r LEFT JOIN simulation_jobs j ON r.id=j.run_id
                GROUP BY r.id ORDER BY r.id DESC LIMIT 100""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Delivery · MailNado</title><style>body{background:#0b1020;color:#e6ecff;font:16px system-ui;max-width:1000px;margin:40px auto;padding:20px}a{color:#89b5ff}table{width:100%;border-collapse:collapse}td,th{padding:12px;border-bottom:1px solid #324158;text-align:left}button{padding:12px;background:#4a7efd;color:white;border:0;border-radius:8px}</style><h1>Delivery simulations</h1><a href="/">Dashboard</a><p>No emails are transmitted. Processing checks current consent and suppression status again.</p><form method="post" action="/delivery/process"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Process next 500 queued jobs</button></form><table><tr><th>Campaign</th><th>Total</th><th>Queued</th><th>Simulated</th><th>Suppressed</th></tr>{% for r in runs %}<tr><td>{{r.subject}}</td><td>{{r.total}}</td><td>{{r.queued}}</td><td>{{r.simulated}}</td><td>{{r.suppressed}}</td></tr>{% endfor %}</table></html>""",runs=runs)
