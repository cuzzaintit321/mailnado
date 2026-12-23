import unittest
import secrets
from test_workspace import app,db

class OneClickTests(unittest.TestCase):
    def setUp(self):
        self.token=secrets.token_urlsafe(32)
        self.email="oneclick-"+self.token[:14]+"@example.test"
        with db() as c:
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
            c.execute("INSERT INTO unsubscribe_tokens(token,email) VALUES(?,?)",(self.token,self.email))
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM unsubscribe_tokens WHERE token=?",(self.token,))
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
    def test_valid_one_click_without_session_and_repeatable(self):
        path="/unsubscribe-one-click/"+self.token
        client=app.test_client()
        payload="List-Unsubscribe=One-Click"
        for _ in range(2):
            r=client.post(path,data=payload,content_type="application/x-www-form-urlencoded")
            self.assertEqual(r.status_code,200)
        with db() as c:
            self.assertEqual(c.execute("SELECT consent FROM contacts WHERE email=?",(self.email,)).fetchone()[0],"unsubscribed")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM suppressions WHERE email=?",(self.email,)).fetchone()[0],1)
    def test_invalid_payload_or_token_cannot_suppress(self):
        path="/unsubscribe-one-click/"+self.token
        client=app.test_client()
        self.assertEqual(client.get(path).status_code,405)
        self.assertEqual(client.post(path,data="wrong=1",content_type="application/x-www-form-urlencoded").status_code,400)
        self.assertEqual(client.post(path,data="List-Unsubscribe=One-Click",content_type="text/plain").status_code,415)
        self.assertEqual(client.post("/unsubscribe-one-click/invalid",data="List-Unsubscribe=One-Click",content_type="application/x-www-form-urlencoded").status_code,404)
        with db() as c:
            self.assertEqual(c.execute("SELECT consent FROM contacts WHERE email=?",(self.email,)).fetchone()[0],"opted_in")
