"""Offline SQLite backup/restore drill.

Runs a consistent backup into a fresh temporary directory, restores a second
copy and verifies table counts and SQLite integrity. Does not modify source.
No network access or live workspace changes.
"""
import argparse
from pathlib import Path
import sqlite3
import tempfile
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backup import backup

def inspect(path):
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise RuntimeError("SQLite integrity check failed")
        names=[r[0] for r in c.execute("""SELECT name FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name""")]
        if not names:raise ValueError("No application tables found")
        counts={}
        for name in names:
            quoted='"'+name.replace('"','""')+'"'
            counts[name]=c.execute("SELECT COUNT(*) FROM "+quoted).fetchone()[0]
        return counts

def drill(source):
    source=Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Database source must be a file")
    with tempfile.TemporaryDirectory(prefix="mailnado-restore-") as dir_:
        dest=Path(dir_)
        first=dest/"backup.sqlite3"
        restored=dest/"restored.sqlite3"
        backup(source,first)
        backup(first,restored)
        first_counts=inspect(first)
        restored_counts=inspect(restored)
        if first_counts!=restored_counts:
            raise RuntimeError("Restored table counts differ")
        return {"tables":len(first_counts),
                "rows":sum(first_counts.values()),
                "integrity":"ok",
                "restored_counts_match":True,
                "external_backup_verified":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db_path",help="Existing MailNado SQLite database")
    args=parser.parse_args()
    result=drill(args.db_path)
    print("Local backup/restore drill passed. Tables:",result["tables"],
          "Rows:",result["rows"])
    print("An off-host encrypted backup and disaster recovery test are still required.")

if __name__=="__main__":main()
