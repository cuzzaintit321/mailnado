# Commercial release acceptance checklist

The README development-preview notice stays until the following are implemented and verified.

- [ ] Tenant-isolated self-service registration, email verification, account recovery (local administrator recovery CLI and read-only viewer reset implemented; owner email-based recovery implemented behind explicit SES/HTTPS configuration (real provider testing outstanding); verified application intake and one-time owner invitation with self-chosen credentials are implemented for private operator-managed workspaces), signed webhook timestamp ordering, operator-initiated current subscription API reconciliation implemented (real Stripe testing outstanding), subscription entitlement enforcement and abuse controls. A script can provision separate operator-managed private Compose installations with distinct secrets, ports and volumes, and invited read-only viewer accounts with owner-controlled session-revoking password resets, and an explicit CLI handoff from verified/reviewed applications into separate private instance configs, but it does not create public customer accounts, deploy them automatically, or prove cross-tenant isolation. A local single-workspace subscription gate is implemented but not a complete SaaS authorization system.
- [ ] Durable live campaign queue with explicit approval, scheduling, cancellation, consent rechecks, provider quotas, duplicate prevention and uncertain-outcome reconciliation; stale worker claims can be marked unknown without resending; real SES sending and RFC 8058 one-click unsubscribe must pass a live staging test.
- [ ] Authenticated provider event ingestion configured and tested against real SES/SQS infrastructure.
- [ ] Tenant isolation, authentication, authorization and rate-limit integration tests. Email-identity-specific sign-in throttling and a shared abuse ceiling now have regression coverage; real network/IP-level abuse defenses and external validation remain outstanding.
- [ ] Deployment with TLS, exact trusted hosts and secure cookies, verified sending domain, restricted AWS permissions, encrypted off-host backups and tested production restoration. A local read-only backup/restore drill is available via `python scripts/restore_drill.py <db_path>`. A production-mode startup configuration validator exists but external staging verification is outstanding.
- [ ] End-to-end staging test with consenting test recipients and independent security review.

Use `python release_gate.py --json` for a machine-readable local configuration assessment. The tool deliberately never returns `commercial_release_ready: true`; manual evidence is required to clear the gates below.

Production-mode application authorization now rejects environment bootstrap-password logins and previously issued bootstrap sessions, requiring an activated owner or authorized team account for authenticated use. This is a local authentication safeguard, not a complete multi-tenant identity system; owner provisioning and recovery still require independent operational verification.

Local CI includes a two-process negative test proving that an administrator session cookie from one differently keyed private instance does not authenticate to another and its contacts do not appear in the second SQLite database. This **does not** establish production network or multi-tenant isolation.

### Batch handoff for verified, approved customers

The offline `scripts/provision_queue.py` command can now process all email-verified, explicitly operator-reviewed applications into separately keyed private workspace Compose configurations, assigning independent randomized administrator bootstrap credentials and unique local ports. This removes repetitive per-customer shell provisioning while retaining a review barrier. For example:

```bash
python3 scripts/provision_queue.py \
  --intake-db /secure/mailnado-intake.db \
  --workspace-root /secure/private-workspaces \
  --port-start 18100 --port-end 18199 --confirm
```

The command does **not** run Docker, send invitations, enable email, create billing subscriptions, or expose a public service. On a dedicated, access-controlled operator host, `--watch --interval-seconds 60 --confirm` optionally polls newly approved applications and generates up to 25 isolated configs per pass; `--max-cycles 3` limits supervised staging runs. The provisioning layer now takes an exclusive filesystem lock during port allocation and directory creation, rejecting concurrent collisions and unsafe workspace roots. Each successfully generated request becomes `provisioned`, and an interrupted claim must follow the guarded recovery workflow below. No generated secrets are printed. The production release still requires an audited control-plane worker, automated deployment, HTTPS routing, owner activation and billing lifecycle before the public self-service checkbox can be completed.

### Explicit SES owner activation invitation delivery

The verified owner handoff now has a separately operator-approved SES delivery command. It reads a protected one-time token file, rechecks that the intake request belongs to an already verified and provisioned owner, and constructs the activation URL from a validated HTTPS-only public origin. It does not send anything unless `--confirm` is supplied. No customer credentials, token, link or message body are printed, and an SES `MessageId` means only provider acceptance, **not** confirmed inbox delivery.

```bash
python3 scripts/deliver_owner_invite.py \
  --intake-db /secure/mailnado-intake.db --request-id REQUEST_ID \
  --token-file /secure/operator-only/owner-REQUEST_ID.token \
  --public-base-url https://mail.example.com \
  --ses-from verified@example.com --aws-region us-east-1 --confirm
```

