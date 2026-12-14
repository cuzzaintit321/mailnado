"""Create a consistent SQLite backup without stopping the application."""
import argparse, sqlite3, pathlib, os

def backup(source, destination):
    source=pathlib.Path(source).resolve()
    destination=pathlib.Path(destination).resolve()
    if source==destination or not source.is_file():
        raise ValueError("Choose an existing source and a different destination")
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True) as src, sqlite3.connect(destination) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("Backup integrity check failed")
    except BaseException:
        destination.unlink(missing_ok=True)
        raise

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    a=p.parse_args()
    backup(a.source,a.destination)
    print("Backup verified")
