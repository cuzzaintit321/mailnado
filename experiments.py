"""Subject-line A/B experiments with reproducible recipient assignment.

Does not infer winners from provider acceptance; no invented open or click metrics.
"""
import hashlib
from flask import abort, redirect, render_template_string, request

def variant_for(campaign_id, email):
    identifier=f"{campaign_id}:{email.strip().lower()}".encode("utf-8")
    return "A" if hashlib.blake2b(identifier, digest_size=8).digest()[0] & 1 == 0 else "B"

def initialize(db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS subject_experiments(
           campaign_id INTEGER PRIMARY KEY,subject_b TEXT NOT NULL,
           created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")

def register_experiments(app,db):
    initialize(db)

    @app.route("/experiments",methods=["GET","POST"])
    def experiments():
        if request.method=="POST":
            campaign=request.form.get("campaign",type=int)
            alt=request.form.get("subject_b","").strip()
            if campaign is None or not 1<=len(alt)<=200 or "\n" in alt or "\r" in alt:abort(400)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                row=c.execute("SELECT subject,status FROM campaigns WHERE id=?",(campaign,)).fetchone()
                if not row or row["status"]!="draft":abort(404)
                if alt==row["subject"]:abort(400,"Subject alternatives must differ")
                if c.execute("SELECT 1 FROM campaign_queues WHERE campaign_id=?",(campaign,)).fetchone():
                    abort(409,"Cannot change experiment after recipient queue preparation")
                c.execute("""INSERT INTO subject_experiments(campaign_id,subject_b) VALUES(?,?)
                  ON CONFLICT(campaign_id) DO UPDATE SET subject_b=excluded.subject_b""",(campaign,alt))
            return redirect("/experiments",code=303)
        with db() as c:
            campaigns=c.execute("""SELECT c.id,c.subject,e.subject_b FROM campaigns c
                 LEFT JOIN subject_experiments e ON e.campaign_id=c.id
                 WHERE c.status='draft' ORDER BY c.id DESC LIMIT 100""").fetchall()
            results=c.execute("""SELECT q.campaign_id,q.subject,q.state,j.variant,
                COUNT(*) AS total,SUM(j.state='accepted') AS accepted,
                SUM(j.state='delivered') AS delivered,
                SUM(j.state IN ('bounced','complained')) AS adverse
                FROM campaign_jobs j JOIN campaign_queues q ON q.id=j.queue_id
                WHERE j.variant IN ('A','B')
                GROUP BY q.id,j.variant ORDER BY q.id DESC,j.variant""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>A/B tests · MailNado</title><style>
        body{font:15px/1.6 system-ui;background:#0b1020;color:#eef5ff;max-width:950px;margin:30px auto;padding:20px}
        section{background:#152238;border:1px solid #2f4560;border-radius:15px;padding:22px;margin:18px 0}
        a{color:#9bc6ff}input,button,select{padding:11px;border-radius:8px;margin:5px}
        input,select{background:#0e1a2d;color:white;border:1px solid #354961}
        button{background:#367bf0;color:#fff;border:0}table{width:100%;border-collapse:collapse}
        th,td{padding:10px;border-bottom:1px solid #314159;text-align:left}
        </style><h1>Subject-line A/B experiments</h1><a href="/">Dashboard</a> · <a href="/campaign-queue">Campaign queue</a>
        <section><p>Create a subject B for a campaign. When you prepare an opted-in
        recipient queue, MailNado assigns each contact to A or B deterministically
        and saves the choice. Experiments cannot change after queue preparation.</p>
        <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <select name="campaign" required>{% for d in campaigns %}
        <option value="{{d.id}}">{{d.subject}}</option>{% endfor %}</select>
        <input name="subject_b" required maxlength="200" placeholder="Alternative subject (B)">
        <button>Save subject B</button></form></section>
        <section><h2>Prepared experiments</h2>
        <p>Counts below describe queue and provider events, not statistically
        significant winners. No open or click tracking is implemented.</p>
        <table><tr><th>Campaign</th><th>Variant</th><th>Recipients</th>
        <th>Accepted</th><th>Delivered</th><th>Bounces/complaints</th></tr>
        {% for r in results %}<tr><td>{{r.subject}}</td><td>{{r.variant}}</td>
        <td>{{r.total}}</td><td>{{r.accepted or 0}}</td><td>{{r.delivered or 0}}</td>
        <td>{{r.adverse or 0}}</td></tr>{% else %}
        <tr><td colspan="6">No A/B recipient queues prepared.</td></tr>{% endfor %}
        </table></section></html>""",campaigns=campaigns,results=results)
