#!/usr/bin/env python3
"""Generate an isolated, private MailNado workspace; DOES NOT run Docker.

This is operator-managed provisioning, NOT public self-service onboarding.
Never places two customers in the same SQLite database or Docker volume.
"""
import argparse
import getpass
import os
import pathlib
import re
import secrets
import tempfile
from werkzeug.security import generate_password_hash

SLUG=re.compile(r"^[a-z][a-z0-9-]{2,39}$")
ROOT=pathlib.Path(__file__).resolve().parents[1]
ENV_TEMPLATE=(
    "SECRET_KEY={secret}\n"
    "ADMIN_PASSWORD_HASH='{password_hash}'\n"
    "COOKIE_SECURE=0\n"
    "MAILNADO_DEPLOYMENT_MODE=private\n"
    "LIVE_QUEUE_ENABLED=0\n"
    "LIVE_PILOT_ENABLED=0\n"
    "SES_TEST_ENABLED=0\n"
    "PUBLIC_FORMS_ENABLED=0\n"
    "FORM_CONFIRMATION_ENABLED=0\n"
    "AUTOMATION_SIMULATION_WORKER=0\n"
    "AI_WRITING_ENABLED=0\n"
    "SIGNUP_REQUESTS_ENABLED=0\n"
    "MAILNADO_REQUIRE_SUBSCRIPTION=0\n"
)
def validate(slug, port, password, destination):
    if not SLUG.fullmatch(slug) or slug.endswith("-"):
        raise ValueError("Workspace slug must be 3–40 lowercase letters, digits or dashes, beginning with a letter")
    if not 1024<=port<=65535:
        raise ValueError("Port must be between 1024 and 65535")
    if len(password)<12:
        raise ValueError("Administrator password must contain at least 12 characters")
    if destination.exists():
        raise FileExistsError("Workspace directory already exists; refusing to overwrite secrets")
    if destination.is_symlink():
        raise ValueError("Workspace directory must not be a symlink")

def compose_text(slug,port):
    # No untrusted YAML interpolations: slug and port are validated before use.
    return (f"""name: mailnado-{slug}
services:
  mailnado:
    build:
      context: ../..
    ports:
      - "127.0.0.1:{port}:8000"
    env_file: .env
    environment:
      DB_PATH: /data/mailnado.db
      MAILNADO_DEPLOYMENT_MODE: private
      LIVE_QUEUE_ENABLED: "0"
      LIVE_PILOT_ENABLED: "0"
      SES_TEST_ENABLED: "0"
      PUBLIC_FORMS_ENABLED: "0"
      FORM_CONFIRMATION_ENABLED: "0"
      AI_WRITING_ENABLED: "0"
      AUTOMATION_SIMULATION_WORKER: "0"
      SIGNUP_REQUESTS_ENABLED: "0"
    volumes:
      - workspace-data:/data
    restart: unless-stopped
volumes:
  workspace-data:
""")

def provision(slug,port,password,root=None):
    parent=pathlib.Path(root) if root is not None else ROOT/"private-workspaces"
    target=parent/slug
    validate(slug,port,password,target)
    # Require a private parent directory; no path traversal or arbitrary shell.
    parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    os.chmod(parent,0o700)
    # Refuse port collision with existing generated workspaces.
    for other in parent.iterdir():
        if not other.is_dir() or other.is_symlink():continue
        config=other/"compose.yaml"
        if config.is_file() and f'127.0.0.1:{port}:8000' in config.read_text():
            raise ValueError("Port already allocated to another generated workspace")
    target.mkdir(mode=0o700)
    try:
        hashed=generate_password_hash(password)
        env=ENV_TEMPLATE.format(secret=secrets.token_hex(32),password_hash=hashed)
        for name,content in ((".env",env),("compose.yaml",compose_text(slug,port))):
            file=target/name
            fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,"w") as handle:handle.write(content)
        return target
    except BaseException:
        for file in target.iterdir():file.unlink()
        target.rmdir()
        raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug",help="Unique workspace slug, e.g. customer-one")
    parser.add_argument("--port",required=True,type=int,help="Unique loopback port")
    args=parser.parse_args()
    password=getpass.getpass("New workspace administrator password (12+ characters): ")
    confirm=getpass.getpass("Confirm password: ")
    if password!=confirm:raise SystemExit("Passwords do not match")
    target=provision(args.slug,args.port,password)
    del password,confirm
    print("Generated private workspace:",target)
    print("Review configuration and start explicitly:")
    print("  docker compose -f "+str(target/"compose.yaml")+" up -d --build")
    print("This command has NOT been run; the new workspace is isolated and live sending is disabled.")

if __name__=="__main__":main()
