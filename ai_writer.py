"""Opt-in AI subject and campaign draft suggestions.

Fixed Responses API endpoint; no automatic outbound campaign sends.
Operator must configure a paid API key and model and explicitly request each
draft. The application does not forward subscriber lists or contacts to the API.
"""
import json
import os
import urllib.request
import urllib.error
from datetime import datetime,timezone
from flask import abort,request,render_template_string

ENDPOINT="https://api.openai.com/v1/responses"
INTENTS=("subject","welcome","promotion","newsletter")

def configured():
    return (os.getenv("AI_WRITING_ENABLED")=="1" and
            bool(os.getenv("OPENAI_API_KEY") and os.getenv("AI_WRITING_MODEL")))

def compose_prompt(kind,topic,tone):
    if kind not in INTENTS:raise ValueError("Invalid content type")
    if not 5<=len(topic.strip())<=1000 or len(tone)>80:
        raise ValueError("Topic must be 5-1000 chars and tone no longer than 80")
    if any(c in topic+tone for c in "\r\x00"):
        raise ValueError("Invalid characters")
    return ("Produce one useful, responsible email-marketing draft. "
            "Do not fabricate testimonials, discount prices, features, claims, "
            "deadlines or delivery guarantees. Do not mention unprovided subscriber data. "
            "No HTML or Markdown. The result must be reviewable by an operator. "
            "Content kind: "+kind+". Topic: "+topic.strip()+". Tone: "+tone.strip()+
            ". Keep under 1200 characters. For subjects, output one concise subject line.")

def extract_text(response):
    parts=[]
    for item in response.get("output",[]):
        if item.get("type")!="message":continue
        for content in item.get("content",[]):
            if content.get("type")=="output_text" and isinstance(content.get("text"),str):
                parts.append(content["text"])
    result="\n".join(parts).strip()
    if not 1<=len(result)<=2000:
        raise ValueError("Response contains no usable text or exceeds limit")
    return result

def request_draft(kind,topic,tone,transport=None):
    if not configured():raise PermissionError("AI writing is disabled")
    prompt=compose_prompt(kind,topic,tone)
    payload={"model":os.environ["AI_WRITING_MODEL"],"input":prompt,
             "max_output_tokens":500,"store":False}
    # Fixed endpoint; no user-controlled URL, tools or model-defined actions.
    call=transport or urllib.request.urlopen
    req=urllib.request.Request(ENDPOINT,data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization":"Bearer "+os.environ["OPENAI_API_KEY"],
                 "Content-Type":"application/json"},method="POST")
    with call(req,timeout=20) as response:
        raw=response.read(100001)
    if len(raw)>100000:raise ValueError("Provider response too large")
    result=json.loads(raw.decode("utf-8"))
    return extract_text(result)

def initialize(db):
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS ai_request_limits(
         window TEXT PRIMARY KEY, requests INTEGER NOT NULL);""")

def reserve_request(db):
    window=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        current=c.execute("SELECT requests FROM ai_request_limits WHERE window=?",(window,)).fetchone()
        if current and current[0]>=20:return False
        c.execute("""INSERT INTO ai_request_limits(window,requests) VALUES(?,1)
            ON CONFLICT(window) DO UPDATE SET requests=requests+1""",(window,))
        c.execute("DELETE FROM ai_request_limits WHERE window<?",(window,))
    return True

def register_ai_writer(app,db):
    initialize(db)
    @app.route("/ai-writer",methods=["GET","POST"])
    def ai_writer():
        text=""
        error=""
        if request.method=="POST":
            if not configured():abort(503,"AI writing not configured")
            kind=request.form.get("kind","")
            topic=request.form.get("topic","")
            tone=request.form.get("tone","friendly")
            try:compose_prompt(kind,topic,tone)
            except ValueError as exc:abort(400,str(exc))
            if not reserve_request(db):abort(429,"Hourly AI request budget reached")
            try:text=request_draft(kind,topic,tone)
            except (urllib.error.URLError,ValueError,UnicodeError,KeyError,TimeoutError):
                error="The provider could not generate a draft. Review API credentials, model and quota."
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>AI writing · MailNado</title>
        <style>body{font:15px/1.6 system-ui;background:#0b1424;color:#eef7ff;max-width:850px;margin:35px auto;padding:20px}
        section{background:#15253b;border:1px solid #2d4860;border-radius:16px;padding:23px;margin:16px 0}
        a{color:#a1d1ff}input,textarea,select,button{padding:12px;border-radius:9px;font:inherit;margin:5px}
        textarea{width:94%;min-height:140px;background:#101c2e;color:white;border:1px solid #37506b}
        input,select{background:#101c2e;color:white;border:1px solid #37506b}
        button{border:0;background:#4088d5;color:white;cursor:pointer;font-weight:700}
        pre{white-space:pre-wrap}</style><a href="/">← Dashboard</a>
        <h1>AI writing assistant</h1><p>Optional operator-assisted draft suggestions only.
        Nothing is saved to campaigns or sent automatically.
        Never paste passwords, customer lists or private subscriber data into prompts.
        Review all copy before use. Requests to the external model may incur charges.</p>
        <section><strong>Status: {{'Configured' if active else 'Disabled'}}</strong>
        <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <p><label>Content type <select name="kind">
        <option value="subject">Subject line</option><option value="welcome">Welcome email</option>
        <option value="promotion">Promotion</option><option value="newsletter">Newsletter</option>
        </select></label></p><p><label>Tone <input name="tone" maxlength="80" value="friendly and professional"></label></p>
        <label>Topic or campaign brief<textarea name="topic" maxlength="1000" required
        placeholder="Describe the offer, audience and confirmed facts..."></textarea></label>
        <p><button {% if not active %}disabled{% endif %}>Generate suggestion</button></p>
        </form></section>
        {% if text %}<section><h2>Suggested draft</h2><pre>{{text}}</pre>
        <p>Review and copy into a separate campaign draft. This is not automatically approved.</p></section>{% endif %}
        {% if error %}<p role="alert">{{error}}</p>{% endif %}</html>""",active=configured(),text=text,error=error)
