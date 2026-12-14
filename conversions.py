"""Operator-imported conversion attribution, without pixels or public tracking.

Conservative exact matching against previously accepted campaign-recipient SES
attempts. Records reflect operator-supplied evidence, not verified sales.
"""
import csv
import io
import re
from datetime import datetime,timezone
from flask import abort,redirect,render_template_string,request

COLUMNS={"event_id","provider_id","email","converted_at","event_name"}
EVENT=re.compile(r"^[a-z][a-z0-9_-]{0,39}$")

def validate(record,now=None):
    now=now or datetime.now(timezone.utc)
    eid=record.get("event_id","").strip()
    provider=record.get("provider_id","").strip()
    email=record.get("email","").strip().lower()
    stamp=record.get("converted_at","").strip()
    name=record.get("event_name","").strip().lower()
    if (not 1<=len(eid)<=128 or not 1<=len(provider)<=255
            or not 3<=len(email)<=254 or "@" not in email
            or not EVENT.fullmatch(name)):
        raise ValueError("Invalid conversion fields")
    if len(stamp)!=20 or not stamp.endswith("Z"):
        raise ValueError("converted_at requires UTC ISO 8601 timestamp")
    try:when=datetime.strptime(stamp,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:raise ValueError("Invalid conversion timestamp") from exc
    if when>now:
        raise ValueError("Future conversions are not accepted")
    return eid,provider,email,stamp,name

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS conversion_events(
            event_id TEXT PRIMARY KEY,
            campaign_id INTEGER NOT NULL,
            provider_id TEXT NOT NULL,
            email TEXT NOT NULL,
            event_name TEXT NOT NULL,
            converted_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'operator_csv',
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS idx_conversions_campaign
            ON conversion_events(campaign_id,event_name);
        """)

def import_csv(db,content):
    if len(content.encode("utf-8"))>1024*1024:
        raise ValueError("CSV maximum 1 MB")
    reader=csv.DictReader(io.StringIO(content))
    if not reader.fieldnames or set(reader.fieldnames)!=COLUMNS:
        raise ValueError("CSV requires event_id,provider_id,email,converted_at,event_name")
    rows=[]
    for row in reader:
        if len(rows)>=1000:raise ValueError("Maximum 1000 events")
        rows.append(validate(row))
    imported=unmatched=duplicates=0
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        for eid,provider,email,stamp,name in rows:
            delivery=c.execute("""SELECT campaign_id FROM live_attempts
                WHERE provider_id=? AND lower(email)=? AND status='accepted'""",
                (provider,email)).fetchone()
            if not delivery:
                unmatched+=1
                continue
            original=c.execute("SELECT provider_id,email,event_name FROM conversion_events WHERE event_id=?",(eid,)).fetchone()
            if original:
                if (original["provider_id"],original["email"],original["event_name"])!=(provider,email,name):
                    raise ValueError("Conflicting conversion event ID")
                duplicates+=1
                continue
            c.execute("""INSERT INTO conversion_events
                (event_id,campaign_id,provider_id,email,event_name,converted_at)
                VALUES(?,?,?,?,?,?)""",
                (eid,delivery["campaign_id"],provider,email,name,stamp))
            imported+=1
    return {"imported":imported,"unmatched":unmatched,"duplicates":duplicates}

def summarize(db):
    with db() as c:
        return c.execute("""SELECT e.campaign_id,COALESCE(c.subject,'Deleted campaign') subject,
            e.event_name,COUNT(*) conversions,COUNT(DISTINCT e.email) unique_contacts
            FROM conversion_events e LEFT JOIN campaigns c ON c.id=e.campaign_id
            GROUP BY e.campaign_id,e.event_name
            ORDER BY e.campaign_id DESC,e.event_name LIMIT 200""").fetchall()

def register_conversions(app,db):
    initialize(db)
    @app.route("/conversions",methods=["GET","POST"])
    def conversions():
        if request.method=="POST":
            upload=request.files.get("csv")
            if upload is None:abort(400,"CSV required")
            try:result=import_csv(db,upload.read(1024*1024+1).decode("utf-8-sig"))
            except (UnicodeError,ValueError) as exc:abort(400,str(exc))
            return redirect("/conversions?imported={}&duplicates={}&unmatched={}".format(
                result["imported"],result["duplicates"],result["unmatched"]),code=303)
        return render_template_string("""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Conversions · MailNado</title><style>
        :root{color-scheme:dark}body{background:#091424;color:#eef6ff;margin:0;font:15px/1.65 system-ui}
        main{max-width:980px;margin:35px auto;padding:20px}
        section{background:#14243b;border:1px solid #2c4963;border-radius:16px;padding:24px;margin:18px 0}
        a{color:#9ccaff}input,button{padding:10px;border-radius:9px}
        button{background:#387fd5;color:white;border:0;font-weight:700}
        table{border-collapse:collapse;width:100%}td,th{padding:12px;border-bottom:1px solid #2b4059;text-align:left}
        p{color:#abbfd1}</style></head><body><main><a href="/">← Dashboard</a>
        <h1>Conversion attribution</h1>
        <section><h2>Import campaign conversion evidence</h2>
        <p>CSV must contain <code>event_id,provider_id,email,converted_at,event_name</code>.
        Each row must match a recorded accepted SES recipient and provider ID.
        Use stable event IDs to prevent double counting. Event names accept letters,
        digits, hyphens, and underscores. Import is operator-only.</p>
        <p>These are operator-supplied attributions, not independently verified
        purchases or revenue. There is no public tracking pixel, conversion webhook
        or automatic integration.</p>
        {% if imported is not none %}<p role="status">Imported {{imported}},
        duplicates {{duplicates}}, unmatched {{unmatched}}.</p>{% endif %}
        <form method="post" enctype="multipart/form-data">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <input name="csv" type="file" accept=".csv,text/csv" required>
        <button>Import conversion CSV</button></form></section>
        <section><h2>Reported conversion outcomes</h2><div style="overflow-x:auto"><table>
        <tr><th>Campaign</th><th>Event</th><th>Conversions</th><th>Unique contacts</th></tr>
        {% for r in rows %}<tr><td>{{r.subject}}</td><td>{{r.event_name}}</td>
        <td>{{r.conversions}}</td><td>{{r.unique_contacts}}</td></tr>{% else %}
        <tr><td colspan="4">No imported conversion records.</td></tr>{% endfor %}
        </table></div></section></main></body></html>""",
        rows=summarize(db),imported=request.args.get("imported",type=int),
        duplicates=request.args.get("duplicates",type=int),
        unmatched=request.args.get("unmatched",type=int))
