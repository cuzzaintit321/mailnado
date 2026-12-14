import unittest
from test_workspace import app

class DashboardDesignTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s: csrf=s["csrf"]
        self.assertEqual(self.client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
    def test_dashboard_sections(self):
        r=self.client.get("/")
        self.assertEqual(r.status_code,200)
        html=r.data.decode()
        for label in ("Workspace overview","Eligible subscribers","Create a campaign","Add subscribers",
                      "Saved campaigns","Template library","Settings","Provider events","MailNado"):
            self.assertIn(label,html)
        for route in ('action="/contacts"','action="/campaigns"','action="/contacts/import"',
                      'href="/billing"','href="/analytics"','href="/audiences"'):
            self.assertIn(route,html)
    def test_login_and_guard_remain(self):
        self.assertEqual(app.test_client().get("/").status_code,302)
        self.assertIn(b"Administrator sign in",app.test_client().get("/login").data)
