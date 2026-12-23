<img src="static/mailnado-icon.webp" alt="MailNado envelope vortex logo" width="100">

![MailNado](assets/cover.png)

# MailNado

[![Application tests](https://github.com/cuzzaintit321/mailnado/actions/workflows/ci.yml/badge.svg)](https://github.com/cuzzaintit321/mailnado/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![License: Proprietary](https://img.shields.io/badge/license-Proprietary-lightgrey)

**Own your audience. Control your infrastructure. Build better campaigns.**

MailNado is a self-hosted email marketing platform built with Python, Flask, SQLite and Docker. Manage subscribers, design branded newsletters, segment audiences, evaluate campaigns and reconcile Amazon SES delivery outcomes from your own infrastructure.

## At a glance

| Category | Available in the development preview | Not yet production-complete |
| --- | --- | --- |
| Contact marketing | Consent-aware contacts, CSV import, custom fields, tags, audiences, segments and personalization | Large-scale validation and enterprise permissions |
| Campaign creation | Drafts, templates, A/B subject allocation, approved-queue HTML block snapshots with text fallback, preview/export and content preflight | Drag-and-drop designer, media library and real SES HTML delivery verification |
| Onboarding | Hosted opt-in pages with email confirmation, disabled by default | Live SES testing, advanced anti-abuse and self-service tenant signup |
| Automation | Timed simulation journeys, confirmed-signup triggers and optional simulation worker | Live triggered delivery, branching and production scheduler |
| Analytics | SES event reconciliation plus operator-imported opens, clicks and conversions | Trusted automatic attribution and independent measurement |
| Integrations | Scoped REST API, optional AI writer, social planner and Stripe workspace billing | CRM/ecommerce OAuth, social publishing and plan enforcement |
| Operations | Local audit log, JSON export, SQLite backups and optional administrator TOTP | Multi-tenant identity, RBAC, security audit and production hosting |

**Quick navigation:** [Campaign workflow](#campaign-workflow) · [Configuration](#configuration) · [REST API](#rest-api-reference) · [Deployment](#quick-start) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Release acceptance](#release-acceptance)

## Branding

The MailNado envelope-vortex logo appears on login, dashboard and other HTML administration pages, as well as the browser favicon. The existing cover image remains unchanged. The branding helper does not alter sent emails, campaign exports or JSON responses.

## Workspace settings and navigation

The new authenticated [Settings](#workspace-settings-and-navigation) screen stores workspace name, draft sender display name, reply-to reference, subject prefix, and default signature in the isolated workspace database. Subject prefix and signature apply to newly created campaign drafts only. Settings do not activate SES sending, configure Stripe, change consent status, or alter existing drafts. The dashboard now has navigation to Settings, Billing, Audiences, Analytics and Delivery.

## Dashboard experience

The responsive dark dashboard now includes a workspace overview, four real SQLite-backed summary metrics, a focused campaign composer, audience import tools, and separate navigation for analytics, billing, segmentation, settings, SES and exports. Existing form actions, recorded-consent safeguards and private-mode delivery restrictions are preserved. No sample metrics or fabricated analytics are shown.

## iContact feature-parity tracking

See [the honest feature comparison](ICONTACT_PARITY.md) for implemented, partial and missing capabilities. MailNado is **not** yet feature-equivalent to iContact, and the public commercial release remains gated.

## A/B subject-line testing

An authenticated `/experiments` screen supports saving a subject B for a campaign before queue preparation. An immutable, deterministic A/B assignment is recorded for each consented queued recipient, and the queue sends the assigned subject on an explicitly approved SES send. Reporting shows assigned, accepted, delivered and adverse-event counts, **not statistically proven winners**; open/click evidence can be imported separately, but automated measurement and statistical winner selection are not implemented. This has only been verified in automated tests, not live SES A/B tests.

## Contact personalization

Campaign drafts support `{{name}}`, `{{email}}`, and `{{field.company}}`-style merge fields with optional fallbacks such as `{{name|Friend}}`. Each campaign has an authenticated [personalization preview](/campaigns/1/personalize) against an eligible saved contact. The guarded SES queue renders assigned subject and body per contact before sending; missing fields default to blank and control characters are stripped from subjects. No HTML injection or programmatic expressions are supported. Live integration remains unverified.

## Hosted signup landing pages (disabled by default)

Authenticated operators can create and manage simple branded landing pages at `/landing-pages`. Drafts are unpublished. Publishing requires `PUBLIC_FORMS_ENABLED=1`, `FORM_CONFIRMATION_ENABLED=1`, an HTTPS `PUBLIC_BASE_URL`, a verified SES sender (`SES_FROM`) and `AWS_REGION`. Public `/landing/<slug>` signup forms use CSRF, a honeypot, database rate limits, hashed 24-hour confirmation tokens and explicit email-owner confirmation before a contact becomes opted in. Confirmation emails are sent via SES only with explicit configuration, and no marketing email is automatically sent. Suppressed or previously unsubscribed addresses cannot be reactivated by a public form. Keep forms disabled until deployment, abuse protections, privacy and deliverability are tested. This is a basic landing page template, not a drag-and-drop builder.

## Campaign preflight checks

Each saved campaign has an authenticated `/campaigns/<id>/preflight` page with advisory content checks for long/short subjects, repeated punctuation, link counts, HTTP links, message length, promotional language and unpreviewed merge tokens, plus an external sender/consent checklist. These heuristics are **not** a spam score, security scan, deliverability test or certification of compliance.

## Automation journey simulator

Authenticated admins can create sequential journeys at `/automations` with **wait** and **simulate campaign** steps, manually enroll contacts with recorded consent or auto-enroll into explicitly configured journeys after confirmed double opt-in, activate/pause dry runs and advance due steps. Enrollment and simulated actions are persisted; suppressions and consent are checked before every step. Journey editing is blocked after enrollment. **No automation journey sends email.** Confirmed-signup triggers can automatically enroll eligible subscribers into configured simulation journeys. An optional scheduled **simulation** worker exists, but live triggered workflows, branching and full automation-builder UX are still missing.

## Block-based email composer

Use `/campaigns/<id>/blocks` for a responsive saved HTML email preview with heading, paragraph, HTTPS button, and divider blocks. Operators can reorder and remove blocks, choose an accent theme and export sanitized HTML. Links are HTTPS-only; user content is escaped and previewed in a sandboxed iframe. **When an operator prepares a new campaign queue, saved blocks are snapshotted with their theme. Only separately approved SES queue sends add a safely escaped HTML alternative alongside the original plain-text body, with unsubscribe and postal-address footer.** Later block edits do not change queued content. This behavior has passed mocked SES tests; real HTML delivery and client rendering remain unverified. Drag-and-drop editing, media assets and versioning remain pending.

## Engagement analytics from trusted operator imports

`/engagement` allows an authenticated administrator to import a bounded CSV of open/click evidence matching **existing SES provider IDs and recipients**, deduplicate events and review total and unique counts by campaign. It does **not** automatically track opens/clicks; sources are operator-supplied and must be trusted independently. Privacy proxies and link scanners may generate events. No URL rewriting, pixels or third-party tracking are enabled. Conversion records can be imported separately at /conversions; neither open/click nor conversion data are automatically tracked or independently verified.

## Conversion attribution from operator evidence

An authenticated `/conversions` page accepts bounded CSV imports (`event_id,provider_id,email,converted_at,event_name`) for conversions independently recorded by an operator. Each item must match an accepted SES provider message and recipient, is deduplicated by event ID, and contributes to campaign-level event and unique-contact counts. **This is not automatically collected tracking, verified purchases or revenue reporting.** The system does not create tracking pixels or issue public conversion webhooks.

## Optional automation simulation worker

After manually opting into the non-production automation simulation profile with `docker compose --profile automation-simulation up -d --build`, a worker can advance up to 100 consent-checked automation steps per 30-second tick. The worker is disabled unless `AUTOMATION_SIMULATION_WORKER=1`. It writes simulated actions to SQLite, **never sends email**, and is not present in `compose.private.yaml`. Run a single worker per SQLite database. The operator can still process steps manually through the Automations page.

## Operator API integrations

Authenticated `/integrations` now issues revocable, SHA-256-hashed API tokens with explicit scopes for read-only contacts, read-only campaigns, idempotent suppression, or controlled tag updates. `GET /api/v1/contacts`, `GET /api/v1/campaigns` and `POST /api/v1/suppressions` require Bearer tokens and have a database-backed 60-requests/minute/key limit. There is **no API capability to opt anyone in, override suppressions, create campaigns or send email**. Use only behind HTTPS and with appropriately scoped keys. Contact tag integrations additionally support `POST /api/v1/contacts/<id>/tags` and `DELETE /api/v1/contacts/<id>/tags/<tag>` with the `contacts:tag` scope. This is not a full CRM/ecommerce integration or OAuth provider.

## Audit logging and expanded workspace exports

MailNado records metadata-only administrative/API mutation events (route templates rather than values, action status, actor category and UTC time) in a bounded local audit table. The authenticated `/audit` screen displays the latest 200 events. This is not immutable forensic logging and it does not record user email addresses, request bodies, API keys or passwords.

The JSON workspace export includes current custom fields, tags, visual-email blocks, automation journeys, campaign queues, confirmed signup page settings and imported engagement/conversion records. It still excludes API secret hashes, confirmation tokens, unconfirmed signup requests and unsubscribe tokens. It remains a sensitive data export, not a restorable backup. The separate SQLite backup utility handles restoration.

## Optional AI writing suggestions

`/ai-writer` offers operator-initiated subject, newsletter, welcome and promotion copy suggestions via the OpenAI Responses API. It is **disabled by default** and requires `AI_WRITING_ENABLED=1`, `OPENAI_API_KEY`, and an explicitly selected `AI_WRITING_MODEL` name. The endpoint is fixed, requests are bounded to 20 per hour per isolated workspace, `store=False` is requested, and no subscribers or contact records are transmitted. Generated drafts are returned for review **without automatically saving, approving or sending**. External API usage may incur charges and must be separately tested. See the [OpenAI Responses API documentation](https://platform.openai.com/docs/api-reference/responses).

## Social content planner

An authenticated `/social` screen stores platform-specific social drafts for Facebook, Instagram, LinkedIn, Pinterest and X, scheduled UTC times, draft/ready/archive states and CSV export. The planner **does not publish content** or connect to social accounts. Real posting requires separately approved OAuth connections and provider-specific APIs. This is a manual scheduling and editorial tool, not full social publishing parity.

## Optional administrator MFA (TOTP)

Configure a securely generated base32 `ADMIN_TOTP_SECRET` as an environment secret to require a six-digit authenticator code **in addition** to the administrator password. Uses standard 30-second SHA-1 TOTP with one step of clock skew. Login throttling covers failed password and factor attempts. The secret is not surfaced by the web interface or exported. Provision and verify recovery procedures before enabling; if the secret is lost, an authorized server operator must rotate it. This is a single-workspace administrator factor, **not** multi-user MFA or a complete IAM system.

## Platform capabilities

| Area | Current functionality |
| --- | --- |
| Subscribers | Contact CRUD, CSV import, consent evidence, tags, custom fields and persistent suppression |
| Audiences and segments | Group membership, saved domain/name/exact-tag filters, recipient previews |
| Campaign composition | Drafts, templates, personalization, advisory preflight, A/B subject split, block-based HTML preview/export |
| Signup and landing pages | Draft/published landing templates and guarded double opt-in, disabled by default |
| Automation | Consent-aware wait/simulate journeys; manual and confirmed-signup triggers; optional simulation worker |
| Delivery | Persistent dry runs; separately gated SES test, single-recipient pilot, and approved live campaign queue |
| Reporting | Provider acceptance, delivery, bounce, complaint, uncertain outcomes and operator-imported engagement/conversion records |
| Integrations | Scoped revocable API with contact/campaign read, suppression and tag operations; optional AI writer; manual social calendar |
| Operations | JSON data export, restorable SQLite backup utility, metadata audit log, optional administrator TOTP |
| Billing and workspaces | Separate operator-provisioned installations and optional Stripe screens; **not** self-service SaaS |

## Deployment status

**MailNado is not installed on yeet.** That private installation, its Docker containers and local data volume were removed. The repository is still available for a future deployment. Nothing in this README change reinstalls it or enables live services.

## Production-oriented deployment template (not live)
The repository includes `compose.production.yaml`, `Caddyfile.production`, and `.env.production.example` for a hardened single-workspace HTTPS deployment. GitHub Actions boots the actual production-mode application, checks its trusted-host and authenticated-owner behavior, validates the Compose/Caddy configuration, and tests that optional services default to disabled. **This is not an operational public production site, automated tenant onboarding, verified public TLS, or commercial release acceptance.** Public signup remains off. Live SES queue delivery, SES/SQS event processing, encrypted S3 backup verification and Stripe subscription reconciliation each have opt-in worker profiles, with independent explicit flags for web campaign approval and live queue processing. The off-host backup path has mocked-provider tests but has not been verified against real S3/KMS infrastructure. Do not activate customer access, real sending or Stripe products until [RELEASE.md](RELEASE.md) is satisfied.

## Isolated private deployment

A separate loopback-only evaluation deployment is described in [DEPLOY_PRIVATE.md](DEPLOY_PRIVATE.md). It does not expose public ports, enable email sending or allow live Stripe checkout.

## Configuration

Environment variables control deployment mode, secrets, database location, and opt-in integrations. Copy [`.env.example`](.env.example) to `.env` for local Compose evaluation or [`.env.production.example`](.env.production.example) to `.env.production` for hardened production-template validation; never commit real `.env` files.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Required | Flask session signing key (>=32 random chars in production) |
| `ADMIN_PASSWORD_HASH` | Required | Werkzeug `scrypt:` or `pbkdf2:` administrator password hash |
| `DB_PATH` | `mailnado.db` (`/data/mailnado.db` in Docker) | SQLite database file path |
| `MAILNADO_DEPLOYMENT_MODE` | `private` | `private`, `development`, or `production` |
| `COOKIE_SECURE` | `0` | Set `1` behind HTTPS (`required` in production) |
| `MAILNADO_TRUSTED_HOSTS` | Unset | Comma-separated exact public DNS hostnames in production |
| `PUBLIC_BASE_URL` | Unset | Origin-only HTTPS URL for unsubscribe, confirmation, and recovery links |
| `ADMIN_TOTP_SECRET` | Unset | Optional base32 TOTP second factor for sign-in |
| `LIVE_QUEUE_ENABLED` / `LIVE_PILOT_ENABLED` / `SES_TEST_ENABLED` | `0` | Explicit opt-in toggles for SES delivery paths |
| `PUBLIC_FORMS_ENABLED` / `SIGNUP_REQUESTS_ENABLED` | `0` | Opt-in public landing pages and workspace intake |

## REST API reference

Tokens generated at `/integrations` are prefixed `mn_`, stored as SHA-256 hashes, rate-limited to 60 requests/minute/key, and restricted to the explicit scopes below:

| Endpoint | Method | Required scope | Purpose |
| --- | --- | --- | --- |
| `/api/v1/contacts` | `GET` | `contacts:read` | Paginated read-only contact list (`offset`, max 100 rows) |
| `/api/v1/campaigns` | `GET` | `campaigns:read` | Paginated read-only campaign list (`offset`, max 100 rows) |
| `/api/v1/suppressions` | `POST` | `contacts:suppress` | Idempotently suppress and unsubscribe an email (`{"email": ...}`) |
| `/api/v1/contacts/<id>/tags` | `POST` | `contacts:tag` | Add a tag (`{"tag": ...}`, max 30 tags/contact) |
| `/api/v1/contacts/<id>/tags/<tag>` | `DELETE` | `contacts:tag` | Remove an existing tag from a contact |

## Quick start

Requires Docker Compose and OpenSSL.

```bash
git clone https://github.com/cuzzaintit321/mailnado.git
cd mailnado
bash setup.sh
```

Choose an administrator password of at least 12 characters. Open http://localhost:8095 on the Docker host. For remote access, forward the loopback port over SSH:

```bash
ssh -L 8095:127.0.0.1:8095 your-server
```

## Campaign workflow

1. Import contacts using UTF-8 CSV (email,name) and record valid subscriber consent. Imports default to unknown consent.
2. Create audience groups or saved segments at /segments. Domain and name rules combine with AND; snapshots are static.
3. Create a campaign draft or reuse a template. Customize the branded layout at /campaigns/<id>/design.
4. Preview eligible recipients at /campaigns/<id>/preview and queue a dry run.
5. Review simulation results at /delivery and live outcomes at /analytics.

Suppressed addresses remain excluded even after contact deletion.

### Scheduling

```bash
docker compose --profile simulation up -d --build
```

The optional worker processes queued simulations every 30 seconds and simulates due drafts once for all eligible contacts. Planned dates are UTC. This worker never sends live email.

## Amazon SES integration

Live functionality is disabled by default. Configure credentials through the AWS SDK credential chain; never commit them.

| Mode | Required configuration |
| --- | --- |
| Test (/delivery/test) | SES_TEST_ENABLED=1, SES_FROM, SES_TEST_RECIPIENT, AWS_REGION |
| Live pilot (/live) | LIVE_PILOT_ENABLED=1, SES_FROM, AWS_REGION, PUBLIC_BASE_URL (HTTPS), SENDER_POSTAL_ADDRESS |

Verify sender and recipient identities as required by SES. The live pilot requires a reachable unsubscribe endpoint and explicit confirmation for each eligible recipient. It permits ten attempts per UTC day and blocks duplicate campaign-recipient attempts. Provider acceptance does not establish inbox delivery; reconcile uncertain outcomes before retrying.

### One-click unsubscribe

The separately gated SES pilot and campaign worker include RFC 8058 `List-Unsubscribe` and `List-Unsubscribe-Post` headers. A token-authenticated HTTPS POST to `/unsubscribe-one-click/<token>` records suppression without requiring a logged-in administrator session; the normal browser unsubscribe page remains available separately. The one-click endpoint rejects other request bodies and does not opt recipients in or reveal their addresses. Providers must be tested in staging to verify header compatibility and public reachability.

### Deliverability and analytics

Import trusted SES event JSON arrays at /provider-events. Events are matched against recorded provider message IDs and recipients. Permanent bounces and complaints create persistent suppressions. An optional SQS worker supports automatic ingestion from an IAM-restricted queue. AWS configuration and live integration testing are required.

Visit /analytics for subscriber eligibility, suppression totals and campaign delivery outcomes. Download aggregate CSV reports at /analytics.csv. Simulations are excluded from live metrics.

## Workspace management

Install Python requirements and provision a separate instance:

```bash
python provision_workspace.py acme 8096
```

Follow the printed Compose command. Each unique project has its own database volume, credentials and loopback port. Live sending is disabled in these instances.

Optional application intake at /signup is enabled with SIGNUP_REQUESTS_ENABLED=1. Administrators review applications at /workspace-requests. This does not automatically create accounts or provision containers. Keep disabled until TLS and external rate limiting are configured.

## Data ownership and backups

Download a consistent JSON export at /export, including contacts, consent, suppressions, campaigns, templates, audiences, segments, designs and delivery records. Credentials and unsubscribe tokens are excluded. JSON reimport is not supported.

For a restorable database backup, run on a host with database access:

```bash
python backup.py SOURCE_DB NEW_BACKUP_DB
```

The utility uses SQLite's online backup API, refuses to overwrite an existing file and checks integrity. Stop the application and worker before restoring, preserve the existing database, and test restoration in a separate workspace. Protect backups and exports with encryption and restricted access.

## Technology and testing

Python · Flask · SQLite · Gunicorn · Docker Compose · Amazon SES (boto3) · Stripe

```bash
pip install -r requirements.txt
pip install -e ".[dev]"
python -W error::ResourceWarning -m unittest discover -s tests -v
ruff check .
bandit -c pyproject.toml -r . -ll
pip-audit --strict --progress-spinner off
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [CHANGELOG.md](CHANGELOG.md) for architecture diagrams, security policy, development workflow, and release notes. GitHub Actions runs automated checks. See the Actions tab for current results.

## Staging-only subscription entitlement gate

`MAILNADO_REQUIRE_SUBSCRIPTION=1` activates a fail-closed local check before approving/claiming live queue recipients or sending through the single-recipient pilot. A workspace must have a **signed-webhook-recorded active subscription**, a matching `MAILNADO_PRICE_STARTER/PRO/BUSINESS` price ID, and a positive configured `MAILNADO_MONTHLY_STARTER/PRO/BUSINESS_LIMIT`. The gate counts already reserved live attempts in the current UTC month; it never retries ambiguous sends. Private/operator-only setups leave this off, and real sending remains disabled there. Production startup refuses configurations that omit the entitlement gate. **This is not complete SaaS tenant billing**: stale/out-of-order webhooks, subscription reconciliation, per-customer identity, concurrent distributed senders and plans still require integration and security review.

## Stripe billing (optional)

MailNado can use the same Reboot Syndicate Stripe account as BeepNado with entirely separate MailNado products and recurring price IDs. This does NOT create customer accounts, enable bulk sending, or change BeepNado billing.

Configure secret STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, STRIPE_SUCCESS_URL (HTTPS), STRIPE_CANCEL_URL (HTTPS), and MAILNADO_PRICE_STARTER, MAILNADO_PRICE_PRO, MAILNADO_PRICE_BUSINESS for each isolated deployment. Never reuse BeepNado price IDs. Create a dedicated MailNado webhook at POST /stripe/webhook subscribing to checkout.session.completed, customer.subscription.created/updated/deleted, invoice.paid, and invoice.payment_failed. Use TLS and verify events in a staging environment first. Webhook events are signature checked and deduplicated. Stripe Checkout and Customer Portal links are available at /billing to logged-in administrators. Billing is not an entitlement gate. Public self-service registration remains incomplete.

### MailNado price IDs

The three **inactive** live-mode Stripe products and their nonsecret recurring price identifiers are recorded in [MailNado billing price configuration](billing-prices.env.example). The price IDs can be added to each private deployment environment; secret keys, webhook signing secrets and HTTPS return URLs must be supplied separately. Do **not** activate products, charge subscribers or enable a public billing flow until tenant isolation, entitlement limits and staging tests are completed.

## Operator-approved campaign delivery

An optional, disabled-by-default SES queue is available at /campaign-queue. Operators can snapshot opted-in recipients, approve sends, schedule by UTC time and cancel unsent jobs. A dedicated worker reserves attempts before SES calls, reconciles matching SES delivery, permanent bounce and complaint events with queue status, never auto-retries unknown outcomes and enforces a configurable daily application cap of 1–1000 attempts. This has only been tested against a mocked SES client, not live AWS. Live usage requires LIVE_QUEUE_ENABLED=1, SES_FROM, AWS_REGION, SENDER_POSTAL_ADDRESS, PUBLIC_BASE_URL with functional public HTTPS unsubscribe, and independent verification of AWS quotas. The previous private installation on yeet was removed; the repository remains on GitHub. Do not expose it to customers yet.

## Production roadmap

Existing implementation does **not** yet establish iContact feature parity or commercial readiness. Before removing the development-preview warning, complete and verify:

- Secure tenant-isolated self-service signup, verified accounts, team roles, MFA and account recovery, with subscription entitlements enforced.
- Real SES/SQS staging tests, verified sending domain, restricted AWS permissions, public unsubscribe, consent auditing, suppression reconciliation, rate limits and provider quotas.
- Live triggered automation with a durable worker, branching and approval safeguards; full visual editor with media management and approved HTML delivery.
- Independently authenticated open/click/conversion measurement, and real CRM/ecommerce plus authorized social platform integrations.
- Production hosting behind TLS, backups and restore drills, monitoring, abuse controls and independent security review.

See [iContact feature-parity checklist](ICONTACT_PARITY.md) and [release acceptance gates](RELEASE.md). GitHub Actions passing is necessary but not proof of production security or deliverability. Never commit API keys, environment files, passwords or subscriber data.

## License

Copyright © 2026 Jason Edwards. All rights reserved.

MailNado is proprietary software. See [LICENSE](LICENSE). Third-party dependencies retain their respective licenses.

---

Developed by [Jason Edwards](https://jasonpauledwards.com/).

### Automatic provider event worker

An optional SQS consumer (`docker compose --profile events up -d --build`) processes SES delivery, permanent bounce and complaint events using the existing reconciliation rules. Configure AWS_REGION and SES_EVENT_QUEUE_URL and run with the same database as the application. Use a dedicated queue with a policy restricting publishers to your trusted SES/SNS infrastructure, least-privilege consumer credentials, encryption and a dead-letter queue. Configure SES event publishing separately. Events are acknowledged only after matching and committing; unmatched or unsupported events are retained for redrive. AWS integration has not been live-tested.

### Sign-in protection

A persistent workspace-wide limit blocks password attempts after ten failures within a 15-minute window. This is a private-workspace safeguard, not a replacement for external rate limiting or MFA; a malicious client could temporarily lock out the administrator if the interface is exposed.

## Production-mode fail-closed configuration

`MAILNADO_DEPLOYMENT_MODE=production` now makes application startup reject unsafe cookie settings, short secrets, missing hashed administrator password, missing exact allowed hosts (`MAILNADO_TRUSTED_HOSTS`) and absent/mismatched HTTPS `PUBLIC_BASE_URL`. Production responses also include HSTS and Flask checks exact hostnames. Set trusted hosts to a comma-separated list of your deployment's real DNS names; **no wildcards**. This is a **basic config safety guard**, not reverse-proxy hardening, real TLS termination, tenant authorization or security certification. The private Compose file remains in `private` mode.

## Operator-managed workspace isolation

`python scripts/provision_workspace.py customer-one --port 18097` generates a **new private Docker Compose project**, unique SQLite-backed volume, unique administrator password hash, separate random session key, and loopback-only port for each customer installation. The script **does not start a container**, allocate billing or register a customer. Each workspace has its own database and Docker volume rather than sharing tenant rows in a common database. It refuses duplicate workspace names and duplicate generated ports, writes secrets with restricted permissions, and forces public forms/live sends/AI off. The generated workspace files remain local under ignored `private-workspaces/`; do not commit them.

This is **operator-managed instance separation**, not web self-service, shared-control-plane identity, customer recovery or independent cross-instance security verification.

## Repeatable backup and recovery drill

`python scripts/restore_drill.py /path/to/mailnado.db` makes a consistent SQLite backup into a temporary directory, restores a second copy and validates SQLite integrity and per-table row counts. It does **not** modify the source and deletes the temporary drill copies. The test uses no external storage. This is useful local evidence but **does not replace an off-host encrypted backup, disaster recovery plan or a real production restore rehearsal**.

## Crash-safe queue uncertainty reconciliation

At `/campaign-queue`, an authenticated operator can identify stale sending attempts (older than 15 minutes) and explicitly mark them `unknown`. This handles worker crashes between reserving a recipient and recording the provider outcome. **Unknown attempts are never automatically retried or assumed undelivered**; provider records must be consulted before any manual reconciliation. Queue reservations remain permanent to prevent duplicate sends.

## Operator-invited read-only team accounts

At `/team`, the private workspace administrator can provision up to 20 password-protected viewer accounts. Viewers sign in using an email and password, with the existing administrator TOTP factor also required if configured. They may view the dashboard and selected report screens but cannot change contacts, send campaigns, approve queues, manage billing, create API tokens or manage team accounts. Disabling a viewer revokes the account immediately, including existing signed-in sessions. An owner can also reset a viewer's password; a random temporary credential is shown once, and changing the stored credential version invalidates all prior viewer sessions. The original administrator login remains unchanged (email blank). This is **not** public self-service registration, multi-tenant identity or complete RBAC; do not share the administrator account with external customers.

## Stripe webhook ordering safeguards

Recorded subscription events now retain their Stripe creation timestamp. When multiple signed events arrive out of order, an older update cannot resurrect a subscription after a newer cancellation or payment failure. At equal timestamps a cancellation wins. This is a conservative safety control, **not** complete subscription reconciliation; production still requires authorized Stripe API reconciliation and integration testing.

## Workspace separation regression tests

The automated suite launches two independent Flask processes with different database paths and session secrets and verifies that a signed session cookie and saved contact from the first instance do not grant access or data in the second. This verifies a narrow local boundary, not deployed-network isolation, public customer identity, SSO or an independent penetration test.

## Local administrator account recovery

An authorized host operator can run `python scripts/rotate_admin.py .env` (or pass the existing workspace's `.env.private` path) to rotate the administrator password hash **and** the Flask session-signing key atomically. The CLI prompts for the new password without putting it on the command line, requires restricted file permissions, and leaves other environment settings unchanged. Restart **only that workspace's application** afterward; old sessions become invalid. This is an operator recovery procedure, **not** public email-based customer account recovery.

## Verified workspace request intake

Public `/signup` remains off unless `SIGNUP_REQUESTS_ENABLED=1`, `WORKSPACE_REQUEST_CONFIRMATION_ENABLED=1`, an HTTPS `PUBLIC_BASE_URL`, a verified `SES_FROM` and `AWS_REGION` are configured. Requesters must confirm a 24-hour, single-use, SHA-256-hashed token sent through SES. Operators can only mark **verified** pending requests reviewed or declined; unverified or expired requests cannot be approved through the UI. The endpoint uses CSRF and bounded database request throttling. Confirmation failure leaves the request unverified. **Requests never create logins or Docker containers.** Full self-service onboarding, verified provider integration and abuse controls are still missing.

## Operator-verified workspace handoff

A host administrator can now provision a **separate private instance** only from a previously email-verified and manually reviewed application in the intake database. Run `python scripts/provision_reviewed.py --intake-db /secure/intake.db --request-id 123 --slug customer-example --port 18120` on a trusted administration host. The script prompts for a new password, claims the request in SQLite to prevent duplicate processing, invokes the isolated Compose configuration generator, and records `provisioned` only after files are created. It refuses unverified, pending, declined or previously provisioned requests. If the file generation fails safely, the application returns to reviewed status; an unexpected interruption leaves `provisioning` for manual investigation rather than automatic re-provisioning. **It does not start containers, enable sending, transmit credentials, or register users over the public web.** It is an operator-managed handoff, not self-service SaaS.

## Manual Stripe subscription reconciliation

The authenticated workspace owner can request a fresh provider read through `POST /billing/reconcile` (or the **Verify current subscription with Stripe** control). This checks the Stripe subscription's ID, customer ID and MailNado workspace metadata against the existing local binding, then updates the stored status and plan price. Unknown provider states, mismatched identities, missing Stripe credentials and unavailable API responses do not grant an entitlement. Checkout-completion events also refuse to replace an existing subscription with an unrelated subscription ID, or to apply an event older than the recorded subscription state. Reconciliation never sends email or changes customer subscription settings. It must be validated using real Stripe test-mode data; this does not establish a complete multi-tenant billing system or compensate for all missed checkout events.

## Invite-only customer owner activation (private workspace)

An operator may run `python scripts/invite_owner.py --db /secure/isolated/mailnado.db --email owner@example.com` on a **stopped/private workspace database**. This generates a single-use, SHA-256-hashed invitation expiring after 24 hours. The token is shown only once; the operator must transfer it securely. With an approved HTTPS instance and `OWNER_ACTIVATION_ENABLED=1`, the customer chooses their own password at `/activate-owner/<token>`, then signs in with their owner email. Once activated, the legacy environment bootstrap password **cannot sign in**, and old bootstrap sessions are denied. The owner can change their password at `/owner-security`, revoking all owner sessions. This is **not** open signup, automated invitation delivery, customer-email recovery, independent tenant verification or production-ready identity. The instance remains off unless explicitly deployed.

## Docker image smoke testing in CI

GitHub Actions now builds the actual Dockerfile and starts a **loopback-only, temporary, sending-disabled** instance on the GitHub runner. It checks `/healthz` and removes the test container. This verifies packaging and a basic boot path in addition to Python unit tests; it does **not** deploy MailNado on `yeet`, prove production HTTPS, authenticate customers, or exercise real AWS/Stripe integrations.

## Owner password recovery (opt-in, 30-minute signed workflow)

An activated private workspace owner can request email recovery at `/forgot-owner-password` only when `OWNER_RECOVERY_ENABLED=1`, a valid HTTPS `PUBLIC_BASE_URL`, `SES_FROM` and `AWS_REGION` are configured. Recovery requests are rate-limited, do not reveal whether an owner address exists, and send an SES link with a hashed, expiring, single-use token. Resetting the password rotates the owner's credential version and invalidates signed-in owner sessions. The 30-minute token cannot be reused. **Real SES, domain ownership and anti-abuse behavior still require live staging verification.** This is not open signup, a recovery mechanism for viewer accounts, or an independently security-audited SaaS identity service.

## Login abuse isolation

Sign-in now uses independent, SHA-256-keyed failure budgets for each email identity (and a separate legacy-bootstrap identity) rather than locking every workspace user after ten failures against one email. A larger 15-minute shared ceiling of 200 failures limits multi-identity stuffing; successful sign-in clears only the matching identity's counter. Stored throttle keys do not include plain email addresses. This reduces trivial cross-account denial of service, but is not a substitute for network-layer IP throttling, CAPTCHA, bot detection, independent security review or real staging load tests.

## Read-only live staging probe

For an **authorized staging deployment** with real HTTPS and restricted SES credentials, `python scripts/staging_probe.py --json` checks the external HTTPS `/healthz` endpoint, SES verified sender domain and DKIM, SES sending/production permissions, and **Stripe test-mode** account API accessibility. It does not send an email, alter accounts, create a charge or modify configuration. Its output deliberately keeps `commercial_release_ready: false` even if every read-only probe passes; real opt-in sends, bounce/complaint ingestion, one-click unsubscribe, billing webhooks, offsite restore, independent security review and tenant isolation still need evidence. Do not paste secret keys or API tokens into logs.

## Release preflight

Run `python release_gate.py` (or `python release_gate.py --json`) to see blocking deployment configuration checks and external acceptance requirements. This offline tool is **intentionally incapable of certifying a production launch**: SES/SQS, public unsubscribe, tenant isolation, billing entitlement and security acceptance require separate end-to-end evidence. The isolated private Compose file explicitly forces live bulk sending, public forms, AI API requests and simulation workers off even if a stale environment file contains enabled flags.

## Release acceptance

See [commercial release acceptance checklist](RELEASE.md) for the outstanding implementation and verification gates. All live provider connections and customer-facing account features require additional security and integration testing.
