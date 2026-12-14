import base64
import unittest
from datetime import datetime, timezone, timedelta
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from sns_verification import verify, _canonical

TOPIC="arn:aws:sns:us-east-1:123456789012:mailnado-events"
URL="https://sns.us-east-1.amazonaws.com/SimpleNotificationService-1234567890abcdef.pem"

class SNSVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        now=datetime.now(timezone.utc)
        cls.cert=(x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"SNS test key")]))
            .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"SNS test key")]))
            .public_key(cls.key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(hours=1))
            .not_valid_after(now+timedelta(hours=1)).sign(cls.key,hashes.SHA256()))
    def signed(self):
        data={"Type":"Notification","MessageId":"id123",
            "Message":'{"eventType":"Delivery"}',"TopicArn":TOPIC,
            "Timestamp":"2026-12-14T20:00:00.000Z",
            "SigningCertURL":URL,"SignatureVersion":"2"}
        sig=self.key.sign(_canonical(data).encode("utf-8"),
            padding.PKCS1v15(),hashes.SHA256())
        data["Signature"]=base64.b64encode(sig).decode("ascii")
        return data
    def test_aws_canonical_notification_uses_real_newlines(self):
        notification={"Type":"Notification","MessageId":"message-123",
            "TopicArn":TOPIC,"Timestamp":"2026-12-14T20:00:00.000Z",
            "Message":"hello","Subject":"Account event"}
        expected=("Message\nhello\n"
                  "MessageId\nmessage-123\n"
                  "Subject\nAccount event\n"
                  "Timestamp\n2026-12-14T20:00:00.000Z\n"
                  "TopicArn\n"+TOPIC+"\n"
                  "Type\nNotification\n")
        self.assertEqual(_canonical(notification),expected)
        self.assertNotIn(r"\\n",_canonical(notification))

    def test_independent_aws_canonical_signature_validates(self):
        # Sign bytes assembled independently from the implementation.
        data=self.signed()
        signed_bytes=("Message\n"+data["Message"]+"\n"+
            "MessageId\n"+data["MessageId"]+"\n"+
            "Timestamp\n"+data["Timestamp"]+"\n"+
            "TopicArn\n"+data["TopicArn"]+"\n"+
            "Type\nNotification\n").encode("utf-8")
        data["Signature"]=base64.b64encode(
            self.key.sign(signed_bytes,padding.PKCS1v15(),hashes.SHA256())).decode("ascii")
        self.assertTrue(verify(data,TOPIC,self.trusted_certificate))

    def trusted_certificate(self,url):
        self.assertEqual(url,URL)
        return self.cert
    def test_valid_signature_and_expected_topic(self):
        self.assertTrue(verify(self.signed(),TOPIC,self.trusted_certificate))
    def test_modified_payload_rejected(self):
        data=self.signed()
        data["Message"]='{"eventType":"Complaint"}'
        from cryptography.exceptions import InvalidSignature
        with self.assertRaises(InvalidSignature):
            verify(data,TOPIC,self.trusted_certificate)
    def test_forged_topic_rejected(self):
        with self.assertRaises(ValueError):
            verify(self.signed(),"arn:aws:sns:us-east-1:123456789012:other",self.trusted_certificate)
    def test_untrusted_certificate_sources_rejected_before_fetch(self):
        bad=("http://sns.us-east-1.amazonaws.com/SimpleNotificationService-123.pem",
             "https://sns.us-west-2.amazonaws.com/SimpleNotificationService-123.pem",
             "https://sns.us-east-1.amazonaws.com.evil.test/SimpleNotificationService-123.pem",
             "https://sns.us-east-1.amazonaws.com:444/SimpleNotificationService-123.pem",
             "https://sns.us-east-1.amazonaws.com/other.pem",
             "https://sns.us-east-1.amazonaws.com/SimpleNotificationService-123.pem?next=evil",
             "https://user@sns.us-east-1.amazonaws.com/SimpleNotificationService-123.pem")
        for value in bad:
            with self.subTest(url=value):
                data=self.signed()
                data["SigningCertURL"]=value
                with self.assertRaises(ValueError):
                    verify(data,TOPIC,lambda _:self.fail("Certificate URL must fail before fetch"))
    def test_unsupported_signature_versions_and_notification_types_fail(self):
        for key,value in (("SignatureVersion","1"),("Type","SubscriptionConfirmation"),
                          ("Signature","not-base64!")):
            with self.subTest(key=key):
                data=self.signed()
                data[key]=value
                with self.assertRaises(ValueError):
                    verify(data,TOPIC,self.trusted_certificate)