**Do not run this until the actual customer hostname routes to its correct isolated workspace, `OWNER_ACTIVATION_ENABLED=1` has been enabled on that specific workspace, SES identity is verified, and an operator has confirmed the recipient.** Email is not sent as a side effect of creating configurations or of running the Docker onboarding tests. The CLI uses real AWS SES only when explicitly executed and has been tested with mocked provider clients; real provider delivery evidence remains missing.

### Approved-customer deployment and live-container activation acceptance

The operator can now run `scripts/deploy_reviewed.py` after verified application approval and private workspace configuration. It checks the recorded workspace identity, launches **only** the approved loopback Compose application, confirms its private HTTP health endpoint, and writes a one-time invitation token using the running container's actual named-volume SQLite database. It requires `--confirm`, writes to an existing private token directory, and never prints the token.

```bash
python3 scripts/deploy_reviewed.py --intake-db /secure/mailnado-intake.db \
  --request-id REQUEST_ID --workspace-root /secure/private-workspaces \
  --token-file /secure/operator-only/owner-REQUEST_ID.token --confirm
```

GitHub Actions runs a dedicated `onboarding-docker-smoke` integration test that creates an approved disposable workspace, boots real Docker Compose, issues an owner invitation into that workspace's named database volume, activates its owner and checks successful login. This proves the local container-volume workflow only—not TLS, public account creation, invitation email delivery, Stripe or actual AWS services. Real public customer onboarding remains blocked by those missing production dependencies.

### Guarded verified owner handoff

After an approved workspace configuration has been provisioned **and** its isolated database has been created on the operator-controlled host, `scripts/owner_handoff.py` can issue a one-time activation invitation tied to the verified email in the intake record. It verifies the original workspace slug and port, refuses a foreign database or symlink, and writes the token only to a new mode-0600 file in a private directory. It never prints or emails the token and cannot reactivate an already active owner.

Example on an authorized operator host:

```bash
python3 scripts/owner_handoff.py --intake-db /secure/intake.db \
  --request-id 123 --workspace-root /secure/private-workspaces \
  --workspace-db /secure/private-workspaces/customer-123/workspace-data/mailnado.db \
  --token-file /secure/operator-only/activation-123.txt --confirm
```

**A real deployment must provide the actual workspace database path** (the generated private Compose configuration currently uses a named volume, not the example filesystem path), independently verify HTTPS routing, enable owner activation deliberately, and deliver the invitation securely. Do not expose tokens in logs, shell transcripts, or public issues. This is operator-managed handoff, **not** complete self-service provisioning.

### Recovering interrupted operator-reviewed workspace provisioning

A reviewed application can be left in a `provisioning` state if the provisioning process is interrupted after claiming it. The offline tool now accepts:

```bash
python3 scripts/provision_reviewed.py --intake-db /path/to/intake.db --request-id REQUEST_ID --slug REVIEWED_SLUG --recover-stuck-claim
```

The provisioning transaction now records the claimed workspace slug and port. Recovery must supply exactly that slug. Only an already verified request still marked `provisioning` may be reset to `reviewed`, and only if the corresponding workspace directory is absent. Any existing directory or symlink causes a hard refusal; operators must reconcile the target and database before reissuing provisioning. This does not automate tenant deployment, validate payment status, or make public registration production-ready.

### Operator-initiated encrypted off-host backup drill

The repository includes `scripts/s3_backup_drill.py` to create a consistent SQLite snapshot, require an S3 bucket with versioning enabled, upload with explicit AWS KMS encryption, inspect uploaded metadata, and download the exact object version to an isolated temporary directory for SHA-256 and SQLite integrity checks. It requires `--confirm-upload`. Example usage on an authorized operator host:

```bash
python3 scripts/s3_backup_drill.py --db /path/to/mailnado.db --bucket YOUR_VERSIONED_BUCKET --prefix mailnado/workspace --kms-key YOUR_KMS_KEY_ARN --confirm-upload
```

This code has a mocked-S3 automated test suite; it has **not** run against an actual user's bucket and is not proof of configured backup schedules, AWS IAM least privilege, disaster-recovery time objectives, retention, or a full production restoration. The real off-host backup acceptance gate remains unchecked until those independent results exist.

### Production subscription freshness guard

Paid campaign sending now fails closed in production if the most recent recorded signed Stripe event or operator/worker-verified subscription reconciliation is older than six hours by default. The bound `MAILNADO_SUBSCRIPTION_MAX_AGE_SECONDS` accepts 900–86400 seconds; missing, malformed, too old, and substantially future-dated timestamps deny paid claims. This prevents a permanently stale `active` record from authorizing indefinite delivery through a Stripe outage. Ensure the separately gated reconciliation worker is monitored with a cadence shorter than the freshness threshold; sustained provider outages intentionally pause sends. Private operator-managed installations keep their existing opt-out behavior. This guard is covered in local tests but still requires real Stripe outage and recovery acceptance.

### Opt-in subscription reconciliation

