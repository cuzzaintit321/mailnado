import unittest
from unittest.mock import patch
from test_workspace import db
from plan_entitlements import allowance,can_claim

class EntitlementTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            row=c.execute("SELECT customer_id,subscription_id,subscription_status,price_id,subscription_event_created FROM billing_workspace WHERE id=1").fetchone()
            self.original=tuple(row)
            c.execute("""UPDATE billing_workspace SET customer_id='cus_mock',
                subscription_id='sub_mock',subscription_status='active',price_id='price_mock',
                subscription_event_created=0 WHERE id=1""")
        self.env={"MAILNADO_REQUIRE_SUBSCRIPTION":"1","MAILNADO_PRICE_PRO":"price_mock",
                  "MAILNADO_MONTHLY_PRO_LIMIT":"50"}
    def tearDown(self):
        with db() as c:
            c.execute("""UPDATE billing_workspace SET customer_id=?,subscription_id=?,
              subscription_status=?,price_id=?,subscription_event_created=? WHERE id=1""",self.original)
    def test_active_matching_entitlement(self):
        with db() as c:
            self.assertEqual(allowance(c,self.env),50)
            self.assertTrue(can_claim(c,self.env))
    def test_status_unknown_price_and_limit_fail_closed(self):
        with db() as c:
            c.execute("UPDATE billing_workspace SET subscription_status='past_due' WHERE id=1")
            self.assertEqual(allowance(c,self.env),0)
            c.execute("UPDATE billing_workspace SET subscription_status='active' WHERE id=1")
            self.assertEqual(allowance(c,{**self.env,"MAILNADO_MONTHLY_PRO_LIMIT":"garbage"}),0)
            self.assertEqual(allowance(c,{**self.env,"MAILNADO_PRICE_PRO":"price_elsewhere"}),0)
    def test_production_disallows_stale_entitlement_and_accepts_fresh(self):
        prod={**self.env, "MAILNADO_DEPLOYMENT_MODE":"production"}
        with db() as c:
            c.execute("UPDATE billing_workspace SET subscription_event_created=? WHERE id=1",(1000,))
            self.assertEqual(allowance(c,prod,now=22601),0)
            self.assertFalse(can_claim(c,prod,now=22601))
            self.assertEqual(allowance(c,prod,now=22600),50)
            self.assertTrue(can_claim(c,prod,now=22600))
            c.execute("UPDATE billing_workspace SET subscription_event_created=? WHERE id=1",(0,))
            self.assertEqual(allowance(c,prod,now=22600),0)
            c.execute("UPDATE billing_workspace SET subscription_event_created=? WHERE id=1",(23000,))
            self.assertEqual(allowance(c,prod,now=22600),0)
            c.execute("UPDATE billing_workspace SET subscription_event_created=? WHERE id=1",(22700,))
            self.assertEqual(allowance(c,prod,now=22600),50)

    def test_production_rejects_unsafe_staleness_limits(self):
        prod={**self.env, "MAILNADO_DEPLOYMENT_MODE":"production"}
        with db() as c:
            c.execute("UPDATE billing_workspace SET subscription_event_created=1000 WHERE id=1")
            for value in ("0","899","86401","bad",""):
                with self.subTest(value=value):
                    self.assertEqual(allowance(c,{**prod,"MAILNADO_SUBSCRIPTION_MAX_AGE_SECONDS":value},now=1000),0)
            self.assertEqual(allowance(c,{**prod,"MAILNADO_SUBSCRIPTION_MAX_AGE_SECONDS":"900"},now=1900),50)
            self.assertEqual(allowance(c,{**prod,"MAILNADO_SUBSCRIPTION_MAX_AGE_SECONDS":"900"},now=1901),0)

    def test_private_workspace_retains_previous_billing_behavior(self):
        with db() as c:
            c.execute("UPDATE billing_workspace SET subscription_event_created=0 WHERE id=1")
            self.assertEqual(allowance(c,self.env,now=99999999),50)

    def test_opt_out_for_operator_workspace_only(self):
        with db() as c:
            self.assertIsNone(allowance(c,{"MAILNADO_REQUIRE_SUBSCRIPTION":"0"}))
