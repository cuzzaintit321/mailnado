import io
import unittest
from datetime import datetime,timezone
from test_workspace import app,db
from conversions import import_csv,summarize

class ConversionTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('Conversion test','Body')").lastrowid
            self.email="conversion-"+str(self.cid)+"@example.test"
            self.provider="conversion-provider-"+str(self.cid)
            c.execute("INSERT INTO live_attempts(campaign_id,email,status,provider_id) VALUES(?,?,'accepted',?)",
                      (self.cid,self.email,self.provider))
        self.time=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM conversion_events WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.cid,))
    def data(self,event="purchase",eid="test-conversion"):
        return ("event_id,provider_id,email,converted_at,event_name\n"+
            f"{eid}-{self.cid},{self.provider},{self.email},{self.time},{event}\n")
    def test_import_and_deduplication(self):
        self.assertEqual(import_csv(db,self.data())["imported"],1)
        self.assertEqual(import_csv(db,self.data())["duplicates"],1)
        with db() as c:
            r=c.execute("SELECT event_name FROM conversion_events WHERE campaign_id=?",(self.cid,)).fetchone()
            self.assertEqual(r["event_name"],"purchase")
        self.assertTrue(any(x["campaign_id"]==self.cid for x in summarize(db)))
    def test_invalid_and_conflicting_ids(self):
        with self.assertRaises(ValueError):import_csv(db,self.data(event="bad event"))
        self.assertEqual(import_csv(db,self.data())["imported"],1)
        with self.assertRaises(ValueError):import_csv(db,self.data(event="signup"))
        with db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM conversion_events WHERE campaign_id=?",(self.cid,)).fetchone()[0],1)
    def test_auth_and_csrf(self):
        client=app.test_client()
        self.assertEqual(client.get("/conversions").status_code,302)
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/conversions",data={"csv":(io.BytesIO(self.data().encode()),"c.csv")},
                          content_type="multipart/form-data").status_code,403)
        resp=client.post("/conversions",data={"csrf":csrf,"csv":(io.BytesIO(self.data().encode()),"c.csv")},
                          content_type="multipart/form-data")
        self.assertEqual(resp.status_code,303)
