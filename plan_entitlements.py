"""Optional, fail-closed per-workspace billing entitlement checks.

Only signed Stripe webhook state stored in billing_workspace is eligible.
Entitlement checking is a local staging control, not complete tenant billing.
"""
import os

PLANS=("STARTER","PRO","BUSINESS")

def enforced(env=None):
    env=os.environ if env is None else env
    return env.get("MAILNADO_REQUIRE_SUBSCRIPTION")=="1"

def allowance(c,env=None):
    env=os.environ if env is None else env
    if not enforced(env):
        return None  # isolated operator-managed installations only
    row=c.execute("""SELECT customer_id,subscription_id,subscription_status,price_id
                     FROM billing_workspace WHERE id=1""").fetchone()
    if not row or not row["customer_id"].startswith("cus_") or not row["subscription_id"].startswith("sub_"):
        return 0
    if row["subscription_status"]!="active":
        return 0
    for plan in PLANS:
        configured=env.get("MAILNADO_PRICE_"+plan,"")
        if not configured.startswith("price_") or row["price_id"]!=configured:continue
        try:quota=int(env.get("MAILNADO_MONTHLY_"+plan+"_LIMIT",""))
        except (TypeError,ValueError):return 0
        return quota if 1<=quota<=1000000 else 0
    return 0

def can_claim(c,env=None):
    quota=allowance(c,env)
    if quota is None:return True
    if quota<=0:return False
    sent=c.execute("""SELECT COUNT(*) FROM live_attempts
        WHERE strftime('%Y-%m',created_at)=strftime('%Y-%m','now')""").fetchone()[0]
    return sent<quota
