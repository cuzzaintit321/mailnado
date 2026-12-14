# iContact capability parity checklist — 2026-12-14

Source basis: public descriptions of iContact in 2026, including G2,
Capterra and TechRadar (April 2026). Exact vendor tiers and availability may change.
This is a feature audit, not a claim of competitive equivalence.

| iContact capability | MailNado status | Validation needed |
| --- | --- | --- |
| Subscriber CRUD and CSV import | Implemented | Scale/edge-case testing |
| Recorded consent and unsubscribes | Partial | End-to-end public unsubscribe tests and compliance review |
| Contact custom fields and tags | Implemented in private operator workspace | UI and migration tests; no customer-scale verification |
| List grouping and segment rules | Partial; domain, name and exact tag | Complex filter builder, segment performance |
| Email designer and templates | Partial; saved safe block editor, HTML preview/export and immutable approved-queue HTML snapshots with text fallback | Drag-and-drop, asset management, WYSIWYG, live SES/recipient-client verification |
| Scheduled campaign sends | Partial; opt-in SES queue | Live SES integration, quotas, deliverability |
| Delivery/bounce/complaint reporting | Partial SES event reconciliation | Production SNS/SQS integration |
| Open/click/conversion reporting | Partial; authenticated import and deduplicated aggregation of operator-supplied open/click events for known SES recipient IDs; operator-imported conversions matched to SES provider/recipient IDs, no tracking | Trusted provider integration, tracking consent, verified conversions and scanner filtering |
| A/B subject-line experiments | Partial; reproducible split for queued recipients | Live integration, conversions, significance, winner logic |
| Signup forms | Partial; inactive-by-default forms with double opt-in | SES staging, bot resistance, external rate limiting and abuse review |
| Landing pages | Partial; hosted branded template and form | Drag-and-drop editor, conversion analytics, production hosting |
| Multi-step automation and autoresponders | Partial; manual or confirmed-signup-triggered multi-step wait/campaign dry runs, no sends | Event triggers, visual branching, live safeguards and worker |
| Personalized content | Partial; name, email and saved custom-field merge tokens with fallbacks | Live verification, conditional blocks |
| Email verification | Missing | External verification service / results |
| Spam/content preflight checks | Partial; offline advisory heuristics and operator checklist | Authentic provider spam testing, deliverability review |
| AI subject/content writing | Partial; opt-in operator review of Responses API suggestions | Provider billing/configuration, live integration and editorial controls |
| Social publishing | Partial; manual social drafts, planned UTC times, workflow states and CSV export | Authorized OAuth, real scheduled posting and platform APIs |
| Third-party integrations | Partial; scoped, revocable Bearer API for contact/campaign reads, suppressions and tag updates | OAuth, webhook subscriptions, CRM/ecommerce integrations, external security tests |
| Team roles | Partial; operator-created read-only viewers, immediate revocation and local audit | Full RBAC, delegated editing, SSO and independent security tests |
| Customer self-service signup | Missing | Verification, recovery, MFA and tenant isolation |
| Stripe subscriptions | Partial | Tenant billing enforcement; live integration |
| Managed commercial hosting | Missing | TLS, operational alerting, backups, compliance |

Commercial release requires meeting RELEASE.md plus full integration and security checks.
Do not remove the development-preview README notice based on this checklist alone.
