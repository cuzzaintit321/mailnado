import sqlite3
import unittest
import warnings
from unittest.mock import patch
from test_workspace import app, db


class HealthTests(unittest.TestCase):
    def test_health_without_auth(self):
        c=app.test_client()
        self.assertEqual(c.get("/healthz").status_code,200)
        self.assertEqual(c.get("/healthz").get_json(),{"status":"ok"})
        self.assertEqual(c.post("/healthz").status_code,405)
    def test_health_returns_503_on_db_error(self):
        with patch("app.db", side_effect=sqlite3.OperationalError("db unavailable")):
            r = app.test_client().get("/healthz")
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.get_json(), {"status": "error"})
    def test_db_context_closes_connections_without_resource_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            with db() as c:
                self.assertEqual(c.execute("SELECT 1").fetchone()[0], 1)
                self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        resource_warnings = [w for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(resource_warnings, [])
    def test_other_routes_still_private(self):
        self.assertEqual(app.test_client().get("/analytics").status_code,302)

    def test_security_headers_present_on_responses(self):
        response = app.test_client().get("/login")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertIn("script-src 'none'", response.headers.get("Content-Security-Policy", ""))
        self.assertIn("frame-ancestors 'none'", response.headers.get("Content-Security-Policy", ""))
        self.assertEqual(response.headers.get("Permissions-Policy"), "camera=(), microphone=(), geolocation=()")
