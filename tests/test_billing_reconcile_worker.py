import unittest
from unittest.mock import patch

from test_workspace import db
from billing_reconcile_worker import enabled, interval_seconds, tick

ENABLED={"BILLING_RECONCILIATION_WORKER_ENABLED":"1",
         "MAILNADO_REQUIRE_SUBSCRIPTION":"1",
         "STRIPE_SECRET_KEY":"sk_test_ci_dummy"}

class BillingWorkerTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            row=c.execute("""SELECT customer_id,subscription_id,subscription_status,
                    price_id,subscription_event_created,workspace_key
                    FROM billing_workspace WHERE id=1""").fetchone()
            self.old=tuple(row[:5])
            self.key=row["workspace_key"]
            c.execute("""UPDATE billing_workspace SET
                customer_id='cus_worker',subscription_id='sub_worker',
                subscription_status='active',price_id='price_valid',
                subscription_event_created=100 WHERE id=1""")
    def tearDown(self):
        with db() as c:
            c.execute("""UPDATE billing_workspace SET customer_id=?,subscription_id=?,
                subscription_status=?,price_id=?,subscription_event_created=?
                WHERE id=1""",self.old)
    def obj(self,**changes):
        value={"id":"sub_worker","customer":"cus_worker","status":"canceled",
            "metadata":{"application":"mailnado","workspace_key":self.key},
            "items":{"data":[{"price":{"id":"price_valid"}}]}}
        value.update(changes)
        return value
    def status(self):
        with db() as c:
            return c.execute("SELECT subscription_status FROM billing_workspace WHERE id=1").fetchone()[0]
    def test_disabled_without_all_explicit_switches(self):
        for config in ({}, {"BILLING_RECONCILIATION_WORKER_ENABLED":"1"},
                       {"BILLING_RECONCILIATION_WORKER_ENABLED":"1","STRIPE_SECRET_KEY":"sk_test_ci"}):
            self.assertFalse(enabled(config))
            with self.assertRaises(PermissionError):
                tick(db, lambda sid:self.obj(), config)
        self.assertEqual(self.status(),"active")
    def test_read_only_provider_reconciliation_updates_known_subscription(self):
        seen=[]
        def fetch(subscription):
            seen.append(subscription)
            return self.obj()
        with patch("billing_reconcile.time.time",return_value=200):
            self.assertEqual(tick(db,fetch,ENABLED),"canceled")
        self.assertEqual(seen,["sub_worker"])
        self.assertEqual(self.status(),"canceled")
    def test_foreign_subscription_does_not_change_entitlement(self):
        with patch("billing_reconcile.time.time",return_value=200):
            with self.assertRaises(ValueError):
                tick(db,lambda sid:self.obj(customer="cus_foreign"),ENABLED)
        self.assertEqual(self.status(),"active")
    def test_bounded_polling_frequency(self):
        self.assertEqual(interval_seconds({"BILLING_RECONCILIATION_INTERVAL_SECONDS":"900"}),900)
        self.assertEqual(interval_seconds({}),3600)
        for value in ("1","899","86401","junk"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    interval_seconds({"BILLING_RECONCILIATION_INTERVAL_SECONDS":value})
