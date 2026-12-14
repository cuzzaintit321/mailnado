"""Local MailNado operator settings.

Preferences affect drafts and previews only; they are NOT authenticated sender
identities and never change live email, billing or subscriber consent.
"""
import re
from flask import abort, redirect, render_template_string, request

FIELDS = {
    "workspace_name": (80, "MailNado Workspace"),
    "sender_display_name": (80, "MailNado"),
    "reply_to": (254, ""),
    "subject_prefix": (40, ""),
    "draft_signature": (500, ""),
}
DEFAULTS = {name: default for name, (_, default) in FIELDS.items()}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def initialize(db):
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS workspace_preferences (
                     name TEXT PRIMARY KEY, value TEXT NOT NULL)""")

def read_preferences(db):
    values = dict(DEFAULTS)
    with db() as c:
        for row in c.execute("SELECT name,value FROM workspace_preferences"):
            if row["name"] in FIELDS:
                values[row["name"]] = row["value"]
    return values

def register_settings(app, db):
    initialize(db)

    @app.route("/settings", methods=["GET", "POST"])
    def settings():
        saved = request.args.get("saved") == "1"
        if request.method == "POST":
            updated = {}
            for key, (limit, _) in FIELDS.items():
                value = request.form.get(key, "")
                value = value.strip() if key != "subject_prefix" else value.strip("\r\n")
                if len(value) > limit or any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
                    abort(400, "Invalid setting")
                if key not in ("reply_to", "draft_signature") and ("\n" in value or "\r" in value):
                    abort(400, "Setting must be one line")
                if key == "reply_to" and value and not EMAIL.fullmatch(value):
                    abort(400, "Invalid reply-to address")
                if key == "workspace_name" and not value:
                    abort(400, "Workspace name required")
                if key == "sender_display_name" and not value:
                    abort(400, "Display name required")
                if key == "subject_prefix" and (len(value) > 40 or "\n" in value):
                    abort(400, "Invalid subject prefix")
                updated[key] = value
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                c.executemany(
                    "INSERT INTO workspace_preferences(name,value) VALUES(?,?) "
                    "ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                    list(updated.items()))
            return redirect("/settings?saved=1", code=303)
        values = read_preferences(db)
        return render_template_string("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Settings · MailNado</title><style>
:root{color-scheme:dark}body{margin:0;background:#0b1020;color:#e9f1ff;font:15px/1.6 system-ui}
main{max-width:900px;margin:auto;padding:28px 20px 70px}a{color:#7ab7ff}
section{background:#151e32;border:1px solid #29354d;border-radius:16px;padding:24px;margin:18px 0}
label{display:block;font-weight:600;margin:16px 0 6px}
input,textarea{display:block;width:100%;max-width:100%;box-sizing:border-box;background:#0e1526;color:white;
border:1px solid #465570;border-radius:8px;padding:12px;font:inherit}
textarea{min-height:115px;resize:vertical}
button{background:#377ef4;border:0;padding:12px 20px;border-radius:9px;color:white;font-weight:700;cursor:pointer}
small{color:#9aacca;display:block;margin-top:4px}
.notice{padding:12px 16px;background:#112b2b;border-left:3px solid #36e6c8;border-radius:6px}
</style></head><body><main><nav><a href="/">Dashboard</a> · <a href="/billing">Billing</a> ·
<a href="/analytics">Analytics</a> · <a href="/export">Export</a></nav>
<h1>Workspace settings</h1><p>Customize draft defaults and workspace labeling.</p>
{% if saved %}<p class="notice" role="status">Settings saved.</p>{% endif %}
<form method="post" action="/settings"><input type="hidden" name="csrf" value="{{session.csrf}}">
<section><h2>Workspace identity</h2>
<label for="workspace_name">Workspace name</label>
<input id="workspace_name" name="workspace_name" maxlength="80" required value="{{v.workspace_name}}">
<label for="sender_display_name">Sender display name (draft preview)</label>
<input id="sender_display_name" name="sender_display_name" maxlength="80" required value="{{v.sender_display_name}}">
<label for="reply_to">Reply-to address (reference only)</label>
<input id="reply_to" name="reply_to" type="email" maxlength="254" value="{{v.reply_to}}">
<small>These fields do not verify sending identity or change SES configuration.</small></section>
<section><h2>Campaign defaults</h2>
<label for="subject_prefix">Subject prefix for new drafts</label>
<input id="subject_prefix" name="subject_prefix" maxlength="40" value="{{v.subject_prefix}}" placeholder="e.g. [News] ">
<label for="draft_signature">Default signature for new drafts</label>
<textarea id="draft_signature" name="draft_signature" maxlength="500">{{v.draft_signature}}</textarea>
<small>Defaults apply only when creating a new draft. Existing campaigns stay unchanged.</small></section>
<section><h2>Safety and status</h2>
<p>Live sending: <strong>{{'Operator-configured pilot' if live else 'Disabled'}}</strong></p>
<p>Stripe billing: <strong>{{'Configured' if billing else 'Not configured'}}</strong></p>
<p>Subscriber consent and suppression rules remain enforced. Safety controls cannot be bypassed here.</p>
<button type="submit">Save settings</button></section></form>
</main></body></html>""", v=values, saved=saved,
live=__import__("os").getenv("LIVE_PILOT_ENABLED")=="1",
billing=bool(__import__("os").getenv("STRIPE_SECRET_KEY")))
