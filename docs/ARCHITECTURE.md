# MailNado Architecture

MailNado is a single-workspace, self-hosted email operations platform built with Python 3.12+, Flask, Gunicorn, SQLite, and Docker Compose. It cleanly separates contact management, campaign composition, dry-run simulations, approved live SES delivery, and provider event reconciliation.

## System Topology

```mermaid
flowchart TD
    Browser["Operator / Subscriber Browser"] -->|HTTPS 443| Caddy["Caddy Reverse Proxy (Caddyfile.production)"]
    Caddy -->|HTTP 8000 internal| Web["MailNado Web App (app.py + Gunicorn)"]
    API["External API Client (Bearer mn_...)"] -->|HTTPS /api/v1/*| Caddy
    Stripe["Stripe Webhooks"] -->|Signed POST /stripe/webhook| Caddy

    Web -->|SQLite + BEGIN IMMEDIATE| DB[("/data/mailnado.db")]

    SimWorker["scheduler.py (simulation profile)"] --> DB
    AutoWorker["automation_worker.py (automation-simulation profile)"] --> DB
    LiveWorker["live_queue_worker.py (live-sending profile)"] --> DB
    EventWorker["event_worker.py (provider-events profile)"] --> DB
    BillingWorker["billing_reconcile_worker.py (billing-reconcile profile)"] --> DB

    LiveWorker -->|HTTPS SESv2| SES["Amazon SES"]
    SES -->|SNS Sig v2| SQS["Amazon SQS + DLQ"]
    SQS -->|Verified Poll| EventWorker
    BillingWorker -->|Subscription Retrieve| StripeAPI["Stripe API"]
    BackupDrill["scripts/s3_backup_drill.py (backup profile)"] -->|Read-Only Backup| DB
    BackupDrill -->|KMS Upload + Read-Back| S3["Amazon S3 (Versioned)"]
```

## Core Application Components

### Entrypoint, Security & Persistence (`app.py`, `deployment_security.py`)

- **`app.py`:** Initializes the Flask app, cookie security flags (`HttpOnly`, `SameSite=Strict`, `Secure` when enabled), `_ManagedConnection` SQLite factory (`timeout=15.0`, `busy_timeout=5000`, `foreign_keys=ON`), `/healthz` DB check, `guard()` before-request authorization & CSRF middleware, `headers()` after-request security header injection (`CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control`, HSTS), generic `500` error handlers, login throttling, logout cookie revocation, and core contact/campaign/template routes.
- **`deployment_security.py`:** Validates startup configuration in `production` mode—enforcing `COOKIE_SECURE=1`, `MAILNADO_REQUIRE_SUBSCRIPTION=1`, `SECRET_KEY >= 32`, hashed `ADMIN_PASSWORD_HASH`, exact `MAILNADO_TRUSTED_HOSTS` (no wildcards or private/loopback hosts), and matching HTTPS `PUBLIC_BASE_URL`.

### Identity, Access & Auditing

- **`owner_accounts.py`:** Single workspace owner activation via offline-issued 24-hour SHA-256-hashed tokens; blocks legacy bootstrap login once active.
- **`owner_recovery.py`:** Opt-in (`OWNER_RECOVERY_ENABLED=1`) 30-minute single-use SES password recovery with per-identity and global hourly limits.
- **`team_access.py`:** Operator-managed read-only viewer accounts (up to 20 active) restricted to `GET` on `READ_ENDPOINTS`, with credential-version session revocation.
- **`admin_mfa.py`:** Optional SHA-1 30-second TOTP verification (`ADMIN_TOTP_SECRET`).
- **`audit_log.py`:** Metadata-only local audit log (`audit_events` bounded to latest 10,000 rows) recording timestamp, actor type, HTTP method, route template, and status code without PII or bodies.

### Audience, Composition & Reporting Modules

