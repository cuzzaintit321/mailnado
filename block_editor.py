"""Safe email block composer and HTML export. Approved SES queues may snapshot blocks.

No draft block edit changes an already prepared queue; HTML is added only after
explicit operator approval. Plain text remains the accessible fallback.
"""
import re
from html import escape
from urllib.parse import urlsplit
from flask import abort, redirect, render_template_string, request, Response

COLORS = {"ocean":"#2fd0c8","blue":"#447deb","violet":"#9270ef"}
KINDS = {"heading","text","button","divider"}
def valid_url(url):
    if not url or len(url)>2048 or any(ord(c)<33 for c in url):
        return False
    p=urlsplit(url)
    return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password

def valid_block(kind, text, url):
    if kind not in KINDS:raise ValueError("Invalid block")
    if len(text)>1500:raise ValueError("Block text too long")
    if kind in ("heading","button") and not text.strip():raise ValueError("Text required")
    if kind=="button" and not valid_url(url):raise ValueError("Button requires an HTTPS URL")
    if kind=="divider":return "divider","",""
    return kind,text.strip(),url if kind=="button" else ""

def render_blocks(blocks, subject, theme="ocean", footer=None):
    color=COLORS.get(theme)
    if not color:raise ValueError("Invalid theme")
    rows=[]
    for row in blocks:
        kind,text,url=valid_block(row["kind"],row["text"],row["url"])
        label=escape(text).replace("\n","<br>")
        if kind=="heading":
            content='<h2 style="font-size:27px;color:#172536;line-height:1.2;margin:0">'+label+'</h2>'
        elif kind=="text":
            content='<p style="font-size:16px;line-height:1.7;color:#33465c;margin:0">'+label+'</p>'
        elif kind=="divider":
            content='<hr style="border:0;border-top:1px solid #d8e5e9;margin:0">'
        else:
            content=('<a href="'+escape(url,quote=True)+'" style="display:inline-block;'
                    'padding:13px 22px;background:'+color+';color:#062532;'
                    'border-radius:9px;text-decoration:none;font-weight:700">'+label+'</a>')
        rows.append('<tr><td style="padding:14px 26px">'+content+'</td></tr>')
    if not rows:rows=['<tr><td style="padding:28px;color:#64748b">Add a content block to begin.</td></tr>']
    title=escape(subject)
    if footer is None:
        footer_html=("Preview only. Sender identity, legal address, unsubscribe and "
                     "provider configuration are required for live campaign delivery.")
    else:
        address=footer["address"]
        unsubscribe=footer["unsubscribe"]
        if not isinstance(address,str) or not address.strip() or not valid_url(unsubscribe):
            raise ValueError("Live HTML footer requires address and HTTPS unsubscribe")
        footer_html=(escape(address).replace("\n","<br>")+
                     '<br><a href="'+escape(unsubscribe,quote=True)+
                     '" style="color:#155e75">Unsubscribe</a>')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
            '<body style="background:#e9eef5;font-family:Arial,Helvetica,sans-serif;margin:0;padding:25px 8px">'
            '<table role="presentation" style="border-collapse:collapse;max-width:640px;width:100%;'
            'margin:0 auto;background:#fff;border-radius:14px" align="center">'
            '<tr><td style="padding:25px;background:#14283e;color:white;font-size:20px;font-weight:bold">'
            'Mail<span style="color:'+color+'">Nado</span></td></tr>'
            '<tr><td style="padding:22px 26px 8px"><h1 style="color:#14283e;font-size:30px;'
            'line-height:1.2;margin:0">'+title+'</h1></td></tr>'
            +''.join(rows)+
            '<tr><td style="padding:24px 26px;color:#64748b;font-size:12px">'+
            footer_html+'</td></tr></table></body></html>')

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS email_blocks(
            id INTEGER PRIMARY KEY, campaign_id INTEGER NOT NULL,
            position INTEGER NOT NULL,kind TEXT NOT NULL,
            text TEXT NOT NULL DEFAULT '',url TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS idx_email_blocks_campaign
            ON email_blocks(campaign_id,position,id);
        CREATE TABLE IF NOT EXISTS email_block_themes(
            campaign_id INTEGER PRIMARY KEY, theme TEXT NOT NULL DEFAULT 'ocean');
        """)

def register_block_editor(app,db):
    initialize(db)
    def fetch(campaign):
        with db() as c:
            draft=c.execute("SELECT id,subject,status FROM campaigns WHERE id=?",(campaign,)).fetchone()
            if not draft:abort(404)
            items=c.execute("SELECT * FROM email_blocks WHERE campaign_id=? ORDER BY position,id",(campaign,)).fetchall()
            selected=c.execute("SELECT theme FROM email_block_themes WHERE campaign_id=?",(campaign,)).fetchone()
        return draft,items,selected["theme"] if selected else "ocean"
    @app.get("/campaigns/<int:campaign>/blocks")
    def block_editor(campaign):
        draft,items,theme=fetch(campaign)
        html=render_blocks(items,draft["subject"],theme)
        return render_template_string("""<!doctype html><html lang="en"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Block editor · MailNado</title><style>
            :root{color-scheme:dark}body{margin:0;background:#0b1323;color:#ebf5ff;font:15px/1.6 system-ui}
            a{color:#a6d4ff}.shell{max-width:1300px;margin:28px auto;padding:18px}
            .grid{display:grid;grid-template-columns:1fr 1.2fr;gap:18px}
            section{background:#15233a;border:1px solid #293f5a;padding:22px;border-radius:18px;margin-bottom:16px}
            .item{background:#101e31;border:1px solid #30445d;border-radius:12px;margin:12px 0;padding:14px}
            input,textarea,select,button{font:inherit;padding:10px;border-radius:9px;margin:5px 0}
            input,textarea,select{background:#091a2c;border:1px solid #39516a;color:white;max-width:100%}
            textarea{width:100%;min-height:100px}
            button{background:#387bda;color:white;border:0;font-weight:700;cursor:pointer}
            .danger{background:#673d4d}iframe{width:100%;min-height:750px;background:white;border:0;border-radius:12px}
            small{color:#9bb3cd}form{margin:7px 0}
            @media(max-width:850px){.grid{grid-template-columns:1fr}iframe{min-height:550px}}</style></head>
            <body><main class="shell"><a href="/">← Dashboard</a>
            <h1>Block email editor</h1><p>Build a responsive HTML newsletter from safe components.
            This editor previews and exports HTML. Preparing a new campaign queue snapshots its saved blocks.\n            Only an explicitly approved live queue may deliver that HTML alongside the plain-text body;\n            later edits never alter a queued campaign.</p>
            <div class="grid"><div>
            <section><h2>{{draft.subject}}</h2><p>Drag-free block composition with move controls.</p>
            <form method="post" action="/campaigns/{{draft.id}}/blocks/theme">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Accent theme <select name="theme">
            {% for key in themes %}<option value="{{key}}" {% if key==theme %}selected{% endif %}>{{key|title}}</option>{% endfor %}
            </select></label><button>Apply</button></form>
            {% for block in items %}<div class="item"><strong>{{loop.index}}. {{block.kind|title}}</strong>
            <p>{{block.text[:180]}}</p>{% if block.url %}<small>{{block.url}}</small>{% endif %}
            <form method="post" action="/campaigns/{{draft.id}}/blocks/{{block.id}}/move">
              <input type="hidden" name="csrf" value="{{session.csrf}}">
              <button name="direction" value="up" aria-label="Move block up">↑</button>
              <button name="direction" value="down" aria-label="Move block down">↓</button></form>
            <form method="post" action="/campaigns/{{draft.id}}/blocks/{{block.id}}/delete">
              <input type="hidden" name="csrf" value="{{session.csrf}}">
              <button class="danger">Delete block</button></form></div>{% endfor %}
            </section><section><h2>Add content block</h2>
            <form method="post" action="/campaigns/{{draft.id}}/blocks">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Block type <select name="kind">
            <option value="heading">Heading</option><option value="text">Text paragraph</option>
            <option value="button">Call-to-action button</option><option value="divider">Divider</option></select></label>
            <p><label>Text<textarea name="text" maxlength="1500" placeholder="Your content..."></textarea></label></p>
            <p><label>Button URL (HTTPS)<input type="url" name="url" maxlength="2048"
            placeholder="https://example.com"></label></p><button>Add block</button></form></section></div>
            <section><h2>Email preview</h2>
            <p><a href="/campaigns/{{draft.id}}/blocks/export">Export safe HTML</a></p>
            <iframe title="Sandboxed newsletter preview" sandbox srcdoc="{{html}}"></iframe>
            </section></div></main></body></html>""",
            draft=draft,items=items,theme=theme,themes=COLORS,html=html)

    @app.post("/campaigns/<int:campaign>/blocks")
    def add_block(campaign):
        draft,items,_=fetch(campaign)
        if draft["status"]!="draft":abort(409)
        if len(items)>=40:abort(400,"Maximum 40 blocks")
        try:kind,text,url=valid_block(request.form.get("kind",""),
                                   request.form.get("text",""),request.form.get("url",""))
        except ValueError as e:abort(400,str(e))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM campaigns WHERE id=? AND status='draft'",(campaign,)).fetchone():
                abort(409)
            pos=c.execute("SELECT COALESCE(MAX(position),0)+1 FROM email_blocks WHERE campaign_id=?",(campaign,)).fetchone()[0]
            c.execute("INSERT INTO email_blocks(campaign_id,position,kind,text,url) VALUES(?,?,?,?,?)",
                      (campaign,pos,kind,text,url))
        return redirect(f"/campaigns/{campaign}/blocks",code=303)

    @app.post("/campaigns/<int:campaign>/blocks/theme")
    def block_theme(campaign):
        draft,_,_=fetch(campaign)
        if draft["status"]!="draft":abort(409)
        theme=request.form.get("theme")
        if theme not in COLORS:abort(400)
        with db() as c:
            c.execute("""INSERT INTO email_block_themes(campaign_id,theme) VALUES(?,?)
                ON CONFLICT(campaign_id) DO UPDATE SET theme=excluded.theme""",(campaign,theme))
        return redirect(f"/campaigns/{campaign}/blocks",code=303)

    @app.post("/campaigns/<int:campaign>/blocks/<int:bid>/delete")
    def delete_block(campaign,bid):
        draft,_,_=fetch(campaign)
        if draft["status"]!="draft":abort(409)
        with db() as c:
            r=c.execute("DELETE FROM email_blocks WHERE campaign_id=? AND id=?",(campaign,bid))
            if not r.rowcount:abort(404)
        return redirect(f"/campaigns/{campaign}/blocks",code=303)

    @app.post("/campaigns/<int:campaign>/blocks/<int:bid>/move")
    def move_block(campaign,bid):
        draft,_,_=fetch(campaign)
        if draft["status"]!="draft":abort(409)
        direction=request.form.get("direction")
        if direction not in ("up","down"):abort(400)
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            blocks=c.execute("SELECT id FROM email_blocks WHERE campaign_id=? ORDER BY position,id",(campaign,)).fetchall()
            ids=[b["id"] for b in blocks]
            if bid not in ids:abort(404)
            pos=ids.index(bid)
            other=pos-1 if direction=="up" else pos+1
            if 0<=other<len(ids):
                ids[pos],ids[other]=ids[other],ids[pos]
                c.executemany("UPDATE email_blocks SET position=? WHERE id=?",
                              [(i+1,id_) for i,id_ in enumerate(ids)])
        return redirect(f"/campaigns/{campaign}/blocks",code=303)

    @app.get("/campaigns/<int:campaign>/blocks/export")
    def export_blocks(campaign):
        draft,items,theme=fetch(campaign)
        body=render_blocks(items,draft["subject"],theme)
        return Response(body,mimetype="text/html",headers={
            "Content-Disposition":f"attachment; filename=mailnado-campaign-{campaign}.html",
            "Content-Security-Policy":"sandbox",
            "X-Content-Type-Options":"nosniff"})
