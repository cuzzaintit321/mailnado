#!/usr/bin/env python3
"""Issue a one-time workspace owner invitation on an OFFLINE private instance.

Do not log/store the resulting activation URL. This command modifies only the
chosen workspace database. No email is sent and no Docker service is started.
"""
import argparse
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from owner_accounts import initialize,begin_invitation

class _ManagedConnection(sqlite3.Connection):
    def __exit__(self,exc_type,exc_val,exc_tb):
        try:return super().__exit__(exc_type,exc_val,exc_tb)
        finally:self.close()

def issue(path,email):
    path=Path(path).resolve(strict=True)
    if not path.is_file():raise ValueError("Database must already exist")
    def db():
        conn=sqlite3.connect(path,factory=_ManagedConnection)
        conn.row_factory=sqlite3.Row
        return conn
    initialize(db)
    return begin_invitation(db,email)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",required=True,help="Existing isolated workspace DB, offline")
    parser.add_argument("--email",required=True,help="Verified owner address")
    args=parser.parse_args()
    token=issue(args.db,args.email)
    print("Owner invitation token (shown only once; deliver securely):")
    print(token)
    print("On a reviewed HTTPS instance with OWNER_ACTIVATION_ENABLED=1,")
    print("owner opens PUBLIC_BASE_URL/activate-owner/<token>.")
    print("No invitation email was sent and no server was started.")

if __name__=="__main__":main()
