# Changelog

All notable changes to MailNado are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased] - Hardening & Production Readiness

### Security
- Enforced mandatory numeric `absolute_expiry` checks in session validation (`app.py`), clearing forged or legacy sessions missing an expiry timestamp.
- Expanded CSRF verification in `app.py` to cover `PUT`, `PATCH`, and `DELETE` form requests in addition to `POST`.
- Added `Content-Security-Policy` (`script-src 'none'`, `frame-ancestors 'none'`), `Permissions-Policy`, and login `noindex,nofollow` headers while preserving `sandbox` CSP on `/campaigns/<id>/blocks/export`.
- Added generic HTML and JSON `500` error handlers (`app.py`) to prevent traceback or internal path leakage.
- Validated HTTPS schemes on Stripe Checkout and Customer Portal redirects (`billing.py`).
- Rejected CR/LF/NUL characters in campaign subjects on creation and edit (`app.py`).
- Expanded CSV formula neutralization in `analytics.py` and `social_planner.py` for leading tab, carriage return, and newline characters.
- Replaced dynamic SQL table string interpolation with explicit static query mappings in `portability.py` and `scripts/restore_drill.py` (removing `# nosec B608`).
- Replaced `urllib.request.urlopen` with explicit loopback/scheme-validated `http.client` probes in `scripts/deploy_reviewed.py`, `scripts/smoke_private.py`, and `scripts/onboarding_docker_smoke.py`, and avoided embedding generated credentials in inline `-c` script strings.
- Added `.env.example` and `.dockerignore` with safe disabled-by-default flags and secret exclusions.

### Reliability & Bug Fixes
- Added `_ManagedConnection` with `timeout=15.0`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`, and guaranteed connection closing on context exit (`app.py`), plus `contextlib.closing` / managed connections across `backup.py`, `scripts/*.py`, and `tests/*.py` (zero `ResourceWarning`s).
- Added graceful `SIGTERM` / `SIGINT` shutdown handling using `threading.Event.wait` in `automation_worker.py`, `billing_reconcile_worker.py`, `event_worker.py`, `live_queue_worker.py`, and `scheduler.py`.
- Fixed `segment_snapshot` in `segments.py` to pass `r["tag"]` when materializing segment snapshots into audiences.
- Fixed `experiments.py` query to reference `campaign_jobs` rather than `campaign_queue_jobs`.
- Made `delete_campaign` in `app.py` transactional (`BEGIN IMMEDIATE`) and cleaned up `subject_experiments` rows.
- Unified `approve()` entitlement check and state update in `live_queue.py` inside one `BEGIN IMMEDIATE` transaction.
- Added `timeout` default on subprocess calls in `scripts/bootstrap_private.py`.

### Infrastructure, CI/CD & Documentation
- Added container `HEALTHCHECK` and Gunicorn `--graceful-timeout 30` in `Dockerfile`.
- Hardened `compose.yaml`, `compose.private.yaml`, `compose.workspace.yaml`, `compose.production.yaml`, and `scripts/provision_workspace.py` with `read_only: true`, `tmpfs`, `cap_drop: ALL`, `no-new-privileges:true`, `mem_limit`, and `pids_limit`.
- Added `pyproject.toml` with Ruff and Bandit configurations and dev extras.
- Added `lint-and-security` (`ruff`, `bandit`), expanded Compose validation, and `-W error::ResourceWarning` test enforcement in `.github/workflows/ci.yml`.
- Added `SECURITY.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/ARCHITECTURE.md`, and added responsive `<meta name="viewport">` tags across UI templates.

## [0.1.0] - 2026-12-23 (Baseline Repository State)

### Added
- Flask + SQLite email marketing platform (`app.py`) with contact CRUD, consent tracking, persistent suppressions, templates, dry-run simulations, and audience groups.
- Segment rules (`segments.py`), contact custom fields and tags (`contact_profiles.py`), email designer (`designer.py`), block-based HTML editor with immutable queue snapshots (`block_editor.py`), personalization merge tags (`personalization.py`), advisory preflight checks (`preflight.py`), and A/B subject allocation (`experiments.py`).
- Opt-in live delivery pilot (`live.py`), durable SES campaign queue (`live_queue.py`, `live_queue_worker.py`), RFC 8058 one-click unsubscribe, SES test delivery (`ses_test.py`), provider event ingestion (`provider_events.py`), and SQS consumer with SNS SignatureVersion 2 and KMS/DLQ preflight (`event_worker.py`, `sns_verification.py`, `sqs_preflight.py`).
- Automation dry-run journeys and simulation worker (`automation.py`, `automation_worker.py`), landing pages with double opt-in (`landing_pages.py`), verified workspace intake (`signup.py`), analytics (`analytics.py`), imported engagement (`engagement.py`), imported conversions (`conversions.py`), social planner (`social_planner.py`), optional AI writer (`ai_writer.py`), and workspace JSON export (`portability.py`).
- Stripe subscription checkout/webhooks with timestamp ordering (`billing.py`), manual & worker reconciliation (`billing_reconcile.py`, `billing_reconcile_worker.py`), and fail-closed production freshness entitlement checks (`plan_entitlements.py`).
- Operator-managed workspace isolation, owner activation/recovery, read-only viewer accounts, TOTP MFA, session revocation on logout, SQLite backup/restore drills, encrypted S3 backup drill, staging probe, and Docker onboarding smoke tests.
