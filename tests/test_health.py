import unittest
from test_workspace import app

class HealthTests(unittest.TestCase):
    def test_health_without_auth(self):
        c=app.test_client()
        self.assertEqual(c.get("/healthz").status_code,200)
        self.assertEqual(c.get("/healthz").get_json(),{"status":"ok"})
        self.assertEqual(c.post("/healthz").status_code,405)
    def test_other_routes_still_private(self):
        self.assertEqual(app.test_client().get("/analytics").status_code,302)
