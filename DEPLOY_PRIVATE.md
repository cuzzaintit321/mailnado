# Isolated private MailNado deployment on yeet

This is a **private evaluation**, not public production or live billing. It binds
only 127.0.0.1:18095 and uses its own Compose project and volume. No changes
to BeepNado, Caddy, reverse proxies, public DNS or live Stripe are required.

On yeet, check that Docker works and port 18095 is unused. Clone the repository
to a NEW directory if it isn't present:

    git clone https://github.com/cuzzaintit321/mailnado.git ~/mailnado
    cd ~/mailnado

For an existing checkout, use git pull. For a NEW isolated evaluation, run:

    python3 scripts/bootstrap_private.py

This script builds the application image, prompts for a private administrator
password, writes a mode-600 secret .env.private and launches the loopback-only
project. It refuses to replace existing private containers or secret files.
Then run the read-only smoke test shown below.

Alternatively, create a secret environment file manually with
restricted permissions and these entries:

    SECRET_KEY=<32-byte-random-secret>
    ADMIN_PASSWORD_HASH=<Werkzeug-generated-password-hash>

Generate SECRET_KEY using openssl rand -hex 32 and generate a password hash
locally with the Werkzeug generate_password_hash function. Do not commit the
secret or password hash. Set mode 600 on .env.private.

Run:

    docker compose -p mailnado-private -f compose.private.yaml up -d --build
    docker compose -p mailnado-private -f compose.private.yaml ps
    python3 scripts/smoke_private.py http://127.0.0.1:18095

From Fedora, run:

    ssh -L 18095:127.0.0.1:18095 yeet

Then open http://127.0.0.1:18095/login. Do not expose this port publicly.

Stop only the MailNado evaluation project with:

    docker compose -p mailnado-private -f compose.private.yaml down

Do not add -v (which deletes the persistent volume). This configuration
disables outbound email and billing, including if live credentials exist in
the private environment file. It has NOT been executed on yeet by ChatGPT;
live infrastructure testing, secure customer accounts and entitlement enforcement
remain part of RELEASE.md.
