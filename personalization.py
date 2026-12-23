"""Safe, bounded contact-specific campaign merge fields.

Supported: {{name}}, {{email}}, {{field.company}} and optional defaults
{{name|Friend}}. Unknown keys use defaults or an empty string.
No expressions, HTML interpretation or arbitrary lookups.
"""
import re
from flask import abort, render_template_string, request

TOKEN = re.compile(r"\{\{(name|email|field\.[a-z][a-z0-9_]{0,39})(?:\|([^{}|]{0,80}))?\}\}")
MAX_SUBJECT = 300
MAX_BODY = 60000

def context_for(c, email):
    contact=c.execute("SELECT name,email FROM contacts WHERE email=?",(email,)).fetchone()
    if contact is None:raise LookupError("Unknown contact")
    data={"name":contact["name"],"email":contact["email"]}
    for row in c.execute("""SELECT key,value FROM contact_fields
        WHERE contact_id=(SELECT id FROM contacts WHERE email=?)""",(email,)):
        data["field."+row["key"]]=row["value"]
    return data

def render(text, context, header=False):
    def replace(match):
        value=context.get(match.group(1),"") or match.group(2) or ""
        value=str(value)
        if header:
            value=re.sub(r"[\r\n\x00-\x1f\x7f]+"," ",value).strip()
        return value
    result=TOKEN.sub(replace,text)
    if header:
        # Avoid header injection from either raw template or values.
        if "\r" in result or "\n" in result:
            raise ValueError("Subject contains prohibited newlines")
        if len(result)>MAX_SUBJECT:
            raise ValueError("Personalized subject too long")
    elif len(result)>MAX_BODY:
        raise ValueError("Personalized message too long")
    return result

def register_personalization(app, db):
    @app.get("/campaigns/<int:campaign>/personalize")
    def personalize_preview(campaign):
        with db() as c:
            draft=c.execute("SELECT subject,body FROM campaigns WHERE id=?",(campaign,)).fetchone()
            if not draft:abort(404)
            contacts=c.execute("""SELECT id,email,name FROM contacts
                WHERE consent='opted_in' AND email NOT IN (SELECT email FROM suppressions)
                ORDER BY id LIMIT 100""").fetchall()
            cid=request.args.get("contact",type=int)
            person=c.execute("SELECT email FROM contacts WHERE id=?",(cid,)).fetchone() if cid else None
            subject=body=""
            error=""
            if person:
                values=context_for(c,person["email"])
                try:
                    subject=render(draft["subject"],values,header=True)
                    body=render(draft["body"],values)
                except ValueError:
                    error="Preview could not be rendered: invalid or excessive content."
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Personalization · MailNado</title><style>
        body{background:#0b1020;color:#eef5ff;font:15px/1.6 system-ui;max-width:900px;margin:35px auto;padding:20px}
        section{background:#152238;border:1px solid #34465e;padding:22px;border-radius:14px;margin:18px 0}
        select,button{padding:10px;border-radius:8px}a{color:#90c1ff}pre{white-space:pre-wrap}
        </style><h1>Personalization preview</h1><a href="/">Dashboard</a>
        <section><p>Use <code>{{ '{{name}}' }}</code>, <code>{{ '{{email}}' }}</code>
        and <code>{{ '{{field.company}}' }}</code> in campaign drafts.
        Add a fallback with <code>{{ '{{name|Friend}}' }}</code>.
        Missing fields otherwise become blank. The preview does not send email.</p>
        <form method="get"><select name="contact">
        {% for c in contacts %}<option value="{{c.id}}" {% if cid==c.id %}selected{% endif %}>{{c.email}}</option>{% endfor %}
        </select><button>Preview selected contact</button></form></section>
        {% if error %}<p role="alert">{{error}}</p>{% elif person %}
        <section><h2>{{subject}}</h2><pre>{{body}}</pre></section>{% endif %}</html>""",
        contacts=contacts,cid=cid,person=person,subject=subject,body=body,error=error)
