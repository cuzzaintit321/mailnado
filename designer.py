import re
from html import escape
from flask import request, abort, redirect, render_template_string, session

def render_email(title, body, brand, color):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("Invalid color")
    paragraphs = "".join("<p>"+escape(p).replace("\n","<br>")+"</p>" for p in body.split("\n\n"))
    return '<!doctype html><html><body style="background:#f3f4f6;font-family:Arial"><table role="presentation" width="100%"><tr><td align="center"><table role="presentation" width="600" style="max-width:100%;background:white"><tr><td style="padding:24px;color:white;background:'+color+'">'+escape(brand)+'</td></tr><tr><td style="padding:32px;color:#222"><h1>'+escape(title)+'</h1>'+paragraphs+'</td></tr><tr><td style="padding:24px;color:#555">Preview only — sender address and unsubscribe link required for delivery.</td></tr></table></td></tr></table></body></html>'

def register_designer(app, db):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS designs(campaign_id INTEGER PRIMARY KEY, brand TEXT NOT NULL, color TEXT NOT NULL)")
    @app.route("/campaigns/<int:campaign>/design", methods=["GET","POST"])
    def design(campaign):
        with db() as c:
            draft=c.execute("SELECT * FROM campaigns WHERE id=?",(campaign,)).fetchone()
            if not draft: abort(404)
            if request.method=="POST":
                brand=request.form.get("brand","").strip()[:120]
                color=request.form.get("color","")
                if not brand or not re.fullmatch(r"#[0-9a-fA-F]{6}",color): abort(400)
                c.execute("INSERT INTO designs VALUES(?,?,?) ON CONFLICT(campaign_id) DO UPDATE SET brand=excluded.brand,color=excluded.color",(campaign,brand,color))
                return redirect(request.path)
            settings=c.execute("SELECT * FROM designs WHERE campaign_id=?",(campaign,)).fetchone()
        brand=settings["brand"] if settings else "MailNado"
        color=settings["color"] if settings else "#2563eb"
        html=render_email(draft["subject"],draft["body"],brand,color)
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Email designer</title><style>body{font:16px system-ui;background:#0b1020;color:white;max-width:1000px;margin:30px auto;padding:20px}a{color:#89b5ff}input,button{padding:10px;margin:8px}iframe{width:100%;height:620px;border:0;background:white}textarea{width:100%;height:180px}</style><h1>Email designer</h1><a href="/">Dashboard</a><form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><label>Brand <input name="brand" value="{{brand}}" required></label><label>Accent <input type="color" name="color" value="{{color}}"></label><button>Save design</button></form><p>Responsive branded newsletter preview</p><iframe sandbox title="Email preview" srcdoc="{{html}}"></iframe><h2>HTML source</h2><textarea readonly>{{html}}</textarea></html>""",brand=brand,color=color,html=html)
