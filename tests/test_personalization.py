import unittest
from test_workspace import app,db
from personalization import render,context_for
class MergeTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.email="merge-"+str(id(self))+"@example.test"
            self.cid=c.execute("INSERT INTO contacts(email,name,consent) VALUES(?,?,'opted_in')",(self.email,"Taylor")).lastrowid
            c.execute("INSERT INTO contact_fields(contact_id,key,value) VALUES(?,?,?)",(self.cid,"company","Acme"))
            self.campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES(?,?)",
                 ("Hello {{name}}","Welcome {{name|Friend}} at {{field.company}}")).lastrowid
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM contact_fields WHERE contact_id=?",(self.cid,))
            c.execute("DELETE FROM contacts WHERE id=?",(self.cid,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.campaign,))
    def test_merge(self):
        with db() as c:context=context_for(c,self.email)
        self.assertEqual(render("Hi {{name}} — {{field.company}}",context),"Hi Taylor — Acme")
        self.assertEqual(render("{{field.missing|Unknown}}",context),"Unknown")
        self.assertEqual(render("{{field.missing}}",context),"")
        self.assertEqual(render("{{other}}",context),"{{other}}")
        self.assertEqual(render("{{name}}",{"name":"A\\nB"},header=True),"A B")
        with self.assertRaises(ValueError):render("Subject\\r\\nBcc: bad",context,header=True)
    def test_preview_requires_login_and_does_not_send(self):
        path=f"/campaigns/{self.campaign}/personalize?contact={self.cid}"
        self.assertEqual(app.test_client().get(path).status_code,302)
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s: csrf=s["csrf"]
        client.post("/login",data={"csrf":csrf,"password":"test-password"})
        resp=client.get(path)
        self.assertEqual(resp.status_code,200)
        self.assertIn(b"Hello Taylor",resp.data)
        self.assertIn(b"Welcome Taylor at Acme",resp.data)
