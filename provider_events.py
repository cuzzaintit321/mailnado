"""Administrator import of trusted SES event exports; no public webhook."""
import json
from flask import request, abort, redirect, render_template_string

def ingest(c, event):
    kind=event.get("eventType",event.get("notificationType"))
    mail=event.get("mail",{})
    provider=mail.get("messageId")
    if kind not in ("Bounce","Complaint","Delivery") or not isinstance(provider,str) or not provider:
        return False
    row=c.execute("SELECT campaign_id,email FROM live_attempts WHERE provider_id=?",(provider,)).fetchone()
    if not row: return False
    email=row["email"]
    if kind=="Bounce":
        bounce=event.get("bounce",{})
        if bounce.get("bounceType")!="Permanent": return False
        recipients=bounce.get("bouncedRecipients",[])
    elif kind=="Complaint":
        recipients=event.get("complaint",{}).get("complainedRecipients",[])
    else:
        recipients=[{"emailAddress":x} for x in event.get("delivery",{}).get("recipients",[])]
    if not any(isinstance(r,dict) and str(r.get("emailAddress","")).lower()==email.lower() for r in recipients): return False
    c.execute("INSERT OR IGNORE INTO provider_events(provider_id,kind,email) VALUES(?,?,?)",(provider,kind,email))
    if kind in ("Bounce","Complaint"):
        c.execute("INSERT OR IGNORE INTO suppressions(email) VALUES(?)",(email,))
        c.execute("UPDATE contacts SET consent='unsubscribed' WHERE email=?",(email,))
    # Preserve the original live_attempts accepted status for existing analytics,
    # while updating campaign queue recipient outcomes when applicable.
    final_state={"Delivery":"delivered","Bounce":"bounced","Complaint":"complained"}[kind]
    c.execute("""UPDATE campaign_jobs SET state=?
        WHERE provider_id=? AND email=? AND state IN ('accepted','delivered')""",
        (final_state,provider,email))
    return True

def register_events(app,db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS provider_events(
            provider_id TEXT NOT NULL,kind TEXT NOT NULL,email TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(provider_id,kind,email))""")
    @app.route("/provider-events",methods=["GET","POST"])
    def provider_events():
        if request.method=="POST":
            try:
                events=json.loads(request.form.get("events",""))
                if not isinstance(events,list) or len(events)>1000 or not all(isinstance(e,dict) for e in events): abort(400)
                with db() as c:
                    c.execute("BEGIN IMMEDIATE")
                    for event in events: ingest(c,event)
            except (ValueError,TypeError,AttributeError): abort(400)
            return redirect(request.path)
        with db() as c:
            counts=c.execute("SELECT kind,COUNT(*) AS total FROM provider_events GROUP BY kind").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Provider events</title><h1>Provider event reporting</h1><a href="/">Dashboard</a><p>Import only trusted SES event exports as a JSON array. Permanent bounces and complaints suppress matched recipients. Unknown message IDs are ignored.</p>{% for r in counts %}<p>{{r.kind}}: {{r.total}}</p>{% endfor %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><textarea name="events" required rows="12" cols="70"></textarea><button>Import events</button></form></html>""",counts=counts)
