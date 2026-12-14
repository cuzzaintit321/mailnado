import unittest
from scripts.staging_probe import run,https_health,ses_identity,stripe_access,sqs_infrastructure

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
                   lambda k:(True,"ok"),lambda region,queue,topic:(True,"ok"))
        self.assertTrue(result["staging_probe_passed"])
        self.assertFalse(result["commercial_release_ready"])
    def test_missing_provider_or_https_fails(self):
        result=run({},lambda v:(False,"missing"),lambda r,s:(False,"missing"),
                   lambda k:(False,"missing"))
        self.assertFalse(result["staging_probe_passed"])

    def test_sqs_infrastructure_missing_and_region_mismatch_fail_closed(self):
        self.assertFalse(sqs_infrastructure("us-east-1","","")[0])
        self.assertFalse(sqs_infrastructure("us-west-2",
            "https://sqs.us-east-1.amazonaws.com/123456789012/mailnado",
            "arn:aws:sns:us-east-1:123456789012:mailnado")[0])
    def test_sqs_infrastructure_reads_provider_when_configured(self):
        import json
        from tests.test_sqs_preflight import attributes, QUEUE, TOPIC, DLQ_ARN
        from unittest.mock import Mock
        attrs=attributes()
        client=Mock()
        client.get_queue_url.return_value={"QueueUrl":"https://sqs.us-east-1.amazonaws.com/123456789012/mailnado-dlq"}
        def read(**kw):
            if kw["QueueUrl"]==QUEUE:return {"Attributes":attrs}
            return {"Attributes":{"QueueArn":DLQ_ARN,"KmsMasterKeyId":"alias/test",
                "MessageRetentionPeriod":"1209600"}}
        client.get_queue_attributes.side_effect=read
        def factory(name,region_name):
            self.assertEqual(name,"sqs")
            self.assertEqual(region_name,"us-east-1")
            return client
        self.assertTrue(sqs_infrastructure("us-east-1",QUEUE,TOPIC,factory)[0])
