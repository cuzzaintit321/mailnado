import unittest
from test_workspace import app,db
from api_integrations import digest
import re
class TagApiTests(unittest.TestCase):
    def setUp(self):
        c=app.test_client()
        c.get("/login")
        with c.session_transaction() as s:csrf=s["csrf"]
        c.post("/login",data={"csrf":csrf,"password":"test-password"})
        with c.session_transaction() as s:csrf=s["csrf"]
        r=c.post("/integrations/keys",data={"csrf":csrf,"name":"CRM tags","scopes":["contacts:tag"]})
        self.assertEqual(r.status_code,200)
        self.token=re.search(rb"mn_[A-Za-z0-9_-]{40,100}",r.data).group(0).decode()
        with db() as con:
            self.keyid=con.execute("SELECT id FROM api_keys WHERE token_hash=?",(digest(self.token),)).fetchone()[0]
            self.email="tags-api-"+str(self.keyid)+"@example.test"
            self.cid=con.execute("INSERT INTO contacts(email,consent) VALUES(?,'unknown')",(self.email,)).lastrowid
        self.api=app.test_client()
        self.headers={"Authorization":"Bearer "+self.token}
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM contact_tags WHERE contact_id=?",(self.cid,))
            c.execute("DELETE FROM contacts WHERE id=?",(self.cid,))
            c.execute("DELETE FROM api_usage WHERE api_key_id=?",(self.keyid,))
            c.execute("DELETE FROM api_keys WHERE id=?",(self.keyid,))
    def test_add_and_remove_tag_without_consent(self):
        path=f"/api/v1/contacts/{self.cid}/tags"
        self.assertEqual(self.api.post(path,json={"tag":"VIP"},headers=self.headers).status_code,200)
        self.assertEqual(self.api.post(path,json={"tag":"VIP"},headers=self.headers).status_code,200)
        with db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM contact_tags WHERE contact_id=?",(self.cid,)).fetchone()[0],1)
            self.assertEqual(c.execute("SELECT consent FROM contacts WHERE id=?",(self.cid,)).fetchone()[0],"unknown")
        self.assertEqual(self.api.delete(path+"/vip",headers=self.headers).status_code,200)
        self.assertEqual(self.api.get("/api/v1/contacts",headers=self.headers).status_code,403)
    def test_invalid_tags_rejected(self):
        path=f"/api/v1/contacts/{self.cid}/tags"
        self.assertEqual(self.api.post(path,json={"tag":"<script>"},headers=self.headers).status_code,400)
        self.assertEqual(self.api.post(path,json={"tag":"valid","consent":"opted_in"},headers=self.headers).status_code,400)
