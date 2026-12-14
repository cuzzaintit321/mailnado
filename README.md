![MailNado](assets/cover.png)

# MailNado

Self-hosted email marketing workspace prototype. Intended for local evaluation, not for public signup or sending bulk email.

## Features

- Responsive dark dashboard
- Single administrator login with password hash and CSRF checks
- Add/delete contacts, UTF-8 CSV import (email,name)
- Draft campaigns and store planned dates
- SQLite persistent Docker volume
- No outgoing email functionality, intentionally

## Install on Yeet

1. Clone this repository to your Docker host.
2. Run bash setup.sh and enter an admin password of 12+ characters.
3. From your workstation, forward the local-only port: ssh -L 8095:127.0.0.1:8095 yeet
4. Open http://localhost:8095 on your workstation.

Requires Docker Compose and OpenSSL. Port 8095 is loopback-only on the host.

## Important limitations

This is a single-admin prototype, NOT a production SaaS. There is no sending, background schedule runner, unsubscribe processing, verified sender system, consent or bounce handling, deliverability monitoring, multi-tenancy, billing or analytics. Saved campaign dates are for display only.

Never commit the .env or customer data. Before public deployment add TLS, rate limiting, audit logging, backups, MFA, compliance and security review.

## Next steps

- Consent records and unsubscribe/suppression lists
- Campaign templates and preview
- Amazon SES integration with anti-abuse controls
- Organization accounts, billing, analytics

## Workspace update

Reusable plain-text templates, draft editing/deletion, administrator-recorded consent and persistent suppression records are available. Imported contacts default to unknown consent. Suppressed addresses remain blocked even after contact deletion. No public unsubscribe endpoint or sending is implemented. Run tests with `python -m unittest discover -s tests -v` after installing requirements.

## Audience and preview update

Create audience groups, assign contacts, preview eligible recipient counts and generate token-based unsubscribe links for local testing. No email is transmitted. Public deployment and delivery infrastructure remain pending.

## Delivery simulation

Campaign previews can queue persistent dry-run jobs for eligible recipients. The delivery dashboard processes up to 500 jobs per request, rechecking consent and suppression before recording simulated or suppressed outcomes. This is not a live sender, automatic scheduler, or delivery analytics provider.

## SES infrastructure test

Optional single-recipient test delivery: set SES_TEST_ENABLED=1, SES_FROM, SES_TEST_RECIPIENT and AWS_REGION in the private environment and provide AWS credentials through the standard SDK credential chain. Verify sender and recipient as required by SES. Never commit credentials. Open /delivery/test as administrator and explicitly request a test. Bulk campaign delivery remains disabled. SES acceptance does not prove inbox delivery.

## Email designer

Drafts support saved brand names and accent colors, sandboxed HTML previews and copyable HTML source. This is a branded newsletter layout, not a drag-and-drop editor or live delivery template.

## Optional automatic simulation worker

Run `docker compose --profile simulation up -d --build` to enable automatic dry runs. Planned dates are UTC. Each due draft is simulated once for all eligible contacts; no live emails are sent. The worker also processes queued simulations every 30 seconds. Audience-specific scheduled delivery and rescheduling are not implemented.

## Live delivery pilot (disabled by default)

A manually confirmed single-recipient campaign pilot is available at /live. Requires LIVE_PILOT_ENABLED=1, SES_FROM, AWS_REGION, PUBLIC_BASE_URL (HTTPS), SENDER_POSTAL_ADDRESS, AWS credentials, verified sender and a reachable unsubscribe endpoint. Maximum ten attempts per UTC day. Only opted-in recipients qualify. Duplicate attempts are blocked; uncertain outcomes require provider reconciliation. This is not bulk delivery, bounce handling or production readiness. Do not expose the administrator interface publicly without hardening.

## Security checks

Administrator sessions expire after eight hours. Referrer headers are suppressed to protect unsubscribe tokens. Automated tests cover disabled live delivery, authentication, CSRF and ineligible recipients. Production launch still requires tenant isolation, billing, bounce handling and a security review.

## Isolated self-hosted workspaces

For separate customer installations, install the Python requirements and run `python provision_workspace.py acme 8096`. Enter a unique administrator password and run the printed Compose command from the repository root. Each workspace uses its own Compose project, database volume, secret, password and loopback port. Choose a different port per workspace. Live sending is disabled. This is operator-managed instance isolation, not shared SaaS registration or billing. Do not reuse project names or expose workspaces directly to the internet.
