import unittest
from datetime import datetime,timezone,timedelta
from test_workspace import app,db
from automation import enroll,process_due,initialize
class AutomationTests(unittest.TestCase):
    def setUp(self):
        initialize(db)
        with db() as c:
            self.email="automate-"+str(id(self))+"@example.test"
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
            self.cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('Welcome','Body')").lastrowid
            self.jid=c.execute("INSERT INTO automation_journeys(name,active) VALUES('Welcome journey',1)").lastrowid
            c.execute("INSERT INTO automation_steps(journey_id,position,kind,wait_minutes) VALUES(?,1,'wait',30)",(self.jid,))
            c.execute("INSERT INTO automation_steps(journey_id,position,kind,campaign_id) VALUES(?,2,'simulate',?)",(self.jid,self.cid))
        self.now=datetime(2026,12,14,12,tzinfo=timezone.utc)
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM automation_simulations WHERE enrollment_id IN (SELECT id FROM automation_enrollments WHERE journey_id=?)",(self.jid,))
            c.execute("DELETE FROM automation_enrollments WHERE journey_id=?",(self.jid,))
            c.execute("DELETE FROM automation_steps WHERE journey_id=?",(self.jid,))
            c.execute("DELETE FROM automation_journeys WHERE id=?",(self.jid,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.cid,))
    def test_wait_and_simulated_message_once(self):
        self.assertEqual(enroll(db,self.jid,self.email,self.now),1)
        self.assertEqual(enroll(db,self.jid,self.email,self.now),0)
        self.assertEqual(process_due(db,self.now)["waited"],1)
        self.assertEqual(process_due(db,self.now)["simulated"],0)
        future=self.now+timedelta(minutes=31)
        self.assertEqual(process_due(db,future)["simulated"],1)
        self.assertEqual(process_due(db,future)["simulated"],0)
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM automation_simulations WHERE email=?",(self.email,)).fetchone()[0],1)
            self.assertEqual(c.execute("SELECT state FROM automation_enrollments WHERE journey_id=?",(self.jid,)).fetchone()[0],"completed")
    def test_suppression_rechecked(self):
        enroll(db,self.jid,self.email,self.now)
        with db() as c:c.execute("INSERT INTO suppressions(email) VALUES(?)",(self.email,))
        self.assertEqual(process_due(db,self.now)["suppressed"],1)
        with db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM automation_simulations WHERE email=?",(self.email,)).fetchone()[0],0)
    def test_journey_paused(self):
        enroll(db,self.jid,self.email,self.now)
        with db() as c:c.execute("UPDATE automation_journeys SET active=0 WHERE id=?",(self.jid,))
        self.assertEqual(process_due(db,self.now)["paused"],1)
        with db() as c:self.assertEqual(c.execute("SELECT state FROM automation_enrollments WHERE journey_id=?",(self.jid,)).fetchone()[0],"queued")
    def test_auth_and_csrf(self):
        import time
        client=app.test_client()
        self.assertEqual(client.get("/automations").status_code,302)
        self.assertEqual(client.post("/automations",data={"name":"No token"}).status_code,302)
        with client.session_transaction() as s:
            s.update(auth=True,csrf="token",absolute_expiry=time.time()+3600)
        self.assertEqual(client.post("/automations",data={"name":"No token"}).status_code,403)
        self.assertEqual(client.get("/automations").status_code,200)
