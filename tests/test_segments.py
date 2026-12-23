import unittest
from test_workspace import app,db
from segments import matching
class SegmentTest(unittest.TestCase):
    def test_rules(self):
        with db() as c:
            c.execute("INSERT INTO contacts(email,name,consent) VALUES('segment-test@example.org','Alice','opted_in')")
            self.assertTrue(any(r["email"]=="segment-test@example.org" for r in matching(c,"example.org","alice")))
            self.assertFalse(any(r["email"]=="segment-test@example.org" for r in matching(c,"example.net","alice")))
            c.execute("INSERT INTO suppressions(email) VALUES('segment-test@example.org')")
            self.assertFalse(any(r["email"]=="segment-test@example.org" for r in matching(c,"example.org","alice")))

    def test_segment_snapshot_enforces_tag_filter(self):
        client=app.test_client()
        client.get("/login")
        with client.session_transaction() as s:csrf=s["csrf"]
        self.assertEqual(client.post("/login",data={"csrf":csrf,"password":"test-password"}).status_code,302)
        with client.session_transaction() as s:csrf=s["csrf"]
        with db() as c:
            vip_id=c.execute("INSERT INTO contacts(email,name,consent) VALUES('vip-seg@example.org','Alice','opted_in')").lastrowid
            other_id=c.execute("INSERT INTO contacts(email,name,consent) VALUES('plain-seg@example.org','Alice','opted_in')").lastrowid
            c.execute("INSERT INTO contact_tags(contact_id,tag) VALUES(?,'vip')",(vip_id,))
        try:
            self.assertEqual(client.post("/segments",data={
                "csrf":csrf,"label":"VIP Example","domain":"example.org","name_contains":"alice","tag":"vip"
            }).status_code,302)
            with db() as c:
                sid=c.execute("SELECT id FROM segments WHERE name='VIP Example'").fetchone()["id"]
            self.assertEqual(client.post(f"/segments/{sid}/snapshot",data={"csrf":csrf}).status_code,302)
            with db() as c:
                aud=c.execute("SELECT id FROM audiences WHERE name LIKE 'VIP Example snapshot %' ORDER BY id DESC LIMIT 1").fetchone()
                self.assertIsNotNone(aud)
                members=[r["contact_id"] for r in c.execute("SELECT contact_id FROM audience_members WHERE audience_id=?",(aud["id"],))]
                self.assertEqual(members,[vip_id])
        finally:
            with db() as c:
                c.execute("DELETE FROM audience_members WHERE contact_id IN (?,?)",(vip_id,other_id))
                c.execute("DELETE FROM audiences WHERE name LIKE 'VIP Example snapshot %'")
                c.execute("DELETE FROM segments WHERE name='VIP Example'")
                c.execute("DELETE FROM contact_tags WHERE contact_id=?",(vip_id,))
                c.execute("DELETE FROM contacts WHERE id IN (?,?)",(vip_id,other_id))
