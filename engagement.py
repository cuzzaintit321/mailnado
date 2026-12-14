"""Consent-aware engagement reporting from explicitly imported provider evidence.

Open/click events are NOT claimed to be automatically collected or verified.
CSV rows must match a stored provider ID and recipient email. Import is an
authenticated operator action, never a public tracking endpoint.
"""
import csv
import hashlib
import io
from datetime import datetime,timezone
from flask import abort, redirect, render_template_string, request

KINDS={"open","click"}
COLUMNS={"provider_id","email","event_type","occurred_at"}

def canonical(item):
    provider=item.get("provider_id","").strip()
    email=item.get("email","").strip().lower()
    kind=item.get("event_type","").strip().lower()
    happened=item.get("occurred_at","").strip()
    if not provider or len(provider)>255 or not email or len(email)>254 or kind not in KINDS:
        raise ValueError("Bad event")
    if len(happened)!=20 or not happened.endswith("Z"):
        raise ValueError("Use UTC timestamps like 2026-12-14T16:00:00Z")
    try:
        parsed=datetime.strptime(happened,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:raise ValueError("Invalid UTC timestamp") from exc
    if parsed>datetime.now(timezone.utc):
        raise ValueError("Future event timestamps are not accepted")
    return provider,email,kind,happened

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS engagement_events(
          fingerprint TEXT PRIMARY KEY,
          campaign_id INTEGER NOT NULL,
          email TEXT NOT NULL,
          provider_id TEXT NOT NULL,
          kind TEXT NOT NULL CHECK(kind IN ('open','click')),
          occurred_at TEXT NOT NULL,
          source TEXT NOT NULL DEFAULT 'operator_csv',
          imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS idx_engagement_campaign
          ON engagement_events(campaign_id,kind);
        """)

def ingest_csv(db,text):
    if len(text)>1024*1024:
        raise ValueError("CSV must be at most 1 MB")
    reader=csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or set(reader.fieldnames)!=COLUMNS:
        raise ValueError("CSV requires exactly: provider_id,email,event_type,occurred_at")
    events=[]
    for item in reader:
        if len(events)>=1000:
            raise ValueError("Maximum 1,000 events per import")
        events.append(canonical(item))
    matched=0
    duplicates=0
    unmatched=0
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        for provider,email,kind,happened in events:
            row=c.execute("""SELECT campaign_id FROM live_attempts
                WHERE provider_id=? AND lower(email)=? AND provider_id!=''
                AND status IN ('accepted','delivered')""",(provider,email)).fetchone()
            if not row:
                unmatched+=1
                continue
            digest=hashlib.sha256("\x00".join((provider,email,kind,happened)).encode("utf-8")).hexdigest()
            count=c.execute("""INSERT OR IGNORE INTO engagement_events
               (fingerprint,campaign_id,email,provider_id,kind,occurred_at)
               VALUES(?,?,?,?,?,?)""",
               (digest,row["campaign_id"],email,provider,kind,happened)).rowcount
            if count:matched+=1
            else:duplicates+=1
    return {"imported":matched,"duplicates":duplicates,"unmatched":unmatched}

def summaries(db):
    with db() as c:
        return c.execute("""SELECT e.campaign_id,COALESCE(c.subject,'Deleted campaign') subject,
            COUNT(*) events,
            SUM(e.kind='open') opens,
            SUM(e.kind='click') clicks,
            COUNT(DISTINCT CASE WHEN e.kind='open' THEN e.email END) unique_opens,
            COUNT(DISTINCT CASE WHEN e.kind='click' THEN e.email END) unique_clicks
            FROM engagement_events e LEFT JOIN campaigns c ON c.id=e.campaign_id
            GROUP BY e.campaign_id ORDER BY e.campaign_id DESC LIMIT 100""").fetchall()

def register_engagement(app,db):
    initialize(db)
    @app.route("/engagement",methods=["GET","POST"])
    def engagement():
        if request.method=="POST":
            file=request.files.get("csv")
            if file is None:abort(400,"CSV required")
            try:
                text=file.read(1024*1024+1).decode("utf-8-sig")
                result=ingest_csv(db,text)
            except (UnicodeError,ValueError) as exc:abort(400,str(exc))
            # Report only counts; don't expose recipient addresses in the UI.
            return redirect("/engagement?imported={}&duplicates={}&unmatched={}".format(
                result["imported"],result["duplicates"],result["unmatched"]),code=303)
        return render_template_string("""<!doctype html><html lang="en"><head>
            <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Engagement analytics · MailNado</title><style>
            :root{color-scheme:dark}body{background:#0b1324;color:#eaf7ff;font:15px/1.6 system-ui;margin:0}
            main{max-width:1050px;margin:32px auto;padding:22px}
            section{background:#14243a;border:1px solid #2d4560;padding:24px;border-radius:17px;margin:16px 0}
            a{color:#9bd2ff}input,button{padding:12px;font:inherit;border-radius:9px}
            button{background:#3984d4;color:white;border:0;font-weight:700}
            table{width:100%;border-collapse:collapse}td,th{padding:13px;border-bottom:1px solid #31435d;text-align:left}
            p,small{color:#aabfd2}</style></head><body><main>
            <a href="/">← Dashboard</a><h1>Engagement analytics</h1>
            <section><h2>Import provider engagement evidence</h2>
            <p>Upload trusted event exports in CSV format with the exact columns
            <code>provider_id,email,event_type,occurred_at</code>. Types: open or click.
            Timestamps: UTC ISO 8601, for example 2026-12-14T16:00:00Z.
            Events must match a known accepted SES provider ID and recipient email.
            This does not track recipients, rewrite email links, or generate pixels.</p>
            <p>Imported events are operator-supplied, not independently authenticated.
            Opens may include automated privacy or security scanning; clicks may include
            link scanners. These metrics are not verified conversions.</p>
            {% if imported is not none %}<p role="status">Imported: {{imported}};
            duplicates: {{duplicates}}; unmatched: {{unmatched}}.</p>{% endif %}
            <form method="post" enctype="multipart/form-data">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <input type="file" name="csv" accept=".csv,text/csv" required>
            <button>Import up to 1,000 events</button></form></section>
            <section><h2>Reported campaign engagement</h2><div style="overflow-x:auto"><table>
            <tr><th>Campaign</th><th>Total opens</th><th>Unique opens</th>
            <th>Total clicks</th><th>Unique clicks</th></tr>
            {% for r in rows %}<tr><td>{{r.subject}}</td><td>{{r.opens}}</td>
            <td>{{r.unique_opens}}</td><td>{{r.clicks}}</td><td>{{r.unique_clicks}}</td></tr>
            {% else %}<tr><td colspan="5">No imported engagement evidence yet.</td></tr>{% endfor %}
            </table></div></section></main></body></html>""",
            rows=summaries(db),imported=request.args.get("imported",type=int),
            duplicates=request.args.get("duplicates",type=int),
            unmatched=request.args.get("unmatched",type=int))
