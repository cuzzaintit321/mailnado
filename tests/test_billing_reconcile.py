import unittest
from test_workspace import app,db
from billing_reconcile import reconcile

class BillingReconciliationTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            row=c.execute("""SELECT customer_id,subscription_id,subscription_status,
                    price_id,subscription_event_created,workspace_key
                    FROM billing_workspace WHERE id=1""").fetchone()
            self.original=tuple(row[:5])
            self.key=row["workspace_key"]
            c.execute("""UPDATE billing_workspace
                SET customer_id='cus_reconcile',subscription_id='sub_reconcile',
                subscription_status='active',price_id='price_old',
                subscription_event_created=100 WHERE id=1""")
    def tearDown(self):
        with db() as c:
            c.execute("""UPDATE billing_workspace
                SET customer_id=?,subscription_id=?,subscription_status=?,
                price_id=?,subscription_event_created=? WHERE id=1""",self.original)
    def obj(self,**overrides):
        obj={"id":"sub_reconcile","customer":"cus_reconcile",
            "status":"canceled",
            "metadata":{"application":"mailnado","workspace_key":self.key},
            "items":{"data":[{"price":{"id":"price_new"}}]}}
        obj.update(overrides)
        return obj
    def state(self):
        with db() as c:
            row=c.execute("""SELECT subscription_status,price_id,
                       subscription_event_created FROM billing_workspace WHERE id=1""").fetchone()
            return tuple(row)
    def test_provider_cancellation_disables_entitlement(self):
        seen=[]
        def fetch(sid):
            seen.append(sid)
            return self.obj()
        self.assertEqual(reconcile(db,fetch,now=200),"canceled")
        self.assertEqual(seen,["sub_reconcile"])
        self.assertEqual(self.state(),("canceled","price_new",200))
    def test_mismatched_customer_or_workspace_is_never_accepted(self):
        original=self.state()
        invalid=[
            self.obj(customer="cus_foreign"),
            self.obj(id="sub_foreign"),
            self.obj(metadata={"application":"mailnado","workspace_key":"foreign"}),
            self.obj(status="surprise"),
            self.obj(items={"data":[{"price":{"id":"price_a"}},{"price":{"id":"price_b"}}]})
        ]
        for payload in invalid[:4]:
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):reconcile(db,lambda sid,payload=payload:payload,now=300)
                self.assertEqual(self.state(),original)
        # Multi-price configuration is rejected as a valid entitlement price.
        self.assertEqual(reconcile(db,lambda sid:invalid[4],now=300),"canceled")
        self.assertEqual(self.state(),("canceled","",300))
    def test_local_stale_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):reconcile(db,lambda sid:self.obj(),now=99)
        self.assertEqual(self.state(),("active","price_old",100))
    def test_reconciliation_requires_authenticated_owner(self):
        client=app.test_client()
        self.assertEqual(client.post("/billing/reconcile").status_code,302)
        client.get("/login")
        with client.session_transaction() as sess:csrf=sess["csrf"]
        client.post("/login",data={"csrf":csrf,"password":"test-password"})
        self.assertEqual(client.post("/billing/reconcile").status_code,403)
