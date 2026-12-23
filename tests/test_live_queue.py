import os
import unittest
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from test_workspace import db,app
from live_queue import prepare,approve,cancel,send_one,claim
ENV={"LIVE_QUEUE_ENABLED":"1","SES_FROM":"verified@example.com","AWS_REGION":"us-east-1",
     "PUBLIC_BASE_URL":"https://mail.example.com","SENDER_POSTAL_ADDRESS":"Postal address",
     "LIVE_QUEUE_DAILY_LIMIT":"100"}
class FakeSES:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail
    def send_email(self,**kwargs):
        self.sent.append(kwargs)
        if self.fail:raise TimeoutError("SES outcome unknown")
        return {"MessageId":"test-provider-id"}
class QueueTests(unittest.TestCase):
    def setUp(self):
        with db() as c:
            self.campaign=c.execute("INSERT INTO campaigns(subject,body,scheduled) VALUES('Hello','Body','2026-01-01T00:00')").lastrowid
            self.email="queue-"+str(self.campaign)+"@example.test"
            c.execute("INSERT INTO contacts(email,consent) VALUES(?,'opted_in')",(self.email,))
        self.q=prepare(db,self.campaign)
    def tearDown(self):
        with db() as c:
            c.execute("DELETE FROM campaign_jobs WHERE queue_id=?",(self.q,))
            c.execute("DELETE FROM campaign_queues WHERE id=?",(self.q,))
            c.execute("DELETE FROM email_blocks WHERE campaign_id=?",(self.campaign,))
            c.execute("DELETE FROM email_block_themes WHERE campaign_id=?",(self.campaign,))
            c.execute("DELETE FROM live_attempts WHERE campaign_id=?",(self.campaign,))
            c.execute("DELETE FROM unsubscribe_tokens WHERE email=?",(self.email,))
            c.execute("DELETE FROM suppressions WHERE email=?",(self.email,))
            c.execute("DELETE FROM contacts WHERE email=?",(self.email,))
            c.execute("DELETE FROM campaigns WHERE id=?",(self.campaign,))
    def test_disabled_never_sends(self):
        self.assertIsNone(claim(db))
        with self.assertRaises(PermissionError):approve(db,self.q)
    def test_approved_send_once(self):
        with patch.dict(os.environ,ENV):
            self.assertIsNone(claim(db))
            approve(db,self.q)
            fake=FakeSES()
            self.assertEqual(send_one(db,fake),"accepted")
            self.assertEqual(len(fake.sent),1)
            self.assertIsNone(send_one(db,fake))
            with db() as c:
                r=c.execute("SELECT status,provider_id FROM live_attempts WHERE campaign_id=?",(self.campaign,)).fetchone()
                self.assertEqual((r["status"],r["provider_id"]),("accepted","test-provider-id"))
    def test_approved_html_send_is_multipart_safe_and_immutable(self):
        # A queue prepared before adding blocks is deliberately plain-text only.
        with db() as c:
            c.execute("DELETE FROM campaign_jobs WHERE queue_id=?",(self.q,))
            c.execute("DELETE FROM campaign_queues WHERE id=?",(self.q,))
            c.execute("""INSERT INTO email_blocks(campaign_id,position,kind,text,url)
                VALUES(?,?,?,?,?)""",(self.campaign,1,"heading","Welcome {{name|Friend}}",""))
            c.execute("""INSERT INTO email_blocks(campaign_id,position,kind,text,url)
                VALUES(?,?,?,?,?)""",(self.campaign,2,"button","Visit","https://example.com/a?b=1&c=2"))
            c.execute("UPDATE contacts SET name=? WHERE email=?",
                      ("<script>alert(1)</script>",self.email))
        self.q=prepare(db,self.campaign)
        with db() as c:
            saved=c.execute("SELECT html_blocks_json FROM campaign_queues WHERE id=?",
                            (self.q,)).fetchone()[0]
            self.assertIn("Welcome",saved)
            c.execute("UPDATE email_blocks SET text='Tampered after snapshot' WHERE campaign_id=?",
                      (self.campaign,))
        with patch.dict(os.environ,ENV):
            approve(db,self.q)
            fake=FakeSES()
            self.assertEqual(send_one(db,fake),"accepted")
        self.assertEqual(len(fake.sent),1)
        raw=fake.sent[0]["Content"]["Raw"]["Data"]
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        self.assertTrue(msg.is_multipart())
        html=msg.get_body(preferencelist=("html",)).get_content()
        plain=msg.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("<script>",html)
        self.assertIn("a?b=1&amp;c=2",html)
        self.assertIn("Postal address",html)
        self.assertIn("/unsubscribe/",html)
        self.assertNotIn("Preview only",html)
        self.assertNotIn("Tampered after snapshot",html)
        self.assertIn("Unsubscribe:",plain)
        self.assertIn("List-Unsubscribe",msg)

    def test_plain_text_queue_without_blocks_stays_plain_text(self):
        with patch.dict(os.environ,ENV):
            approve(db,self.q)
            fake=FakeSES()
            self.assertEqual(send_one(db,fake),"accepted")
        msg=BytesParser(policy=policy.default).parsebytes(
            fake.sent[0]["Content"]["Raw"]["Data"])
        self.assertFalse(msg.is_multipart())
        self.assertIn("Unsubscribe:",msg.get_content())

    def test_uncertain_never_retries(self):
        with patch.dict(os.environ, ENV):
            approve(db, self.q)
            fake = FakeSES(True)
            self.assertEqual(send_one(db,fake),"unknown")
            self.assertIsNone(send_one(db,fake))
            self.assertEqual(len(fake.sent),1)
    def test_suppression_checked(self):
        with patch.dict(os.environ,ENV):
            approve(db,self.q)
            with db() as c:c.execute("INSERT INTO suppressions(email) VALUES(?)",(self.email,))
            fake=FakeSES()
            self.assertEqual(send_one(db,fake),"suppressed")
            self.assertEqual(fake.sent,[])
    def test_cancel_before_send(self):
        with patch.dict(os.environ, ENV):
            approve(db, self.q)
            cancel(db, self.q)
            self.assertIsNone(claim(db))
    def test_page_private(self):
        self.assertEqual(app.test_client().get("/campaign-queue").status_code,302)
