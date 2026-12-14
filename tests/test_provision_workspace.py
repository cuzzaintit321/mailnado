import os
import pathlib
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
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
    def test_concurrent_creators_cannot_share_loopback_port(self):
        with tempfile.TemporaryDirectory() as d:
            ready=Barrier(2)
            def create(slug):
                ready.wait(timeout=5)
                try:
                    provision(slug,18102,"long-test-password-1234",d)
                    return "created"
                except ValueError:
                    return "port-collision"
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(create,("alpha-team","beta-team")))
            self.assertEqual(sorted(results),["created","port-collision"])
            self.assertEqual(sum((path/"compose.yaml").exists()
                for path in pathlib.Path(d).iterdir() if path.is_dir()),1)

    def test_symlinked_workspace_parent_is_refused_without_modification(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            real=root/"real-parent"
            real.mkdir(mode=0o700)
            link=root/"workspace-link"
            link.symlink_to(real,target_is_directory=True)
            with self.assertRaises(ValueError):
                provision("alpha-team",18103,"long-test-password-1234",link)
            self.assertEqual(list(real.iterdir()),[])

    def test_publicly_accessible_workspace_parent_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            parent=pathlib.Path(d)/"shared"
            parent.mkdir(mode=0o755)
            with self.assertRaises(ValueError):
                provision("alpha-team",18104,"long-test-password-1234",parent)
            self.assertFalse((parent/"alpha-team").exists())
    def test_slug_and_port_validation(self):
        with tempfile.TemporaryDirectory() as d:
            for slug in ("../escape","A-Team","ab","a--../b","-start"):
                with self.assertRaises(ValueError):provision(slug,18097,"long-test-password",d)
            with self.assertRaises(ValueError):provision("normal-team",80,"long-test-password",d)
            with self.assertRaises(ValueError):provision("normal-team",18097,"short",d)
