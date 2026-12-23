#!/usr/bin/env python3
"""Explicit offline provisioning from a *reviewed and verified* application.

This command is owner-only at the host shell. It creates a private workspace
configuration, never runs Docker, never sends email, and never enables sending.
It is NOT public self-service registration or a production billing workflow.
"""
import argparse
from contextlib import closing
import getpass
import pathlib
import sqlite3

try:
    from scripts.provision_workspace import provision, validate, SLUG, ROOT
except ModuleNotFoundError:
    from provision_workspace import provision, validate, SLUG, ROOT

def provision_reviewed(db_path, request_id, slug, port, password, root=None):
    db_path=pathlib.Path(db_path)
    if db_path.is_symlink() or not db_path.is_file():
        raise ValueError("Intake database must be a regular file")
    db_path=db_path.resolve(strict=True)
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("A valid reviewed request ID is required")
    parent=pathlib.Path(root) if root is not None else pathlib.Path(__file__).resolve().parents[1]/"private-workspaces"
    target=parent/slug
    validate(slug,port,password,target)
    with closing(sqlite3.connect(db_path,timeout=10)) as conn:
        conn.row_factory=sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        columns={r["name"] for r in conn.execute("PRAGMA table_info(workspace_requests)")}
        if "provision_slug" not in columns:
            conn.execute("ALTER TABLE workspace_requests ADD COLUMN provision_slug TEXT NOT NULL DEFAULT ''")
        if "provision_port" not in columns:
            conn.execute("ALTER TABLE workspace_requests ADD COLUMN provision_port INTEGER NOT NULL DEFAULT 0")
        row=conn.execute("""SELECT status,verified_at,email FROM workspace_requests
            WHERE id=?""",(request_id,)).fetchone()
        if not row or row["status"]!="reviewed" or not row["verified_at"]:
            raise PermissionError("Only verified and operator-reviewed requests may be provisioned")
        # Persistent pending claim blocks concurrent or repeated provisioning.
        changed=conn.execute("""UPDATE workspace_requests SET status='provisioning',
            provision_slug=?, provision_port=?
            WHERE id=? AND status='reviewed' AND verified_at!=''""",(slug,port,request_id))
        if changed.rowcount!=1:
            raise RuntimeError("Application was already claimed")
        conn.commit()

    try:
        result=provision(slug,port,password,parent)
    except Exception:
        # Safe retry only if provisioning failed and no target directory exists.
        with closing(sqlite3.connect(db_path,timeout=10)) as conn:
            with conn:
                if not target.exists():
                    conn.execute("""UPDATE workspace_requests SET status='reviewed',
                        provision_slug='', provision_port=0
                        WHERE id=? AND status='provisioning' AND provision_slug=?""",(request_id,slug))
        raise

    with closing(sqlite3.connect(db_path,timeout=10)) as conn:
        with conn:
            changed=conn.execute("""UPDATE workspace_requests SET status='provisioned'
                WHERE id=? AND status='provisioning'""",(request_id,))
            if changed.rowcount!=1:
                raise RuntimeError("Workspace generated but final state was not saved; inspect before retry")
    return result

def recover_interrupted_claim(db_path, request_id, slug, root=None):
    """Operator-only recovery of a claim whose workspace was never created.

    Never automatically retries, deletes directories, or changes a provisioned
    application. The caller must identify the exact reviewed request and slug.
    """
    db_path=pathlib.Path(db_path)
    if db_path.is_symlink() or not db_path.is_file():
        raise ValueError("Intake database must be a regular file")
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("A valid request ID is required")
    if not SLUG.fullmatch(slug) or slug.endswith("-"):
        raise ValueError("Invalid workspace slug")
    parent=pathlib.Path(root) if root is not None else ROOT/"private-workspaces"
    target=parent/slug
    # Refuse to reset a claimed request if *any* filesystem evidence for the
    # selected slug exists. Operators must investigate and reconcile manually.
    if target.exists() or target.is_symlink():
        raise FileExistsError("Workspace path exists; manual reconciliation required")
    with closing(sqlite3.connect(db_path.resolve(strict=True),timeout=10)) as conn:
        with conn:
            conn.row_factory=sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            changed=conn.execute("""UPDATE workspace_requests SET status='reviewed',
                provision_slug='', provision_port=0
                WHERE id=? AND status='provisioning' AND verified_at!=''
                  AND provision_slug=? AND provision_port BETWEEN 1024 AND 65535""",
                (request_id,slug))
            if changed.rowcount!=1:
                raise PermissionError("Only a verified interrupted provisioning claim may be reset")
    return True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True,help="Existing trusted intake SQLite database")
    parser.add_argument("--request-id",required=True,type=int,help="Verified and reviewed application ID")
    parser.add_argument("--slug",required=True,help="New isolated workspace slug")
    parser.add_argument("--port",type=int,help="New unique loopback port")
    parser.add_argument("--recover-stuck-claim",action="store_true",help="Reset a verified provisioning claim only when the workspace directory is absent; operator reconciliation required")
    args=parser.parse_args()
    if args.recover_stuck_claim:
        if args.port is not None:parser.error("--port must be omitted when recovering")
        recover_interrupted_claim(args.intake_db,args.request_id,args.slug)
        print("Interrupted claim reset for explicit operator review. No workspace created.")
        return
    if args.port is None:parser.error("--port is required for provisioning")
    first=getpass.getpass("New workspace admin password (12+ characters): ")
    second=getpass.getpass("Confirm password: ")
    if first!=second:raise SystemExit("Passwords do not match")
    result=provision_reviewed(args.intake_db,args.request_id,args.slug,args.port,first)
    print("Created private workspace config:",result)
    print("No Docker services were started. Live sending and public forms remain off.")
    print("Review the instance and deploy explicitly only after a security review.")

if __name__=="__main__":
    main()
