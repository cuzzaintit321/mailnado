"""Reconcile one isolated MailNado workspace with current Stripe state.

Explicit authenticated administrator action only. Never sends email, provisions
tenants or changes plan limits. Strictly binds provider data to the workspace's
existing customer, subscription, and metadata before updating billing status.
"""
import os
import time
from flask import abort, redirect, request

def reconcile(db, provider, now=None):
    """Fetch current provider subscription, reject mismatches, update atomically.

    Raises ValueError on invalid or untrusted provider state without granting
    entitlements. An API outage is surfaced to the operator, not treated as an
    active subscription.
    """
    with db() as c:
        stored=c.execute("""SELECT workspace_key,customer_id,subscription_id
            FROM billing_workspace WHERE id=1""").fetchone()
        if not stored or not stored["customer_id"].startswith("cus_") or not stored["subscription_id"].startswith("sub_"):
            raise ValueError("Workspace has no recorded Stripe customer/subscription")
        workspace_key=stored["workspace_key"]
        customer_id=stored["customer_id"]
        subscription_id=stored["subscription_id"]

    obj=provider(subscription_id)  # replaced below
    if not isinstance(obj,dict):
        raise ValueError("Unexpected subscription response")
    from billing import customer
    metadata=obj.get("metadata")
    if (obj.get("id")!=subscription_id or customer(obj)!=customer_id
        or not isinstance(metadata,dict)
        or metadata.get("application")!="mailnado"
        or metadata.get("workspace_key")!=workspace_key):
        raise ValueError("Subscription does not belong to this workspace")
    allowed_status={"active","trialing","past_due","unpaid","canceled","incomplete","incomplete_expired","paused"}
    status=obj.get("status")
    if status not in allowed_status:
        raise ValueError("Unknown Stripe subscription status")
    price_id=""
    items=obj.get("items")
    if isinstance(items,dict) and isinstance(items.get("data"),list) and len(items["data"])==1:
        entry=items["data"][0]
        if isinstance(entry,dict):
            price=entry.get("price")
            if isinstance(price,dict) and isinstance(price.get("id"),str):
                price_id=price["id"]
    # Empty or multiple ambiguous prices fail closed under plan_entitlements.
    stamp=int(time.time() if now is None else now)
    if stamp<=0:raise ValueError("Invalid reconciliation time")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        current=c.execute("""SELECT workspace_key,customer_id,subscription_id,
            subscription_event_created FROM billing_workspace WHERE id=1""").fetchone()
        if (not current or current["workspace_key"]!=workspace_key
            or current["customer_id"]!=customer_id or current["subscription_id"]!=subscription_id):
            raise ValueError("Workspace binding changed during reconciliation")
        if stamp<current["subscription_event_created"]:
            raise ValueError("Reconciliation timestamp predates a recorded provider event")
        c.execute("""UPDATE billing_workspace
            SET subscription_status=?,price_id=?,subscription_event_created=?
            WHERE id=1""",(status,price_id,stamp))
    return status

def register_billing_reconciliation(app,db):
    @app.post("/billing/reconcile")
    def reconcile_billing_status():
        # The normal guard checks session, CSRF and read-only viewer access.
        from billing import sdk
        stripe=sdk()
        def fetch(subscription_id):
            # Stripe SDK returns a StripeObject: convert to an ordinary dict
            # before validating provider-controlled fields.
            obj=stripe.Subscription.retrieve(subscription_id)
            return obj.to_dict_recursive() if hasattr(obj,"to_dict_recursive") else dict(obj)
        try:
            reconcile(db,fetch)
        except ValueError as exc:
            abort(409,str(exc))
        except Exception:
            app.logger.warning("Stripe reconciliation request failed",exc_info=False)
            abort(503,"Unable to verify current Stripe subscription status")
        return redirect("/billing",code=303)
