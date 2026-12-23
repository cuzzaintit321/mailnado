"""Create a consistent SQLite backup without stopping the application."""
import argparse
import sqlite3
import pathlib
import os
import tempfile
from contextlib import closing

def backup(source, destination):
    source=pathlib.Path(source).resolve()
    destination=pathlib.Path(destination).resolve()
    if source==destination or not source.is_file():
        raise ValueError("Choose an existing source and a different destination")
    if destination.exists():
        raise FileExistsError(destination)
    fd,temp=tempfile.mkstemp(dir=destination.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("Backup integrity check failed")
        with open(temp,"rb") as snapshot:
            os.fsync(snapshot.fileno())
        os.link(temp,destination)
        directory_fd=os.open(destination.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        os.unlink(temp)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    a=p.parse_args()
    backup(a.source,a.destination)
    print("Backup verified")
