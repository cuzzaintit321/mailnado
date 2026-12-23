"""Explicit, single-recipient SES test delivery. No automatic bulk sends."""
import os
import re
from email.message import EmailMessage
from flask import request, abort, render_template_string

def register_ses(app, db):
    @app.route("/delivery/test", methods=["GET","POST"])
    def ses_test():
        enabled=os.getenv("SES_TEST_ENABLED")=="1"
        sender=os.getenv("SES_FROM","")
        recipient=os.getenv("SES_TEST_RECIPIENT","")
        configured=enabled and bool(sender and recipient and os.getenv("AWS_REGION"))
        result=""
        if request.method=="POST":
            if not configured: abort(409,"SES test delivery is not configured")
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",recipient): abort(400)
            import boto3
            from botocore.config import Config
            from botocore.exceptions import BotoCoreError, ClientError
            msg=EmailMessage()
            msg["From"]=sender
            msg["To"]=recipient
            msg["Subject"]="MailNado delivery test"
            msg.set_content("This is a manually requested MailNado infrastructure test.")
            try:
                client=boto3.client("sesv2",region_name=os.environ["AWS_REGION"],config=Config(connect_timeout=5,read_timeout=10,retries={"total_max_attempts":1}))
                response=client.send_email(FromEmailAddress=sender,Destination={"ToAddresses":[recipient]},Content={"Raw":{"Data":msg.as_bytes()}})
                result="SES accepted the test message: "+response["MessageId"]
            except (BotoCoreError,ClientError):
                result="SES request failed or its outcome is unknown. Check provider logs before retrying."
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SES test · MailNado</title><h1>SES test delivery</h1><a href="/">Dashboard</a><p>Only the administrator-configured test recipient can receive this fixed infrastructure message.</p><p>{{ 'Configured' if configured else 'Disabled or incomplete configuration' }}</p>{% if configured %}<p>Recipient: {{recipient}}</p><form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Send one test email</button></form>{% endif %}<p>{{result}}</p></html>""",configured=configured,recipient=recipient,result=result)
