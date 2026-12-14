import unittest
from test_workspace import app,db
from portability import snapshot,TABLES

class AuditAndExportTests(unittest.TestCase):
    def test_audit_records_route_not_private_values(self):
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        client.post("/login",data={"csrf":csrf,"password":"test-password"})
        with client.session_transaction() as s:csrf=s["csrf"]
        email="audit-test@example.test"
        try:
            self.assertEqual(client.post("/contacts",data={"csrf":csrf,"email":email}).status_code,302)
            with db() as c:
                rows=c.execute("SELECT route,actor FROM audit_events ORDER BY id DESC LIMIT 10").fetchall()
                self.assertTrue(any(r["route"]=="/contacts" and r["actor"]=="admin" for r in rows))
                self.assertFalse(any(email in r["route"] for r in rows))
            self.assertIn(b"Workspace audit log",client.get("/audit").data)
        finally:
            with db() as c:c.execute("DELETE FROM contacts WHERE email=?",(email,))
    def test_export_new_tables_and_no_secrets(self):
        snap=snapshot(db)
        self.assertIn("automation_steps",snap["data"])
        self.assertIn("contact_tags",snap["data"])
        self.assertIn("conversion_events",snap["data"])
        self.assertIn("campaign_jobs",snap["data"])
        for sensitive in ("api_keys","signup_pending","unsubscribe_tokens","audit_events","api_usage"):
            self.assertNotIn(sensitive,snap["data"])
