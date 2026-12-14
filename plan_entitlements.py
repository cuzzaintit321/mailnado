"""Optional, fail-closed per-workspace billing entitlement checks.

Only signed Stripe webhook state stored in billing_workspace is eligible.
Entitlement checking is a local staging control, not complete tenant billing.
"""
import os
import time

PLANS=("STARTER","PRO","BUSINESS")

def enforced(env=None):
    env=os.environ if env is None else env
    return env.get("MAILNADO_REQUIRE_SUBSCRIPTION")=="1"

def allowance(c,env=None,now=None):
    env=os.environ if env is None else env
    if not enforced(env):
        return None  # isolated operator-managed installations only
    row=c.execute("""SELECT customer_id,subscription_id,subscription_status,price_id,subscription_event_created
                     FROM billing_workspace WHERE id=1""").fetchone()
    if not row or not row["customer_id"].startswith("cus_") or not row["subscription_id"].startswith("sub_"):
        return 0
    if row["subscription_status"]!="active":
        return 0
    # Production must not keep sending against an indefinitely stale Stripe
    # entitlement. The signed event timestamp or last explicit reconciliation
    # is the most recent trusted evidence of current subscription status.
    # Developer-managed private installs preserve their previous behavior.
    if env.get("MAILNADO_DEPLOYMENT_MODE")=="production":
        try:
            maximum_age=int(env.get("MAILNADO_SUBSCRIPTION_MAX_AGE_SECONDS","21600"))
        except (ValueError,TypeError):
            return 0
        if not 900<=maximum_age<=86400:
            return 0
        current=int(time.time() if now is None else now)
        verified=row["subscription_event_created"]
        if (not isinstance(verified,int) or isinstance(verified,bool)
                or verified<=0 or verified>current+300
                or current-verified>maximum_age):
            return 0
    for plan in PLANS:
        configured=env.get("MAILNADO_PRICE_"+plan,"")
        if not configured.startswith("price_") or row["price_id"]!=configured:continue
        try:quota=int(env.get("MAILNADO_MONTHLY_"+plan+"_LIMIT",""))
        except (TypeError,ValueError):return 0
        return quota if 1<=quota<=1000000 else 0
    return 0

def can_claim(c,env=None,now=None):
    quota=allowance(c,env,now=now)
    if quota is None:return True
    if quota<=0:return False
    sent=c.execute("""SELECT COUNT(*) FROM live_attempts
        WHERE strftime('%Y-%m',created_at)=strftime('%Y-%m','now')""").fetchone()[0]
    return sent<quota
