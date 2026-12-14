import os
import unittest
from unittest.mock import patch
from test_workspace import app,db

class StripeOrderingTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        with db() as c:
            w=c.execute("""SELECT customer_id,subscription_id,subscription_status,
                price_id,subscription_event_created,workspace_key
                FROM billing_workspace WHERE id=1""").fetchone()
            self.original=tuple(w[:5])
            self.key=w["workspace_key"]
            c.execute("""UPDATE billing_workspace SET customer_id='cus_ordering',
                subscription_id='sub_ordering',subscription_status='none',price_id='',
                subscription_event_created=0 WHERE id=1""")
        self.env={"STRIPE_SECRET_KEY":"sk_test_dummy","STRIPE_WEBHOOK_SECRET":"whsec_dummy"}
    def tearDown(self):
        with db() as c:
            c.execute("""UPDATE billing_workspace SET customer_id=?,subscription_id=?,
               subscription_status=?,price_id=?,subscription_event_created=?
               WHERE id=1""",self.original)
            c.execute("DELETE FROM stripe_webhook_events WHERE id LIKE 'evt_ordering_%'")
    def event(self,id_,kind,stamp,status="active"):
        obj={"id":"sub_ordering","customer":"cus_ordering","status":status,
             "metadata":{"application":"mailnado","workspace_key":self.key},
             "items":{"data":[{"price":{"id":"price_ordering"}}]}}
        return {"id":id_,"type":kind,"created":stamp,"data":{"object":obj}}
    def post(self,event):
        with patch.dict(os.environ,self.env),patch("stripe.Webhook.construct_event",return_value=event):
            r=self.client.post("/stripe/webhook",data=b"{}",headers={"Stripe-Signature":"mock"})
        self.assertEqual(r.status_code,200)
    def status(self):
        with db() as c:
            row=c.execute("""SELECT subscription_status,subscription_event_created
                FROM billing_workspace WHERE id=1""").fetchone()
            return tuple(row)
    def test_old_activation_cannot_reverse_cancellation(self):
        self.post(self.event("evt_ordering_1","customer.subscription.updated",100,"active"))
        self.assertEqual(self.status(),("active",100))
        self.post(self.event("evt_ordering_2","customer.subscription.deleted",110,"canceled"))
        self.assertEqual(self.status(),("canceled",110))
        self.post(self.event("evt_ordering_3","customer.subscription.updated",105,"active"))
        self.assertEqual(self.status(),("canceled",110))
        self.post(self.event("evt_ordering_4","customer.subscription.updated",110,"active"))
        self.assertEqual(self.status(),("canceled",110))
    def test_same_second_cancellation_precedence(self):
        self.post(self.event("evt_ordering_5","customer.subscription.updated",200,"active"))
        self.post(self.event("evt_ordering_6","customer.subscription.deleted",200,"canceled"))
        self.assertEqual(self.status(),("canceled",200))
    def test_checkout_cannot_replace_existing_subscription(self):
        checkout={"id":"evt_ordering_checkout","type":"checkout.session.completed",
          "created":300,"data":{"object":{
          "id":"cs_test_other","mode":"subscription","payment_status":"paid",
          "customer":"cus_ordering","subscription":"sub_unrelated",
          "client_reference_id":self.key,
          "metadata":{"application":"mailnado","workspace_key":self.key}}}}
        self.post(checkout)
        with db() as c:
            row=c.execute("SELECT subscription_id FROM billing_workspace WHERE id=1").fetchone()
            self.assertEqual(row[0],"sub_ordering")
        # A properly scoped checkout for the existing subscription remains idempotent.
        checkout["id"]="evt_ordering_checkout_valid"
        checkout["data"]["object"]["subscription"]="sub_ordering"
        self.post(checkout)
        with db() as c:
            self.assertEqual(c.execute("SELECT subscription_id FROM billing_workspace WHERE id=1").fetchone()[0],"sub_ordering")
    def test_stale_checkout_cannot_restore_recorded_binding(self):
        with db() as c:
            c.execute("UPDATE billing_workspace SET subscription_event_created=350 WHERE id=1")
        checkout={"id":"evt_ordering_checkout_stale","type":"checkout.session.completed",
          "created":250,"data":{"object":{
          "mode":"subscription","payment_status":"paid","customer":"cus_ordering",
          "subscription":"sub_ordering","client_reference_id":self.key,
          "metadata":{"application":"mailnado","workspace_key":self.key}}}}
        self.post(checkout)
        self.assertEqual(self.status(),("none",350))
    def test_malformed_timestamp_does_not_mutate(self):
        with patch.dict(os.environ,self.env),patch("stripe.Webhook.construct_event",
                    return_value=self.event("evt_ordering_7","customer.subscription.updated",None)):
            self.assertEqual(self.client.post("/stripe/webhook",data=b"{}").status_code,400)
        self.assertEqual(self.status(),("none",0))
