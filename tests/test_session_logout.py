import unittest
from unittest.mock import patch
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

    def test_missing_absolute_expiry_clears_session(self):
        client = app.test_client()
        with client.session_transaction() as state:
            state.update(auth=True, csrf="csrf-token")
        response = client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

    def test_generic_500_handlers_hide_internals(self):
        client = app.test_client()
        client.get("/login")
        with client.session_transaction() as state:
            csrf = state["csrf"]
        client.post("/login", data={"csrf": csrf, "password": "test-password"})
        with patch.dict(app.config, {"PROPAGATE_EXCEPTIONS": False}):
            with (
                patch("app.db", side_effect=RuntimeError("sensitive db path /tmp/secret")),
                patch("api_integrations.authenticate", side_effect=RuntimeError("sensitive db path /tmp/secret")),
            ):
                web_err = client.get("/")
                self.assertEqual(web_err.status_code, 500)
                self.assertNotIn(b"sensitive db path", web_err.data)
                self.assertNotIn(b"Traceback", web_err.data)
                api_err = app.test_client().get("/api/v1/contacts", headers={"Authorization": "Bearer mn_" + "a" * 45})
                self.assertEqual(api_err.status_code, 500)
                self.assertEqual(api_err.get_json(), {"error": "Internal Server Error", "message": "An unexpected error occurred."})
