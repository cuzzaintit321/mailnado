import unittest
from test_workspace import app, db
from contact_profiles import validate_fields,validate_tags
from segments import matching

class ContactProfileTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.cid=c.execute("INSERT INTO contacts(email,name,consent) VALUES(?,?,?)",
                    ("profile-test-"+str(id(self))+"@example.test","Test","opted_in")).lastrowid
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s: csrf=s["csrf"]
        self.assertEqual(self.client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with self.client.session_transaction() as s: self.csrf=s["csrf"]
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM contact_fields WHERE contact_id=?",(self.cid,))
            c.execute("DELETE FROM contact_tags WHERE contact_id=?",(self.cid,))
            c.execute("DELETE FROM contacts WHERE id=?",(self.cid,))
    def test_saved_fields_and_tags(self):
        path=f"/contacts/{self.cid}/profile"
        response=self.client.post(path,data={"csrf":self.csrf,"tags":"VIP, newsletter, VIP",
                        "field_key":["company","region"],"field_value":["Reboot Syndicate","Florida"]})
        self.assertEqual(response.status_code,303)
        self.assertIn(b"Reboot Syndicate",self.client.get(path).data)
        with db() as c:
            tags=[x["tag"] for x in c.execute("SELECT tag FROM contact_tags WHERE contact_id=?",(self.cid,))]
            self.assertEqual(sorted(tags),["newsletter","vip"])
            self.assertIn(self.cid,[r["id"] for r in matching(c,"","","vip")])
            self.assertNotIn(self.cid,[r["id"] for r in matching(c,"","","prospect")])
        self.assertEqual(self.client.post(path,data={"csrf":self.csrf,"tags":"loyal"}).status_code,303)
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM contact_fields WHERE contact_id=?",(self.cid,)).fetchone()[0],0)
    def test_validation_and_protection(self):
        path=f"/contacts/{self.cid}/profile"
        self.assertEqual(app.test_client().get(path).status_code,302)
        self.assertEqual(self.client.post(path,data={"tags":"vip"}).status_code,403)
        self.assertEqual(self.client.post(path,data={"csrf":self.csrf,"field_key":["bad key"],
                          "field_value":["value"]}).status_code,400)
        self.assertEqual(self.client.post(path,data={"csrf":self.csrf,"tags":"bad<script>"}).status_code,400)
        with self.assertRaises(ValueError):validate_fields([("a","x"),("a","y")])
        with self.assertRaises(ValueError):validate_tags("bad@tag")
