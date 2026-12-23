#!/usr/bin/env python3
"""Provision a separate self-hosted workspace; does not start containers."""
import argparse
import pathlib
import re
import secrets
import os
import getpass
from werkzeug.security import generate_password_hash

def provision(root, name, port, password):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,39}",name):
        raise ValueError("Use 3–40 lowercase letters, digits or hyphens")
    if not 1024 <= port <= 65535 or len(password)<12:
        raise ValueError("Use a valid unprivileged port and a password of at least 12 characters")
    root=pathlib.Path(root).resolve()
    directory=root/name
    directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    config=directory/"workspace.env"
    values={"SECRET_KEY":secrets.token_hex(32),"ADMIN_PASSWORD_HASH":generate_password_hash(password),"WORKSPACE_PORT":str(port),"LIVE_PILOT_ENABLED":"0","SES_TEST_ENABLED":"0"}
    fd=os.open(config,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:
        for key,value in values.items():
            f.write(key+"='"+value+"'\n")
    return config

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("port",type=int)
    p.add_argument("--root",default="workspaces")
    a=p.parse_args()
    password=getpass.getpass("Workspace administrator password: ")
    if password!=getpass.getpass("Repeat password: "): p.error("Passwords differ")
    config=provision(a.root,a.name,a.port,password)
    print("Created private workspace configuration:",config)
    print(f"docker compose --env-file '{config}' -p mailnado-{a.name} -f compose.workspace.yaml up -d --build")
