# Commercial release acceptance checklist

The README development-preview notice stays until the following are implemented and verified.

- [ ] Tenant-isolated self-service registration, email verification, account recovery and abuse controls.
- [ ] Durable live campaign queue with explicit approval, scheduling, cancellation, consent rechecks, provider quotas, duplicate prevention and uncertain-outcome reconciliation.
- [ ] Authenticated provider event ingestion configured and tested against real SES/SQS infrastructure.
- [ ] Tenant isolation, authentication, authorization and rate-limit integration tests.
- [ ] Deployment with TLS, verified sending domain, restricted AWS permissions, backups and tested restoration.
- [ ] End-to-end staging test with consenting test recipients and independent security review.

Passing unit tests alone is not a production readiness determination.
