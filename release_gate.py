"""Offline MailNado release/deployment preflight.

This checker NEVER declares a commercial release ready. It checks only locally
observable configuration and lists mandatory external acceptance evidence.
"""
import argparse
import json
import os
from urllib.parse import urlsplit

EXTERNAL = (
    "Real SES/SQS staging acceptance with consenting test recipients and verified delivery events",
    "Sending domain SPF/DKIM/DMARC and verified public unsubscribe",
    "Tenant-isolated account registration, recovery, authorization and entitlement tests",
    "TLS ingress, least-privilege IAM, tested backups/restoration and incident monitoring",
    "Provider quota/rate tests, security review and abuse/compliance assessment",
)

def https_url(value):
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    try:
        p=urlsplit(value or "")
        port = p.port
        return (
            p.scheme == "https"
            and bool(p.hostname)
            and not p.netloc.endswith(":")
            and (port is None or port > 0)
            and not p.username
            and not p.password
            and not p.fragment
        )
    except ValueError:
        return False

def check(environ=None):
    env=os.environ if environ is None else environ
    checks=[]
    def add(name,passed,why,mandatory=True):
        checks.append({"name":name,"passed":bool(passed),"required":mandatory,"detail":why})
    add("Secret key",len(env.get("SECRET_KEY",""))>=32,
        "Provision a random >=32-character SECRET_KEY outside source control")
    add("Administrator password hash",env.get("ADMIN_PASSWORD_HASH","").startswith(("scrypt:","pbkdf2:")),
        "Use a Werkzeug-derived hash, never a plaintext password")
    add("Secure cookies",env.get("COOKIE_SECURE")=="1",
        "Secure session cookies must be enabled behind HTTPS")
    add("Public HTTPS URL",https_url(env.get("PUBLIC_BASE_URL","")),
        "Provide a real public HTTPS base URL for all unsubscribe and confirmation links")
    add("Postal sender address",bool(env.get("SENDER_POSTAL_ADDRESS","").strip()),
        "Campaign footer requires a verified physical mailing address")
    add("Verified sender configuration",bool(env.get("SES_FROM") and env.get("AWS_REGION")),
        "Configure an SES verified email/domain and AWS region (verification is external)")
    add("No live pilot by default",env.get("LIVE_PILOT_ENABLED","0")!="1",
        "Single-recipient live sending must remain off until separately tested")
    add("No live bulk sending by default",env.get("LIVE_QUEUE_ENABLED","0")!="1",
        "Bulk worker must remain off until separately tested")
    add("No public forms by default",env.get("PUBLIC_FORMS_ENABLED","0")!="1",
        "Turn public forms on only after SES, abuse prevention and TLS staging tests")
    add("Subscription enforcement",False,
        "Customer billing entitlements and account isolation are not implemented")
    add("Real production integration tests",False,
        "Unit tests/mocked AWS clients do not verify provider infrastructure")
    add("Independent security review",False,
        "External assessment and a documented response plan are still required")
    return {"locally_passed":all(item["passed"] for item in checks),
            "commercial_release_ready":False,
            "checks":checks,
            "external_evidence_required":list(EXTERNAL)}

def main():
    parser=argparse.ArgumentParser(description="MailNado offline release preflight")
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    report=check()
    if args.json:
        print(json.dumps(report,indent=2))
    else:
        print("MailNado deployment and release preflight")
        for item in report["checks"]:
            print(("PASS" if item["passed"] else "BLOCK")+": "+item["name"]+" — "+item["detail"])
        print("\nCommercial release: BLOCKED (external evidence and implementation still required).")
    return 0 if report["locally_passed"] else 1

if __name__=="__main__":
    raise SystemExit(main())
