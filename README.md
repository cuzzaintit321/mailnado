<img src="static/mailnado-icon.webp" alt="MailNado envelope vortex logo" width="100">

![MailNado](assets/cover.png)

# MailNado

**Own your audience. Control your infrastructure. Build better campaigns.**

MailNado is a self-hosted email marketing platform built with Python, Flask, SQLite and Docker. Manage subscribers, design branded newsletters, segment audiences, evaluate campaigns and reconcile Amazon SES delivery outcomes from your own infrastructure.

> Current release: development preview for private evaluation and operator-managed installations. A persistent, operator-approved SES campaign queue and UTC scheduling worker are available behind explicit configuration; public self-service accounts and real-world production verification are not yet available.

## Branding

The MailNado envelope-vortex logo appears on login, dashboard and other HTML administration pages, as well as the browser favicon. The existing cover image remains unchanged. The branding helper does not alter sent emails, campaign exports or JSON responses.

## Workspace settings and navigation

The new authenticated [Settings](#workspace-settings-and-navigation) screen stores workspace name, draft sender display name, reply-to reference, subject prefix, and default signature in the isolated workspace database. Subject prefix and signature apply to newly created campaign drafts only. Settings do not activate SES sending, configure Stripe, change consent status, or alter existing drafts. The dashboard now has navigation to Settings, Billing, Audiences, Analytics and Delivery.

## Dashboard experience

The responsive dark dashboard now includes a workspace overview, four real SQLite-backed summary metrics, a focused campaign composer, audience import tools, and separate navigation for analytics, billing, segmentation, settings, SES and exports. Existing form actions, recorded-consent safeguards and private-mode delivery restrictions are preserved. No sample metrics or fabricated analytics are shown.

## iContact feature-parity tracking

See [the honest feature comparison](ICONTACT_PARITY.md) for implemented, partial and missing capabilities. MailNado is **not** yet feature-equivalent to iContact, and the public commercial release remains gated.

## A/B subject-line experiments

An authenticated `/experiments` screen supports saving a subject B for a campaign before queue preparation. An immutable, deterministic A/B assignment is recorded for each consented queued recipient, and the queue sends the assigned subject on an explicitly approved SES send. Reporting shows assigned, accepted, delivered and adverse-event counts, **not statistically proven winners**; open/click measurement is not implemented. This has only been verified in automated tests, not real SES experiments.

## Contact personalization

Campaign drafts support `{{name}}`, `{{email}}`, and `{{field.company}}`-style merge fields with optional fallbacks such as `{{name|Friend}}`. Each campaign has an authenticated [personalization preview](/campaigns/1/personalize) against an eligible saved contact. The guarded SES queue renders assigned subject and body per contact before sending; missing fields default to blank and control characters are stripped from subjects. No HTML injection or programmatic expressions are supported. Live integration remains unverified.

## Hosted signup landing pages (disabled by default)

Authenticated operators can create and manage simple branded landing pages at `/landing-pages`. Drafts are unpublished. Publishing requires `PUBLIC_FORMS_ENABLED=1`, `FORM_CONFIRMATION_ENABLED=1`, an HTTPS `PUBLIC_BASE_URL`, a verified SES sender (`SES_FROM`) and `AWS_REGION`. Public `/landing/<slug>` signup forms use CSRF, a honeypot, database rate limits, hashed 24-hour confirmation tokens and explicit email-owner confirmation before a contact becomes opted in. Confirmation emails are sent via SES only with explicit configuration, and no marketing email is automatically sent. Suppressed or previously unsubscribed addresses cannot be reactivated by a public form. Keep forms disabled until deployment, abuse protections, privacy and deliverability are tested. This is a basic landing page template, not a drag-and-drop builder.

## Campaign preflight checks

Each saved campaign has an authenticated `/campaigns/<id>/preflight` page with advisory content checks for long/short subjects, repeated punctuation, link counts, HTTP links, message length, promotional language and unpreviewed merge tokens, plus an external sender/consent checklist. These heuristics are **not** a spam score, security scan, deliverability test or certification of compliance.

## Automation journey simulator

Authenticated admins can create sequential journeys at `/automations` with **wait** and **simulate campaign** steps, manually enroll contacts with recorded consent or auto-enroll into explicitly configured journeys after confirmed double opt-in, activate/pause dry runs and advance due steps. Enrollment and simulated actions are persisted; suppressions and consent are checked before every step. Journey editing is blocked after enrollment. **No automation sends email or enrolls contacts automatically.** Live triggered workflows, conditional branching, a scheduled worker and full automation-builder UX are still missing.

## Block-based email composer

Use `/campaigns/<id>/blocks` for a responsive saved HTML email preview with heading, paragraph, HTTPS button, and divider blocks. Operators can reorder and remove blocks, choose an accent theme and export sanitized HTML. Links are HTTPS-only; user content is escaped and previewed in a sandboxed iframe. **The block composer is preview/export only; it does not silently change any SES campaign payload or approval state.** Full drag-and-drop editing, media assets, versioning and live HTML sending are still pending.

## Engagement analytics from trusted operator imports

`/engagement` allows an authenticated administrator to import a bounded CSV of open/click evidence matching **existing SES provider IDs and recipients**, deduplicate events and review total and unique counts by campaign. It does **not** automatically track opens/clicks; sources are operator-supplied and must be trusted independently. Privacy proxies and link scanners may generate events. No URL rewriting, pixels or third-party tracking are enabled. Actual conversion tracking remains unimplemented.

## Conversion attribution from operator evidence

An authenticated `/conversions` page accepts bounded CSV imports (`event_id,provider_id,email,converted_at,event_name`) for conversions independently recorded by an operator. Each item must match an accepted SES provider message and recipient, is deduplicated by event ID, and contributes to campaign-level event and unique-contact counts. **This is not automatically collected tracking, verified purchases or revenue reporting.** The system does not create tracking pixels or issue public conversion webhooks.

## Optional automation simulation worker

After manually opting into the non-production automation simulation profile with `docker compose --profile automation-simulation up -d --build`, a worker can advance up to 100 consent-checked automation steps per 30-second tick. The worker is disabled unless `AUTOMATION_SIMULATION_WORKER=1`. It writes simulated actions to SQLite, **never sends email**, and is not present in `compose.private.yaml`. Run a single worker per SQLite database. The operator can still process steps manually through the Automations page.

## Operator API integrations

Authenticated `/integrations` now issues revocable, SHA-256-hashed API tokens with explicit scopes for read-only contacts, read-only campaigns idempotent suppression or controlled tag updates. `GET /api/v1/contacts`, `GET /api/v1/campaigns` and `POST /api/v1/suppressions` require Bearer tokens and have a database-backed 60-requests/minute/key limit. There is **no API capability to opt anyone in, override suppressions, create campaigns or send email**. Use only behind HTTPS and with appropriately scoped keys. This is not a full CRM/ecommerce integration or OAuth provider.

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

| Area | Available functionality |
| --- | --- |
| Subscribers | Contact management, CSV import, tags, custom fields, recorded consent, persistent suppression |
| Audiences | Groups, membership management, eligible-recipient previews |
| Segmentation | Saved domain, name, and exact-tag rules; dynamic counts and static audience snapshots |
| Campaigns | Draft creation, editing, deletion, planned UTC dates |
| Templates | Reusable plain-text templates and branded HTML previews |
| Email design | Brand name, accent color, responsive newsletter layout, sandboxed preview and HTML source |
| Delivery | Persistent dry-run queue, optional scheduler, Amazon SES test and bounded live pilot |
| Deliverability | Token-based unsubscribe, manual SES event reconciliation, permanent bounce and complaint suppression |
| Analytics | Campaign attempts, acceptance, delivery, bounces, complaints, uncertain outcomes and CSV reporting |
| Workspaces | Separate Docker instances, credentials, databases and volumes |
| Onboarding | Optional workspace application intake and operator review |
| Data ownership | JSON workspace export and verified SQLite backup utility |
| Security | Hashed administrator password, CSRF protection, eight-hour sessions, loopback binding and opt-in live delivery |

## Isolated private deployment

A separate loopback-only evaluation deployment is described in [DEPLOY_PRIVATE.md](DEPLOY_PRIVATE.md). It does not expose public ports, enable email sending or allow live Stripe checkout.

## Quick start

Requires Docker Compose and OpenSSL.

```bash
git clone https://github.com/cuzzaintit321/mailnado.git
cd mailnado
bash setup.sh
```

Choose an administrator password of at least 12 characters. Open http://localhost:8095 on the Docker host. For remote access, forward the loopback port over SSH:

```bash
ssh -L 8095:127.0.0.1:8095 yeet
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
python -m unittest discover -s tests -v
```

GitHub Actions runs automated checks. See the Actions tab for current results.

## Stripe billing (optional)

MailNado can use the same Reboot Syndicate Stripe account as BeepNado with entirely separate MailNado products and recurring price IDs. This does NOT create customer accounts, enable bulk sending, or change BeepNado billing.

Configure secret STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, STRIPE_SUCCESS_URL (HTTPS), STRIPE_CANCEL_URL (HTTPS), and MAILNADO_PRICE_STARTER, MAILNADO_PRICE_PRO, MAILNADO_PRICE_BUSINESS for each isolated deployment. Never reuse BeepNado price IDs. Create a dedicated MailNado webhook at POST /stripe/webhook subscribing to checkout.session.completed, customer.subscription.created/updated/deleted, invoice.paid, and invoice.payment_failed. Use TLS and verify events in a staging environment first. Webhook events are signature checked and deduplicated. Stripe Checkout and Customer Portal links are available at /billing to logged-in administrators. Billing is not an entitlement gate. Public self-service registration remains incomplete.

### MailNado price IDs

The three **inactive** live-mode Stripe products and their nonsecret recurring price identifiers are recorded in [MailNado billing price configuration](billing-prices.env.example). The price IDs can be added to each private deployment environment; secret keys, webhook signing secrets and HTTPS return URLs must be supplied separately. Do **not** activate products, charge subscribers or enable a public billing flow until tenant isolation, entitlement limits and staging tests are completed.

## Operator-approved campaign delivery

An optional, disabled-by-default SES queue is available at /campaign-queue. Operators can snapshot opted-in recipients, approve sends, schedule by UTC time and cancel unsent jobs. A dedicated worker reserves attempts before SES calls, reconciles matching SES delivery, permanent bounce and complaint events with queue status, never auto-retries unknown outcomes and enforces a configurable daily application cap of 1–1000 attempts. This has only been tested against a mocked SES client, not live AWS. Live usage requires LIVE_QUEUE_ENABLED=1, SES_FROM, AWS_REGION, SENDER_POSTAL_ADDRESS, PUBLIC_BASE_URL with functional public HTTPS unsubscribe, and independent verification of AWS quotas. The private yeet deployment remains disabled. Do not expose it to customers yet.

## Production roadmap

- Automated bulk delivery and live scheduling
- Authenticated provider event ingestion, sender verification and deliverability monitoring
- Self-service registration, account recovery and subscription billing
- Engagement analytics, A/B testing and visual automation
- Production hardening, rate limiting, MFA, audit logging and independent security review

Do not expose the administrator interface publicly before deployment hardening. Never commit environment files, credentials or subscriber data.

## License

Copyright © 2026 Jason Edwards. All rights reserved.

MailNado is proprietary software. See [LICENSE](LICENSE). Third-party dependencies retain their respective licenses.

---

Developed by [Jason Edwards](https://jasonpauledwards.com/).

### Automatic provider event worker

An optional SQS consumer (`docker compose --profile events up -d --build`) processes SES delivery, permanent bounce and complaint events using the existing reconciliation rules. Configure AWS_REGION and SES_EVENT_QUEUE_URL and run with the same database as the application. Use a dedicated queue with a policy restricting publishers to your trusted SES/SNS infrastructure, least-privilege consumer credentials, encryption and a dead-letter queue. Configure SES event publishing separately. Events are acknowledged only after matching and committing; unmatched or unsupported events are retained for redrive. AWS integration has not been live-tested.

### Sign-in protection

A persistent workspace-wide limit blocks password attempts after ten failures within a 15-minute window. This is a private-workspace safeguard, not a replacement for external rate limiting or MFA; a malicious client could temporarily lock out the administrator if the interface is exposed.

## Release acceptance

See [commercial release acceptance checklist](RELEASE.md) for the outstanding implementation and verification gates.