- **`audience.py`:** Audience groups, membership management, campaign preview, browser `/unsubscribe/<token>`, and RFC 8058 `/unsubscribe-one-click/<token>`.
- **`contact_profiles.py` & `segments.py`:** Contact custom fields (`MAX_FIELDS=20`), tags (`MAX_TAGS=30`), and dynamic domain/name/tag segment materialization into static audience snapshots.
- **`designer.py` & `block_editor.py`:** Sandboxed HTML newsletter designer and block composer (`heading`, `text`, `button`, `divider`) with HTTPS-only URLs and immutable queue snapshots.
- **`personalization.py` & `preflight.py`:** Safe merge tokens (`{{name}}`, `{{email}}`, `{{field.key|fallback}}`) with header-injection stripping and advisory content checks.
- **`experiments.py`:** Deterministic BLAKE2b A/B subject variant assignment at queue preparation time.
- **`delivery.py`, `scheduler.py`, `automation.py`, `automation_worker.py`:** Persistent dry-run campaign and journey simulations that never send email.
- **`analytics.py`, `engagement.py`, `conversions.py`, `portability.py`, `social_planner.py`, `ai_writer.py`, `settings.py`:** Delivery metrics and formula-safe CSV exports, operator-imported open/click/conversion CSVs, workspace JSON snapshot export, social calendar drafts/CSV, opt-in OpenAI Responses API draft assistant, and workspace defaults.

### Live Sending, Provider Events & Billing

- **`ses_test.py` & `live.py`:** Single-recipient infrastructure test (`SES_TEST_ENABLED=1`) and bounded single-recipient live pilot (`LIVE_PILOT_ENABLED=1`, max 10/UTC day).
- **`live_queue.py` & `live_queue_worker.py`:** Opt-in campaign queue (`LIVE_QUEUE_ENABLED=1`) with operator approval, daily attempt caps (1–1000), permanent `live_attempts` deduplication, crash-safe `unknown` claim reconciliation (`>15 minutes`), and multipart plain-text + HTML block rendering.
- **`provider_events.py`, `event_worker.py`, `sns_verification.py`, `sqs_preflight.py`:** Reconciles `Delivery`, permanent `Bounce`, and `Complaint` outcomes; SQS worker requires preflight KMS/DLQ/SNS-policy verification and RSA-SHA256 SNS SignatureVersion 2 validation before acknowledging messages.
- **`billing.py`, `billing_reconcile.py`, `billing_reconcile_worker.py`, `plan_entitlements.py`:** Stripe Checkout/Portal sessions, signature-verified and timestamp-ordered webhook handling, read-only subscription reconciliation, and production 6-hour freshness entitlement enforcement.

## Operator CLIs (`scripts/` & Root Utilities)

- **`backup.py` & `scripts/restore_drill.py`:** Consistent SQLite online backup (`src.backup(dst)`) with `PRAGMA integrity_check` and table row-count verification.
- **`scripts/s3_backup_drill.py`:** KMS-encrypted, versioned S3 snapshot upload with read-back checksum and SQLite integrity verification.
- **`signup.py`, `scripts/provision_workspace.py`, `scripts/provision_reviewed.py`, `scripts/provision_queue.py`, `scripts/deploy_reviewed.py`, `scripts/owner_handoff.py`, `scripts/handoff_running.py`, `scripts/deliver_owner_invite.py`:** Verified workspace intake and offline/loopback isolated Compose provisioning and owner invitation handoff tools.
- **`scripts/bootstrap_private.py`, `scripts/smoke_private.py`, `scripts/rotate_admin.py`, `scripts/invite_owner.py`, `scripts/staging_probe.py`, `release_gate.py`:** Private evaluation bootstrap, credential rotation, read-only staging probe, and offline release preflight.

## Persistence & Concurrency Model

- **SQLite with Locking:** `app.py` configures `sqlite3.connect(DB, timeout=15.0, factory=_ManagedConnection)` with `PRAGMA busy_timeout=5000` and `PRAGMA foreign_keys=ON`.
- **Transactional Integrity:** Mutating state transitions acquire `BEGIN IMMEDIATE` locks before reading/updating quotas, queue claims, webhook timestamps, or tokens.
- **Read-Only Backup Compatibility:** Standard rollback-journal mode is retained so `backup-drill` in `compose.production.yaml` can mount `/data:ro` safely even when no active writer holds `-shm` files.

## Deployment Topologies

- **`compose.yaml`:** Local evaluation (`127.0.0.1:8095`) with opt-in `simulation`, `live-queue`, `automation-simulation`, and `events` profiles.
- **`compose.private.yaml`:** Loopback private evaluation (`127.0.0.1:18095`) forcing all live sending, billing, AI, and public form toggles off.
- **`compose.workspace.yaml`:** Parameterized isolated workspace template used by `provision_workspace.py`.
- **`compose.production.yaml` + `Caddyfile.production`:** Single-workspace production template with isolated `app-internal`, `public-edge`, and `service-egress` networks, Caddy automatic TLS, and opt-in `live-sending`, `provider-events`, `billing-reconcile`, and `backup` profiles.
