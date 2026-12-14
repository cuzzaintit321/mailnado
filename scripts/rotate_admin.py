#!/usr/bin/env python3
"""Local owner password recovery. Never exposes a public reset endpoint.

Run as the authorized workspace host operator, then restart that one instance.
Rotates SECRET_KEY to invalidate all browser sessions, including viewer sessions.
"""
import argparse
import getpass
import os
from pathlib import Path
import re
import secrets
import tempfile
from werkzeug.security import generate_password_hash

ENV_KEY=re.compile(r"^([A-Z_][A-Z0-9_]*)=")

def rotate(path,password):
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected an existing regular environment file")
    if os.stat(path).st_mode & 0o077:
        raise PermissionError("Environment file must not be accessible by group or others (chmod 600)")
    if len(password)<12 or len(password)>1024:
        raise ValueError("Password must be between 12 and 1024 characters")
    old=path.read_text()
    lines=old.splitlines(keepends=True)
    keys={}
    for i,line in enumerate(lines):
        m=ENV_KEY.match(line)
        if m:
            if m.group(1) in keys:raise ValueError("Duplicate environment key: "+m.group(1))
            keys[m.group(1)]=i
    if "ADMIN_PASSWORD_HASH" not in keys or "SECRET_KEY" not in keys:
        raise ValueError("Missing administrator password hash or secret key")
    # Hashed password and random key consist of URL-safe values.
    new_hash=generate_password_hash(password)
    new_key=secrets.token_hex(32)
    lines[keys["ADMIN_PASSWORD_HASH"]]="ADMIN_PASSWORD_HASH='"+new_hash+"'\n"
    lines[keys["SECRET_KEY"]]="SECRET_KEY="+new_key+"\n"
    fd,temp=tempfile.mkstemp(prefix=".mailnado-reset-",dir=path.parent)
    try:
        os.chmod(temp,0o600)
        with os.fdopen(fd,"w") as out:
            out.writelines(lines)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp,path)
        # Durability for the atomic file replacement on POSIX.
        parent_fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(parent_fd)
        finally:os.close(parent_fd)
    finally:
        if os.path.exists(temp):os.unlink(temp)
    return True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file",help="Existing restricted .env or .env.private")
    args=parser.parse_args()
    target=Path(args.env_file)
    if target.is_symlink():
        raise SystemExit("Refusing symlink environment file")
    password=getpass.getpass("New MailNado administrator password (12+ characters): ")
    repeat=getpass.getpass("Confirm password: ")
    if password!=repeat:raise SystemExit("Passwords did not match")
    rotate(target,password)
    print("Administrator credential and session key rotated.")
    print("Restart ONLY this MailNado application to apply the new settings.")
    print("All existing browser sessions will become invalid after restart.")

if __name__=="__main__":main()
