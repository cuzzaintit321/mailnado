"""Contact profile fields and tags for authenticated workspaces.

No consent changes, no tracking, and no outgoing mail.
"""
import re
import sqlite3
from flask import abort, redirect, render_template_string, request

KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
TAG = re.compile(r"^[a-z0-9][a-z0-9 _-]{0,39}$")
MAX_FIELDS = 20
MAX_TAGS = 30

def initialize(db):
    with db() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS contact_fields(
                contact_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
                PRIMARY KEY(contact_id, key));
            CREATE TABLE IF NOT EXISTS contact_tags(
                contact_id INTEGER NOT NULL, tag TEXT NOT NULL,
                PRIMARY KEY(contact_id,tag));
            CREATE INDEX IF NOT EXISTS idx_contact_tags_tag ON contact_tags(tag,contact_id);
        """)

def clear_profile(c, contact_id):
    c.execute("DELETE FROM contact_fields WHERE contact_id=?", (contact_id,))
    c.execute("DELETE FROM contact_tags WHERE contact_id=?", (contact_id,))

def validate_fields(field_pairs):
    result = {}
    for key, value in field_pairs:
        key = key.strip().lower()
        value = value.strip()
        if not key and not value:
            continue
        if not KEY.fullmatch(key) or len(value) > 500 or "\r" in value:
            raise ValueError("Invalid custom field")
        if key in result:
            raise ValueError("Duplicate field key")
        result[key] = value
    if len(result) > MAX_FIELDS:
        raise ValueError("Too many custom fields")
    return result

def validate_tags(raw):
    tags = set()
    for entry in raw.split(","):
        entry=entry.strip().lower()
        if not entry:
            continue
        if not TAG.fullmatch(entry):
            raise ValueError("Invalid tag")
        tags.add(entry)
    if len(tags) > MAX_TAGS:
        raise ValueError("Too many tags")
    return sorted(tags)

def register_profiles(app,db):
    initialize(db)

    @app.route("/contacts/<int:cid>/profile", methods=["GET","POST"])
    def contact_profile(cid):
        with db() as c:
            contact = c.execute("SELECT * FROM contacts WHERE id=?",(cid,)).fetchone()
        if contact is None:
            abort(404)
        if request.method == "POST":
            keys=request.form.getlist("field_key")
            values=request.form.getlist("field_value")
            if len(keys)!=len(values) or len(keys)>MAX_FIELDS or any(len(k)>40 for k in keys):
                abort(400, "Invalid field count")
            try:
                fields=validate_fields(zip(keys,values))
                tags=validate_tags(request.form.get("tags", ""))
            except ValueError as exc:
                abort(400,str(exc))
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if not c.execute("SELECT 1 FROM contacts WHERE id=?",(cid,)).fetchone():
                    abort(404)
                clear_profile(c,cid)
                c.executemany("INSERT INTO contact_fields(contact_id,key,value) VALUES(?,?,?)",
                              ((cid,k,v) for k,v in fields.items()))
                c.executemany("INSERT INTO contact_tags(contact_id,tag) VALUES(?,?)",
                              ((cid,tag) for tag in tags))
            return redirect("/contacts/"+str(cid)+"/profile?saved=1",code=303)
        with db() as c:
            fields=c.execute("SELECT key,value FROM contact_fields WHERE contact_id=? ORDER BY key",(cid,)).fetchall()
            tags=[r["tag"] for r in c.execute(
                "SELECT tag FROM contact_tags WHERE contact_id=? ORDER BY tag",(cid,))]
        return render_template_string("""<!doctype html><html lang="en">
        <head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
        <title>Contact profile · MailNado</title><style>
        :root{color-scheme:dark}body{background:#0b1020;color:#f0f5ff;font:15px/1.6 system-ui;margin:0}
        main{max-width:840px;margin:30px auto;padding:24px}
        section{background:#152238;border:1px solid #30425c;border-radius:16px;padding:24px;margin:18px 0}
        a{color:#8cc4ff}input,button{padding:12px;border-radius:9px;font:inherit}
        input{background:#10192b;border:1px solid #435573;color:#fff;max-width:100%}
        .field{display:flex;gap:10px;align-items:center;margin:10px 0}.field input{flex:1;min-width:0}
        button{background:#4d87ec;color:#fff;border:0;cursor:pointer}
        small{color:#9daec8}
        </style></head><body><main><a href="/">← Dashboard</a>
        <h1>Contact profile</h1><p><strong>{{contact.email}}</strong> · {{contact.name}}</p>
        {% if saved %}<p role="status">Profile saved.</p>{% endif %}
        <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <section><h2>Audience tags</h2><label for="tags">Tags, separated by commas</label>
        <input id="tags" name="tags" value="{{tags|join(', ')}}" style="display:block;width:100%;margin-top:10px" maxlength="1229"
        placeholder="customer, newsletter, vip">
        <small>Tags are lowercase and can be used in dynamic segments.</small></section>
        <section><h2>Custom fields</h2><p>Up to 20 fields per contact. Keys use lowercase letters, numbers and underscores.</p>
        {% for key,value in fields %}<div class="field">
        <input name="field_key" aria-label="Field key" value="{{key}}" maxlength="40">
        <input name="field_value" aria-label="Field value" value="{{value}}" maxlength="500"></div>{% endfor %}
        {% for i in range(0, 20-fields|length) %}<div class="field">
        <input name="field_key" aria-label="New field key" placeholder="e.g. company" maxlength="40">
        <input name="field_value" aria-label="New field value" placeholder="Value" maxlength="500"></div>{% endfor %}
        </section><button type="submit">Save profile</button></form></main></body></html>""",
        contact=contact,fields=[(x["key"],x["value"]) for x in fields],
        tags=tags,saved=request.args.get("saved")=="1")
