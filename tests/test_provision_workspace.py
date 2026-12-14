import os
import pathlib
import stat
import tempfile
import unittest
from scripts.provision_workspace import provision,validate

class ProvisionTests(unittest.TestCase):
    def test_separate_workspace_configs_and_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            a=provision("alpha-team",18097,"long-test-password-abc",root)
            b=provision("beta-team",18098,"long-test-password-xyz",root)
            ea=(a/".env").read_text()
            eb=(b/".env").read_text()
            self.assertNotEqual(ea,eb)
            self.assertIn("LIVE_QUEUE_ENABLED=0",ea)
            self.assertIn("MAILNADO_DEPLOYMENT_MODE=private",ea)
            self.assertNotIn("long-test-password-abc",ea)
            self.assertIn("127.0.0.1:18097:8000",(a/"compose.yaml").read_text())
            self.assertIn("127.0.0.1:18098:8000",(b/"compose.yaml").read_text())
            self.assertIn("name: mailnado-alpha-team",(a/"compose.yaml").read_text())
            self.assertIn("name: mailnado-beta-team",(b/"compose.yaml").read_text())
            self.assertEqual(stat.S_IMODE(os.stat(a/".env").st_mode),0o600)
            self.assertEqual(stat.S_IMODE(os.stat(a).st_mode),0o700)
    def test_refuse_duplicate_and_port_collision(self):
        with tempfile.TemporaryDirectory() as d:
            provision("alpha-team",18097,"long-test-password",d)
            with self.assertRaises(FileExistsError):provision("alpha-team",18098,"long-test-password",d)
            with self.assertRaises(ValueError):provision("beta-team",18097,"long-test-password",d)
    def test_slug_and_port_validation(self):
        with tempfile.TemporaryDirectory() as d:
            for slug in ("../escape","A-Team","ab","a--../b","-start"):
                with self.assertRaises(ValueError):provision(slug,18097,"long-test-password",d)
            with self.assertRaises(ValueError):provision("normal-team",80,"long-test-password",d)
            with self.assertRaises(ValueError):provision("normal-team",18097,"short",d)
