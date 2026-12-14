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
