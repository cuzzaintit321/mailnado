#!/usr/bin/env python3
"""Read-only staging checks, not a commercial release certification.

Probes actual HTTPS health, SES domain identity and account sending readiness,
and Stripe account API access. No emails are sent, payments are created or
production configuration is changed. Run only on an authorized staging host.
"""
import argparse
import json
import os
from urllib.parse import urlsplit
from urllib.request import urlopen

def https_health(base_url, opener=None):
    u=urlsplit(base_url or "")
    if (u.scheme!="https" or not u.hostname or u.username or u.password
        or u.query or u.fragment or u.path not in ("","/")):
        return False,"PUBLIC_BASE_URL must be an origin-only HTTPS URL"
    opener=opener or urlopen
    try:
        with opener(base_url.rstrip("/")+"/healthz",timeout=6) as response:
            if response.status!=200:
                return False,"HTTP health returned a non-200 status"
            body=json.load(response)
            if body!={"status":"ok"}:
                return False,"HTTP health payload failed"
        return True,"HTTPS /healthz returned status ok"
    except Exception:
        return False,"HTTPS health probe failed"

def ses_identity(region,sender,client_factory=None):
    if not region or not sender or "@" not in sender:
        return False,"AWS_REGION and SES_FROM must be set"
    try:
        if client_factory is None:
            import boto3
            client_factory=boto3.client
        client=client_factory("sesv2",region_name=region)
        identity=sender.split("@",1)[1].lower()
        result=client.get_email_identity(EmailIdentity=identity)
        state=result.get("VerificationStatus","")
        dkim=result.get("DkimAttributes") or {}
        if state!="SUCCESS":
            return False,"SES domain verification is not SUCCESS"
        if dkim.get("Status")!="SUCCESS":
            return False,"SES DKIM verification is not SUCCESS"
        account=client.get_account()
        sending=account.get("SendingEnabled") is True
        prod=(account.get("ProductionAccessEnabled") is True)
        if not sending or not prod:
            return False,"SES sending or production-access authorization is not enabled"
        return True,"SES domain, DKIM, sending and account production access verified"
    except Exception:
        return False,"SES account or identity probe failed"

def stripe_access(key,client=None):
    if not key or not key.startswith("sk_test_"):
        return False,"Use a Stripe test-mode secret for staging"
    try:
        if client is None:
            import stripe
            stripe.api_key=key
            client=stripe.Account
        account=client.retrieve()
        if not account or not account.get("id","").startswith("acct_"):
            return False,"Stripe test-mode account response invalid"
        return True,"Stripe test-mode account API responded"
    except Exception:
        return False,"Stripe test-mode API probe failed"

def sqs_infrastructure(region, queue_url, topic_arn, client_factory=None):
    """Read actual queue/DLQ attributes, KMS setting and SNS publisher policy."""
    if not region or not queue_url or not topic_arn:
        return False,"SES_EVENT_QUEUE_URL, SES_EVENT_SNS_TOPIC_ARN and AWS_REGION required"
    if topic_arn.split(":")[3:4]!=[region]:
        return False,"SNS topic and AWS_REGION mismatch"
    try:
        from sqs_preflight import check_queue
        if client_factory is None:
            import boto3
            client_factory=boto3.client
        client=client_factory("sqs",region_name=region)
        checks=check_queue(client,queue_url,topic_arn)
        if not all(checks.values()):
            return False,"One or more SQS infrastructure requirements failed"
        return True,"SNS publisher, encrypted queue and encrypted DLQ retention verified"
    except Exception:
        return False,"SQS infrastructure or IAM access failed the read-only preflight"

def run(env,health=https_health,ses=ses_identity,stripe=stripe_access,
        sqs=sqs_infrastructure):
    checks={
        "https_health":health(env.get("PUBLIC_BASE_URL","")),
        "ses_identity":ses(env.get("AWS_REGION",""),env.get("SES_FROM","")),
        "stripe_test_access":stripe(env.get("STRIPE_SECRET_KEY","")),
        "sqs_infrastructure":sqs(env.get("AWS_REGION",""),
            env.get("SES_EVENT_QUEUE_URL",""),
            env.get("SES_EVENT_SNS_TOPIC_ARN",""))
    }
    results={name:{"passed":bool(value[0]),"detail":value[1]}
             for name,value in checks.items()}
    return {"staging_probe_passed":all(x["passed"] for x in results.values()),
            "commercial_release_ready":False,
            "checks":results,
            "limitations":"No actual sends, unsubscribe clicks, signed SQS events, billing events, backups, security review or multi-customer isolation testing"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json",action="store_true",help="Print read-only results as JSON")
    args=parser.parse_args()
    result=run(os.environ)
    print(json.dumps(result,indent=2))
    return 0 if result["staging_probe_passed"] else 1

if __name__=="__main__":
    raise SystemExit(main())
