import unittest
from test_workspace import app,db
from api_integrations import digest

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s:csrf=s["csrf"]
        self.client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
        response=self.client.post("/integrations/keys",data={"csrf":self.csrf,"name":"Test key","scopes":["contacts:read","contacts:suppress"]})
        self.assertEqual(response.status_code,200)
        import re
        self.token=re.search(rb"mn_[A-Za-z0-9_-]{40,100}",response.data).group(0).decode()
        with db() as c:self.keyid=c.execute("SELECT id FROM api_keys WHERE token_hash=?",(digest(self.token),)).fetchone()[0]
        self.email="api-"+str(self.keyid)+"@example.test"
        with db() as c:c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM api_usage WHERE api_key_id=?",(self.keyid,))
            c.execute("DELETE FROM api_keys WHERE id=?",(self.keyid,))
    def headers(self):
        return {"Authorization":"Bearer "+self.token}
    def test_auth_scope_and_no_session_bypass(self):
        self.assertEqual(app.test_client().get("/api/v1/contacts").status_code,401)
        self.assertEqual(self.client.get("/api/v1/contacts").status_code,401)
        r=app.test_client().get("/api/v1/contacts",headers=self.headers())
        self.assertEqual(r.status_code,200)
        self.assertTrue(any(x["email"]==self.email for x in r.json["data"]))
        self.assertEqual(app.test_client().get("/api/v1/campaigns",headers=self.headers()).status_code,403)
        self.assertEqual(app.test_client().post("/contacts",data={"email":"bad"}).status_code,302)
    def test_api_suppression_is_monotonic(self):
        r=app.test_client().post("/api/v1/suppressions",json={"email":self.email},headers=self.headers())
        self.assertEqual(r.status_code,200)
        self.assertEqual(app.test_client().post("/api/v1/suppressions",json={"email":self.email},
                                                headers=self.headers()).status_code,200)
        with db() as c:
            self.assertEqual(c.execute("SELECT consent FROM contacts WHERE email=?",(self.email,)).fetchone()[0],"unsubscribed")
            self.assertIsNotNone(c.execute("SELECT 1 FROM suppressions WHERE email=?",(self.email,)).fetchone())
    def test_revocation_and_secret_storage(self):
        with db() as c:
            row=c.execute("SELECT token_hash FROM api_keys WHERE id=?",(self.keyid,)).fetchone()
            self.assertNotEqual(row["token_hash"],self.token)
        self.assertEqual(self.client.post(f"/integrations/keys/{self.keyid}/revoke",data={"csrf":self.csrf}).status_code,303)
        self.assertEqual(app.test_client().get("/api/v1/contacts",headers=self.headers()).status_code,401)
    def test_validation(self):
        self.assertEqual(app.test_client().post("/api/v1/suppressions",json={"email":"invalid"},headers=self.headers()).status_code,400)
        self.assertEqual(app.test_client().post("/api/v1/suppressions",data="hello",headers=self.headers()).status_code,415)
        self.assertEqual(app.test_client().get("/api/v1/contacts?offset=-1",headers=self.headers()).status_code,400)
