"""Opt-in, bounded SES campaign pilot. No automatic live sending."""
import os
import secrets
from deployment_security import valid_public_base_url
from email.message import EmailMessage
from flask import request, abort, render_template_string, redirect

def register_live(app, db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS live_attempts(
            campaign_id INTEGER NOT NULL, email TEXT NOT NULL,
            status TEXT NOT NULL, provider_id TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(campaign_id,email))""")
    def settings():
        base=os.getenv("PUBLIC_BASE_URL","").rstrip("/")
        sender=os.getenv("SES_FROM","")
        address=os.getenv("SENDER_POSTAL_ADDRESS","")
        enabled=(os.getenv("LIVE_PILOT_ENABLED")=="1"
                 and bool(sender and address and os.getenv("AWS_REGION"))
                 and valid_public_base_url(base))
        return enabled,base,sender,address
    @app.get("/live")
    def live_dashboard():
        enabled,*_=settings()
        with db() as c:
            drafts=c.execute("SELECT id,subject FROM campaigns WHERE status='draft' ORDER BY id DESC LIMIT 100").fetchall()
            results=c.execute("SELECT campaign_id,status,COUNT(*) AS total FROM live_attempts GROUP BY campaign_id,status").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Live pilot</title><h1>Live delivery pilot</h1><a href="/">Dashboard</a><p>{{ 'Enabled' if enabled else 'Disabled' }}. One explicitly selected, opted-in recipient per request; maximum 10 attempts per UTC day. Accepted does not mean delivered.</p>{% if enabled %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><select name="campaign">{% for d in drafts %}<option value="{{d.id}}">{{d.subject}}</option>{% endfor %}</select><input type="email" name="email" required><label><input type="checkbox" name="confirm" value="yes" required>Send one real email</label><button>Send</button></form>{% endif %}{% for r in results %}<p>Campaign {{r.campaign_id}}: {{r.status}} — {{r.total}}</p>{% endfor %}</html>""",enabled=enabled,drafts=drafts,results=results)
    @app.post("/live")
    def live_send():
        enabled,base,sender,address=settings()
        if not enabled or request.form.get("confirm")!="yes": abort(403)
        campaign=request.form.get("campaign",type=int)
        email=request.form.get("email","").strip().lower()
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            draft=c.execute("SELECT * FROM campaigns WHERE id=? AND status='draft'",(campaign,)).fetchone()
            if not draft: abort(404)
            if not c.execute("SELECT 1 FROM contacts WHERE email=? AND consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)",(email,)).fetchone(): abort(409,"Recipient not eligible")
            if c.execute("SELECT COUNT(*) FROM live_attempts WHERE date(created_at)=date('now')").fetchone()[0]>=10: abort(429)
            from plan_entitlements import can_claim
            if not can_claim(c):abort(403,"Subscription inactive or monthly limit reached")
            if c.execute("SELECT 1 FROM live_attempts WHERE campaign_id=? AND email=?",(campaign,email)).fetchone(): abort(409,"Already attempted; check provider records")
            token=secrets.token_urlsafe(32)
            c.execute("INSERT INTO unsubscribe_tokens VALUES(?,?)",(token,email))
            c.execute("INSERT INTO live_attempts(campaign_id,email,status) VALUES(?,?,'attempting')",(campaign,email))
        status="unknown"
        provider=""
        try:
            import boto3
            from botocore.config import Config
            msg=EmailMessage()
            msg["From"]=sender
            msg["To"]=email
            msg["Subject"]=draft["subject"]
            link=base+"/unsubscribe/"+token
            msg["List-Unsubscribe"]="<"+base+"/unsubscribe-one-click/"+token+">"
            msg["List-Unsubscribe-Post"]="List-Unsubscribe=One-Click"
            msg.set_content(draft["body"]+"\n\n"+address+"\nUnsubscribe: "+link)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if not c.execute("SELECT 1 FROM contacts WHERE email=? AND consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)",(email,)).fetchone():
                    status="suppressed"
                else:
                    client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
                    response=client.send_email(FromEmailAddress=sender,Destination={"ToAddresses":[email]},Content={"Raw":{"Data":msg.as_bytes()}})
                    provider=response["MessageId"]
                    status="accepted"
        except Exception:
            app.logger.warning("Live pilot attempt failed or outcome uncertain; no automatic retry")
        with db() as c:
            c.execute("UPDATE live_attempts SET status=?,provider_id=? WHERE campaign_id=? AND email=?",(status,provider,campaign,email))
        return redirect("/live")
