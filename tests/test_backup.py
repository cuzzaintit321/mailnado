from contextlib import closing
import tempfile
import pathlib
import sqlite3
import unittest
from backup import backup
class BackupTest(unittest.TestCase):
    def test_copy_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            src=pathlib.Path(d)/"source.db"
            dst=pathlib.Path(d)/"backup.db"
            with closing(sqlite3.connect(src)) as c:
                with c:
                    c.execute("CREATE TABLE sample(value TEXT)")
                    c.execute("INSERT INTO sample VALUES('hello')")
            backup(src,dst)
            with closing(sqlite3.connect(dst)) as c:
                self.assertEqual(c.execute("SELECT value FROM sample").fetchone()[0],"hello")
            with self.assertRaises(FileExistsError):
                backup(src,dst)
