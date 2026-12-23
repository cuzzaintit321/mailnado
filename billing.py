"""Opt-in Stripe subscription billing for separately provisioned MailNado workspaces."""
import os
import secrets
from urllib.parse import urlsplit
from flask import abort, redirect, request, render_template_string

PLANS = ("starter", "pro", "business")
def sdk():
    import stripe
    if not os.getenv("STRIPE_SECRET_KEY"):
        abort(503, "Stripe is not configured")
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    return stripe

def url(name):
    value=os.getenv(name, "")
    p=urlsplit(value)
    if p.scheme != "https" or not p.netloc or p.username or p.password:
        abort(503, "HTTPS billing return URL required")
    return value

def customer(obj):
    v=obj.get("customer")
    return v.get("id","") if isinstance(v,dict) else v

def register_billing(app,db):
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS billing_workspace(
          id INTEGER PRIMARY KEY CHECK(id=1), workspace_key TEXT NOT NULL UNIQUE,
          customer_id TEXT NOT NULL DEFAULT '', subscription_id TEXT NOT NULL DEFAULT '',
          subscription_status TEXT NOT NULL DEFAULT 'none', price_id TEXT NOT NULL DEFAULT '');
          CREATE TABLE IF NOT EXISTS stripe_webhook_events(
          id TEXT PRIMARY KEY, event_type TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);""")
        cols={row["name"] for row in c.execute("PRAGMA table_info(billing_workspace)")}
        if "subscription_event_created" not in cols:
            c.execute("ALTER TABLE billing_workspace ADD COLUMN subscription_event_created INTEGER NOT NULL DEFAULT 0")
        c.execute("INSERT OR IGNORE INTO billing_workspace(id,workspace_key) VALUES(1,?)",(secrets.token_urlsafe(24),))
    def workspace():
        with db() as c:
            return dict(c.execute("SELECT * FROM billing_workspace WHERE id=1").fetchone())

    @app.get("/billing")
    def billing_page():
        w=workspace()
        plans=[(p,bool(os.getenv("MAILNADO_PRICE_"+p.upper()))) for p in PLANS]
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MailNado Billing</title>
        <h1>MailNado Billing</h1><a href="/">Dashboard</a><p>Subscription status: {{w.subscription_status}}</p>
        <p>Optional billing for an operator-managed workspace. Payment does not enable bulk sending.</p>
        {% if w.customer_id and w.subscription_id %}
        <form method="post" action="/billing/reconcile">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <button>Verify current subscription with Stripe</button></form>
        {% endif %}
        {% for p,configured in plans %}{% if configured %}
        <form method="post" action="/billing/checkout"><input type="hidden" name="csrf" value="{{session.csrf}}">
        <input type="hidden" name="plan" value="{{p}}"><button>Subscribe: {{p|capitalize}}</button></form>{% endif %}{% endfor %}
        {% if w.customer_id %}<form method="post" action="/billing/portal">
        <input type="hidden" name="csrf" value="{{session.csrf}}"><button>Manage subscription</button></form>{% endif %}
        </html>""",w=w,plans=plans)

    @app.post("/billing/checkout")
    def billing_checkout():
        plan=request.form.get("plan","")
        if plan not in PLANS: abort(400)
        price=os.getenv("MAILNADO_PRICE_"+plan.upper(),"")
        if not price.startswith("price_"): abort(503,"Price not configured")
        stripe=sdk()
        w=workspace()
        data=dict(mode="subscription",line_items=[dict(price=price,quantity=1)],
                  success_url=url("STRIPE_SUCCESS_URL")+"?session_id={CHECKOUT_SESSION_ID}",
                  cancel_url=url("STRIPE_CANCEL_URL"),
                  client_reference_id=w["workspace_key"],
                  metadata=dict(application="mailnado",workspace_key=w["workspace_key"]),
                  subscription_data=dict(metadata=dict(application="mailnado",workspace_key=w["workspace_key"])))
        if w["customer_id"]: data["customer"]=w["customer_id"]
        result=stripe.checkout.Session.create(**data)
        if urlsplit(result.url or "").scheme!="https":
            abort(502,"Invalid billing checkout redirect")
        return redirect(result.url,code=303)

    @app.post("/billing/portal")
    def billing_portal():
        w=workspace()
        if not w["customer_id"]: abort(409)
        stripe=sdk()
        result=stripe.billing_portal.Session.create(customer=w["customer_id"],return_url=url("STRIPE_CANCEL_URL"))
        if urlsplit(result.url or "").scheme!="https":
            abort(502,"Invalid billing portal redirect")
        return redirect(result.url,code=303)

    @app.post("/stripe/webhook")
    def stripe_webhook():
        secret=os.getenv("STRIPE_WEBHOOK_SECRET")
        if not secret: abort(503)
        stripe=sdk()
        try:
            event=stripe.Webhook.construct_event(request.get_data(cache=False),
                request.headers.get("Stripe-Signature",""),secret)
        except Exception:
            abort(400,"Invalid webhook signature")
        eid=event.get("id","")
        kind=event.get("type","")
        event_created=event.get("created")
        if not isinstance(event_created,int) or isinstance(event_created,bool) or event_created<=0:
            abort(400,"Stripe event timestamp required")
        if not isinstance(eid,str) or not eid.startswith("evt_"): abort(400)
        obj=event.get("data",{}).get("object",{})
        if not isinstance(obj,dict): abort(400)
        allowed=("checkout.session.completed","customer.subscription.created",
                 "customer.subscription.updated","customer.subscription.deleted",
                 "invoice.paid","invoice.payment_failed")
        if kind not in allowed: return "",200
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM stripe_webhook_events WHERE id=?",(eid,)).fetchone():
                return "",200
            w=c.execute("SELECT * FROM billing_workspace WHERE id=1").fetchone()
            cust=customer(obj)
            if kind=="checkout.session.completed":
                m=obj.get("metadata") or {}
                if (obj.get("mode")=="subscription" and obj.get("payment_status") in ("paid","no_payment_required")
                    and obj.get("client_reference_id")==w["workspace_key"]
                    and m.get("workspace_key")==w["workspace_key"] and m.get("application")=="mailnado"
                    and isinstance(cust,str) and cust.startswith("cus_")
                    and (not w["customer_id"] or w["customer_id"]==cust)):
                    sub=obj.get("subscription")
                    if isinstance(sub,dict): sub=sub.get("id")
                    # An old or unrelated checkout must never swap an existing
                    # subscription binding. Replacing subscriptions requires
                    # deliberate operator reconciliation, not a stale webhook.
                    if (isinstance(sub,str) and sub.startswith("sub_")
                        and (not w["subscription_id"] or w["subscription_id"]==sub)
                        and event_created>=w["subscription_event_created"]):
                        c.execute("""UPDATE billing_workspace SET
                            customer_id=?,subscription_id=? WHERE id=1""",(cust,sub))
            elif cust and cust==w["customer_id"]:
                if kind.startswith("customer.subscription."):
                    m=obj.get("metadata") or {}
                    if (m.get("application")=="mailnado" and m.get("workspace_key")==w["workspace_key"]
                        and obj.get("id")==w["subscription_id"]):
                        last=w["subscription_event_created"]
                        # Fail closed for simultaneous or out-of-order provider events:
                        # a same-second cancellation wins, while same-second activation
                        # is not allowed to supersede an already recorded event.
                        new_cancellation=(kind=="customer.subscription.deleted")
                        newer=(event_created>last or
                               (event_created==last and new_cancellation and
                                w["subscription_status"]!="canceled"))
                        if newer:
                            items=obj.get("items",{}).get("data",[])
                            price=items[0].get("price",{}).get("id","") if items else ""
                            status="canceled" if new_cancellation else obj.get("status","unknown")
                            c.execute("""UPDATE billing_workspace SET
                                subscription_status=?,price_id=?,subscription_event_created=?
                                WHERE id=1""",(status,price,event_created))
                elif kind=="invoice.payment_failed":
                    sub=obj.get("subscription")
                    if sub and sub==w["subscription_id"] and event_created>w["subscription_event_created"]:
                        c.execute("""UPDATE billing_workspace
                            SET subscription_status='past_due',subscription_event_created=?
                            WHERE id=1""",(event_created,))
            c.execute("INSERT INTO stripe_webhook_events(id,event_type) VALUES(?,?)",(eid,kind))
        return "",200
