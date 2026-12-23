from contextlib import closing
import pathlib
import sqlite3
import tempfile
import unittest
from scripts.restore_drill import drill

class RestoreDrillTests(unittest.TestCase):
    def test_roundtrip_preserves_tables_without_touching_original(self):
        with tempfile.TemporaryDirectory() as root:
            path=pathlib.Path(root)/"mailnado.sqlite3"
            with closing(sqlite3.connect(path)) as c:
                with c:
                    c.execute("CREATE TABLE contacts(id INTEGER PRIMARY KEY,email TEXT NOT NULL)")
                    c.execute("INSERT INTO contacts(email) VALUES('one@example.test'),('two@example.test')")
                    c.execute("CREATE TABLE campaigns(id INTEGER PRIMARY KEY,subject TEXT)")
                    c.execute("INSERT INTO campaigns(subject) VALUES('Test')")
                    c.execute("CREATE TABLE custom_notes(id INTEGER PRIMARY KEY,note TEXT)")
                    c.execute("INSERT INTO custom_notes(note) VALUES('line1\nline2')")
            old=path.read_bytes()
            result=drill(path)
            self.assertEqual(result["tables"],3)
            self.assertEqual(result["rows"],4)
            self.assertEqual(result["integrity"],"ok")
            self.assertTrue(result["restored_counts_match"])
            self.assertFalse(result["external_backup_verified"])
            self.assertEqual(path.read_bytes(),old)
    def test_reject_empty_database(self):
        with tempfile.TemporaryDirectory() as root:
            path=pathlib.Path(root)/"empty.sqlite3"
            with closing(sqlite3.connect(path)):pass
            with self.assertRaises(ValueError):drill(path)
    def test_missing_source(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(FileNotFoundError):
                drill(pathlib.Path(root)/"missing.db")
