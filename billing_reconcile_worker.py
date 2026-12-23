"""Opt-in, read-only Stripe subscription state reconciliation worker.

Never creates customers, subscriptions, prices, checkout sessions or charges.
Cannot activate without an explicit operator flag. On provider failures it
reports an error without inventing payment state or changing entitlements.
"""
import logging
import os
import signal
import threading

from billing_reconcile import reconcile


def enabled(env=None):
    env = os.environ if env is None else env
    return (env.get("BILLING_RECONCILIATION_WORKER_ENABLED") == "1"
            and bool(env.get("STRIPE_SECRET_KEY"))
            and env.get("MAILNADO_REQUIRE_SUBSCRIPTION") == "1")


def interval_seconds(env=None):
    env = os.environ if env is None else env
    try:
        number = int(env.get("BILLING_RECONCILIATION_INTERVAL_SECONDS", "3600"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Billing reconciliation interval must be an integer") from exc
    if not 900 <= number <= 86400:
        raise ValueError("Billing reconciliation interval must be 900-86400 seconds")
    return number


def tick(db, provider=None, env=None):
    if not enabled(env):
        raise PermissionError("Automatic Stripe reconciliation is disabled")
    if provider is None:
        import stripe
        stripe.api_key = (os.environ if env is None else env)["STRIPE_SECRET_KEY"]
        def provider(subscription_id):
            result = stripe.Subscription.retrieve(subscription_id)
            return result.to_dict_recursive() if hasattr(result, "to_dict_recursive") else dict(result)
    return reconcile(db, provider)


def main():
    from app import db
    logging.basicConfig(level=logging.INFO)
    if not enabled():
        raise SystemExit("Stripe reconciliation worker explicitly disabled")
    interval = interval_seconds()
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop_event.set())
    while not stop_event.is_set():
        try:
            state = tick(db)
            logging.info("Subscription state reconciled: %s", state)
        except ValueError:
            # Unbound workspace or invalid remote state does not authorize delivery.
            logging.warning("Billing state could not be reconciled; inspect workspace binding")
        except Exception:
            logging.warning("Stripe reconciliation failed; previous state not refreshed")
        stop_event.wait(interval)


if __name__ == "__main__":
    main()
