![MailNado](assets/cover.png)

# MailNado

Self-hosted email marketing platform for managing subscribers, designing newsletters, organizing audiences and evaluating campaign delivery with Amazon SES.

**Development preview:** suitable for private evaluation and operator-managed workspaces. Public self-service signup and automated bulk sending are not yet supported.

## Features

- Subscriber management, CSV import, recorded consent and persistent suppression
- Audience groups and eligible-recipient previews
- Campaign drafts, reusable templates and branded HTML previews
- Token-based unsubscribe confirmation
- Persistent simulation queue and optional automatic simulation worker
- Optional Amazon SES test and manually confirmed single-recipient campaign pilot
- Delivery attempt reporting and provider message IDs
- Isolated Docker workspace provisioning
- SQLite backup utility and automated tests

## Quick start

Clone the repository to a Docker host, run `bash setup.sh`, and choose an administrator password of at least 12 characters. The service binds to loopback port 8095. For remote access use an SSH tunnel, for example `ssh -L 8095:127.0.0.1:8095 yeet`, then open http://localhost:8095.

## Scheduling

Run `docker compose --profile simulation up -d --build` to enable the dry-run worker. Planned dates are UTC. Due drafts are simulated once for all eligible contacts; queued simulations are processed every 30 seconds. No live emails are sent by this worker.

## Amazon SES

The test endpoint /delivery/test requires SES_TEST_ENABLED=1, SES_FROM, SES_TEST_RECIPIENT and AWS_REGION. The live pilot /live requires LIVE_PILOT_ENABLED=1, SES_FROM, AWS_REGION, PUBLIC_BASE_URL (HTTPS), SENDER_POSTAL_ADDRESS and a reachable unsubscribe endpoint. Supply AWS credentials through the SDK credential chain and verify identities as required by SES. Never commit credentials.

The pilot requires explicit confirmation per recipient, limits attempts to ten per UTC day and blocks duplicate campaign-recipient attempts. Provider acceptance does not establish inbox delivery. Uncertain outcomes require reconciliation before retrying.

## Separate workspaces

Install requirements and run `python provision_workspace.py acme 8096`. Follow the printed Compose command. Each unique project has its own volume, administrator credentials and loopback port. Live sending is disabled in these instances.

## Backups and tests

Run `python backup.py SOURCE_DB NEW_BACKUP_DB` on a host with access to the database. The utility uses SQLite's online backup API, creates a private file without overwriting existing files and checks integrity. Keep backups private and test restoration before relying on them.

Install requirements and run `python -m unittest discover -s tests -v`.

## Production roadmap

- Automated bulk delivery and live scheduling
- Bounce and complaint processing, sender verification and deliverability monitoring
- Self-service accounts, recovery, billing and engagement analytics
- Deployment hardening, rate limiting, MFA, audit logging, restore drills and independent security review

Do not expose the administrator interface publicly before completing deployment hardening. Never commit environment files or subscriber data.

## Workspace access requests

Optional public intake at /signup (SIGNUP_REQUESTS_ENABLED=1) collects workspace applications for operator review at /workspace-requests. It does not create accounts, verify addresses or provision containers. Keep disabled until TLS and external rate limiting are configured.

## Provider event reporting

Administrators can import trusted SES event JSON arrays at /provider-events. Events are matched against recorded provider message IDs and recipient addresses. Permanent bounces and complaints create persistent suppressions; delivery events are counted separately. This is manual reconciliation, not an authenticated automatic SNS webhook.

## License

Copyright © 2026 Jason Edwards. All rights reserved. MailNado is proprietary software; see [LICENSE](LICENSE). Third-party dependencies retain their respective licenses.

### Restore precautions

Stop the application and simulation worker before restoring a database. Preserve the current database separately, verify the backup integrity, and restore into a test workspace before replacing production data. Keep database backups encrypted and access restricted.

## Campaign analytics

Visit /analytics for subscriber eligibility, suppression totals and per-campaign live delivery outcomes. Export aggregate reports from /analytics.csv. Imported provider events are distinguished from SES acceptance; simulation jobs are excluded. Open and click tracking are not yet implemented.

## Data portability

Authenticated administrators can download a consistent JSON workspace export at /export. It includes subscriber consent, suppressions, campaigns, templates, audience memberships, designs and delivery records. Credentials and unsubscribe tokens are excluded. Protect exported personal data. Use the database backup utility for restoration; JSON reimport is not implemented.

## Dynamic audience rules

At /segments save exact email-domain and name-contains rules, combined with AND when both are present. Counts reflect current opted-in, non-suppressed contacts. Create an explicit audience snapshot for campaign previews and simulations. Snapshots are static; refresh by creating a new snapshot. Rules are included in workspace exports.
