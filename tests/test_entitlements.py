import unittest
from unittest.mock import patch
from test_workspace import db
from plan_entitlements import allowance,can_claim

class EntitlementTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            row=c.execute("SELECT customer_id,subscription_id,subscription_status,price_id FROM billing_workspace WHERE id=1").fetchone()
            self.original=tuple(row)
            c.execute("""UPDATE billing_workspace SET customer_id='cus_mock',
                subscription_id='sub_mock',subscription_status='active',price_id='price_mock' WHERE id=1""")
        self.env={"MAILNADO_REQUIRE_SUBSCRIPTION":"1","MAILNADO_PRICE_PRO":"price_mock",
                  "MAILNADO_MONTHLY_PRO_LIMIT":"50"}
    def tearDown(self):
        with db() as c:
            c.execute("""UPDATE billing_workspace SET customer_id=?,subscription_id=?,
              subscription_status=?,price_id=? WHERE id=1""",self.original)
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
    def test_opt_out_for_operator_workspace_only(self):
        with db() as c:
            self.assertIsNone(allowance(c,{"MAILNADO_REQUIRE_SUBSCRIPTION":"0"}))
