# Security Policy

## Supported Versions & Deployment Modes

MailNado provides three explicit deployment modes configured via `MAILNADO_DEPLOYMENT_MODE`:

| Mode | Intended Use | Public Internet Exposure |
| --- | --- | --- |
| `private` (default) | Loopback-only (`127.0.0.1`) operator evaluation | Not supported; live sending & public forms forced off in `compose.private.yaml` |
| `development` | Local development and automated testing | Not supported |
| `production` | Single-workspace HTTPS behind TLS reverse proxy (`compose.production.yaml` + `Caddyfile.production`) | Requires external staging acceptance per [RELEASE.md](RELEASE.md) |

Security updates apply to the latest `main` branch. See [RELEASE.md](RELEASE.md) before enabling public traffic, live SES sending, or Stripe billing.

## Reporting a Vulnerability

Do **not** open a public GitHub issue for suspected security vulnerabilities, credential leaks, or exploitable bugs.

Report security issues privately to the maintainer:

- **Maintainer:** Jason Edwards (`caintfukkwityaww@gmail.com`)
- **Include:** Affected component/route/script, steps to reproduce, impact assessment, and any suggested remediation.

Please allow reasonable time for investigation and remediation before public disclosure.

## Implemented Security Controls

- **Fail-Closed Production Guard (`deployment_security.py`):** Startup in `production` mode rejects short `SECRET_KEY` (<32 chars), non-hashed `ADMIN_PASSWORD_HASH`, `COOKIE_SECURE != 1`, `MAILNADO_REQUIRE_SUBSCRIPTION != 1`, missing/wildcard `MAILNADO_TRUSTED_HOSTS`, and non-HTTPS or untrusted `PUBLIC_BASE_URL`.
- **Authentication & Session Security (`app.py`, `owner_accounts.py`, `team_access.py`, `admin_mfa.py`):**
  - Werkzeug password hashing (`scrypt:` / `pbkdf2:`), optional SHA-1 30-second TOTP MFA (`ADMIN_TOTP_SECRET`).
  - `HttpOnly`, `SameSite=Strict`, and production `Secure` session cookies with mandatory 8-hour `absolute_expiry` enforcement and server-side logout token revocation (`revoked_logins`).
  - Production mode blocks legacy environment bootstrap-password logins and requires an activated workspace owner (`owner_accounts.py`) or read-only viewer (`team_access.py`).
  - Per-identity (SHA-256 keyed) and global 15-minute login throttling (`login_limits`).
- **CSRF & HTTP Security Headers (`app.py`):**
  - Constant-time (`secrets.compare_digest`) CSRF validation across `POST`, `PUT`, `PATCH`, and `DELETE` form routes.
  - Response headers: `Content-Security-Policy` (`script-src 'none'; frame-ancestors 'none'`, or `sandbox` on HTML block exports), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cache-Control: no-store`, and HSTS in `production` mode.
- **Database & Input Safety:**
  - Parameterized SQLite queries (`?` placeholders) with `busy_timeout=5000`, `foreign_keys=ON`, and automatic connection closure (`_ManagedConnection`).
  - HTML escaping (`html.escape` + Jinja2 autoescaping), sandboxed `iframe` email previews, HTTPS-only button/return URL validation, header-injection checks on email subjects/merge tokens, and CSV formula neutralization (`=`, `+`, `-`, `@`, leading tab/CR/LF) in `/analytics.csv` and `/social/export.csv`.
- **Provider & Integration Verification:**
  - AWS SNS `SignatureVersion` 2 RSA-SHA256 verification and AWS-origin PEM validation (`sns_verification.py`).
  - Fail-closed SQS startup preflight checking SSE-KMS, DLQ redrive/retention, and SNS topic policy (`sqs_preflight.py`).
  - Stripe webhook HMAC signature verification plus monotonic event timestamp ordering (`billing.py`, `billing_reconcile.py`).
  - Scoped, revocable SHA-256 hashed Bearer tokens (`api_integrations.py`) with 60 req/min/key database rate limits.
- **Container & Operator Isolation:**
  - Non-root container user (`mailnado`), `read_only: true` root filesystem, `cap_drop: ALL`, `no-new-privileges:true`, bounded `tmpfs`, `mem_limit`, and `pids_limit` across Compose topologies.
  - Mode-0600 secret files and symlink/path-traversal guards in operator provisioning and backup scripts (`scripts/`).

## Secrets & Configuration Hygiene

- Never commit `.env`, `.env.private`, `.env.production`, SQLite `.db` files, or `private-workspaces/` directories.
- Use `.env.example` and `.env.production.example` as templates with placeholder values only.
- Rotate credentials and session keys on isolated workspaces with `python scripts/rotate_admin.py <env-file>`.
