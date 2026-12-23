#!/usr/bin/env python3
"""Explicitly deliver a verified MailNado owner's one-time activation link.

Never used during public request processing or batch provisioning. This command
requires an existing verified, provisioned intake record, the previously
prepared mode-0600 token file, a validated public HTTPS origin, an SES verified
sender and explicit confirmation. No tokens or message text are printed.
"""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment_security import valid_public_base_url
from owner_accounts import TOKEN, EMAIL

def _read_token(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Existing regular token file required")
    if path.stat().st_mode & 0o077:
        raise PermissionError("Owner invitation token must not be accessible to others")
    parent=path.parent
    if parent.is_symlink() or (parent.stat().st_mode & 0o077):
        raise PermissionError("Owner invitation directory must be private")
    token=path.read_text(encoding="ascii").strip()
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid owner invitation token")
    return token

def _verified_owner(intake,request_id):
    path=Path(intake)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Existing trusted intake database required")
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("Invalid intake request ID")
    with closing(sqlite3.connect(path.resolve(strict=True),timeout=10)) as c:
        c.row_factory=sqlite3.Row
        row=c.execute("""SELECT email,status,verified_at FROM workspace_requests
            WHERE id=?""",(request_id,)).fetchone()
    if not row or not row["verified_at"] or row["status"]!="provisioned":
        raise PermissionError("Only a verified, approved provisioned owner may be invited")
    email=row["email"]
    if not isinstance(email,str) or len(email)>254 or not EMAIL.fullmatch(email):
        raise ValueError("Invalid verified owner email")
    return email

def send(intake_db,request_id,token_file,*,origin,sender,region,
         confirmed=False,client=None):
    if not confirmed:
        raise PermissionError("Explicit --confirm required for invitation delivery")
    if not valid_public_base_url(origin):
        raise ValueError("A validated public HTTPS origin is required")
    if not isinstance(sender,str) or len(sender)>254 or not EMAIL.fullmatch(sender):
        raise ValueError("Verified SES sender email required")
    if not isinstance(region,str) or not re.fullmatch(r"[a-z]{2}(-gov)?-[a-z]+-\d",region):
        raise ValueError("Valid AWS SES region required")
    recipient=_verified_owner(intake_db,request_id)
    token=_read_token(token_file)
    # SESv2 SendEmail returns only a MessageId; do not log token, link,
    # provider request bodies or customer PII in operator output.
    url=origin.rstrip("/")+"/activate-owner/"+token
    body=("Your MailNado workspace invitation is ready.\n\n"
          "Open the private activation link to choose your password:\n"
          +url+"\n\nThis link expires 24 hours after issuance. "
          "If you did not request this account, ignore this email.")
    if client is None:
        import boto3
        client=boto3.client("sesv2",region_name=region)
    response=client.send_email(
        FromEmailAddress=sender,
        Destination={"ToAddresses":[recipient]},
        Content={"Simple":{"Subject":{"Data":"Activate your MailNado workspace",
                                      "Charset":"UTF-8"},
                            "Body":{"Text":{"Data":body,"Charset":"UTF-8"}}}})
    if not isinstance(response,dict) or not response.get("MessageId"):
        raise RuntimeError("SES did not acknowledge invitation delivery")
    # Do NOT remove the file on provider acknowledgement. An SMTP acceptance is
    # not a final inbox delivery; operator can reconcile provider events.
    return {"request_id":request_id,"provider_accepted":True,
            "email_delivered":False,"message_id":response["MessageId"]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True)
    parser.add_argument("--request-id",required=True,type=int)
    parser.add_argument("--token-file",required=True)
    parser.add_argument("--public-base-url",required=True)
    parser.add_argument("--ses-from",required=True)
    parser.add_argument("--aws-region",required=True)
    parser.add_argument("--confirm",action="store_true")
    args=parser.parse_args()
    result=send(args.intake_db,args.request_id,args.token_file,
                origin=args.public_base_url,sender=args.ses_from,
                region=args.aws_region,confirmed=args.confirm)
    print("Owner invitation accepted for provider processing for request",
          result["request_id"],"(inbox delivery not yet verified).")

if __name__=="__main__":
    main()
