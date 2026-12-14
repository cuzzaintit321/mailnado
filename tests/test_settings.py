import unittest
from test_workspace import app, db
from settings import read_preferences

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s:
            token=s["csrf"]
        self.assertEqual(self.client.post("/login",data={"csrf":token,"password":"test-password"}).status_code,302)
        with self.client.session_transaction() as s:
            self.csrf=s["csrf"]

    def data(self,**overrides):
        data=dict(workspace_name="Space Coast",sender_display_name="MailNado News",
                  reply_to="hello@example.test",subject_prefix="[News] ",
                  draft_signature="Team MailNado")
        data.update(overrides)
        data["csrf"]=self.csrf
        return data

    def test_auth_and_csrf(self):
        self.assertEqual(app.test_client().get("/settings").status_code,302)
        self.assertEqual(self.client.post("/settings",data={}).status_code,403)

    def test_invalid_reply_to(self):
        self.assertEqual(self.client.post("/settings",data=self.data(reply_to="not-email")).status_code,400)

    def test_settings_save_and_draft_defaults(self):
        self.assertEqual(self.client.post("/settings",data=self.data()).status_code,303)
        self.assertEqual(read_preferences(db)["workspace_name"],"Space Coast")
        r=self.client.get("/settings")
        self.assertIn(b"Space Coast",r.data)
        self.assertIn(b"Settings saved",self.client.get("/settings?saved=1").data)
        response=self.client.post("/campaigns",data=dict(csrf=self.csrf,
                                  subject="Launch",body="Hello subscribers"))
        self.assertEqual(response.status_code,302)
        with db() as c:
            item=c.execute("SELECT subject,body FROM campaigns ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(item["subject"],"[News] Launch")
            self.assertEqual(item["body"],"Hello subscribers\n\nTeam MailNado")
        self.assertIn(b"Settings",self.client.get("/").data)

    def test_newline_header_rejected(self):
        self.assertEqual(self.client.post("/settings",
                         data=self.data(subject_prefix="Bad\nPrefix")).status_code,400)
