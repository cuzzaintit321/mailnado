import unittest
from test_workspace import app,db
from social_planner import validate

class SocialPlannerTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s:csrf=s["csrf"]
        self.client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
    def tearDown(self):
        with db() as c:c.execute("DELETE FROM social_posts WHERE text IN ('=2+2','\t=2+2','Hello audience')")
    def test_validation(self):
        with self.assertRaises(ValueError):validate("bad-platform","Hello","")
        with self.assertRaises(ValueError):validate("facebook","Hello","nonsense")
    def test_save_and_export_safe_csv(self):
        response=self.client.post("/social",data={"csrf":self.csrf,"platform":"facebook",
             "text":"=2+2","scheduled":"2027-01-01T13:30"})
        self.assertEqual(response.status_code,303)
        with db() as c:
            row=c.execute("SELECT * FROM social_posts WHERE text='=2+2' ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(row["state"],"draft")
            self.assertEqual(row["scheduled_utc"],"2027-01-01T13:30")
        out=self.client.get("/social/export.csv")
        self.assertEqual(out.status_code,200)
        self.assertIn(b"'=2+2",out.data)
        self.assertEqual(self.client.post(f"/social/{row['id']}/state",data={"csrf":self.csrf,"state":"ready"}).status_code,303)
        with db() as c:
            c.execute("INSERT INTO social_posts(platform,text,scheduled_utc) VALUES('x','\t=2+2','')")
        out2=self.client.get("/social/export.csv")
        self.assertIn(b"'\t=2+2",out2.data)
    def test_private(self):
        self.assertEqual(app.test_client().get("/social").status_code,302)
        self.assertEqual(self.client.post("/social",data={"platform":"pinterest","text":"Hello audience"}).status_code,403)
