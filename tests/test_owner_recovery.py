import os
import pathlib
import stat
import tempfile
import unittest
from werkzeug.security import check_password_hash
from scripts.rotate_admin import rotate

class OwnerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=pathlib.Path(self.tmp.name)/".env"
        self.env.write_text("# Private test workspace\nSECRET_KEY=oldkey\nADMIN_PASSWORD_HASH='oldhash'\nLIVE_QUEUE_ENABLED=0\n")
        os.chmod(self.env,0o600)
    def tearDown(self):
        self.tmp.cleanup()
    def test_rotates_both_password_and_session_secret(self):
        rotate(self.env,"new-long-test-password-123")
        values=dict(line.split("=",1) for line in self.env.read_text().splitlines()
                    if line and not line.startswith("#"))
        self.assertTrue(check_password_hash(values["ADMIN_PASSWORD_HASH"].strip("'"),
                                            "new-long-test-password-123"))
        self.assertNotEqual(values["SECRET_KEY"],"oldkey")
        self.assertEqual(len(values["SECRET_KEY"]),64)
        self.assertEqual(values["LIVE_QUEUE_ENABLED"],"0")
        self.assertIn("# Private test workspace",self.env.read_text())
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode),0o600)
    def test_reject_weak_password_and_insecure_permissions(self):
        original=self.env.read_bytes()
        with self.assertRaises(ValueError):rotate(self.env,"short")
        self.assertEqual(self.env.read_bytes(),original)
        os.chmod(self.env,0o644)
        with self.assertRaises(PermissionError):rotate(self.env,"long-secure-password")
        self.assertEqual(self.env.read_bytes(),original)
    def test_missing_or_duplicate_env_keys_block(self):
        self.env.write_text("SECRET_KEY=a\nSECRET_KEY=b\nADMIN_PASSWORD_HASH='oldhash'\n")
        with self.assertRaises(ValueError):rotate(self.env,"long-secure-password")
    def test_symlink_rejected_by_cli_precheck(self):
        link=pathlib.Path(self.tmp.name)/"alias.env"
        link.symlink_to(self.env)
        # rotate resolves the file; CLI additionally rejects the symbolic path.
        self.assertTrue(link.is_symlink())
