#!/usr/bin/env python3
"""Operator-only handoff from a reviewed provisioned request to owner activation.

Requires an existing, separately deployed workspace database. Looks up the
VERIFIED owner email exclusively in the intake database, checks that the
recorded workspace slug and loopback port match the generated configuration,
then issues one one-time activation token in that workspace only. The token
is written to a new mode-0600 file, NEVER stdout or an application log.
No customer is provisioned, Docker is not started, and no email is sent.
"""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

try:
    from scripts.invite_owner import issue
    from scripts.provision_workspace import ROOT, SLUG
except ModuleNotFoundError:
    from invite_owner import issue
    from provision_workspace import ROOT, SLUG

def regular_private_file(filename):
    path=Path(filename)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Existing regular non-symlink database required")
    return path.resolve(strict=True)

def handoff(intake_db, request_id, workspace_root, workspace_db, token_file,
            *, confirmed=False):
    if not confirmed:
        raise PermissionError("Explicit operator --confirm required")
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("Valid request ID required")
    intake=regular_private_file(intake_db)
    db_path=regular_private_file(workspace_db)
    root=Path(workspace_root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Trusted workspace root required")
    with closing(sqlite3.connect(intake,timeout=10)) as c:
        c.row_factory=sqlite3.Row
        request=c.execute("""SELECT email,verified_at,status,provision_slug,
            provision_port FROM workspace_requests WHERE id=?""",(request_id,)).fetchone()
        if (not request or not request["verified_at"] or request["status"]!="provisioned"
            or not SLUG.fullmatch(request["provision_slug"] or "")
            or not isinstance(request["provision_port"],int)
            or not 1024<=request["provision_port"]<=65535):
            raise PermissionError("Verified provisioned workspace required")
        email=request["email"]
        slug=request["provision_slug"]
        port=request["provision_port"]
    workspace=root/slug
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError("Invalid workspace directory")
    # Require workspace DB in the selected workspace tree; do not let an
    # operator accidentally invite the customer into another instance.
    if workspace.resolve(strict=True) not in db_path.parents:
        raise ValueError("Workspace database lies outside the selected customer directory")
    compose=workspace/"compose.yaml"
    if compose.is_symlink() or not compose.is_file():
        raise ValueError("Workspace Compose configuration missing")
    if f'127.0.0.1:{port}:8000' not in compose.read_text(encoding="utf-8"):
        raise ValueError("Workspace port does not match approved intake record")
    output=Path(token_file)
    if output.is_symlink() or output.exists():
        raise FileExistsError("Refusing to overwrite or follow an invitation file")
    if output.parent.is_symlink() or not output.parent.is_dir():
        raise ValueError("Invitation output directory must exist and not be a symlink")
    if output.parent.stat().st_mode & 0o077:
        raise ValueError("Invitation directory must be private")
    # Reserve a fresh private file before consuming an invitation; the token
    # remains inaccessible to other local users even on process failure.
    descriptor=os.open(output,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    try:
        token=issue(db_path,email)
        with os.fdopen(descriptor,"w") as file:
            file.write(token+"\n")
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        # fdopen may already own the descriptor.
        try:os.close(descriptor)
        except OSError:pass
        output.unlink(missing_ok=True)
        raise
    return {"request_id":request_id,"workspace":slug,
            "token_file":str(output),"email":email,"email_sent":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True)
    parser.add_argument("--request-id",type=int,required=True)
    parser.add_argument("--workspace-root",default=str(ROOT/"private-workspaces"))
    parser.add_argument("--workspace-db",required=True,
                        help="Existing DB for the selected isolated workspace")
    parser.add_argument("--token-file",required=True,
                        help="New private file to hand to the verified owner securely")
    parser.add_argument("--confirm",action="store_true")
    args=parser.parse_args()
    result=handoff(args.intake_db,args.request_id,args.workspace_root,
                   args.workspace_db,args.token_file,confirmed=args.confirm)
    print("One-time owner activation invitation prepared for request",
          result["request_id"],"in workspace",result["workspace"])
    print("Secret token written to protected file; no email was sent.")
    print("Do not enable activation until a verified HTTPS URL and private delivery exist.")

if __name__=="__main__":
    main()
