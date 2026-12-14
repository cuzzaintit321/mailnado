import unittest
from scripts.staging_probe import run,https_health,ses_identity,stripe_access

class _Response:
    status=200
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self,*args):return b'{"status":"ok"}'
class _SES:
    def __init__(self,verified=True):self.verified=verified
    def get_email_identity(self,EmailIdentity):
        assert EmailIdentity=="example.test"
        status="SUCCESS" if self.verified else "FAILED"
        return {"VerificationStatus":status,"DkimAttributes":{"Status":status}}
    def get_account(self):
        return {"SendingEnabled":True,"ProductionAccessEnabled":True}
class _Stripe:
    def retrieve(self):return {"id":"acct_test123"}

class StagingProbeTests(unittest.TestCase):
    def test_https_health_requires_real_https_shape(self):
        self.assertFalse(https_health("http://mail.example.test",lambda *a,**kw:_Response())[0])
        self.assertFalse(https_health("https://mail.example.test/path",lambda *a,**kw:_Response())[0])
        self.assertFalse(https_health("https://user:pass@mail.example.test",lambda *a,**kw:_Response())[0])
        called=[]
        def fake(url,timeout):
            called.append(url)
            return _Response()
        self.assertTrue(https_health("https://mail.example.test",fake)[0])
        self.assertEqual(called,["https://mail.example.test/healthz"])
    def test_verified_ses_identity_and_dkim_are_required(self):
        self.assertTrue(ses_identity("us-east-1","sender@example.test",lambda *a,**kw:_SES())[0])
        self.assertFalse(ses_identity("us-east-1","sender@example.test",lambda *a,**kw:_SES(False))[0])
    def test_stripe_test_mode_only(self):
        self.assertFalse(stripe_access("sk_live_forbidden",_Stripe())[0])
        self.assertTrue(stripe_access("sk_test_example",_Stripe())[0])
    def test_successful_preflight_never_certifies_release(self):
        env={"PUBLIC_BASE_URL":"https://mail.example.test","AWS_REGION":"us-east-1",
             "SES_FROM":"sender@example.test","STRIPE_SECRET_KEY":"sk_test_example"}
        result=run(env,lambda v:(True,"ok"),lambda r,s:(True,"ok"),
                   lambda k:(True,"ok"))
        self.assertTrue(result["staging_probe_passed"])
        self.assertFalse(result["commercial_release_ready"])
    def test_missing_provider_or_https_fails(self):
        result=run({},lambda v:(False,"missing"),lambda r,s:(False,"missing"),
                   lambda k:(False,"missing"))
        self.assertFalse(result["staging_probe_passed"])
