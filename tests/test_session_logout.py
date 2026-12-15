import unittest
from test_workspace import app


class SessionLogout(unittest.TestCase):
    def test_logout_invalidates_saved_cookie(self):
        client = app.test_client()
        client.get("/login")
        with client.session_transaction() as state:
            csrf = state["csrf"]
        result = client.post("/login", data={"csrf":csrf,"password":"test-password"})
        self.assertEqual(result.status_code,302)
        with client.session_transaction() as state:
            csrf = state["csrf"]
            self.assertIn("absolute_expiry",state)
        cookie = client.get_cookie("session").value
        self.assertEqual(client.post("/logout",data={"csrf":csrf}).status_code,302)
        client.set_cookie("session",cookie)
        self.assertEqual(client.get("/").location,"/login")
