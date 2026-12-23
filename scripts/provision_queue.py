#!/usr/bin/env python3
"""Provision all verified, operator-reviewed MailNado applications in one batch.

This is a deliberately offline, operator-triggered provisioning handoff.
It does NOT expose public self-service registration, run Docker, publish DNS,
send email, create Stripe subscriptions or enable live campaigns.

Usage:
    python3 scripts/provision_queue.py --intake-db /secure/intake.db \
        --workspace-root /secure/private-workspaces --port-start 18100 \
        --port-end 18199 --confirm

Each reviewed request gets its own isolated workspace .env, Compose file,
random administrative bootstrap credential, and unique loopback port. No
generated secret is printed. Failed requests are not marked provisioned.
"""
import argparse
from contextlib import closing
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import time

try:
    from scripts.provision_reviewed import provision_reviewed
    from scripts.provision_workspace import SLUG, ROOT
except ModuleNotFoundError:
    from provision_reviewed import provision_reviewed
    from provision_workspace import SLUG, ROOT

def slug_for(organization, request_id):
    # Incorporate immutable database ID to avoid same-name tenant collisions.
    clean=re.sub(r"[^a-z0-9]+","-",organization.lower()).strip("-")
    clean=clean[:30].strip("-")
    if not clean or not clean[0].isalpha():
        clean="workspace"
    slug=f"{clean}-{request_id}"
    if not SLUG.fullmatch(slug) or slug.endswith("-"):
        raise ValueError("Cannot derive safe workspace slug")
    return slug

def intake_path(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Existing non-symlink intake SQLite database required")
    return path.resolve(strict=True)

def safe_parent(path):
    path=Path(path)
    if path.is_symlink():
        raise ValueError("Workspace parent must not be a symlink")
    if path.exists() and not path.is_dir():
        raise ValueError("Workspace parent must be a directory")
    if path.exists() and (path.stat().st_mode & 0o022):
        raise ValueError("Workspace parent must not be writable by group or others")
    return path

def used_ports(parent):
    ports=set()
    if not parent.exists():
        return ports
    for entry in parent.iterdir():
        if entry.is_symlink():
            raise ValueError("Workspace symlink found; manual review required")
        if not entry.is_dir():
            continue
        compose=entry/"compose.yaml"
        if compose.is_symlink():
            raise ValueError("Symlinked workspace Compose file is unsafe")
        if not compose.is_file():
            continue
        content=compose.read_text(encoding="utf-8")
        for hit in re.finditer(r"127\.0\.0\.1:(\d{4,5}):8000",content):
            ports.add(int(hit.group(1)))
    return ports

def run_once(database, parent, port_start, port_end, *, confirmed=False, on_result=None,
             max_requests=25):
    if not confirmed:
        raise PermissionError("Explicit --confirm required to generate workspace credentials")
    if not (isinstance(port_start,int) and isinstance(port_end,int)
            and 1024<=port_start<=port_end<=65535 and port_end-port_start<=999):
        raise ValueError("Invalid limited loopback port range")
    if not isinstance(max_requests,int) or not 1<=max_requests<=25:
        raise ValueError("A batch may create at most 25 workspaces")
    database=intake_path(database)
    parent=safe_parent(parent)
    # Never perform the security decision based on the browser caller or a
    # public request; this is an operator shell workflow against a local DB.
    with closing(sqlite3.connect(database,timeout=10)) as c:
        c.row_factory=sqlite3.Row
        rows=c.execute("""SELECT id,organization FROM workspace_requests
            WHERE status='reviewed' AND verified_at!='' ORDER BY id LIMIT ?""",
            (max_requests,)).fetchall()
    consumed=used_ports(parent)
    results=[]
    for row in rows:
        rid=row["id"]
        try:
            slug=slug_for(row["organization"],rid)
            free=next((p for p in range(port_start,port_end+1) if p not in consumed),None)
            if free is None:
                raise RuntimeError("No unallocated ports in approved range")
            # Generates an unpredictable password stored solely in the
            # owner-protected .env. No user-chosen reusable password involved.
            password=secrets.token_urlsafe(48)
            path=provision_reviewed(database,rid,slug,free,password,parent)
            consumed.add(free)
            result={"request_id":rid,"status":"provisioned","workspace":str(path),
                    "port":free}
        except (ValueError,PermissionError,FileExistsError,RuntimeError,OSError,sqlite3.Error) as exc:
            result={"request_id":rid,"status":"requires_operator_review",
                    "error":type(exc).__name__}
        results.append(result)
        if on_result:
            on_result(result)
    return results

def watch(database, parent, port_start, port_end, *, confirmed=False,
          interval_seconds=60, cycles=None, on_result=None, sleep=time.sleep):
    """Opt-in operator polling. No Docker startup or public side effects.

    This function only provisions requests that are already verified and
    reviewed by an authorized operator. Limits each pass to 25 requests.
    """
    if not confirmed:
        raise PermissionError("Explicit operator confirmation required")
    if not isinstance(interval_seconds,int) or not 30<=interval_seconds<=3600:
        raise ValueError("Polling interval must be 30–3600 seconds")
    if cycles is not None and (not isinstance(cycles,int) or not 1<=cycles<=1000):
        raise ValueError("Invalid bounded cycle count")
    completed=0
    while cycles is None or completed<cycles:
        run_once(database,parent,port_start,port_end,confirmed=True,
                 on_result=on_result,max_requests=25)
        completed+=1
        if cycles is None or completed<cycles:
            sleep(interval_seconds)
    return completed

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True)
    parser.add_argument("--workspace-root",default=str(ROOT/"private-workspaces"))
    parser.add_argument("--port-start",type=int,default=18100)
    parser.add_argument("--port-end",type=int,default=18199)
    parser.add_argument("--watch",action="store_true",
                        help="Poll verified, reviewed requests continuously; never starts Docker")
    parser.add_argument("--interval-seconds",type=int,default=60,
                        help="Watch polling period, 30–3600 seconds")
    parser.add_argument("--max-cycles",type=int,
                        help="Stop watch after 1–1000 cycles; useful for supervised test runs")
    parser.add_argument("--confirm",action="store_true",
                        help="Explicitly approve generation of reviewed private workspace configs")
    args=parser.parse_args()
    if args.watch:
        if not args.confirm:
            parser.error("--watch requires --confirm")
        def report(item):
            print("Request",item["request_id"],item["status"],
                  item.get("workspace",""),item.get("port",""),flush=True)
        watch(args.intake_db,args.workspace_root,args.port_start,args.port_end,
              confirmed=True,interval_seconds=args.interval_seconds,
              cycles=args.max_cycles,on_result=report)
        print("Watch stopped; no services or payments were started.")
        return 0
    if args.max_cycles is not None:
        parser.error("--max-cycles is only valid with --watch")
    results=run_once(args.intake_db,args.workspace_root,args.port_start,args.port_end,
                     confirmed=args.confirm)
    for item in results:
        print("Request",item["request_id"],item["status"],
              item.get("workspace",""),item.get("port",""))
    print("No Docker containers, emails, payments or public services were started.")
    return 1 if any(item["status"]!="provisioned" for item in results) else 0

if __name__=="__main__":
    sys.exit(main())
