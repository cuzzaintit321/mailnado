#!/usr/bin/env python3
"""Operator-only owner invitation for an *already running* isolated workspace.

The generated Compose workspaces use Docker named volumes, not host database
files. This tool resolves the verified approved request, checks its generated
workspace/port, then invokes the existing in-container owner invitation helper.
Its stdout is captured, validated, and written only to a new mode-0600 file.
Never prints the token, starts services, or enables production sending.
"""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import subprocess

try:
    from scripts.provision_workspace import ROOT, SLUG
except ModuleNotFoundError:
    from provision_workspace import ROOT, SLUG

TOKEN=re.compile(r"^[A-Za-z0-9_-]{30,128}$")
PORT=re.compile(r"127\.0\.0\.1:([0-9]{4,5}):8000")

def inspect(intake_db, request_id, workspace_root):
    intake=Path(intake_db)
    root=Path(workspace_root)
    if (intake.is_symlink() or not intake.is_file()
            or root.is_symlink() or not root.is_dir()):
        raise ValueError("Trusted intake database and workspace root required")
    if not isinstance(request_id,int) or isinstance(request_id,bool) or request_id<=0:
        raise ValueError("Invalid application ID")
    with closing(sqlite3.connect(intake.resolve(strict=True),timeout=10)) as c:
        c.row_factory=sqlite3.Row
        row=c.execute("""SELECT email,status,verified_at,provision_slug,provision_port
            FROM workspace_requests WHERE id=?""",(request_id,)).fetchone()
    if (not row or row["status"]!="provisioned" or not row["verified_at"]
            or not SLUG.fullmatch(row["provision_slug"] or "")
            or not isinstance(row["provision_port"],int)
            or not 1024<=row["provision_port"]<=65535):
        raise PermissionError("Only verified, approved, provisioned customers qualify")
    slug=row["provision_slug"]
    workspace=root/slug
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError("Expected isolated workspace directory missing")
    if workspace.resolve(strict=True).parent!=root.resolve(strict=True):
        raise ValueError("Workspace path escapes intended root")
    compose=workspace/"compose.yaml"
    env=workspace/".env"
    if any(p.is_symlink() or not p.is_file() for p in (compose,env)):
        raise ValueError("Expected private workspace configuration missing")
    content=compose.read_text(encoding="utf-8")
    ports=[int(p) for p in PORT.findall(content)]
    if ports!=[row["provision_port"]]:
        raise ValueError("Workspace port does not match verified intake record")
    if (f"name: mailnado-{slug}" not in content
            or "127.0.0.1:" not in content):
        raise ValueError("Workspace identity mismatch")
    return workspace,row["email"]

def running_handoff(intake_db, request_id, workspace_root, token_file, *,
                    confirmed=False, runner=subprocess.run):
    if not confirmed:
        raise PermissionError("Explicit --confirm required")
    workspace,email=inspect(intake_db,request_id,workspace_root)
    output=Path(token_file)
    if output.is_symlink() or output.exists():
        raise FileExistsError("Token output already exists")
    parent=output.parent
    if parent.is_symlink() or not parent.is_dir() or parent.stat().st_mode & 0o077:
        raise ValueError("Token output parent must be existing private directory")
    # Reserve the private destination before invoking an externally running
    # service; never expose a token if the file cannot be created.
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        # Pass only known static code, and the verified email as an argv value.
        # No shell, no tty, no Docker start; stdout/stderr never reach logs.
        script=("import sqlite3,sys\n"
                "from owner_accounts import begin_invitation\n"
                "class _Conn(sqlite3.Connection):\n"
                "    def __exit__(self,*exc):\n"
                "        try:return super().__exit__(*exc)\n"
                "        finally:self.close()\n"
                "def db():\n"
                "    c=sqlite3.connect('/data/mailnado.db',factory=_Conn)\n"
                "    c.row_factory=sqlite3.Row\n"
                "    return c\n"
                "print(begin_invitation(db,sys.argv[1]))\n")
        command=["docker","compose","--project-directory",str(workspace),
                 "-f",str(workspace/"compose.yaml"),"exec","-T",
                 "mailnado","python","-c",script,email]
        try:
            result=runner(command,capture_output=True,text=True,timeout=25,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise RuntimeError("Unable to contact selected running workspace") from exc
        if result.returncode!=0:
            raise RuntimeError("Owner invite failed inside selected workspace")
        token=result.stdout.strip()
        if not TOKEN.fullmatch(token):
            raise RuntimeError("Unexpected owner invitation output")
        with os.fdopen(fd,"w",encoding="ascii") as handle:
            handle.write(token+"\n")
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:os.close(fd)
        except OSError:pass
        output.unlink(missing_ok=True)
        raise
    return {"request_id":request_id,"workspace":workspace.name,
            "token_file":str(output),"email_sent":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True)
    parser.add_argument("--request-id",type=int,required=True)
    parser.add_argument("--workspace-root",default=str(ROOT/"private-workspaces"))
    parser.add_argument("--token-file",required=True)
    parser.add_argument("--confirm",action="store_true")
    args=parser.parse_args()
    result=running_handoff(args.intake_db,args.request_id,
            args.workspace_root,args.token_file,confirmed=args.confirm)
    print("Protected owner activation token created for request",result["request_id"])
    print("No token printed, no email delivered, no services started.")

if __name__=="__main__":
    main()
