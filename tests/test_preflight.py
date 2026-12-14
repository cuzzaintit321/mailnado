import unittest
from test_workspace import app, db
from preflight import analyze
class PreflightTests(unittest.TestCase):
    def test_detects_issues_and_no_fake_scores(self):
        issues=analyze("ACT NOW!!! "+("X"*75),"Free money — visit http://example.test")
        self.assertTrue(any("HTTP" in message for _,message in issues))
        self.assertTrue(any("promotional" in message for _,message in issues))
        self.assertTrue(any("65 characters" in message for _,message in issues))
        self.assertFalse(any("score" in message for _,message in issues))
    def test_requires_login_and_existing_campaign(self):
        with db() as c:
            campaign=c.execute("INSERT INTO campaigns(subject,body) VALUES(?,?)",
                ("Launch","A detailed text campaign for people who want updates.")).lastrowid
        try:
            self.assertEqual(app.test_client().get(f"/campaigns/{campaign}/preflight").status_code,302)
            client=app.test_client()
            client.get("/login")
            with client.session_transaction() as s:csrf=s["csrf"]
            client.post("/login",data={"csrf":csrf,"password":"test-password"})
            self.assertEqual(client.get(f"/campaigns/{campaign}/preflight").status_code,200)
            self.assertIn(b"Campaign preflight",client.get(f"/campaigns/{campaign}/preflight").data)
            self.assertEqual(client.get("/campaigns/99999999/preflight").status_code,404)
        finally:
            with db() as c:c.execute("DELETE FROM campaigns WHERE id=?",(campaign,))
