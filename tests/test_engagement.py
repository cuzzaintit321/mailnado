import io,unittest
from datetime import datetime, timezone
from test_workspace import db,app
from engagement import ingest_csv,summaries

class EngagementTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('Engagement','Message')").lastrowid
            self.email="engage-"+str(self.cid)+"@example.test"
            self.pid="provider-engagement-"+str(self.cid)
            c.execute("INSERT INTO live_attempts(campaign_id,email,status,provider_id) VALUES(?,?,'accepted',?)",
                      (self.cid,self.email,self.pid))
        self.now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM engagement_events WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.cid,))
    def csv(self,kind="click",email=None,provider=None):
        return ("provider_id,email,event_type,occurred_at\n"
                +f"{provider or self.pid},{email or self.email},{kind},{self.now}\n")
    def test_import_matches_existing_delivery_and_deduplicates(self):
        self.assertEqual(ingest_csv(db,self.csv())["imported"],1)
        self.assertEqual(ingest_csv(db,self.csv())["duplicates"],1)
        with db() as c:
            r=c.execute("SELECT COUNT(*) FROM engagement_events WHERE campaign_id=?",(self.cid,)).fetchone()[0]
            self.assertEqual(r,1)
        self.assertEqual(ingest_csv(db,self.csv(email="wrong@example.com"))["unmatched"],1)
        with db() as c:
            count=c.execute("SELECT COUNT(*) FROM engagement_events WHERE campaign_id=?",(self.cid,)).fetchone()[0]
            self.assertEqual(count,1)
    def test_invalid_data_rejected_atomically(self):
        bad=self.csv()+"garbage,person@example.com,click,invalid\n"
        with self.assertRaises(ValueError):ingest_csv(db,bad)
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM engagement_events WHERE campaign_id=?",(self.cid,)).fetchone()[0],0)
    def test_authenticated_upload(self):
        c=app.test_client()
        self.assertEqual(c.get("/engagement").status_code,302)
        c.get("/login")
        with c.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(c.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with c.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(c.post("/engagement",data={"csv":(io.BytesIO(self.csv().encode()),"events.csv")}).status_code,403)
        resp=c.post("/engagement",data={"csrf":csrf,"csv":(io.BytesIO(self.csv().encode()),"events.csv")},
                    content_type="multipart/form-data")
        self.assertEqual(resp.status_code,303)
        self.assertIn("imported=1",resp.headers["Location"])
        self.assertIn(b"Engagement analytics",c.get("/engagement").data)
