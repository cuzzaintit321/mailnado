import unittest
from datetime import datetime,timezone
from test_workspace import db
from automation import enroll_confirmed_signup,process_due
from landing_pages import confirm,make_hash

class TriggerTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.email="trigger-"+str(id(self))+"@example.test"
            self.page=c.execute("INSERT INTO signup_pages(slug,title,description,button_text) VALUES(?,?,?,?)",
                                ("trigger-"+str(id(self)),"Welcome","Test","Subscribe")).lastrowid
            self.campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES('Welcome','Body')").lastrowid
            self.journey=c.execute("""INSERT INTO automation_journeys(name,active,trigger_kind)
                 VALUES('Signup follow-up',1,'confirmed_signup')""").lastrowid
            c.execute("""INSERT INTO automation_steps(journey_id,position,kind,campaign_id)
                         VALUES(?,1,'simulate',?)""",(self.journey,self.campaign))
            self.token="confirmed-"+str(self.page)+"-longtoken123456789012345"
            c.execute("""INSERT INTO signup_pending(page_id,email,name,token_hash,expires_at)
              VALUES(?,?,?,?,datetime('now','+1 day'))""",
              (self.page,self.email,"Subscriber",make_hash(self.token)))
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM automation_simulations WHERE enrollment_id IN (SELECT id FROM automation_enrollments WHERE journey_id=?)",(self.journey,))
            c.execute("DELETE FROM automation_enrollments WHERE journey_id=?",(self.journey,))
            c.execute("DELETE FROM automation_steps WHERE journey_id=?",(self.journey,))
            c.execute("DELETE FROM automation_journeys WHERE id=?",(self.journey,))
            c.execute("DELETE FROM signup_pending WHERE page_id=?",(self.page,))
            c.execute("DELETE FROM signup_pages WHERE id=?",(self.page,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.campaign,))
    def test_confirmed_signup_enrolls_once_and_runs_only_simulation(self):
        self.assertTrue(confirm(db,self.token))
        with db() as c:
            r=c.execute("SELECT id FROM automation_enrollments WHERE journey_id=? AND email=?",(self.journey,self.email)).fetchone()
            self.assertIsNotNone(r)
            self.assertEqual(enroll_confirmed_signup(c,self.email),0)
        self.assertEqual(process_due(db,datetime.now(timezone.utc))["simulated"],1)
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM automation_simulations WHERE email=?",(self.email,)).fetchone()[0],1)
    def test_no_enrollment_when_journey_inactive(self):
        with db() as c:c.execute("UPDATE automation_journeys SET active=0 WHERE id=?",(self.journey,))
        self.assertTrue(confirm(db,self.token))
        with db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM automation_enrollments WHERE journey_id=?",(self.journey,)).fetchone()[0],0)
    def test_no_enrollment_of_suppressed_address(self):
        with db() as c:
            c.execute("INSERT INTO suppressions(email) VALUES(?)",(self.email,))
        with self.assertRaises(ValueError):confirm(db,self.token)
        with db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM automation_enrollments WHERE journey_id=?",(self.journey,)).fetchone()[0],0)
