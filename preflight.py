"""Advisory, local campaign preflight checks. Not a deliverability guarantee."""
import re
from urllib.parse import urlsplit
from flask import abort,render_template_string

URL=re.compile(r"https?://[^\s<>()\"']+",re.IGNORECASE)
HYPE=(re.compile(r"\bfree money\b",re.I),
      re.compile(r"\bguaranteed income\b",re.I),
      re.compile(r"\bact now\b",re.I),
      re.compile(r"\b100%\s*free\b",re.I))

def analyze(subject, body):
    issues=[]
    if len(subject)>65:
        issues.append(("advice","Subject exceeds 65 characters and may be truncated in inboxes."))
    if len(subject)<5:
        issues.append(("advice","Subject is very short; consider making it descriptive."))
    if subject.count("!")>=3:
        issues.append(("advice","Repeated exclamation marks can appear overly promotional."))
    if len(body)<80:
        issues.append(("advice","Message body is short; provide useful context and a clear purpose."))
    if len(body)>40000:
        issues.append(("advice","Long messages can be clipped or difficult to read."))
    if any(pattern.search(subject+" "+body) for pattern in HYPE):
        issues.append(("advice","Review promotional language that may create trust concerns."))
    urls=URL.findall(body)
    invalid=[]
    for candidate in urls:
        parsed=urlsplit(candidate.rstrip(".,;"))
        if parsed.scheme!="https":
            invalid.append(candidate)
    if invalid:
        issues.append(("advice","At least one link uses HTTP instead of HTTPS."))
    if len(urls)>10:
        issues.append(("advice","This message contains many links; consider simplifying it."))
    if "{{" in subject+body and "}}" in subject+body:
        issues.append(("check","Merge fields detected. Preview against real eligible contacts to confirm fallbacks."))
    if not re.search(r"\b(?:unsubscribe|opt.?out)\b",body,re.I):
        issues.append(("check","Add an unsubscribe mechanism when sending. The SES worker inserts one automatically."))
    issues.append(("check","Verify sender identity, SPF/DKIM/DMARC, legal postal address, audience consent and SES quotas externally."))
    return issues

def register_preflight(app,db):
    @app.get("/campaigns/<int:campaign>/preflight")
    def campaign_preflight(campaign):
        with db() as c:
            draft=c.execute("SELECT id,subject,body FROM campaigns WHERE id=?",(campaign,)).fetchone()
        if draft is None:abort(404)
        checks=analyze(draft["subject"],draft["body"])
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>Preflight · MailNado</title>
        <style>body{font:15px/1.7 system-ui;background:#0b1020;color:#eef6ff;margin:0}
        main{max-width:880px;margin:36px auto;padding:22px}a{color:#8cc5ff}
        section{border:1px solid #314760;background:#142339;border-radius:16px;padding:25px;margin:16px 0}
        li{padding:10px 0;border-bottom:1px solid #2b4257}li:last-child{border:0}
        .tag{color:#5fe1c8;font-weight:700;margin-right:10px}</style>
        <main><a href="/">← Dashboard</a><h1>Campaign preflight</h1>
        <p>Static content checks for <strong>{{draft.subject}}</strong>. These are advisory signals, not
        spam scores, inbox placement predictions or proof of legal compliance.</p>
        <section><h2>Review before sending</h2><ul>{% for level,message in checks %}
        <li><span class="tag">{{level|upper}}</span>{{message}}</li>{% endfor %}</ul></section>
        <p><a href="/campaigns/{{draft.id}}/personalize">Preview personalized content</a> ·
        <a href="/campaign-queue">Campaign queue</a></p></main></html>""",draft=draft,checks=checks)
