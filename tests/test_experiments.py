import unittest
from test_workspace import db,app
from experiments import variant_for
from live_queue import prepare

class ExperimentTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES('Subject A','Body')").lastrowid
            self.email="ab-"+str(self.campaign)+"@example.test"
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s:token=s["csrf"]
        self.assertEqual(self.client.post("/login",data={"csrf":token,"password":"test-password"}).status_code,302)
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
    def tearDown(self):
        with db() as c:
            q=c.execute("SELECT id FROM campaign_queues WHERE campaign_id=?",(self.campaign,)).fetchone()
            if q:
                c.execute("DELETE FROM campaign_jobs WHERE queue_id=?",(q["id"],))
                c.execute("DELETE FROM campaign_queues WHERE id=?",(q["id"],))
            c.execute("DELETE FROM subject_experiments WHERE campaign_id=?",(self.campaign,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.campaign,))
    def test_persistent_assignment_and_no_rewrite_after_queue(self):
        self.assertEqual(variant_for(self.campaign,self.email),
                         variant_for(self.campaign,self.email.upper()))
        self.assertEqual(self.client.get("/experiments").status_code,200)
        r=self.client.post("/experiments",data={"csrf":self.csrf,"campaign":self.campaign,"subject_b":"Subject B"})
        self.assertEqual(r.status_code,303)
        q=prepare(db,self.campaign)
        page=self.client.get("/experiments")
        self.assertEqual(page.status_code,200)
        self.assertIn(b"Subject A",page.data)
        with db() as c:
            row=c.execute("SELECT variant,subject_override FROM campaign_jobs WHERE queue_id=?",(q,)).fetchone()
            v=variant_for(self.campaign,self.email)
            self.assertEqual(row["variant"],v)
            self.assertEqual(row["subject_override"],"Subject A" if v=="A" else "Subject B")
        self.assertEqual(self.client.post("/experiments",data={"csrf":self.csrf,
               "campaign":self.campaign,"subject_b":"Subject C"}).status_code,409)
    def test_validation_and_auth(self):
        self.assertEqual(app.test_client().get("/experiments").status_code,302)
        self.assertEqual(self.client.post("/experiments",data={"campaign":self.campaign,
                             "subject_b":"Other"}).status_code,403)
        self.assertEqual(self.client.post("/experiments",data={"csrf":self.csrf,"campaign":self.campaign,
                             "subject_b":"Subject A"}).status_code,400)
