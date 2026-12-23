import unittest
from test_workspace import app,db
from block_editor import render_blocks,valid_block,valid_url
class BlockEditorTests(unittest.TestCase):
    def setUp(self):
        with db() as c:self.cid=c.execute("INSERT INTO campaigns(subject,body) VALUES('Blocks','Text')").lastrowid
        self.client=app.test_client()
        self.client.get("/login")
        with self.client.session_transaction() as s:csrf=s["csrf"]
        self.client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM email_blocks WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM email_block_themes WHERE campaign_id=?",(self.cid,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.cid,))
    def post(self,path,**fields):
        return self.client.post(path,data={"csrf":self.csrf,**fields})
    def test_safe_html_and_urls(self):
        self.assertFalse(valid_url("javascript:alert(1)"))
        self.assertFalse(valid_url("http://example.com"))
        self.assertFalse(valid_url("https://a.example.com/\nInjected"))
        self.assertTrue(valid_url("https://example.com/path"))
        with self.assertRaises(ValueError):valid_block("button","Click","http://test.com")
        doc=render_blocks([{"kind":"heading","text":"<script>alert(1)</script>","url":""},
                           {"kind":"button","text":"Click","url":"https://example.com/?a=1&b=2"}],"Hello")
        self.assertNotIn("<script>",doc)
        self.assertIn("&lt;script&gt;",doc)
        self.assertIn("a=1&amp;b=2",doc)
    def test_create_move_export_delete(self):
        path=f"/campaigns/{self.cid}/blocks"
        self.assertEqual(self.post(path,kind="heading",text="First",url="").status_code,303)
        self.assertEqual(self.post(path,kind="text",text="Second",url="").status_code,303)
        with db() as c:
            ids=[x["id"] for x in c.execute("SELECT id FROM email_blocks WHERE campaign_id=? ORDER BY position",(self.cid,))]
        self.assertEqual(self.post(f"{path}/{ids[1]}/move",direction="up").status_code,303)
        with db() as c:
            rows=c.execute("SELECT text FROM email_blocks WHERE campaign_id=? ORDER BY position",(self.cid,)).fetchall()
            self.assertEqual([r["text"] for r in rows],["Second","First"])
        self.assertEqual(self.client.get(path).status_code,200)
        exported=self.client.get(path+"/export")
        self.assertEqual(exported.status_code,200)
        self.assertIn(b"Second",exported.data)
        self.assertEqual(exported.headers["Content-Disposition"].split(";")[0],"attachment")
        self.assertEqual(exported.headers.get("Content-Security-Policy"),"sandbox")
        self.assertEqual(self.post(f"{path}/{ids[0]}/delete").status_code,303)
    def test_auth_csrf_and_invalid_button(self):
        path=f"/campaigns/{self.cid}/blocks"
        self.assertEqual(app.test_client().get(path).status_code,302)
        self.assertEqual(self.client.post(path,data={"kind":"text","text":"No csrf"}).status_code,403)
        self.assertEqual(self.post(path,kind="button",text="Open",url="http://example.com").status_code,400)
