import unittest
from deployment_security import validate, trusted_hosts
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
