#!/usr/bin/env python3
"""Bootstrap a new private MailNado Docker evaluation project on yeet."""
import getpass
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.private"
PORT = 18095
PROJECT = "mailnado-private"

def run(args, **kwargs):
    kwargs.setdefault("timeout", 300)
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)

def main():
    os.chdir(ROOT)
    if ENV.exists():
        raise RuntimeError("Existing .env.private detected; refusing overwrite")
    run(["docker", "compose", "version"], stdout=subprocess.DEVNULL)
    current = run(["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True)
    if any(name.startswith(PROJECT + "-") for name in current.stdout.splitlines()):
        raise RuntimeError("Existing mailnado-private containers detected; refusing replacement")
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", PORT))
        except OSError as exc:
            raise RuntimeError("Loopback port 18095 is already in use") from exc
    password = getpass.getpass("Private MailNado admin password (12+ characters): ")
    confirm = getpass.getpass("Repeat password: ")
    if password != confirm or len(password) < 12:
        raise RuntimeError("Passwords do not match or are too short")
    run(["docker", "build", "-t", "mailnado-private-bootstrap:local", "."])
    hashed = run([
        "docker", "run", "--rm", "-i", "--entrypoint", "python",
        "mailnado-private-bootstrap:local", "-c",
        "import sys; from werkzeug.security import generate_password_hash; print(generate_password_hash(sys.stdin.read()))"
    ], input=password, capture_output=True, text=True).stdout.strip()
    del password, confirm
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write("SECRET_KEY=" + secrets.token_hex(32) + "\n")
        file.write("ADMIN_PASSWORD_HASH=\'" + hashed + "\'\n")
    print("Starting private Compose project...")
    run(["docker", "compose", "-p", PROJECT, "-f", "compose.private.yaml", "up", "-d", "--build"])
    print("Private deployment launched on 127.0.0.1:18095.")
    print("Run: python3 scripts/smoke_private.py http://127.0.0.1:18095")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        print("Private bootstrap failed: " + str(exc), file=sys.stderr)
        sys.exit(1)
