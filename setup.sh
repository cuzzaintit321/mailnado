#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  umask 077
  read -rsp 'Choose admin password (12+ characters): ' PW; echo
  if [ "$(printf '%s' "$PW" | wc -c)" -lt 12 ]; then echo 'Password must have at least 12 characters'; exit 1; fi
  printf 'SECRET_KEY=%s\n' "$(openssl rand -hex 32)" > .env
  docker compose build
  HASH="$(printf '%s' "$PW" | docker compose run --rm -T --no-deps --entrypoint python mailnado -c 'import sys; from werkzeug.security import generate_password_hash; print(generate_password_hash(sys.stdin.read()))')"
  printf "ADMIN_PASSWORD_HASH='%s'\n" "$HASH" >> .env
  unset PW HASH
fi
docker compose up -d --build
echo "MailNado running on host loopback port 8095. Use SSH forwarding to access privately."
