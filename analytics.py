from flask import render_template_string, Response
import csv
import io

def metrics(c):
    return c.execute("""SELECT a.campaign_id, COALESCE(c.subject,'Deleted campaign') AS subject,
        COUNT(*) AS attempts,
        SUM(a.status='accepted') AS accepted,
        SUM(a.status='unknown' OR a.status='attempting') AS uncertain,
        SUM(EXISTS(SELECT 1 FROM provider_events e WHERE e.provider_id=a.provider_id AND e.email=a.email AND e.kind='Delivery')) AS delivered,
        SUM(EXISTS(SELECT 1 FROM provider_events e WHERE e.provider_id=a.provider_id AND e.email=a.email AND e.kind='Bounce')) AS bounced,
        SUM(EXISTS(SELECT 1 FROM provider_events e WHERE e.provider_id=a.provider_id AND e.email=a.email AND e.kind='Complaint')) AS complaints
        FROM live_attempts a LEFT JOIN campaigns c ON c.id=a.campaign_id GROUP BY a.campaign_id ORDER BY a.campaign_id DESC""").fetchall()

def register_analytics(app,db):
    @app.get("/analytics")
    def analytics():
        with db() as c:
            rows=metrics(c)
            contacts=c.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
            eligible=c.execute("SELECT COUNT(*) FROM contacts WHERE consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)").fetchone()[0]
            suppressed=c.execute("SELECT COUNT(*) FROM suppressions").fetchone()[0]
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Analytics · MailNado</title><style>body{font:16px system-ui;background:#0b1020;color:#e6ecff;max-width:1100px;margin:40px auto;padding:20px}a{color:#89b5ff}.cards{display:flex;gap:16px;flex-wrap:wrap}.card{background:#151e32;padding:24px;border-radius:12px;flex:1}table{width:100%;border-collapse:collapse}td,th{padding:12px;text-align:left;border-bottom:1px solid #324158}.scroll{overflow:auto}</style><h1>Campaign analytics</h1><a href="/">Dashboard</a> · <a href="/analytics.csv">Export CSV</a> · <a href="/provider-events">Import provider events</a> · <a href="/engagement">Engagement evidence</a><div class="cards"><div class="card">Contacts<h2>{{contacts}}</h2></div><div class="card">Eligible<h2>{{eligible}}</h2></div><div class="card">Suppressed addresses<h2>{{suppressed}}</h2></div></div><h2>Live campaign outcomes</h2><p>Delivery events reflect imported provider records, not inbox placement. Simulations are excluded. Missing events do not imply failed delivery.</p><div class="scroll"><table><tr><th>Campaign</th><th>Attempts</th><th>Accepted</th><th>Delivered</th><th>Bounces</th><th>Complaints</th><th>Uncertain</th></tr>{% for r in rows %}<tr><td>{{r.subject}}</td><td>{{r.attempts}}</td><td>{{r.accepted}}</td><td>{{r.delivered}}</td><td>{{r.bounced}}</td><td>{{r.complaints}}</td><td>{{r.uncertain}}</td></tr>{% else %}<tr><td colspan="7">No live attempts yet.</td></tr>{% endfor %}</table></div></html>""",rows=rows,contacts=contacts,eligible=eligible,suppressed=suppressed)
    @app.get("/analytics.csv")
    def analytics_csv():
        with db() as c:
            rows=metrics(c)
        out=io.StringIO()
        writer=csv.writer(out)
        writer.writerow(["campaign_id","subject","attempts","accepted","uncertain","delivered","bounced","complaints"])
        for r in rows:
            values=list(r)
            if isinstance(values[1],str) and (values[1].lstrip().startswith(("=","+","-","@")) or values[1].lstrip(" ").startswith(("\t","\r","\n"))):
                values[1]="'"+values[1]
            writer.writerow(values)
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=mailnado-analytics.csv"})
