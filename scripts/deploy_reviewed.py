#!/usr/bin/env python3
"""Explicitly start one approved private workspace and prepare owner activation.

This is an operator-controlled deployment step, not public self-service. It
performs NO Stripe/AWS operations, publishes NO public ports, and will not
enable sending. The deployment is loopback-only; TLS routing and activation
email delivery require an independently reviewed operator procedure.
"""
import argparse
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

try:
    from scripts.handoff_running import inspect, running_handoff, PORT
    from scripts.provision_workspace import ROOT
except ModuleNotFoundError:
    from handoff_running import inspect, running_handoff, PORT
    from provision_workspace import ROOT

def deploy(intake_db, request_id, workspace_root, token_file, *,
           confirmed=False, runner=subprocess.run, probe=None, delay=time.sleep):
    if not confirmed:
        raise PermissionError("Explicit --confirm required to start a workspace")
    workspace,_email=inspect(intake_db,request_id,workspace_root)
    config=(workspace/"compose.yaml").read_text(encoding="utf-8")
    matches=PORT.findall(config)
    if len(matches)!=1:
        raise ValueError("Expected one approved loopback-only published port")
    port=int(matches[0])
    command=["docker","compose","--project-directory",str(workspace),
             "-f",str(workspace/"compose.yaml")]
    try:
        result=runner(command+["up","--detach","--build"],
                      capture_output=True,text=True,check=False,timeout=180)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Unable to start approved workspace") from exc
    if result.returncode!=0:
        raise RuntimeError("Approved workspace startup failed; review private Docker logs")

    def default_probe(url):
        with urllib.request.urlopen(url,timeout=3) as response:
            return response.status==200
    health=default_probe if probe is None else probe
    for attempt in range(30):
        try:
            if health(f"http://127.0.0.1:{port}/healthz"):
                break
        except (OSError,urllib.error.URLError,TimeoutError):
            pass
        if attempt==29:
            raise RuntimeError("Workspace did not pass local health check; review deployment")
        delay(2)
    result=running_handoff(intake_db,request_id,workspace_root,token_file,
                           confirmed=True,runner=runner)
    return {"request_id":request_id,"workspace":workspace.name,
            "loopback_port":port,"invitation_file":result["token_file"],
            "public_deployed":False,"email_sent":False,"payments_created":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake-db",required=True)
    parser.add_argument("--request-id",required=True,type=int)
    parser.add_argument("--workspace-root",default=str(ROOT/"private-workspaces"))
    parser.add_argument("--token-file",required=True)
    parser.add_argument("--confirm",action="store_true")
    args=parser.parse_args()
    result=deploy(args.intake_db,args.request_id,args.workspace_root,
                  args.token_file,confirmed=args.confirm)
    print("Healthy loopback-only workspace deployed for request",result["request_id"])
    print("One-time owner activation secret stored in private token file.")
    print("Public HTTPS routing, owner invitation delivery, payments and live sending remain disabled.")

if __name__=="__main__":
    main()
