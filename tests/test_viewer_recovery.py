import re
import unittest
from test_workspace import app,db
from team_access import authenticate

class ViewerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.owner=app.test_client()
        self.owner.get("/login")
        with self.owner.session_transaction() as s:csrf=s["csrf"]
        self.owner.post("/login",data={"csrf":csrf,"password":"test-password"})
        with self.owner.session_transaction() as s:self.csrf=s["csrf"]
        self.email="recovery-"+str(id(self))+"@example.test"
        self.old_password="long-original-password"
        self.assertEqual(self.owner.post("/team",data={"csrf":self.csrf,"email":self.email,
                    "password":self.old_password}).status_code,303)
        with db() as c:self.uid=c.execute("SELECT id FROM workspace_viewers WHERE email=?",(self.email,)).fetchone()[0]
    def tearDown(self):
        with db() as c:c.execute("DELETE FROM workspace_viewers WHERE id=?",(self.uid,))
    def viewer(self,password):
        c=app.test_client()
        c.get("/login")
        with c.session_transaction() as s:csrf=s["csrf"]
        result=c.post("/login",data={"csrf":csrf,"email":self.email,"password":password})
        return c,result
    def test_password_reset_revokes_old_session_and_credential(self):
        viewer,r=self.viewer(self.old_password)
        self.assertEqual(r.status_code,302)
        self.assertEqual(viewer.get("/").status_code,200)
        response=self.owner.post(f"/team/{self.uid}/reset",data={"csrf":self.csrf})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        value=re.search(rb"<pre>([A-Za-z0-9_-]{30,})</pre>",response.data)
        self.assertIsNotNone(value)
        temporary=value.group(1).decode()
        self.assertEqual(viewer.get("/").status_code,403)
        self.assertIsNone(authenticate(db,self.email,self.old_password))
        self.assertIsNotNone(authenticate(db,self.email,temporary))
        _,login=self.viewer(temporary)
        self.assertEqual(login.status_code,302)
    def test_reset_owner_only_and_csrf_protected(self):
        self.assertEqual(self.owner.post(f"/team/{self.uid}/reset").status_code,403)
        viewer,login=self.viewer(self.old_password)
        self.assertEqual(login.status_code,302)
        with viewer.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(viewer.post(f"/team/{self.uid}/reset",data={"csrf":csrf}).status_code,403)
