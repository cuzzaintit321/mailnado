import unittest
from test_workspace import app,db
from team_access import authenticate

class TeamTests(unittest.TestCase):
    def setUp(self):
        self.admin=app.test_client()
        self.admin.get("/login")
        with self.admin.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(self.admin.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with self.admin.session_transaction() as s:self.csrf=s["csrf"]
        self.email="viewer-"+str(id(self))+"@example.test"
        self.password="viewer-test-password-123"
    def tearDown(self):
        with db() as c:c.execute("DELETE FROM workspace_viewers WHERE email=?",(self.email,))
    def create(self):
        r=self.admin.post("/team",data={"csrf":self.csrf,"email":self.email,"password":self.password})
        self.assertEqual(r.status_code,303)
    def viewer(self):
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"email":self.email,"password":self.password}).status_code,302)
        with client.session_transaction() as s:csrf=s["csrf"]
        return client,csrf
    def test_viewer_is_read_only_and_cannot_manage_privileged_pages(self):
        self.create()
        v,csrf=self.viewer()
        self.assertEqual(v.get("/").status_code,200)
        self.assertEqual(v.get("/analytics").status_code,200)
        self.assertEqual(v.get("/team").status_code,403)
        self.assertEqual(v.get("/integrations").status_code,403)
        self.assertEqual(v.get("/billing").status_code,403)
        self.assertEqual(v.post("/contacts",data={"csrf":csrf,"email":"notcreated@example.test"}).status_code,403)
        self.assertEqual(v.post("/campaign-queue/reconcile-stale",data={"csrf":csrf,"confirm":"yes"}).status_code,403)
        with db() as c:self.assertIsNone(c.execute("SELECT id FROM contacts WHERE email='notcreated@example.test'").fetchone())
    def test_revocation_invalidates_signed_in_session(self):
        self.create()
        viewer,_=self.viewer()
        with db() as c:uid=c.execute("SELECT id FROM workspace_viewers WHERE email=?",(self.email,)).fetchone()[0]
        self.assertEqual(self.admin.post(f"/team/{uid}/disable",data={"csrf":self.csrf}).status_code,303)
        self.assertEqual(viewer.get("/").status_code,403)
        self.assertIsNone(authenticate(db,self.email,self.password))
    def test_existing_admin_login_and_team_access(self):
        self.assertEqual(self.admin.get("/team").status_code,200)
        self.assertEqual(self.admin.get("/").status_code,200)
        self.assertEqual(app.test_client().get("/team").status_code,302)
        self.assertEqual(self.admin.post("/team",data={"csrf":self.csrf,"email":self.email,"password":"short"}).status_code,400)