A dedicated `billing-reconcile-worker` profile now reads the existing workspace's Stripe subscription and reconciles it through the strict customer ID, subscription ID and workspace metadata checks already used by the authenticated manual action. It never creates customers, subscriptions, payments or prices, and it is disabled unless the operator explicitly configures `MAILNADO_BILLING_WORKER_ENABLED=1`, sets a Stripe secret and selects the profile. Its polling interval is bounded to 15 minutes–24 hours. External failures do not authorize new entitlement state.

This is a reliability improvement, **not** proof that live Stripe webhooks or payment acceptance are correctly configured. Provider calls, credential scope, missing-event behavior and recovery need staging verification before activation.

### Explicitly gated production SES workers

The production Compose stack now includes a `live-queue-worker` profile and an `ses-event-worker` profile. Neither starts with ordinary `docker compose up`. To prevent accidental delivery, the web service and the delivery worker have **independent opt-in controls** (`MAILNADO_LIVE_WEB_ENABLED` and `MAILNADO_LIVE_WORKER_ENABLED`), both disabled by default. The event worker requires an operator-configured, IAM-restricted `SES_EVENT_QUEUE_URL` and the exact authorized `SES_EVENT_SNS_TOPIC_ARN`. SNS events now require a verified RSA-SHA256 signature (SNS SignatureVersion 2), an AWS SNS HTTPS signing certificate URL for the topic region, and successful integrity verification before processing. Raw or unsigned SQS payloads are rejected and not acknowledged. The SQS queue policy must independently restrict writes to the intended SNS topic; these local tests do not establish that AWS policy is in place. The workers share the same persistent workspace database but have no public ports and run with reduced privileges.

Do not enable any worker profile or either sending control until AWS sender verification, bounce/complaint redrive, suppression, unsubscribe, plan limits, network security and real staging delivery evidence are complete. A syntactically valid Compose file and passing CI are not substitutes for those provider acceptance tests.

### SES/SQS infrastructure prerequisites

The SES event worker now runs a read-only SQS startup preflight before polling. It requires the SQS queue URL and ARN to match the exact SNS topic region and AWS account, an SSE-KMS key, a valid dead-letter queue redrive policy with 3–10 maximum receives, and an SNS `SendMessage` resource-policy statement constrained to the expected topic ARN. It now verifies the actual dead-letter queue exists in that account and region, uses its own SSE-KMS key, and retains failures for 4–14 days. The worker's IAM role therefore needs read-only `sqs:GetQueueUrl` and `sqs:GetQueueAttributes` on the configured dead-letter queue in addition to its narrowly scoped primary queue permissions. It also rejects a separately broad or wildcard `SendMessage` allow even if a restricted SNS allow is present. Without them, the worker refuses to poll or acknowledge events.

This preflight does not prove that the SQS queue policy contains no other permissive statements, that SNS delivery or redrive works, or that AWS IAM and KMS key policies are least privilege. The live queue, DLQ behavior, and provider integration must still be verified independently.

### Live staging preflight

On an authorized staging host, `python scripts/staging_probe.py --json` performs read-only HTTPS, SES verified-domain/DKIM/account-permission and Stripe test-mode API checks. These are preliminary prerequisites only, not live delivery/billing/security acceptance. Do not run using a live Stripe secret key; the script intentionally requires a test-mode key and never prints credentials.

### Evidence required for every gate

- Tenant authentication and authorization: signed integration test records showing two independent customers cannot access one another's data or reports.
- Live sending: verified consent, HTTPS unsubscribe, SES/SQS bounce and complaint tests, provider quotas, suppression, cancellation and unknown-outcome replay checks.
- Billing: signed Stripe test events and application entitlement tests on active, past-due and cancelled subscriptions.
- Hosting: externally reachable TLS, least privilege, verified domain authentication, verified backup restoration and uptime/error alerts.
- Security: external security testing, abuse protection review and documented incident-response plan.

CI runs on pushes, pull requests, daily at 09:17 UTC, and manual workflow dispatch. The daily run can detect newly disclosed dependency vulnerabilities even when application code has not changed. GitHub Actions schedules can be delayed or skipped, so operational alerting should independently monitor failures.

CI now includes a **dependency vulnerability audit** using `pip-audit --strict`. This checks resolved Python packages against known advisories at run time; it may block CI when advisories are found. A clean audit is not a penetration test, security certification, or proof of safe dependency behavior. No vulnerability ignores are configured.

CI also validates the production-oriented Compose topology and HTTPS Caddyfile, builds the Docker image and performs a private loopback `/healthz` smoke test. A successful build and health check do not certify production security, multi-tenant authorization or provider delivery.

Approved-queue multipart HTML delivery now snapshots safe editor blocks and includes text fallback and legal footer in mocked SES tests. Its real-world SES and recipient-client acceptance is still outstanding. Passing unit tests alone is not a production readiness determination.
