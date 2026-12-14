import unittest
from deployment_security import validate, trusted_hosts, valid_public_base_url
class DeploymentSecurityTests(unittest.TestCase):
    def setUp(self):
        self.good={
            "MAILNADO_DEPLOYMENT_MODE":"production","COOKIE_SECURE":"1","MAILNADO_REQUIRE_SUBSCRIPTION":"1",
            "SECRET_KEY":"X"*64,"ADMIN_PASSWORD_HASH":"scrypt:mock",
            "MAILNADO_TRUSTED_HOSTS":"mail.example.com",
            "PUBLIC_BASE_URL":"https://mail.example.com"
        }
    def test_private_mode_is_unchanged(self):
        self.assertEqual(validate({"MAILNADO_DEPLOYMENT_MODE":"private"}),[])
    def test_production_exact_valid(self):
        self.assertEqual(validate(self.good),["mail.example.com"])
    def test_reject_missing_or_insecure_production(self):
        for key,value in (
            ("COOKIE_SECURE","0"),("SECRET_KEY","short"),
            ("ADMIN_PASSWORD_HASH","plaintext"),("MAILNADO_TRUSTED_HOSTS","*.example.com"),
            ("PUBLIC_BASE_URL","http://mail.example.com"),
            ("PUBLIC_BASE_URL","https://elsewhere.example.com"),
            ("PUBLIC_BASE_URL","https://mail.example.com/evil"),
            ("PUBLIC_BASE_URL","https://mail.example.com?next=wrong"),
            ("PUBLIC_BASE_URL","https://mail.example.com:8443"),
            ("PUBLIC_BASE_URL","https://mail.example.com:invalid"),
            ("MAILNADO_TRUSTED_HOSTS","localhost"),
            ("MAILNADO_TRUSTED_HOSTS","127.0.0.1"),
            ("MAILNADO_TRUSTED_HOSTS","mail.local"),
            ("MAILNADO_TRUSTED_HOSTS","-mail.example.com"),
            ("MAILNADO_TRUSTED_HOSTS","mail..example.com"),
            ("MAILNADO_TRUSTED_HOSTS","mail.example.com."),
        ):
            cfg=dict(self.good)
            cfg[key]=value
            with self.subTest(key=key,value=value):
                with self.assertRaises(ValueError):validate(cfg)
    def test_production_root_url_trailing_slash(self):
        cfg=dict(self.good)
        cfg["PUBLIC_BASE_URL"]="https://mail.example.com/"
        self.assertEqual(validate(cfg),["mail.example.com"])
    def test_reject_invalid_mode(self):
        with self.assertRaises(ValueError):validate({"MAILNADO_DEPLOYMENT_MODE":"unknown"})

class ProductionRequestHostBoundaryTests(unittest.TestCase):
    def test_trusted_hosts_are_checked_before_private_and_public_routes(self):
        # Production startup sets TRUSTED_HOSTS; simulate the setting on the
        # shared private test app without permanently changing its configuration.
        from unittest.mock import patch
        from test_workspace import app
        with patch.dict(app.config, {"TRUSTED_HOSTS": ["mail.example.com"]}):
            for path in ("/healthz", "/login", "/"):
                with self.subTest(path=path):
                    self.assertEqual(app.test_client().get(path,
                        headers={"Host": "evil.example.com"}).status_code, 400)
                    allowed=app.test_client().get(path,
                        headers={"Host": "mail.example.com"})
                    self.assertNotEqual(allowed.status_code,400)

class PublicAccountOriginTests(unittest.TestCase):
    def test_public_https_origin_accepts_only_canonical_root(self):
        for value in ("https://mail.example.com", "https://mail.example.com/",
                      "https://mail.example.com:443"):
            with self.subTest(value=value):
                self.assertTrue(valid_public_base_url(value))

    def test_public_https_origin_rejects_injection_and_internal_aliases(self):
        for value in ("", "http://mail.example.com", "https://localhost",
                      "https://127.0.0.1", "https://mail.internal",
                      "https://mail.example.com/signups",
                      "https://mail.example.com?x=1",
                      "https://mail.example.com#fragment",
                      "https://user:password@mail.example.com",
                      "https://mail.example.com:8443",
                      "https://mail.example.com:bad",
                      "https://mail..example.com", "https://-mail.example.com"):
            with self.subTest(value=value):
                self.assertFalse(valid_public_base_url(value))

    def test_account_flows_share_url_validation(self):
        from unittest.mock import patch
        from signup import configured
        from owner_recovery import enabled
        shared = {"PUBLIC_BASE_URL": "https://mail.example.com",
                  "SES_FROM": "sender@example.com", "AWS_REGION": "us-east-1",
                  "SIGNUP_REQUESTS_ENABLED": "1",
                  "WORKSPACE_REQUEST_CONFIRMATION_ENABLED": "1",
                  "OWNER_RECOVERY_ENABLED": "1"}
        with patch.dict("os.environ", shared):
            self.assertTrue(configured())
            self.assertTrue(enabled())
        for url in ("https://mail.example.com/evil", "https://localhost",
                    "https://mail.example.com?next=evil"):
            with patch.dict("os.environ", dict(shared, PUBLIC_BASE_URL=url)):
                with self.subTest(url=url):
                    self.assertFalse(configured())
                    self.assertFalse(enabled())
