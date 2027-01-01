import unittest
from release_gate import check,https_url

class ReleaseGateTests(unittest.TestCase):
    def test_release_is_never_certified_by_local_config(self):
        good={
            "SECRET_KEY":"x"*64,"ADMIN_PASSWORD_HASH":"scrypt:mock",
            "COOKIE_SECURE":"1","PUBLIC_BASE_URL":"https://mail.example.com",
            "SENDER_POSTAL_ADDRESS":"123 Example Road","SES_FROM":"sender@example.com",
            "AWS_REGION":"us-east-1","LIVE_PILOT_ENABLED":"0","LIVE_QUEUE_ENABLED":"0",
            "PUBLIC_FORMS_ENABLED":"0"
        }
        report=check(good)
        self.assertFalse(report["commercial_release_ready"])
        self.assertFalse(report["locally_passed"])
        self.assertTrue(any(item["name"]=="Subscription enforcement" and not item["passed"]
                            for item in report["checks"]))
        self.assertGreaterEqual(len(report["external_evidence_required"]),4)
    def test_insecure_urls_rejected(self):
        for candidate in ("http://mail.example.com","https://user:pass@mail.example.com",
                          "https://mail.example.com/#fragment","javascript:alert(1)","",
                          "https://mail.example.com:bad","https://:443",
                          "https://mail.example.com:65536","https://mail.example.com:0",
                          "https://mail.example.com:","https://mail.example.com/path with space"):
            self.assertFalse(https_url(candidate))
        self.assertTrue(https_url("https://mail.example.com"))
        self.assertTrue(https_url("https://mail.example.com:8443/status"))
    def test_disabled_live_flags_checked(self):
        items={i["name"]:i for i in check({"LIVE_QUEUE_ENABLED":"1",
                       "PUBLIC_FORMS_ENABLED":"1"})["checks"]}
        self.assertFalse(items["No live bulk sending by default"]["passed"])
        self.assertFalse(items["No public forms by default"]["passed"])
