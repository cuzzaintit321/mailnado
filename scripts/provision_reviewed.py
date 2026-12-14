#!/usr/bin/env python3
"""Explicit offline provisioning from a *reviewed and verified* application.

This command is owner-only at the host shell. It creates a private workspace
configuration, never runs Docker, never sends email, and never enables sending.
It is NOT public self-service registration or a production billing workflow.
"""
import argparse
import getpass
import pathlib
import sqlite3
import sys

try:
    from scripts.provision_workspace import provision, validate
except ModuleNotFoundError:
    from provision_workspace import provision, validate

def provision_reviewed(db_path, request_id, slug, port, password, root=None):
    db_path=pathlib.Path(db_path).resolve(strict=True)
    if not db_path.is_file() or db_path.is_symlink():
        raise ValueError("Intake database must be a regular file")
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("A valid reviewed request ID is required")
    parent=pathlib.Path(root) if root is not None else pathlib.Path(__file__).resolve().parents[1]/"private-workspaces"
    target=parent/slug
    validate(slug,port,password,target)
    with sqlite3.connect(db_path,timeout=10) as conn:
        conn.row_factory=sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("""SELECT status,verified_at,email FROM workspace_requests
            WHERE id=?""",(request_id,)).fetchone()
        if not row or row["status"]!="reviewed" or not row["verified_at"]:
            raise PermissionError("Only verified and operator-reviewed requests may be provisioned")
        # Persistent pending claim blocks concurrent or repeated provisioning.
        changed=conn.execute("""UPDATE workspace_requests SET status='provisioning'
            WHERE id=? AND status='reviewed' AND verified_at!=''""",(request_id,))
        if changed.rowcount!=1:
            raise RuntimeError("Application was already claimed")
        conn.commit()

    try:
        result=provision(slug,port,password,parent)
    except Exception:
        # Safe retry only if provisioning failed and no target directory exists.
        with sqlite3.connect(db_path,timeout=10) as conn:
            if not target.exists():
                conn.execute("""UPDATE workspace_requests SET status='reviewed'
                    WHERE id=? AND status='provisioning'""",(request_id,))
        raise

    with sqlite3.connect(db_path,timeout=10) as conn:
        changed=conn.execute("""UPDATE workspace_requests SET status='provisioned'
            WHERE id=? AND status='provisioning'""",(request_id,))
        if changed.rowcount!=1:
            raise RuntimeError("Workspace generated but final state was not saved; inspect before retry")
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True,help="Existing trusted intake SQLite database")
    parser.add_argument("--request-id",required=True,type=int,help="Verified and reviewed application ID")
    parser.add_argument("--slug",required=True,help="New isolated workspace slug")
    parser.add_argument("--port",required=True,type=int,help="New unique loopback port")
    args=parser.parse_args()
    first=getpass.getpass("New workspace admin password (12+ characters): ")
    second=getpass.getpass("Confirm password: ")
    if first!=second:raise SystemExit("Passwords do not match")
    result=provision_reviewed(args.intake_db,args.request_id,args.slug,args.port,first)
    print("Created private workspace config:",result)
    print("No Docker services were started. Live sending and public forms remain off.")
    print("Review the instance and deploy explicitly only after a security review.")

if __name__=="__main__":
    main()
