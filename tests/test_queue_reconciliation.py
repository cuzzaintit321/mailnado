import unittest
from datetime import datetime,timezone,timedelta
from test_workspace import db,app
from live_queue import prepare,reconcile_stale_claims

class QueueReconciliationTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('Crash test','Body')").lastrowid
            self.email="stale-"+str(self.cid)+"@example.test"
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
        self.qid=prepare(db,self.cid)
        with db() as c:
            c.execute("UPDATE campaign_jobs SET state='attempting' WHERE queue_id=?",(self.qid,))
            c.execute("""INSERT INTO live_attempts(campaign_id,email,status,created_at)
               VALUES(?,?,'attempting','2026-01-01 00:00:00')""",(self.cid,self.email))
        self.now=datetime(2026,1,2,tzinfo=timezone.utc)
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM campaign_jobs WHERE queue_id=?",(self.qid,))
            c.execute("DELETE FROM campaign_queues WHERE id=?",(self.qid,))
            c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.cid,))
    def test_stale_never_returns_to_queued(self):
        self.assertEqual(reconcile_stale_claims(db,self.now),1)
        self.assertEqual(reconcile_stale_claims(db,self.now),0)
        with db() as c:
            self.assertEqual(c.execute("SELECT state FROM campaign_jobs WHERE queue_id=?",(self.qid,)).fetchone()[0],"unknown")
            self.assertEqual(c.execute("SELECT status FROM live_attempts WHERE campaign_id=?",(self.cid,)).fetchone()[0],"unknown")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM campaign_jobs WHERE queue_id=? AND state='queued'",(self.qid,)).fetchone()[0],0)
    def test_young_claim_is_not_reconciled(self):
        recent=(self.now-timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        with db() as c:
            c.execute("UPDATE live_attempts SET created_at=? WHERE campaign_id=?",(recent,self.cid))
        self.assertEqual(reconcile_stale_claims(db,self.now),0)
    def test_age_must_be_at_least_15_minutes(self):
        with self.assertRaises(ValueError):reconcile_stale_claims(db,self.now,60)
    def test_manual_route_requires_admin_and_csrf(self):
        url="/campaign-queue/reconcile-stale"
        client=app.test_client()
        self.assertEqual(client.post(url,data={"confirm":"yes"}).status_code,302)
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post(url,data={"csrf":csrf}).status_code,403)
        self.assertEqual(client.post(url,data={"csrf":csrf,"confirm":"yes"}).status_code,303)
